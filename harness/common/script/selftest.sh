#!/usr/bin/env bash
# selftest.sh — full-chain self-test for the ported artifact CLIs (Phase 1).
#
# WHY: the CLIs are the ONLY write channel for loop artifacts (hard
# constraint). Before any loop skill relies on them we must prove the
# whole chain works in THIS repo: -h contracts, append -> status flow ->
# lint -> topological batching (incl. the cycle exit-3 branch) ->
# passed_commit rules -> renumber propagation -> diff counting -> unwrap.
#
# Runs in a throwaway sandbox under <repo>/tmp/ (cleaned on exit); the
# real execution/ tree is never touched. Re-run any time:
#   bash harness/common/script/selftest.sh
# Exit 0 = all checks passed; 1 = at least one failure (details printed).

set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"   # harness/common/script
ROOT="$(cd "$HERE/../../.." && pwd)"                    # repo root
CLI="$ROOT/harness/common/script/cli"
SANDBOX="$ROOT/tmp/selftest.$$"
PY=(uv run --with pyyaml python)

mkdir -p "$SANDBOX/execution"
trap 'rm -rf "$SANDBOX"' EXIT
cd "$SANDBOX"   # execution/ resolves relative to CWD (feature_paths convention)

PASS=0; FAIL=0
ok()   { echo "PASS: $1"; PASS=$((PASS+1)); }
bad()  { echo "FAIL: $1"; FAIL=$((FAIL+1)); }

# expect <wanted-exit> <label> <cmd...> — run cmd, compare exit code.
expect() {
  local want="$1" label="$2"; shift 2
  local got=0
  "$@" > "$SANDBOX/last.out" 2>&1 || got=$?
  if [ "$got" = "$want" ]; then ok "$label (exit $got)";
  else bad "$label: want exit $want, got $got"; sed 's/^/    /' "$SANDBOX/last.out"; fi
}

# assert_grep <label> <pattern> <file>
assert_grep() {
  # WHY(F4): `--` guards patterns starting with '-' (e.g. `--- round N (…) ---`)
  # from being parsed as grep options.
  if grep -q -- "$2" "$3"; then ok "$1"; else bad "$1: pattern '$2' not in $3"; fi
}

cli() { "${PY[@]}" "$CLI/$1.py" "${@:2}"; }

echo "== 1. -h contracts (all 9 CLIs) =="
for f in find_task append_task update_status update_requirement \
         compute_parallel_batches check_plan_quality check_review_quality \
         count_diff_lines unwrap_md; do
  expect 0 "-h $f" cli "$f" -h
done
# WHY(F3): -h is now a compact summary + exit codes + full-contract pointer
# (long epilog=__doc__ output was truncated by IDE terminal capture). Assert
# the compact form still carries the exit-code contract and the pointer.
expect 0 "-h update_status (compact epilog probe)" cli update_status -h
assert_grep "F3: -h keeps EXIT CODES section" "EXIT CODES" "$SANDBOX/last.out"
assert_grep "F3: -h points at full contract" "FULL CONTRACT" "$SANDBOX/last.out"
expect 0 "-h archive_round (compact epilog probe)" cli archive_round -h
assert_grep "F3: exit-3 refusal stays in -h" "3 — target round dir already exists" "$SANDBOX/last.out"

echo "== 2. append_task: dev-plan categories + global contiguous ids =="
expect 0 "append T01 (auto-create cat-a / C01)" cli append_task --type dev-plan \
  --feature-id FEAT-900 --category cat-a --category-description "Foundation tasks." \
  --task-json '{"name":"foundation","depends_on":[],"task_requirement":"Do the foundation.","what_is_done":"","status":"pending","done":false}'
expect 0 "append T02 (depends T01)" cli append_task --type dev-plan \
  --feature-id FEAT-900 --category cat-a \
  --task-json '{"name":"second","depends_on":["T01"],"task_requirement":"Do the second.","what_is_done":"","status":"pending","done":false}'
expect 0 "append T03 (auto-create cat-b / C02, depends T01)" cli append_task --type dev-plan \
  --feature-id FEAT-900 --category cat-b --category-description "Parallel branch." \
  --task-json '{"name":"third","depends_on":["T01"],"task_requirement":"Do the third.","what_is_done":"","status":"pending","done":false}'
expect 0 "append T04 (depends T02,T03)" cli append_task --type dev-plan \
  --feature-id FEAT-900 --category cat-b \
  --task-json '{"name":"join","depends_on":["T02","T03"],"task_requirement":"Join.","what_is_done":"","status":"pending","done":false}'
