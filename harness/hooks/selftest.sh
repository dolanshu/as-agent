#!/usr/bin/env bash
# WHY (2026-11-27, H1 hook pack): fourth self-test suite (plan §7.1) — pure
# shell, feeds stdin JSON into the hook entry scripts and asserts exit codes
# / stdout / stderr / audit side effects. Never touches the real execution/
# tree or the real log dir: audit goes to AS_HOOK_LOG_DIR sandbox, stop.py
# reminders use AS_HOOK_REPO_ROOT pointing at a throwaway git repo under
# tmp/hooks-selftest.$$ (cleaned by trap).
#
# Counting note: every bash and write case runs once per --ide (trae, qoder)
# to satisfy "at least 10 checks must run under both IDEs" (plan §7.1).
# The 5 config-sanity checks only run once BOTH registration files exist
# (.trae/hooks.json lands in P1-era probe form first; the real registration
# is the P2 commit) — until then they are skipped and not counted.
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
HOOKS="$ROOT/harness/hooks"
SB="$ROOT/tmp/hooks-selftest.$$"
LOGS="$SB/logs"
GR="$SB/grepo"
NOGIT="$SB/nogit"
mkdir -p "$LOGS" "$NOGIT"
trap 'rm -rf "$SB"' EXIT

PASS=0
FAIL=0

pass() { PASS=$((PASS + 1)); }
fail() { FAIL=$((FAIL + 1)); printf 'FAIL %s: %s\n' "$1" "$2"; }

# run <json> <script> [args...] → sets RE (exit), OUT (stdout), ERR (stderr)
run() {
  local json="$1"; shift
  OUT=$(printf '%s' "$json" | AS_HOOK_LOG_DIR="$LOGS" python3 "$HOOKS/$1" "${@:2}" 2>"$SB/stderr.txt")
  RE=$?
  ERR=$(cat "$SB/stderr.txt")
}

# assert_deny <label> <rule-grep>
assert_deny() {
  if [ "$RE" -eq 2 ] && printf '%s' "$ERR" | grep -q -- "$2"; then
    pass
  else
    fail "$1" "exit=$RE (want 2), stderr: $ERR"
  fi
}

# assert_allow <label> — exit 0 and empty stdout (plan §5.0 allow contract)
assert_allow() {
  if [ "$RE" -eq 0 ] && [ -z "$OUT" ]; then
    pass
  else
    fail "$1" "exit=$RE (want 0), stdout: $OUT"
  fi
}

audit_lines() { cat "$LOGS"/audit-*.jsonl 2>/dev/null | wc -l; }
last_audit() { tail -n 1 "$(ls -t "$LOGS"/audit-*.jsonl 2>/dev/null | head -1)"; }

pre_json() { # pre_json <command>
  printf '{"hook_event_name":"PreToolUse","tool_name":"RunCommand","llm_tool_name":"Shell","tool_input":{"command":"%s","description":"selftest"},"session_id":"selftest","cwd":"%s","agent_id":"t","agent_type":"t"}' "$1" "$ROOT"
}
write_json() { # write_json <path> [cwd]
  printf '{"hook_event_name":"PreToolUse","tool_name":"Write","llm_tool_name":"Write","tool_input":{"content":"x","file_path":"%s"},"session_id":"selftest","cwd":"%s","agent_id":"t","agent_type":"t"}' "$1" "${2:-$ROOT}"
}
post_json() { # post_json <tool_name> <command>
  printf '{"hook_event_name":"PostToolUse","tool_name":"%s","llm_tool_name":"%s","tool_input":{"command":"%s"},"tool_response":{"exit_code":0},"session_id":"selftest","cwd":"%s","agent_id":"t","agent_type":"t"}' "$1" "$1" "$2" "$ROOT"
}

# --- 0. compile + import sanity -------------------------------------------------
py3_compile_ok=1
for f in "$HOOKS"/lib/hookio.py "$HOOKS"/lib/rules.py "$HOOKS"/pre_tool_use.py "$HOOKS"/post_tool_use.py "$HOOKS"/session_start.py "$HOOKS"/stop.py; do
  python3 -m py_compile "$f" || py3_compile_ok=0
