# `testbed/contracts/call-trace/` — declarative call-trace query contract

This directory holds the **call-trace query contract**: data, not code. Each case
states one fact in the form "given these store rows, a query by this `call_id`
returns this HTTP-shaped response", and it does so without reference to Python,
Go, or any other host language. The general rules of `../README.md` apply: cases
are declarative, and an implementation that cannot express a case has found a
real difference between the stacks, not a reason to weaken the case.

## What this contract pins

The query semantics of `GET /api/v1/traces/{call_id}`, the call-trace query
entry specified in [`docs/architecture/lld.md`](../../../docs/architecture/lld.md)
§6.1 (REQ-F-13, REQ-NF-7):

- A known `call_id` answers **200** with a body `{ "call_id", "messages" }`;
  messages are ordered by `(at, seq)` — `at` primary, `seq` tie-break — regardless
  of storage order, and each message carries exactly `call_id`, `direction`,
  `method`, `at`, `payload`.
- An unknown `call_id` answers **404**.
- Messages of another `call_id` never leak into a response, even when rows share
  identical timestamps, directions, and methods.
- A message recorded after the call end mark is still part of the trace and is
  returned within the retention window: retention counts from `call_end_at`,
  never the write time, so late-written or back-filled records are not purged
  prematurely.

## What this contract does not pin

Retention arithmetic, write-path transactionality, the purge job's scheduling
and audit trail, and the endpoint's authentication/authorization/audit wiring
are specified in lld.md §6.1 and [ADR-0028](../../../docs/architecture/adr/0028-call-trace-storage-and-retention.md);
they are exercised by implementation tests, not by this declarative case set.
Retention appears here only as the reason a late-written message stays returned.

## Files

| File | Contents |
|---|---|
| `cases.json` | the case set, a JSON array of cases |
| `README.md` | this file: what the fields mean |

## Case fields

| Field | Type | Meaning |
|---|---|---|
| `case_id` | string | Stable identifier. It is the replay test's parameter name. |
| `description` | string | One sentence on which fact the case pins down. |
| `applies_to` | array | Which replay target must answer it. See below. |
| `store.trace_call` | array | Given rows of `as_trace.trace_call`: `call_id`, `first_seen_at`, `last_activity_at`, `call_end_at` (nullable), `use_case`. |
| `store.trace_message` | array | Given rows of `as_trace.trace_message`: `call_id`, `seq`, `direction` (`in`/`out`), `method`, `at`, `payload` (raw message text). The surrogate `id` column is omitted: it is store-assigned and carries no query semantics. |
| `query.call_id` | string | The `call_id` the query is issued for. |
| `expected` | object | `status` is `200` or `404`. For `200`, `body` is `{ "call_id", "messages" }` as described above. For `404`, only the status is pinned; the error body is not part of this contract. |

`at` values are epoch seconds as data, like `received_at` in the decision
contract: an implementation must never read a clock to answer a case. Ordering
is asserted on the response array order, not on any storage order.

## `applies_to`

| Value | Meaning |
|---|---|
| `fake-store` | Replayed against the in-memory fake trace store at the unit layer. |
| `postgres-store` | Replayed against the real PostgreSQL trace store (`as_trace` schema) at the integration layer. |

Both targets must answer every case identically, field for field: the fake
store proves query semantics cheaply, the PostgreSQL store proves the same
semantics survive the real schema, `UNIQUE (call_id, seq)`, and
`ON DELETE CASCADE` behavior.

## Replaying the case set

A replay fails if its applicable case set is empty — a contract that is not
replayed is not enforced. A missing `cases.json` fails the replay loudly.

Replay command (both targets):

```sh
pytest src/platform/tests/test_call_trace_contract.py
```

The PostgreSQL target additionally requires the integration layer (a live
`as_trace` schema) — run it under `pytest -m integration`. Add or change a case
only with an ADR (see "Changing the case set" below); the contract is an
interface, not sample data.

## Changing the case set

Per `../README.md`: adding or changing a contract case is an **interface
change**. It needs an ADR, and every implementation's gate has to be re-run.
[ADR-0028](../../../docs/architecture/adr/0028-call-trace-storage-and-retention.md)
is the authorizing ADR for this contract's introduction; further changes to
these cases need their own ADR.
