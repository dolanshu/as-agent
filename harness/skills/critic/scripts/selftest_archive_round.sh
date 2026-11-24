#!/usr/bin/env bash
# selftest_archive_round.sh — targeted self-test for archive_round.py (Phase 3).
# Throwaway sandbox under <repo>/tmp/ (gitignored, cleaned on exit); the real
# execution/ tree is never touched. Re-run any time from anywhere:
#   bash harness/skills/critic/scripts/selftest_archive_round.sh
# Exit 0 = all checks passed; 1 = at least one failure (details printed).
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"   # harness/skills/critic/scripts
ROOT="$(cd "$HERE/../../../.." && pwd)"                 # repo root
CLI="$ROOT/harness/common/script/cli/archive_round.py"
SANDBOX="$ROOT/tmp/archive-round-selftest.$$"
PY=(uv run --with pyyaml python)

mkdir -p "$SANDBOX/execution"
trap 'rm -rf "$SANDBOX"' EXIT
cd "$SANDBOX"   # execution/ resolves relative to CWD

PASS=0; FAIL=0
ok()  { echo "PASS: $1"; PASS=$((PASS+1)); }
bad() { echo "FAIL: $1"; FAIL=$((FAIL+1)); }
expect() {
  local want="$1" label="$2"; shift 2
  local got=0
  "$@" > "$SANDBOX/last.out" 2>&1 || got=$?
  if [ "$got" = "$want" ]; then ok "$label (exit $got)";
  else bad "$label: want exit $want, got $got"; sed 's/^/    /' "$SANDBOX/last.out"; fi
}
assert_grep() {
  if grep -q "$2" "$3"; then ok "$1"; else bad "$1: pattern '$2' not in $3"; fi
}
cli() { "${PY[@]}" "$CLI" "$@"; }

# ---- fixture FEAT-900: full four-dir tree + lock sidecars ----
F=execution/FEAT-900
mkdir -p "$F/dev_plan/cat-a" "$F/dev_self_review/cat-a" \
         "$F/test_plan/cat-t" "$F/test_self_review/cat-t"
printf 'id: C01\nname: cat-a\ndescription: fixture category\n' > "$F/dev_plan/cat-a/category.yaml"
printf 'task_id: T01\nstatus: done\ndone: true\n' > "$F/dev_plan/cat-a/task_T01.yaml"
printf 'task_id: T01\nfindings: []\n' > "$F/dev_self_review/cat-a/task_T01.yaml"
printf 'id: C01\nname: cat-t\ndescription: fixture test category\n' > "$F/test_plan/cat-t/category.yaml"
printf 'task_id: T01\nstatus: pending\ndone: false\n' > "$F/test_plan/cat-t/task_T01.yaml"
printf 'task_id: T01\nfindings: []\n' > "$F/test_self_review/cat-t/task_T01.yaml"
printf 'task_id: T01\nstatus: done\ndone: true\n' > "$F/dev_plan/summary.yaml"
touch "$F/dev_plan/.append_task.lock" "$F/dev_self_review/.append_task.lock"

echo "== 1. -h contract =="
expect 0 "-h exits 0" cli -h
assert_grep "-h documents exit 3 refusal" "3 — target round dir already exists" "$SANDBOX/last.out"

echo "== 2. auto round001 + snapshot integrity + meta fields =="
expect 0 "auto archive -> round001" cli --feature-id FEAT-900 --req-version req-v3
R1="$F/round001"
[ -d "$R1/dev_plan" ] && [ -d "$R1/dev_self_review" ] && [ -d "$R1/test_plan" ] && [ -d "$R1/test_self_review" ] \
  && ok "all four dirs snapshotted" || bad "missing snapshot dirs"
diff "$F/dev_plan/cat-a/task_T01.yaml" "$R1/dev_plan/cat-a/task_T01.yaml" >/dev/null \
  && ok "task file byte-identical" || bad "task file content drifted"
diff "$F/dev_plan/summary.yaml" "$R1/dev_plan/summary.yaml" >/dev/null \
  && ok "summary.yaml snapshotted" || bad "summary.yaml missing/drifted"