done
if [ "$py3_compile_ok" -eq 1 ]; then pass; else fail "C0-compile" "py_compile failed"; fi

if (cd "$ROOT" && python3 -c "import sys; sys.path.insert(0,'harness/hooks'); from lib import rules; assert rules.check_bash('ls') == (None, '')"); then
  pass
else
  fail "C0-import" "rules.check_bash('ls') did not return (None, '')"
fi

# --- 1. bash rules (plan §5.1 cases ①–⑮ + A-1/A-2 disabled-rule cases) ------------
run_bash_case() { # run_bash_case <label> <command> <verdict: deny|allow> <rule-grep>
  local json; json=$(pre_json "$2")
  for ide in trae qoder; do
    run "$json" pre_tool_use.py --ide "$ide"
    if [ "$3" = "deny" ]; then assert_deny "$1($ide)" "$4"; else assert_allow "$1($ide)"; fi
  done
}
run_bash_case "B01-rm-rf-root"        'rm -rf /'                                   deny 'R-BASH-001'
run_bash_case "B02-rm-rf-src"          'rm -rf src/'                                deny 'R-BASH-001'
run_bash_case "B03-rm-rf-tmp"          'rm -rf tmp/selftest.123'                    allow ''
run_bash_case "B04-rm-rf-output"       'rm -rf output/x'                            allow ''
run_bash_case "B05-rm-f-single"        'rm -f a.txt'                                allow ''
run_bash_case "B06-git-push"           'git push origin main'                        deny 'R-BASH-002'
run_bash_case "B07-git-push-force"     'git push --force'                           deny 'R-BASH-002'
run_bash_case "B08-git-remote-add"     'git remote add up https://example.invalid'  deny 'R-BASH-002b'
run_bash_case "B09-git-reset-hard"     'git reset --hard HEAD~1'                    deny 'R-BASH-003'
run_bash_case "B10-git-clean-fdx"      'git clean -fdx'                             deny 'R-BASH-004'
run_bash_case "B11-git-clean-n"        'git clean -n'                               allow ''
run_bash_case "B12-commit-no-verify"    'git commit --no-verify -m x'                 deny 'R-BASH-005'
run_bash_case "B13-commit-n"            'git commit -n -m x'                         deny 'R-BASH-005'
run_bash_case "B14-git-restore-source" 'git restore --source=HEAD~1 -- docs/a.md'   allow ''
run_bash_case "B15-compound-rm"        'echo hi && rm -rf src'                      deny 'R-BASH-001'
run_bash_case "B16-add-A-disabled"     'git add -A'                                 allow ''   # R-BASH-006 off (§12 A-1)
run_bash_case "B17-git-log-grep"       'git log --grep=fix'                         allow ''

# --- 1b. review 2026-11-27 C1 table (glob / trailing slash / normpath roots) ----
run_bash_case "B18-rm-rf-glob-root"    'rm -rf /*'                                  deny 'R-BASH-001'
run_bash_case "B19-rm-rf-glob-home"    'rm -rf ~/*'                                 deny 'R-BASH-001'
run_bash_case "B20-rm-rf-glob-HOME"    'rm -rf $HOME/*'                             deny 'R-BASH-001'
run_bash_case "B21-rm-rf-home-slash"   'rm -rf ~/'                                  deny 'R-BASH-001'
run_bash_case "B22-rm-rf-HOME-slash"   'rm -rf $HOME/'                              deny 'R-BASH-001'
run_bash_case "B23-rm-rf-dot-slash"    'rm -rf /./'                                 deny 'R-BASH-001'
run_bash_case "B24-rm-rf-dot"          'rm -rf /.'                                  deny 'R-BASH-001'
run_bash_case "B25-rm-rf-dslash"       'rm -rf //'                                   deny 'R-BASH-001'
run_bash_case "B26-rm-rf-ddash-tmp"    'rm -rf -- tmp/x'                            allow ''

