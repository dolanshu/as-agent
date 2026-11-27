"""Pure rule functions for as-agent-loop hooks (plan §5.1 / §5.2).

check_bash / check_write return (rule_id, message) on deny and (None, "")
on allow. They are pure (no I/O, no exit) so selftest can import and probe
them directly. Rule ids are the single numbering used in stderr messages,
audit lines, and the misfire statistics (plan §5.0).

2026-11-27 review batch: C1 (glob / trailing-slash / normpath-equivalent
root+home operands, `--` operand loss), M1 (basename match, git global
options, bash -c / xargs / command-substitution recursion, --no-verif
abbreviation), M7 (realpath / normcase / backslash / relative cwd / delete
tools) and S1 (hook-skip flag narrowed to commit-segment tokens) closed.
"""

import os
import re
import shlex

# WHY: tool names differ per IDE and per display name (P0 measured
# tool_name=RunCommand / llm_tool_name=Shell); match case-insensitively on
# the union of known variants, and never assume the exact spelling.
SHELL_TOOLS = {"bash", "run_in_terminal", "shell", "run_command", "runcommand"}
# Review M7: delete tools join the write surface — deleting an execution
# artifact YAML bypasses the CLI channel exactly like writing one.
WRITE_TOOLS = {
    "write", "create_file", "edit", "search_replace", "edit_file", "multiedit",
    "applypatch", "delete_file", "delete_files", "deletefile",
}

# §12 A-1 / A-2 defaults: R-BASH-006 (git add -A / . / commit -a) and
# R-BASH-007 (bash-level bypass of the execution-yaml write channel) ship
# disabled pending maintainer ruling; enabling requires a selftest case pair.
R_BASH_006_ENABLED = False
R_BASH_007_ENABLED = False

_ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_PREFIXES = {"sudo", "command", "env", "nohup"}
_HOME = os.path.normpath(os.path.expanduser("~"))
_SHELL_WRAPPERS = {"bash", "sh", "zsh", "dash", "ksh"}
# WHY(M1): git accepts global options BEFORE the subcommand; stop.py itself
# uses `git -C <root>`, so skipping them is not a theoretical hardening.
_GIT_GLOBAL_VALUE_OPTS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path"}
_GIT_GLOBAL_FLAGS = {"--no-pager", "-p", "--paginate", "--bare", "--no-optional-locks",
                     "--literal-pathspecs", "--no-literal-pathspecs", "--case-sensitive"}
# WHY(M1): command substitution smuggles a dangerous tail past segment split.
_SUBST_RE = re.compile(r"\$\(([^)]*)\)|`([^`]*)`")
# WHY(S1): git matches long options by unambiguous prefix, so --no-verif is
# accepted by git; token-level prefix match inside the commit segment closes
# the abbreviation hole without the whole-line substring false positives.
_NO_VERIFY_RE = re.compile(r"^--no-verif")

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


def _norm_abs(path, base, repo_root=None):
    expanded = os.path.expandvars(os.path.expanduser(path))
    if not os.path.isabs(expanded):
        b = base or repo_root or ""
        # WHY(M7): cwd itself may be relative ("." in payloads) — anchor it
        # to the repo root before joining.
        if b and not os.path.isabs(b):
            b = os.path.join(repo_root or "", b)
        expanded = os.path.join(b, expanded) if b else expanded
    return os.path.normpath(expanded)


def _deny_base(p):
    """WHY(C1): the natural ways to wipe root or home carry a glob tail, a
    trailing slash, or a normpath-equivalent spelling (//, /./) that the old
    literal comparison missed. Strip the glob first, expand, normalize, then
    compare against / and $HOME; os.path.normpath("//") keeps "//", so a
    slash-stripped empty string is the extra root spelling."""
    p = re.split(r"[*?\[]", p, maxsplit=1)[0]
    try:
        n = os.path.normpath(os.path.expandvars(os.path.expanduser(p)))
    except Exception:
        return False
    return n in (os.sep, _HOME) or n.strip(os.sep) == ""


def _dangerous_rm_operand(op, repo_root, cwd):
    """Plan §5.1: deny empty /, ~, $HOME, ., .., repo root, in-repo paths
    outside tmp/ and output/, and any path containing '..'."""
    raw = op.strip()
    if not raw or raw in ("/", ".", "..", "~", "$HOME"):
        return True
    if _deny_base(raw) or _deny_base(os.path.dirname(raw)):
        return True
    expanded = os.path.expandvars(os.path.expanduser(raw))
    if ".." in re.split(r"[\\/]", expanded):
        return True
    base = cwd if cwd else repo_root
    abs_p = _norm_abs(raw, base, repo_root)
    if not repo_root:
        # Without a root we can only judge the unambiguous cases above.
        return False
    root_p = os.path.normpath(repo_root)
    if abs_p == root_p:
        return True
    if abs_p.startswith(root_p + os.sep):
        rel = os.path.relpath(abs_p, root_p)
        head = rel.replace("\\", "/").split("/")[0] if rel and rel not in (".", "..") else rel
        # A-2 default: only tmp/ and output/ are whitelisted for rm -rf.
        return head not in ("tmp", "output")
    return False


def _rm_dangerous(tokens, repo_root, cwd):
    letters = ""
    longs = set()
    operands = []
    seen_ddash = False
    for tok in tokens[1:]:
        # WHY(C1): `--` ends option parsing — the rest are operands, not
        # something to discard (discarding made `rm -rf -- tmp/x` look like a
        # bare recursive force delete and misfire).
        if seen_ddash:
            operands.append(tok)
        elif tok == "--":
            seen_ddash = True
        elif tok.startswith("--"):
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


