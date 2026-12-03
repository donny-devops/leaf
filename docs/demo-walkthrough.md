# Demo walkthrough

A guided run of all four scenarios. Expected output is abbreviated; your SHAs and
tokens will differ. Run scenarios in this order (the queue and budget are stateful),
or `./scripts/demo.sh reset` between them.

## 0. Bring the stack up

```bash
./scripts/up.sh     # builds leaf-core + mock-agents, pulls n8n, waits for health
./scripts/seed.sh   # imports + activates the workflow in n8n
```

Sanity check:

```bash
./scripts/demo.sh state
# {
#   "config": { "daily_token_cap": 60000, "loops": { "dependency-sweeper": { "level": "L1", ... } }, ... },
#   "spent_today": 0, "remaining_today": 60000, "killed": false,
#   "cooldowns": {}, "pending_gates": []
# }
```

## 1. Happy path — human-in-the-loop

```bash
./scripts/demo.sh happy
# >> firing loop webhook
# >> waiting for the human approval gate...
# >> loop is PAUSED at the human gate
# >> gate_token=3f9a...   <- L1 policy: execute requires a human
```

The workflow ran triage, debited tokens, hit the execute gate, and stopped. In the
n8n UI (`http://localhost:5678`) the execution shows the *Awaiting Approval* end
node. Nothing has touched the workspace.

```bash
./scripts/demo.sh approve
# >> approving gate 3f9a... as you
# >> resuming loop via webhook
# >> workspace git log:
# b2c3d4e chore(deps): LEAF-approved dependency bump
# a1b2c3d chore(deps): apply dep-001 (pending verification)
# 9z8y7x6 chore: seed demo workspace
# >> audit tail: gate → debit → gate(require_approval) → approval → gate(proceed) → debit → verify(pass)
```

The approval minted a one-shot grant; the re-fired webhook carried the `gate_token`,
the execute gate consumed the grant, the executor bumped `express` to `4.19.2`, the
verifier (a different identity) passed it, and the result was committed.

## 2. Verifier rejection — rollback + cooldown

The next queued task is sabotaged (its "patch" writes a broken version).

```bash
./scripts/demo.sh reject
# >> firing loop (next queued task is sabotaged — verification must fail)
# >> approving gate 7c2e... (human approves; verifier still gets the last word)
# >> workspace git log (expect a revert commit on top):
# 9f8e7d6 Revert "chore(deps): apply dep-002 (pending verification)"
# 8e7d6c5 chore(deps): apply dep-002 (pending verification)
# b2c3d4e chore(deps): LEAF-approved dependency bump
# >> gate check after failure (expect deny: cooldown):
# { "decision": "deny", "reason": "cooldown active until ..." }
```

Note the layering: the human approved, the executor executed — and the independent
verifier still caught the bad patch, reverted it, and froze the loop for 60 minutes.

## 3. Kill switch

```bash
./scripts/demo.sh kill
# { "killed": true }
# >> firing loop under the kill switch (expect an immediate gate deny)...
#    gate -> {'stage': 'triage', 'decision': 'deny', 'reason': 'kill switch engaged'}
./scripts/demo.sh resume    # thaw
```

## 4. Budget runaway (run last)

```bash
./scripts/demo.sh runaway
# >> simulating a runaway loop: 5000 tokens per step against the 60000/day cap
#    step 1: ok=True remaining=...   (note: earlier scenarios already spent some)
#    ...
#    step N: ok=False remaining=<cap hit>
# >> gate check with exhausted budget (expect deny):
# { "decision": "deny", "reason": "daily budget exhausted" }
```

The ledger is the enforcement: no debit, no gate, no work. The cap is config, not code
(`config/leaf.config.yaml`), and `GET /state` shows spend and remaining at all times.

## Reset

```bash
./scripts/demo.sh reset   # docker compose down -v, rebuild, reseed
```

## What to look at afterwards

- `./scripts/demo.sh logs 50` — the full audit trail of everything you just did.
- n8n UI → Executions — each webhook fire as a workflow run, including the paused one.
- `docker compose exec mock-agents git -C /workspace log --oneline` — the workspace
  history, including the revert.