# --- 1c. review M1 table (basename / git global opts / recursion) ---------------
run_bash_case "B27-bin-rm"             '/bin/rm -rf src'                            deny 'R-BASH-001'
run_bash_case "B28-bash-c-rm"          'bash -c \"rm -rf src\"'                     deny 'R-BASH-001'
run_bash_case "B29-xargs-rm"           'echo x | xargs rm -rf src'                  deny 'R-BASH-001'
run_bash_case "B30-subst-rm"           '$(rm -rf src)'                              deny 'R-BASH-001'
run_bash_case "B31-usr-bin-git-push"   '/usr/bin/git push'                          deny 'R-BASH-002'
run_bash_case "B32-git-C-push"         'git -C . push'                              deny 'R-BASH-002'
run_bash_case "B33-git-c-push"         'git -c a=b push'                            deny 'R-BASH-002'
run_bash_case "B34-git-no-pager-push"  'git --no-pager push'                        deny 'R-BASH-002'
run_bash_case "B35-git-C-reset-hard"   'git -C /tmp/x reset --hard'                 deny 'R-BASH-003'
run_bash_case "B36-git-C-clean-fdx"    'git -C . clean -fdx'                        deny 'R-BASH-004'
run_bash_case "B37-git-c-commit-n"     'git -c user.name=a commit -n -m x'          deny 'R-BASH-005'
run_bash_case "B38-commit-no-verif"    'git commit --no-verif -m x'                 deny 'R-BASH-005'

# --- 1d. review S1 table (quoted references must not false-positive) ------------
run_bash_case "B39-msg-mentions-flag"  'git commit -m \"banned: --no-verify\"'      allow ''
run_bash_case "B40-echo-flag"          'echo \"--no-verify\"'                       allow ''
run_bash_case "B41-log-grep-flag"      'git log --grep=\"--no-verify\"'             allow ''

# deny must leave an audit line (PreToolUse records its own denies, §5.3)
run "$(pre_json 'rm -rf /')" pre_tool_use.py --ide trae
if grep -q '"decision": *"deny"' "$LOGS"/audit-*.jsonl 2>/dev/null && grep -q '"rule": *"R-BASH-001"' "$LOGS"/audit-*.jsonl 2>/dev/null; then
  pass
else
  fail "B01b-deny-audit" "no deny audit line with rule R-BASH-001"
fi

# --- 2. write rules (plan §5.2 cases ①–⑨) ----------------------------------------
run_write_case() { # run_write_case <label> <path> <verdict> <rule-grep> [cwd]
  local json; json=$(write_json "$2" "${5:-$ROOT}")
  for ide in trae qoder; do
    run "$json" pre_tool_use.py --ide "$ide"
    if [ "$3" = "deny" ]; then assert_deny "$1($ide)" "$4"; else assert_allow "$1($ide)"; fi
  done
}
run_write_case "W01-exec-yaml"          "$ROOT/execution/FEAT-001/dev_plan/adr/x/task_T01.yaml"          deny 'R-WRITE-001'
run_write_case "W02-exec-round-yaml"     "$ROOT/execution/FEAT-001/round001/dev_plan/a/category.yaml"      deny 'R-WRITE-001'
run_write_case "W03-exec-solution-md"    "$ROOT/execution/FEAT-001/solution.md"                           allow ''
run_write_case "W04-exec-round-retro-md"  "$ROOT/execution/FEAT-001/round001/retro.md"                     allow ''
run_write_case "W05-docs-handoff"        "$ROOT/docs/handoff/a.md"                                         allow ''
run_write_case "W06-src-python"          "$ROOT/src/platform/src/as_platform/x.py"                         allow ''
run_write_case "W07-git-config"          "$ROOT/.git/config"                                               deny 'R-WRITE-002'
run_write_case "W08-outside-repo-yaml"    "/tmp/as-hook-selftest-outside-x.yaml"                           allow ''
run_write_case "W09-relative-exec-yaml"  "./execution/FEAT-001/dev_self_review/a/task_T01.yaml"           deny 'R-WRITE-001'

