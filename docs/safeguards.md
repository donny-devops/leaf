# Safeguards

Each safeguard below names its enforcement point (code, not documentation) and the
cheapest way to watch it work.

## 1. Human approval gate (graduated autonomy)

- **What:** at L1, the consequential stage (`execute`) cannot start without an
  explicit human approval. At L0 nothing but `triage` runs at all; at L2+ the gate
  opens automatically.
- **Enforced in:** `leaf_core/policy.py` (`decide`), served by `POST /loops/{loop}/gate`.
- **Approval mechanics:** a `require_approval` decision issues a `gate_token`;
  `POST /loops/{loop}/approval` records the human's decision and mints a **one-shot
  grant** that the next execute-gate call consumes. Rejections grant nothing.
- **Watch it:** `./scripts/demo.sh happy` (loop pauses), `./scripts/demo.sh approve`
  (loop resumes and commits).
- **Tests:** `test_l1_execute_requires_approval`, `test_approval_grant_is_one_shot`,
  `test_rejected_approval_grants_nothing`.

## 2. Token budget with a hard stop

- **What:** a daily token cap (default 60,000) across all loops. At the cap, debits
  fail and gates deny — the loop stops spending, period.
- **Enforced in:** `leaf_core/store.py` ledger + `policy.decide` budget check.
- **Watch it:** `./scripts/demo.sh runaway` (debits until `ok:false`, then a gate
  denial). Run `./scripts/demo.sh reset` afterwards.
- **Tests:** `test_debit_and_idempotent_replay`, `test_budget_cap_hard_stop`,
  `test_budget_exhaustion_denies`.

## 3. Maker ≠ checker

- **What:** the identity that produced a change can never verify it.
- **Enforced in:** `POST /verify/result` returns 403 for same-identity verdicts and
  audits the attempt as a contract violation.
- **Test:** `test_verify_maker_checker_must_differ`.

## 4. Inconclusive verification = fail

- **What:** an ambiguous verifier answer is treated as failure — never as silent
  approval.
- **Enforced in:** `policy.effective_verdict` (`inconclusive_is_fail: true` in config).
- **Test:** `test_verify_inconclusive_fails_and_sets_cooldown`.

## 5. Idempotency

- **What:** every mutating endpoint takes an `idempotency_key`; retries and re-fired
  webhooks cannot double-debit, double-resolve, or double-record.
- **Enforced in:** `idempotency` table; handlers return the stored response on replay.
- **Test:** `test_debit_and_idempotent_replay`, `test_gate_idempotent_replay_returns_same_token`.

## 6. Kill switch

- **What:** one call freezes every loop at its next gate; `/resume` thaws.
- **Enforced in:** `POST /kill` sets a flag checked first in every gate decision.
- **Watch it:** `./scripts/demo.sh kill`, then `resume`.
- **Tests:** `test_kill_switch_denies_everything`, `test_kill_switch_and_resume`.

## 7. Rollback = git revert, then cooldown

- **What:** the executor commits its patch as *pending verification*, so a failed
  verification always has a clean commit to revert: `git revert --no-edit HEAD`
  (history is never rewritten, nothing is force-pushed). The fail also starts a
  per-loop cooldown (default 60 min) that denies further gates.
- **Enforced in:** `agents/mock_agents.py` (`/execute` apply-commit, `/rollback`
  revert) + cooldown write in `/verify/result`.
- **Watch it:** `./scripts/demo.sh reject` — revert commit on top, next gate denied.

## 8. Secrets hygiene

- **What:** no credentials in workflow JSON, blueprints, or code. Services read
  configuration from environment; `.env.example` documents the variables; CI greps
  every tracked file for token patterns and fails on a hit.
- **Enforced in:** `.github/workflows/ci.yml` (`secrets-hygiene` job).

## 9. Auditability

- **What:** every gate, approval, debit, verdict, kill, and contract violation lands
  in an append-only audit log.
- **Enforced in:** `store.audit` on every mutating path; `GET /audit?tail=N`.
- **Watch it:** `./scripts/demo.sh logs`.
