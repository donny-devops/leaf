# The operational problem

## Automation's two failure modes

**Mode 1 — full autonomy.** You give an agent loop a goal and credentials and let it
run. It works in the demo. Then, some Tuesday: a triage heuristic misfires, an executor
applies a plausible-but-wrong patch, a verifier rubber-stamps it (or the same agent
verifies its own work), and the loop merges the result and moves on. Nothing alarms,
because nothing was watching. The token bill arrives with the incident report.

**Mode 2 — full supervision.** Burned by mode 1, you route every step through a human.
Now the loop is a ticket queue with extra latency. Reviewers rubber-stamp under load —
which is worse than mode 1, because you have the *appearance* of control without the
substance.

## What actually works: graduated, enforced autonomy

High-reliability domains converged on the same pattern decades ago: autonomy is
**earned in levels**, and the level is enforced by the system, not by the operator's
vigilance.

- **L0 — observe.** The loop may look and report. It may not touch anything.
- **L1 — supervised.** The loop may prepare work; a human approves the consequential
  step. Approval is explicit, per-action, and recorded.
- **L2 — autonomous with verification.** The loop acts alone, but an independent
  checker (never the maker) must pass the result, and failures trigger automatic
  rollback and a cooldown.
- **L3 — autonomous within grants.** As L2, with per-category standing grants and
  budget ceilings instead of per-action approval.

Two properties make this real rather than decorative:

1. **The gate is code.** The orchestrator asks a policy service "may I proceed?" at
   every stage transition and obeys the answer. The policy — levels, thresholds,
   budgets, cooldowns — is versioned configuration that changes through review, not
   through someone's memory of a runbook.
2. **The evidence is a log.** Every decision, approval, debit, verdict, and rollback
   lands in an append-only audit log. You can reconstruct any run after the fact.

## What LEAF does about it

LEAF is that pattern packaged as a platform you can run:

- `leaf-core` is the policy service — gates, budget ledger, approval grants,
  kill switch, audit log — as a small HTTP API.
- n8n (or Make.com) is the orchestrator you already know how to operate. The workflow
  stays thin: it moves work between agents and asks the gate before every stage.
- Agents are interchangeable HTTP services. The demo ships deterministic mocks so the
  safeguards are observable without LLM keys; production agents drop in behind the
  same three endpoints.
- The demo loop, `dependency-sweeper`, runs at **L1** — the level where most real
  teams should start — and every safeguard can be triggered on demand from
  `scripts/demo.sh`.

The point is not that agents are dangerous. The point is that *unsupervised anything*
is unreliable, and supervision that isn't machine-enforced is theater. LEAF makes the
middle path — graduated, enforced, auditable autonomy — the path of least resistance.