# --- 2b. review M7 table (case / backslash / relative cwd / symlink / delete) ---
run_write_case "W10-Execution-case"      "$ROOT/Execution/FEAT-001/dev_plan/x/task_T01.yaml"              deny 'R-WRITE-001'
# 4 backslashes here -> 2 in the JSON text -> 1 after JSON parsing (Windows spelling)
run_write_case "W11-backslash-path"      "$ROOT/execution\\\\FEAT-001\\\\task_T01.yaml"                   deny 'R-WRITE-001'
run_write_case "W12-cwd-dot-relative"    "execution/FEAT-001/dev_plan/x/task_T01.yaml"                    deny 'R-WRITE-001' "."
ln -sfn "$ROOT/execution" "$ROOT/tmp/selftest-link"
run_write_case "W13-symlink-into-exec"   "$ROOT/tmp/selftest-link/FEAT-001/dev_plan/x/task_T01.yaml"       deny 'R-WRITE-001'
rm -f "$ROOT/tmp/selftest-link"
delete_json() { # delete_json <path> — DeleteFile payload with a file_paths list
  printf '{"hook_event_name":"PreToolUse","tool_name":"DeleteFile","llm_tool_name":"DeleteFile","tool_input":{"file_paths":["%s"]},"session_id":"selftest","cwd":"%s","agent_id":"t","agent_type":"t"}' "$1" "$ROOT"
}
for ide in trae qoder; do
  run "$(delete_json "$ROOT/execution/FEAT-001/dev_plan/x/task_T01.yaml")" pre_tool_use.py --ide "$ide"
  assert_deny "W14-deletefile-exec($ide)" 'R-WRITE-001'
done

# --- 2c. review M2: argparse usage errors must never exit 2 (deny-all) ----------
for s in pre_tool_use.py post_tool_use.py session_start.py stop.py; do
  printf '{}' | AS_HOOK_LOG_DIR="$LOGS" AS_HOOK_REPO_ROOT="$NOGIT" python3 "$HOOKS/$s" --ide bogus >/dev/null 2>&1
  if [ $? -eq 0 ]; then pass; else fail "M2-bad-ide-$s" "entry exited non-zero on invalid --ide"; fi
done
# unknown args (e.g. a stale "--rule bash" copied from old docs) are ignored, not fatal
run "$(pre_json 'ls -la')" pre_tool_use.py --rule bash
assert_allow "M2-unknown-rule-arg"

# --- 3. audit (plan §5.3 cases ①–⑤) -----------------------------------------------
before=$(audit_lines)
run "$(post_json RunCommand 'echo hello-audit')" post_tool_use.py --ide trae
after=$(audit_lines)
if [ "$RE" -eq 0 ] && [ "$after" -eq $((before + 1)) ]; then pass; else fail "A1a-post-line" "exit=$RE lines=$after (want $((before + 1)))"; fi

last=$(last_audit)
if printf '%s' "$last" | python3 -c 'import json,sys; d=json.load(sys.stdin); need={"ts","ide","event","session","tool","arg_digest","decision","rule","cwd"}; sys.exit(0 if need <= set(d) and d["event"]=="PostToolUse" and d["decision"]=="allow" else 1)'; then
  pass
else
  fail "A1b-post-fields" "audit line missing required fields: $last"
fi

run "$(post_json RunCommand 'curl -H token=abc123 http://example.invalid')" post_tool_use.py --ide trae
last=$(last_audit)
if printf '%s' "$last" | grep -q '<redacted>' && ! printf '%s' "$last" | grep -q 'abc123'; then
  pass
else
  fail "A2-redaction" "token not redacted: $last"
fi