assert_grep "category.yaml C01 created" "id: C01" execution/FEAT-900/dev_plan/cat-a/category.yaml
assert_grep "category.yaml C02 created" "id: C02" execution/FEAT-900/dev_plan/cat-b/category.yaml
assert_grep "summary.yaml machine-written" "total: 4" execution/FEAT-900/dev_plan/summary.yaml

echo "== 3. append_task negative branches =="
expect 2 "reject self-reference depends_on" cli append_task --type dev-plan \
  --feature-id FEAT-900 --category cat-a \
  --task-json '{"name":"bad","depends_on":["T05"],"task_requirement":"x","what_is_done":"","status":"pending","done":false}'
expect 2 "reject duplicate depends_on" cli append_task --type dev-plan \
  --feature-id FEAT-900 --category cat-a \
  --task-json '{"name":"bad","depends_on":["T01","T01"],"task_requirement":"x","what_is_done":"","status":"pending","done":false}'
expect 2 "reject non-tail explicit task_id" cli append_task --type dev-plan \
  --feature-id FEAT-900 --category cat-a \
  --task-json '{"task_id":"T99","name":"bad","depends_on":[],"task_requirement":"x","what_is_done":"","status":"pending","done":false}'

echo "== 4. find_task =="
expect 0 "find all pending" cli find_task --type dev-plan --feature-id FEAT-900 --status pending
assert_grep "find output lists T04" "T04" "$SANDBOX/last.out"
expect 0 "find by task-id T02" cli find_task --type dev-plan --feature-id FEAT-900 --task-id T02
expect 1 "find no-match exit 1" cli find_task --type dev-plan --feature-id FEAT-900 --task-id T99

echo "== 5. update_status: plan status flow + invariant =="
expect 0 "T01 -> done (+what_is_done_append)" cli update_status --type dev-plan \
  --feature-id FEAT-900 --update-data '{"task_id":"T01","status":"done","what_is_done_append":"--- round 1 (2026-11-24) ---\nImplemented foundation."}'
assert_grep "done:true invariant" "done: true" execution/FEAT-900/dev_plan/cat-a/task_T01.yaml
expect 0 "T02 -> blocked" cli update_status --type dev-plan \
  --feature-id FEAT-900 --update-data '{"task_id":"T02","status":"blocked"}'
assert_grep "blocked keeps done:false" "done: false" execution/FEAT-900/dev_plan/cat-a/task_T02.yaml
expect 2 "reject unknown update key" cli update_status --type dev-plan \
  --feature-id FEAT-900 --update-data '{"task_id":"T03","status":"done","name":"hack"}'
# WHY(F4): auto-separator safety net — an append WITHOUT a `--- … ---` first
# line gets `--- round N (today) ---` inserted (N = existing count + 1); an
# explicit header passes through verbatim (backward compatible).
assert_grep "F4: explicit header kept verbatim" "--- round 1 (2026-11-24) ---" execution/FEAT-900/dev_plan/cat-a/task_T01.yaml
expect 0 "T01 append without header (auto round 2)" cli update_status --type dev-plan \
  --feature-id FEAT-900 --update-data '{"task_id":"T01","status":"done","what_is_done_append":"Follow-up note without a separator."}'
assert_grep "F4: auto round 2 inserted" "--- round 2 (" execution/FEAT-900/dev_plan/cat-a/task_T01.yaml
expect 0 "T02 append without header (auto round 1)" cli update_status --type dev-plan \
  --feature-id FEAT-900 --update-data '{"task_id":"T02","status":"blocked","what_is_done_append":"Blocker note without a separator."}'
assert_grep "F4: auto round 1 on empty trail" "--- round 1 (" execution/FEAT-900/dev_plan/cat-a/task_T02.yaml

echo "== 6. update_requirement =="
expect 0 "rewrite T03 task_requirement" cli update_requirement --type dev-plan \
  --feature-id FEAT-900 --update-data '{"task_id":"T03","task_requirement":"Revised spec for T03."}'
assert_grep "requirement rewritten" "Revised spec for T03." execution/FEAT-900/dev_plan/cat-b/task_T03.yaml

echo "== 7. quality lints =="
expect 0 "check_plan_quality all" cli check_plan_quality all --type dev-plan --feature-id FEAT-900
expect 0 "check_review_quality all (empty tree)" cli check_review_quality all --type dev-self-review --feature-id FEAT-900

echo "== 8. compute_parallel_batches: topological layers =="
expect 0 "batches json" cli compute_parallel_batches --type dev-plan --feature-id FEAT-900 --output json
"${PY[@]}" - "$SANDBOX/last.out" <<'EOF'
import json, sys
d = json.load(open(sys.argv[1]))
batches = [[t["task_id"] if isinstance(t, dict) else t for t in b] for b in d["batches"]]
assert batches == [["T01"], ["T02", "T03"], ["T04"]], batches
print("PASS: batches ==", batches)
EOF
PASS=$((PASS+1))
expect 0 "batches --max-parallel 1 slices layers" cli compute_parallel_batches --type dev-plan --feature-id FEAT-900 --max-parallel 1 --output json
"${PY[@]}" - "$SANDBOX/last.out" <<'EOF'
import json, sys
d = json.load(open(sys.argv[1]))
assert len(d["batches"]) == 4, d["batches"]
print("PASS: max-parallel 1 -> 4 sequential batches")
EOF
PASS=$((PASS+1))

