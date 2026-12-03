# Architecture

## Components

| Component | Role | Implementation |
|---|---|---|
| `leaf-core` | Control plane: gate policy, budget ledger, approval grants, kill switch, cooldowns, audit log | FastAPI + SQLite (`leaf_core/`) |
| n8n workflow | Orchestrator: moves work between stages, asks the gate before each one | `n8n/workflows/leaf-loop.json` |
| Make.com blueprint | Same loop on a second substrate, same API | `make/leaf-scenario.blueprint.json` |
| Agents | Workers behind HTTP: `/triage` `/execute` `/verify` `/commit` `/rollback` | demo mocks in `agents/` |
| Demo workspace | Git repo the agents mutate | `demo-workspace/` (volume) |
| Policy config | Levels, thresholds, budget cap, cooldowns — versioned | `config/leaf.config.yaml` |

## Why a control plane instead of logic in the workflow

Orchestrator JSON is a poor home for policy: it is verbose to review, hard to unit
test, and every substrate (n8n, Make, a cron script) would need its own copy — copies
drift. So all decisions live behind one HTTP API, and the workflow is a thin state
machine that obeys it. The same `leaf-core` serves the n8n workflow, the Make.com
blueprint, and the `demo.sh` CLI simultaneously, which is the proof: one policy, many
substrates.

## The loop, stage by stage

1. **Trigger.** Webhook (`POST /webhook/leaf-loop`) or manual. A webhook body carrying
   `gate_token` is a *resumption* — routed straight to the execute gate.
2. **Gate: triage.** `POST /loops/{loop}/gate {stage: triage}`. Kill switch, cooldown,
   and budget are checked first; at L0 triage is the only stage allowed.
3. **Triage agent.** Proposes the next task from `queue.json` (deterministic mock).
4. **Debit.** Estimated triage tokens are charged to the daily ledger.
5. **Gate: execute.** At L1 this returns `require_approval` plus a `gate_token`, and
   the workflow ends in an *awaiting approval* state. The human approves out-of-band
   (`POST /loops/{loop}/approval`), which mints a **one-shot grant**; re-firing the
   webhook with the `gate_token` re-enters at the execute gate, where the grant is
   consumed. At L2+ this gate returns `proceed` immediately.
6. **Execute agent.** Applies the patch in the workspace and commits it as *pending
   verification* (the maker owns a commit), then reports its token cost, which is
   debited.
7. **Verify agent.** An identity distinct from the maker checks the result.
8. **Record verdict.** `POST /verify/result` enforces the contract (maker ≠ checker,
   inconclusive ⇒ fail). A fail sets a per-loop cooldown.
9. **Commit or rollback.** Pass ⇒ an approval marker commit (`--allow-empty`), so the
   history reads *apply → approve*. Fail ⇒ `git revert --no-edit HEAD` reverts the
   unverified apply commit (never force-push) and the cooldown blocks further gates
   until it expires.

Every arrow above writes to the audit log inside `leaf-core`.

## Data model (SQLite)

- `ledger` — one row per debit: `(ts, loop, tokens, day, idempotency_key)`. Daily
  spend is `SUM(tokens) WHERE day = today (UTC)`; the cap is global.
- `gates` — every gate evaluation; unresolved rows are the pending approvals.
- `audit` — append-only event log: `(ts, loop, event, detail_json)`.
- `idempotency` — key → stored response. Replays return the stored response with no
  double effect.
- `kv` — kill flag, per-loop cooldowns, one-shot approval grants.

## Failure handling

- Any gate can answer `deny`; the workflow ends in a *denied* state with the reason.
- The verifier contract is enforced server-side: a same-identity verdict is a 403,
  and the attempt itself is audited as a contract violation.
- A failed verification always sets a cooldown, so a broken loop cannot retry-storm.
- The kill switch is checked before everything else at every gate — it freezes loops
  mid-flight, and `/resume` thaws them.

## Extension points

- **Real agents:** implement `/triage` `/execute` `/verify` against your LLM or
  tooling; the platform is unchanged.
- **New loops:** add a loop entry to `leaf.config.yaml` with its level and cooldown;
  gates are per-loop.
- **L3 grants:** the policy module already models levels; per-category grant tables
  are the natural next table in `store.py`.