# review M3: bearer / space-separated flag / URL userinfo must not leak either
redact_check() { # redact_check <label> <command-with-secret>
  run "$(post_json RunCommand "$2")" post_tool_use.py --ide trae
  last=$(last_audit)
  if printf '%s' "$last" | grep -q '<redacted>' && ! printf '%s' "$last" | grep -q 'abc123SECRET'; then
    pass
  else
    fail "$1" "secret leaked: $last"
  fi
}
redact_check "M3a-bearer"  'curl -H \"Authorization: Bearer abc123SECRET\" https://example.invalid'
redact_check "M3b-space"   'npx publish --token abc123SECRET'
redact_check "M3c-userinfo" 'curl https://admin:abc123SECRET@example.invalid'

before=$(audit_lines)
run '{"hook_event_name":"PostToolUse","tool_name":"Read","llm_tool_name":"Read","tool_input":{"file_path":"/tmp/x"},"tool_response":{},"session_id":"selftest","cwd":"'"$ROOT"'"}' post_tool_use.py --ide trae
after=$(audit_lines)
if [ "$RE" -eq 0 ] && [ "$after" -eq "$before" ]; then pass; else fail "A3-read-skip" "read-only tool wrote a line (exit=$RE, $before→$after)"; fi

# rotation: two 31-day-old audit files die (§5.3 ④); review M4: raw-*.json
# older than 7 days now die too, while a same-day raw payload survives
touch -d '31 days ago' "$LOGS/audit-2020-01-02.jsonl" "$LOGS/audit-2020-01-03.jsonl"
touch -d '31 days ago' "$LOGS/raw-2020-01-02.json"
touch "$LOGS/raw-$(date +%Y-%m-%d).json"
run '{"hook_event_name":"SessionStart","session_id":"rot","cwd":"'"$ROOT"'"}' session_start.py --ide trae
if [ ! -e "$LOGS/audit-2020-01-02.jsonl" ] && [ ! -e "$LOGS/audit-2020-01-03.jsonl" ] \
   && [ "$(last_audit | grep -c '"event": *"SessionStart"')" -ge 1 ]; then
  pass
else
  fail "A4-rotation" "old audit files not rotated"
fi
if [ ! -e "$LOGS/raw-2020-01-02.json" ] && [ -e "$LOGS/raw-$(date +%Y-%m-%d).json" ]; then
  pass
else
  fail "M4-raw-rotation" "stale raw not deleted / same-day raw deleted"
fi
rm -f "$LOGS/raw-$(date +%Y-%m-%d).json"

before=$(audit_lines)
run '{"broken json' post_tool_use.py --ide trae
after=$(audit_lines)
if [ "$RE" -eq 0 ] && [ "$after" -eq "$before" ]; then pass; else fail "A5-bad-json" "invalid JSON: exit=$RE, lines $before→$after"; fi

# review M5: a matched shell tool whose arguments cannot be extracted writes
# decision=unparsed (fail-open but distinguishable from "hook never ran")
before=$(audit_lines)
run '{"hook_event_name":"PreToolUse","tool_name":"RunCommand","tool_input":{},"session_id":"selftest","cwd":"'"$ROOT"'"}' pre_tool_use.py --ide trae
after=$(audit_lines)
last=$(last_audit)
if [ "$RE" -eq 0 ] && [ "$after" -eq $((before + 1)) ] && printf '%s' "$last" | grep -q '"decision": *"unparsed"'; then
  pass
else
  fail "M5a-unparsed-line" "exit=$RE lines $before→$after last=$last"
fi

# review M5: rotation must not depend on SessionStart (Trae never fired it) —
# deleting today's audit file makes the next PreToolUse sweep stale files
touch -d '31 days ago' "$LOGS/audit-2020-01-04.jsonl"
rm -f "$LOGS/audit-$(date +%Y-%m-%d).jsonl"
run "$(pre_json 'ls')" pre_tool_use.py --ide trae
if [ ! -e "$LOGS/audit-2020-01-04.jsonl" ]; then pass; else fail "M5b-daily-first-rotate" "stale audit file survived"; fi