echo "== 9. cycle branch: exit 3 (FEAT-901) =="
expect 0 "append T01 depends dangling T02" cli append_task --type dev-plan \
  --feature-id FEAT-901 --category cyc --category-description "Cycle fixture." \
  --task-json '{"name":"a","depends_on":["T02"],"task_requirement":"x","what_is_done":"","status":"pending","done":false}'
expect 0 "append T02 depends T01 (closes cycle)" cli append_task --type dev-plan \
  --feature-id FEAT-901 --category cyc \
  --task-json '{"name":"b","depends_on":["T01"],"task_requirement":"x","what_is_done":"","status":"pending","done":false}'
expect 3 "CYCLE detected -> exit 3" cli compute_parallel_batches --type dev-plan --feature-id FEAT-901
assert_grep "cycle witness printed" "cycle" "$SANDBOX/last.out"
expect 3 "CYCLE exit 3 (json)" cli compute_parallel_batches --type dev-plan --feature-id FEAT-901 --output json
assert_grep "json error=cycle" '"error": *"cycle"' "$SANDBOX/last.out"

echo "== 10. self-review chain: findings + severity prefix + status =="
expect 0 "append review block T01 (2 findings)" cli append_task --type dev-self-review \
  --feature-id FEAT-900 --category cat-a \
  --task-json '{"task_id":"T01","findings":[{"finding_requirement":"[severity: minor] — Naming drift in helper.\n","what_is_done":"","status":"pending","done":false},{"finding_requirement":"[severity: major] — Missing edge-case coverage.\n","what_is_done":"","status":"pending","done":false}]}'
expect 0 "append finding to existing block T01" cli append_task --type dev-self-review \
  --feature-id FEAT-900 --category cat-a \
  --task-json '{"task_id":"T01","finding":{"finding_requirement":"[severity: minor] — Comment typo.\n","what_is_done":"","status":"pending","done":false}}'
expect 0 "finding 0 -> done" cli update_status --type dev-self-review \
  --feature-id FEAT-900 --update-data '{"task_id":"T01","finding_index":0,"status":"done","what_is_done_append":"--- round 1 (2026-11-24) ---\nRenamed helper."}'
expect 0 "finding 1 -> disagreed (by exact match)" cli update_status --type dev-self-review \
  --feature-id FEAT-900 --update-data '{"task_id":"T01","finding_requirement_match":"[severity: major] — Missing edge-case coverage.\n","status":"disagreed"}'
expect 2 "reject finding_index XOR match violation" cli update_status --type dev-self-review \
  --feature-id FEAT-900 --update-data '{"task_id":"T01","finding_index":0,"finding_requirement_match":"x","status":"done"}'
# WHY(F4): finding-level auto separator — finding 2 gets its own round 1
# even though finding 0 already carries an explicit round 1 in the same file.
expect 0 "finding 2 append without header (auto round 1)" cli update_status --type dev-self-review \
  --feature-id FEAT-900 --update-data '{"task_id":"T01","finding_index":2,"status":"done","what_is_done_append":"Typo fixed, no separator passed."}'
"${PY[@]}" - execution/FEAT-900/dev_self_review/cat-a/task_T01.yaml <<'EOF'
import sys, yaml
data = yaml.safe_load(open(sys.argv[1]))
trail = data["findings"][2]["what_is_done"]
assert trail.startswith("--- round 1 ("), trail
assert "Typo fixed, no separator passed." in trail
print("PASS: F4 finding-level auto separator")
EOF
PASS=$((PASS+1))
expect 0 "check_review_quality all" cli check_review_quality all --type dev-self-review --feature-id FEAT-900
assert_grep "review summary counts findings" "total_findings: 3" execution/FEAT-900/dev_self_review/summary.yaml

echo "== 11. test-plan chain: traceability fields + passed_commit rules =="
expect 0 "append test-plan T01 (passed_commit auto none)" cli append_task --type test-plan \
  --feature-id FEAT-902 --category tc --category-description "Feature tests." \
  --task-json '{"name":"tc1","depends_on":[],"addressed_requirement":["FEAT-900.RQ0001"],"test_case_reference":["tests/unit/test_config_loader.py"],"task_requirement":"Adapt config loader test.","what_is_done":"","status":"pending","done":false}'