[ ! -e "$R1/dev_plan/.append_task.lock" ] && ok "lock sidecar excluded" || bad "lock sidecar leaked into snapshot"
M="$R1/round_meta.yaml"
assert_grep "meta feature_id" "^feature_id: FEAT-900$" "$M"
assert_grep "meta round=1" "^round: 1$" "$M"
assert_grep "meta requirement_version" "^requirement_version: req-v3$" "$M"
assert_grep "meta ide_model unpinned" "^ide_model: unpinned$" "$M"
assert_grep "meta date today" "^date: '$(date +%F)'$" "$M"
assert_grep "meta source_paths dev_plan" "execution/FEAT-900/dev_plan" "$M"
SHA="$(git rev-parse --short HEAD)"
# WHY: PyYAML quotes all-digit short SHAs (e.g. '0412720') to keep them
# strings; accept both quoted and bare forms so the check never depends
# on the accidental shape of the current HEAD.
assert_grep "meta harness_commit == git HEAD" "^harness_commit: '\?$SHA'\?$" "$M"
assert_grep "meta file_counts" "^file_counts:$" "$M"

echo "== 3. auto-increment -> round002 =="
expect 0 "second auto archive -> round002" cli --feature-id FEAT-900 --req-version req-v3
[ -d "$F/round002" ] && ok "round002 created" || bad "round002 missing"
assert_grep "round002 meta round=2" "^round: 2$" "$F/round002/round_meta.yaml"

echo "== 4. duplicate round refused (history preservation) =="
BEFORE="$(find "$R1" -type f | sort | xargs md5sum | md5sum)"
expect 3 "--round 1 refused exit 3" cli --feature-id FEAT-900 --req-version req-v3 --round 1
AFTER="$(find "$R1" -type f | sort | xargs md5sum | md5sum)"
[ "$BEFORE" = "$AFTER" ] && ok "round001 untouched after refusal" || bad "round001 mutated by refused call"
expect 0 "auto-increment never collides (round003)" cli --feature-id FEAT-900 --req-version req-v3
[ -d "$F/round003" ] && ok "auto-increment picked round003" || bad "round003 missing"

echo "== 5. explicit --round + --model =="
expect 0 "--round 5 --model probe-model" cli --feature-id FEAT-900 --req-version req-v4 --round 5 --model probe-model
assert_grep "meta ide_model recorded" "^ide_model: probe-model$" "$F/round005/round_meta.yaml"
assert_grep "meta round=5" "^round: 5$" "$F/round005/round_meta.yaml"
assert_grep "meta requirement_version req-v4" "^requirement_version: req-v4$" "$F/round005/round_meta.yaml"

echo "== 6. error branches =="
expect 2 "--round 0 rejected" cli --feature-id FEAT-900 --req-version req-v3 --round 0
expect 2 "missing feature dir" cli --feature-id FEAT-999 --req-version req-v3
G=execution/FEAT-901
mkdir -p "$G/dev_plan/cat-a"
printf 'task_id: T01\nstatus: done\ndone: true\n' > "$G/dev_plan/cat-a/task_T01.yaml"
expect 2 "missing dev_self_review rejected" cli --feature-id FEAT-901 --req-version req-v3

echo "== 7. optional test dirs absent -> skipped, not faked =="
mkdir -p "$G/dev_self_review/cat-a"
printf 'task_id: T01\nfindings: []\n' > "$G/dev_self_review/cat-a/task_T01.yaml"
expect 0 "dev-only feature archives" cli --feature-id FEAT-901 --req-version req-v3
assert_grep "skipped test dirs reported" "skipped (absent): test_plan, test_self_review" "$SANDBOX/last.out"
[ ! -d "$G/round001/test_plan" ] && ok "no fake test_plan in snapshot" || bad "phantom test_plan dir"
assert_grep "source_paths only dev dirs" "execution/FEAT-901/dev_self_review" "$G/round001/round_meta.yaml"
if grep -q "test_plan" "$G/round001/round_meta.yaml"; then bad "meta lists absent test dirs"; else ok "meta omits absent test dirs"; fi

echo
echo "RESULT: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]