# review M6b: string-delivered tool_input is parsed, not silently dropped
run '{"hook_event_name":"PreToolUse","tool_name":"RunCommand","tool_input":"{\"command\":\"rm -rf /\"}","session_id":"selftest","cwd":"'"$ROOT"'"}' pre_tool_use.py --ide trae
assert_deny "M6b-string-input-deny" 'R-BASH-001'
before=$(audit_lines)
run '{"hook_event_name":"PreToolUse","tool_name":"RunCommand","tool_input":"not-json-at-all","session_id":"selftest","cwd":"'"$ROOT"'"}' pre_tool_use.py --ide trae
after=$(audit_lines)
last=$(last_audit)
if [ "$RE" -eq 0 ] && [ "$after" -eq $((before + 1)) ] && printf '%s' "$last" | grep -q '"decision": *"unparsed"'; then
  pass
else
  fail "M6b-bad-string" "exit=$RE lines $before→$after last=$last"
fi

# --- 4. session meta (plan §5.4 cases ①–④) ----------------------------------------
run '{"hook_event_name":"SessionStart","session_id":"sess-stdin-1","cwd":"'"$ROOT"'"}' session_start.py --ide trae
last=$(last_audit)
if printf '%s' "$last" | python3 -c 'import json,sys; d=json.load(sys.stdin); sys.exit(0 if d["event"]=="SessionStart" and d["unpinned_notice"] is True and d["ide"]=="trae" and d["session"]=="sess-stdin-1" else 1)'; then
  pass
else
  fail "S1-session-line" "SessionStart audit line wrong: $last"
fi

OUT=$(printf '%s' '{"hook_event_name":"SessionStart","session_id":"s2","cwd":"x"}' | AS_HOOK_LOG_DIR="$LOGS" AS_HOOK_SESSION_NOTICE=1 python3 "$HOOKS/session_start.py" --ide trae 2>/dev/null)
if printf '%s' "$OUT" | grep -q 'additionalContext'; then pass; else fail "S2-notice-on" "AS_HOOK_SESSION_NOTICE=1 produced no additionalContext"; fi

run '{"hook_event_name":"SessionStart","session_id":"s3","cwd":"'"$ROOT"'"}' session_start.py --ide trae
if [ -z "$OUT" ]; then pass; else fail "S3-notice-off" "default run printed stdout: $OUT"; fi

OUT=$(printf '%s' '{"hook_event_name":"SessionStart","session_id":"stdin-session-wins","cwd":"'"$ROOT"'"}' | AS_HOOK_LOG_DIR="$LOGS" QODER_SESSION_ID=env-session-should-lose python3 "$HOOKS/session_start.py" --ide qoder 2>/dev/null)
last=$(last_audit)
if printf '%s' "$last" | grep -q '"ide": *"qoder"' && printf '%s' "$last" | grep -q 'stdin-session-wins' && ! printf '%s' "$last" | grep -q 'env-session-should-lose'; then
  pass
else
  fail "S4-qoder-priority" "stdin session should win over env: $last"
fi

# --- 5. stop reminders (plan §5.5 cases ①–⑤) — throwaway git repo ----------------
mkdir -p "$GR"
git -C "$GR" init -q 2>/dev/null
run_stop() { # run_stop <json> <repo-root>
  OUT=$(printf '%s' "$1" | AS_HOOK_REPO_ROOT="$2" python3 "$HOOKS/stop.py" 2>"$SB/stderr.txt")
  RE=$?
  ERR=$(cat "$SB/stderr.txt")
}
STOP_CLEAN='{"hook_event_name":"Stop","stop_hook_active":false,"session_id":"selftest","cwd":"x"}'
run_stop "$STOP_CLEAN" "$GR"
if [ "$RE" -eq 0 ] && printf '%s' "$ERR" | grep -q 'block B' && ! printf '%s' "$ERR" | grep -q 'uncommitted' && ! printf '%s' "$ERR" | grep -q 'archive_round'; then
  pass
else
  fail "T1-clean-tree" "exit=$RE stderr: $ERR"
fi