assert_grep "passed_commit auto-filled none" "passed_commit: none" execution/FEAT-902/test_plan/tc/task_T01.yaml
expect 2 "reject empty addressed_requirement" cli append_task --type test-plan \
  --feature-id FEAT-902 --category tc \
  --task-json '{"name":"bad","depends_on":[],"addressed_requirement":[],"test_case_reference":["tests/unit/test_config_loader.py"],"task_requirement":"x","what_is_done":"","status":"pending","done":false}'
SHA="$(git -C "$ROOT" log -n 1 --format=%H -- Makefile)"
expect 0 "passed_commit rule 1: none -> real SHA" cli update_status --type test-plan \
  --feature-id FEAT-902 --passed-commit-repo "$ROOT" \
  --update-data "{\"task_id\":\"T01\",\"status\":\"done\",\"passed_commit\":\"$SHA\"}"
assert_grep "SHA recorded" "$SHA" execution/FEAT-902/test_plan/tc/task_T01.yaml
expect 2 "reject non-existent 40-hex SHA" cli update_status --type test-plan \
  --feature-id FEAT-902 --passed-commit-repo "$ROOT" \
  --update-data '{"task_id":"T01","status":"done","passed_commit":"0000000000000000000000000000000000000000"}'
expect 2 "passed_commit without --passed-commit-repo rejected" cli update_status --type test-plan \
  --feature-id FEAT-902 --update-data "{\"task_id\":\"T01\",\"status\":\"done\",\"passed_commit\":\"$SHA\"}"

echo "== 12. renumber --fix-id-gap + review propagation (FEAT-903) =="
for i in 1 2 3; do
  expect 0 "append T0$i" cli append_task --type dev-plan --feature-id FEAT-903 --category gap \
    --category-description "Gap fixture." \
    --task-json "{\"name\":\"t$i\",\"depends_on\":[],\"task_requirement\":\"x\",\"what_is_done\":\"\",\"status\":\"pending\",\"done\":false}"
done
expect 0 "review back-fill block T02" cli append_task --type dev-self-review \
  --feature-id FEAT-903 --category gap --task-json '{"task_id":"T02","findings":[]}'
rm execution/FEAT-903/dev_plan/gap/task_T01.yaml   # fixture: simulate a dropped task leaving a gap
expect 0 "renumber without --fix-id-gap is opt-in no-op (exit 0)" cli check_plan_quality renumber --type dev-plan --feature-id FEAT-903
assert_grep "renumber skipped message" "skipped (pass --fix-id-gap" "$SANDBOX/last.out"
expect 0 "renumber --fix-id-gap closes gap" cli check_plan_quality renumber --type dev-plan --feature-id FEAT-903 --fix-id-gap
[ -f execution/FEAT-903/dev_plan/gap/task_T01.yaml ] && ok "old T02 renamed to T01" || bad "T01 missing after renumber"
[ -f execution/FEAT-903/dev_plan/gap/task_T02.yaml ] && ok "old T03 renamed to T02" || bad "T02 missing after renumber"
[ -f execution/FEAT-903/dev_self_review/gap/task_T01.yaml ] && ok "review twin propagated to T01" || bad "review twin not propagated"
assert_grep "inner task_id rewritten" "task_id: T01" execution/FEAT-903/dev_plan/gap/task_T01.yaml

echo "== 13. count_diff_lines (against the real repo, read-only) =="
expect 0 "count_diff_lines json vs base tag" cli count_diff_lines --repo "$ROOT" --target-branch base-r2612-e254292 --source-ref HEAD --json
"${PY[@]}" - "$SANDBOX/last.out" <<'EOF'
import json, sys
d = json.load(open(sys.argv[1]))
assert d["total"] > 0 and d["total"] >= d["ex_ut"] >= d["ex_ut_ex_comment"], d
print("PASS: total=%s ex_ut=%s ex_ut_ex_comment=%s" % (d["total"], d["ex_ut"], d["ex_ut_ex_comment"]))
EOF
PASS=$((PASS+1))

echo "== 14. unwrap_md --check / rewrite =="
printf 'This paragraph is hard-wrapped\nacross two physical lines.\n\n# Heading\n\n```\ncode block\n stays verbatim\n```\n' > wrapped.md
expect 1 "--check flags pending change (exit 1)" cli unwrap_md --check wrapped.md
expect 0 "unwrap rewrite" cli unwrap_md wrapped.md
expect 0 "--check clean after rewrite" cli unwrap_md --check wrapped.md
assert_grep "paragraph joined" "hard-wrapped across two physical lines." wrapped.md

echo
echo "RESULT: $PASS passed, $FAIL failed"
[ "$FAIL" = 0 ] || exit 1