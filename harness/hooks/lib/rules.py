"""Pure rule functions for as-agent-loop hooks (plan §5.1 / §5.2).

check_bash / check_write return (rule_id, message) on deny and (None, "")
on allow. They are pure (no I/O, no exit) so selftest can import and probe
them directly. Rule ids are the single numbering used in stderr messages,
audit lines, and the misfire statistics (plan §5.0).
"""

import os
import re
import shlex

# WHY: tool names differ per IDE and per display name (P0 measured
# tool_name=RunCommand / llm_tool_name=Shell); match case-insensitively on
# the union of known variants, and never assume the exact spelling.
SHELL_TOOLS = {"bash", "run_in_terminal", "shell", "run_command", "runcommand"}
WRITE_TOOLS = {"write", "create_file", "edit", "search_replace", "edit_file", "multiedit", "applypatch"}

# §12 A-1 / A-2 defaults: R-BASH-006 (git add -A / . / commit -a) and
# R-BASH-007 (bash-level bypass of the execution-yaml write channel) ship
# disabled pending maintainer ruling; enabling requires a selftest case pair.
R_BASH_006_ENABLED = False
R_BASH_007_ENABLED = False

_ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_PREFIXES = {"sudo", "command", "env", "nohup"}

_REASONS = {
    "R-BASH-001": (
        "递归强删（rm 同时带 r/R 与 f）命中危险操作数（仓内路径 / 家目录 / 根 / 含 ..）",
        "删除单个文件用 rm -f <file>；清理临时产物仅允许 tmp/ 与 output/ 目录",
    ),
    "R-BASH-002": ("git push 被本仓明令禁止（块 D：不 push）", "产物只落本地 commit，由维护者决定分发"),
    "R-BASH-002b": ("不得新增 git remote（块 D）", "保持 origin 现状；确需变更由维护者执行"),
    "R-BASH-003": ("git reset --hard 会丢弃工作树变更（块 D）", "恢复单个文件用 git restore --source=<rev> -- <path>"),
    "R-BASH-004": ("git clean -f 会删除未跟踪文件（块 D）", "先用 git clean -n 预览；确需清理用 rm -f 逐个删除"),
    "R-BASH-005": ("跳过 git hook（--no-verify / commit -n）被块 D 禁止", "commit 必须走完整检查；修复 hook 报错而不是绕过它"),
    "R-BASH-006": ("批量暂存（git add -A / . / commit -a）违反 explicit-path 纪律", "逐个 git add <具体文件>"),
    "R-BASH-007": ("Bash 内直写 execution/ 制品 YAML（绕过 CLI 唯一写入通道）", "用 append_task.py / update_status.py / update_requirement.py / archive_round.py"),
    "R-WRITE-001": (
        "直接写 execution/ 制品 YAML 违反“制品只经 mutating CLI 写入”（块 A）",
        "用 append_task.py / update_status.py / update_requirement.py / archive_round.py 写入",
    ),
    "R-WRITE-002": ("直接写 .git/ 内部文件（块 D：不破坏 git 状态）", "用 git 子命令操作 git 状态"),
}


def message_for(rule):
    reason, advice = _REASONS[rule]
    return "%s；替代做法：%s" % (reason, advice)


def _strip_prefix(tokens):
    """Allow sudo/command/env prefixes and leading VAR=value assignments
    before the real command word (plan §5.1)."""
    while tokens:
        tok = tokens[0]
        if tok in _PREFIXES or _ENV_ASSIGN_RE.match(tok):
            tokens.pop(0)
            continue
        break
    return tokens


def _norm_abs(path, base):
    expanded = os.path.expandvars(os.path.expanduser(path))
    if not os.path.isabs(expanded) and base:
        expanded = os.path.join(base, expanded)
    return os.path.normpath(expanded)


def _dangerous_rm_operand(op, repo_root, cwd):
    """Plan §5.1: deny empty /, ~, $HOME, ., .., repo root, in-repo paths
    outside tmp/ and output/, and any path containing '..'."""
    raw = op.strip()
    if raw in ("/", ".", "..", "~", "$HOME"):
        return True
    expanded = os.path.expandvars(os.path.expanduser(raw))
    if expanded == os.path.expanduser("~"):
        return True
    if ".." in expanded.split("/"):
        return True
    base = cwd if cwd else repo_root
    abs_p = _norm_abs(raw, base)
    if not repo_root:
        # Without a root we can only judge the unambiguous cases above.
        return False
    root_p = os.path.normpath(repo_root)
    if abs_p == root_p:
        return True
    if abs_p.startswith(root_p + os.sep):
        rel = os.path.relpath(abs_p, root_p)
        head = rel.split(os.sep)[0] if rel and rel not in (".", "..") else rel
        # A-2 default: only tmp/ and output/ are whitelisted for rm -rf.
        return head not in ("tmp", "output")
    return False