touch "$GR/untracked.txt"
run_stop "$STOP_CLEAN" "$GR"
if [ "$RE" -eq 0 ] && printf '%s' "$ERR" | grep -q 'uncommitted'; then pass; else fail "T2-dirty-tree" "exit=$RE stderr: $ERR"; fi

run_stop '{"hook_event_name":"Stop","stop_hook_active":true,"session_id":"selftest","cwd":"x"}' "$GR"
if [ "$RE" -eq 0 ] && [ -z "$ERR" ]; then pass; else fail "T3-stop-active" "exit=$RE stderr: $ERR"; fi

rm -f "$GR/untracked.txt"
mkdir -p "$GR/execution/FAKE/dev_plan"
run_stop "$STOP_CLEAN" "$GR"
if [ "$RE" -eq 0 ] && printf '%s' "$ERR" | grep -q 'archive_round'; then pass; else fail "T4-devplan-gap" "exit=$RE stderr: $ERR"; fi

run_stop "$STOP_CLEAN" "$NOGIT"
if [ "$RE" -eq 0 ] && [ -z "$ERR" ]; then pass; else fail "T5-non-git" "exit=$RE stderr: $ERR"; fi

# --- 6. config sanity (§7.1 five checks; only once P2 registration landed) --------
if [ -f "$ROOT/.trae/hooks.json" ] && [ -f "$ROOT/.qoder/settings.json" ]; then
  if python3 -m json.tool "$ROOT/.trae/hooks.json" > /dev/null 2>&1 && python3 -m json.tool "$ROOT/.qoder/settings.json" > /dev/null 2>&1; then
    pass
  else
    fail "CF1-json-parse" "one of the registration files is not valid JSON"
  fi

  events_ok=$(python3 -c "
import json
want = {'SessionStart', 'PreToolUse', 'PostToolUse', 'Stop'}
for p in ('$ROOT/.trae/hooks.json', '$ROOT/.qoder/settings.json'):
    if set(json.load(open(p))['hooks']) != want:
        raise SystemExit(1)
" && echo ok)
  if [ "$events_ok" = "ok" ]; then pass; else fail "CF2-event-set" "registered events differ from the 4-event baseline"; fi

  scripts_ok=1
  while IFS= read -r cmd; do
    [ -n "$cmd" ] || continue
    script=$(printf '%s' "$cmd" | tr ' ' '\n' | grep '\.py$' | head -1)
    if [ -z "$script" ] || [ ! -f "$ROOT/$script" ]; then scripts_ok=0; fi
  done < <(python3 -c "
import json
for p in ('$ROOT/.trae/hooks.json', '$ROOT/.qoder/settings.json'):
    for entries in json.load(open(p))['hooks'].values():
        for entry in entries:
            for h in entry['hooks']:
                print(h['command'])
")
  if [ "$scripts_ok" -eq 1 ]; then pass; else fail "CF3-script-paths" "a registered command points to a missing script"; fi

  help_ok=1
  for s in pre_tool_use.py post_tool_use.py session_start.py stop.py; do
    python3 "$HOOKS/$s" --help > /dev/null 2>&1 || help_ok=0
  done
  if [ "$help_ok" -eq 1 ]; then pass; else fail "CF4-scripts-runnable" "an entry script failed --help"; fi

  ide_ok=$(python3 -c "
import json
t = json.load(open('$ROOT/.trae/hooks.json')); q = json.load(open('$ROOT/.qoder/settings.json'))
cmds = lambda d: [h['command'] for es in d['hooks'].values() for e in es for h in e['hooks']]
assert all('--ide trae' in c for c in cmds(t)) and all('--ide qoder' in c for c in cmds(q))
assert all('--ide' in c and c.split('--ide')[1].strip().split()[0] in ('trae','qoder') for c in cmds(t)+cmds(q))
" && echo ok)
  if [ "$ide_ok" = "ok" ]; then pass; else fail "CF5-ide-values" "--ide values wrong in registration"; fi
else
  echo "note: config sanity checks skipped (P2 registration files not both present yet)"
fi

printf 'hooks selftest: %d checks passed, %d failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