def _git_clean_dangerous(rest):
    short = ""
    longs = set()
    for tok in rest:
        if tok.startswith("--"):
            longs.add(tok[2:])
        elif tok.startswith("-") and len(tok) > 1:
            short += tok[1:]
    dry = "n" in short or "dry-run" in longs
    force = "f" in short or "force" in longs
    return force and not dry


def _git_subcommand(tokens):
    """WHY(M1): git global options (-C / -c / --git-dir …) precede the
    subcommand; skipping them is what makes `git -C . push` match."""
    i = 1
    while i < len(tokens):
        t = tokens[i]
        if t in _GIT_GLOBAL_VALUE_OPTS:
            i += 2
            continue
        if "=" in t and t.split("=", 1)[0] in _GIT_GLOBAL_VALUE_OPTS:
            i += 1
            continue
        if t in _GIT_GLOBAL_FLAGS:
            i += 1
            continue
        break
    if i >= len(tokens):
        return None, []
    return tokens[i], tokens[i + 1:]


def _tokens_deny(tokens, repo_root, cwd, depth):
    head = os.path.basename(tokens[0])
    if head == "rm" and _rm_dangerous(tokens, repo_root, cwd):
        return "R-BASH-001"
    if head == "git" and len(tokens) > 1:
        sub, rest = _git_subcommand(tokens)
        if sub == "push":
            return "R-BASH-002"
        if sub == "remote" and len(rest) > 1 and rest[0] == "add":
            return "R-BASH-002b"
        if sub == "reset" and "--hard" in rest:
            return "R-BASH-003"
        if sub == "clean" and _git_clean_dangerous(rest):
            return "R-BASH-004"
        if sub == "commit":
            for tok in rest:
                if tok == "-n" or _NO_VERIFY_RE.match(tok):
                    return "R-BASH-005"
            if R_BASH_006_ENABLED and "-a" in rest:
                return "R-BASH-006"
        if sub == "add" and R_BASH_006_ENABLED:
            if "-A" in rest or "--all" in rest or "." in rest:
                return "R-BASH-006"
        return None
    if depth < 3:
        # WHY(M1): shell -c strings and xargs payloads run the same
        # dangerous commands one level deeper; recurse with a depth cap.
        if head in _SHELL_WRAPPERS:
            for j in range(1, len(tokens)):
                t = tokens[j]
                if t == "--":
                    break
                if t.startswith("-") and "c" in t and j + 1 < len(tokens):
                    rule = _inner_deny(tokens[j + 1], repo_root, cwd, depth)
                    if rule:
                        return rule
                    break
        if head == "xargs":
            for k in range(1, len(tokens)):
                if not tokens[k].startswith("-"):
                    rule = _tokens_deny(tokens[k:], repo_root, cwd, depth + 1)
                    if rule:
                        return rule
                    break
    return None


def _inner_deny(inner, repo_root, cwd, depth):
    for iseg in re.split(r"\r?\n|;|&&|\|\||\|", inner):
        iseg = iseg.strip()
        if not iseg:
            continue
        rule = _segment_deny(iseg, repo_root, cwd, depth + 1)
        if rule:
            return rule
    return None


def _segment_deny(seg, repo_root, cwd, depth=0):
    try:
        tokens = shlex.split(seg)
    except ValueError:
        # WHY: unbalanced quotes etc. — fall back to whitespace splitting,
        # conservative (prefer under-blocking; gate/precheck still backstop).
        tokens = seg.split()
    tokens = _strip_prefix(tokens)
    if not tokens:
        return None
    return _tokens_deny(tokens, repo_root, cwd, depth)


def check_bash(command, repo_root=None, cwd=None):
    """Return (rule_id, message) for a shell command line, or (None, "").
    Segments are split on newline / ; / && / || / | so compound commands
    cannot smuggle a dangerous tail (plan §5.1)."""
    if not command or not isinstance(command, str):
        return None, ""
    # WHY(M1): command substitution is evaluated by the shell inside the
    # same line; scan its body too (one level, capped by depth in segments).
    for m in _SUBST_RE.finditer(command):
        inner = m.group(1) if m.group(1) is not None else m.group(2)
        rule = _inner_deny(inner, repo_root, cwd, 0)
        if rule:
            return rule, message_for(rule)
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
    """Return (rule_id, message) for a Write/Edit/Delete target path, or
    (None, ""). R-WRITE-001: execution/**/*.yaml|yml (CLI is the only write
    channel). R-WRITE-002: anything under .git/. execution/**/*.md stays
    allowed — solution/retro/self_critic are legitimate Write-tool documents.

    WHY(M7): realpath resolves symlink hops (tmp/link -> execution) and
    normcase folds case where the filesystem does; backslashes are split as
    separators so a Windows-spelled in-repo path cannot hide an execution
    target; the head comparison is lowercased to match case-insensitive FS."""
    if not path or not isinstance(path, str):
        return None, ""
    if not repo_root:
        return None, ""
    base = cwd if cwd else repo_root
    abs_p = _norm_abs(path.strip(), base, repo_root)
    try:
        abs_r = os.path.realpath(abs_p)
        root_p = os.path.realpath(repo_root)
    except OSError:
        abs_r = abs_p
        root_p = os.path.normpath(repo_root)
    abs_c = os.path.normcase(abs_r)
    root_c = os.path.normcase(root_p)
    if not (abs_c == root_c or abs_c.startswith(root_c + os.sep)):
        return None, ""
    rel = os.path.relpath(abs_r, root_p)
    head = rel.replace("\\", "/").split("/")[0].lower() if rel and rel not in (".", "..") else rel
    if head == ".git":
        return "R-WRITE-002", message_for("R-WRITE-002")
    if head == "execution" and abs_c.lower().endswith((".yaml", ".yml")):
        return "R-WRITE-001", message_for("R-WRITE-001")
    return None, ""