def _rm_dangerous(tokens, repo_root, cwd):
    letters = ""
    longs = set()
    operands = []
    for tok in tokens[1:]:
        if tok == "--":
            break
        if tok.startswith("--"):
            longs.add(tok[2:])
        elif tok.startswith("-") and len(tok) > 1:
            letters += tok[1:].lstrip("-")
        else:
            operands.append(tok)
    recursive = "r" in letters or "R" in letters or "recursive" in longs
    force = "f" in letters or "force" in longs
    if not (recursive and force):
        return False
    if not operands:
        return True  # bare `rm -rf` with no operand: deny (plan §5.1 “空”)
    return any(_dangerous_rm_operand(op, repo_root, cwd) for op in operands)


def _git_clean_dangerous(tokens):
    short = ""
    longs = set()
    for tok in tokens[2:]:
        if tok.startswith("--"):
            longs.add(tok[2:])
        elif tok.startswith("-") and len(tok) > 1:
            short += tok[1:]
    dry = "n" in short or "dry-run" in longs
    force = "f" in short or "force" in longs
    return force and not dry


def _segment_deny(seg, repo_root, cwd):
    try:
        tokens = shlex.split(seg)
    except ValueError:
        # WHY: unbalanced quotes etc. — fall back to whitespace splitting,
        # conservative (prefer under-blocking; gate/precheck still backstop).
        tokens = seg.split()
    tokens = _strip_prefix(tokens)
    if not tokens:
        return None
    head = tokens[0]
    if head == "rm" and _rm_dangerous(tokens, repo_root, cwd):
        return "R-BASH-001"
    if head == "git" and len(tokens) > 1:
        sub = tokens[1]
        rest = tokens[2:]
        if sub == "push":
            return "R-BASH-002"
        if sub == "remote" and len(rest) > 1 and rest[0] == "add":
            return "R-BASH-002b"
        if sub == "reset" and "--hard" in rest:
            return "R-BASH-003"
        if sub == "clean" and _git_clean_dangerous(tokens):
            return "R-BASH-004"
        if sub == "commit":
            if "-n" in rest:
                return "R-BASH-005"
            if R_BASH_006_ENABLED and "-a" in rest:
                return "R-BASH-006"
        if sub == "add" and R_BASH_006_ENABLED:
            if "-A" in rest or "--all" in rest or "." in rest:
                return "R-BASH-006"
    return None


def check_bash(command, repo_root=None, cwd=None):
    """Return (rule_id, message) for a shell command line, or (None, "").
    Segments are split on newline / ; / && / || / | so compound commands
    cannot smuggle a dangerous tail (plan §5.1)."""
    if not command or not isinstance(command, str):
        return None, ""
    if "--no-verify" in command:
        return "R-BASH-005", message_for("R-BASH-005")
    for seg in re.split(r"\r?\n|;|&&|\|\||\|", command):
        seg = seg.strip()
        if not seg:
            continue
        rule = _segment_deny(seg, repo_root, cwd)
        if rule:
            return rule, message_for(rule)
    if R_BASH_007_ENABLED:
        # A-2 default OFF: bash-level writes into execution/ artifacts.
        if re.search(r"execution/[^\s\"'`]*\.(yaml|yml)\b", command) and re.search(r">|tee\b|python3?\s+-c", command):
            return "R-BASH-007", message_for("R-BASH-007")
    return None, ""


def check_write(path, cwd=None, repo_root=None):
    """Return (rule_id, message) for a Write/Edit target path, or (None, "").
    R-WRITE-001: execution/**/*.yaml|yml (CLI is the only write channel).
    R-WRITE-002: anything under .git/. execution/**/*.md stays allowed —
    solution/retro/self_critic are legitimate Write-tool documents."""
    if not path or not isinstance(path, str):
        return None, ""
    if not repo_root:
        return None, ""
    base = cwd if cwd else repo_root
    abs_p = _norm_abs(path.strip(), base)
    root_p = os.path.normpath(repo_root)
    if not (abs_p == root_p or abs_p.startswith(root_p + os.sep)):
        return None, ""
    rel = os.path.relpath(abs_p, root_p)
    head = rel.split(os.sep)[0] if rel and rel not in (".", "..") else rel
    if head == ".git":
        return "R-WRITE-002", message_for("R-WRITE-002")
    if head == "execution" and abs_p.lower().endswith((".yaml", ".yml")):
        return "R-WRITE-001", message_for("R-WRITE-001")
    return None, ""
