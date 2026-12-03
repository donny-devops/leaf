"""LEAF gate policy — pure decision functions, no I/O.

Stage semantics (the readiness ladder):
- kill switch on            -> deny
- cooldown active           -> deny
- daily budget exhausted    -> deny
- L0 (observe)              -> proceed for `triage` only
- L1 (supervised)           -> execute requires a one-shot human approval grant
- L2/L3 (autonomous)        -> proceed (verification still mandatory downstream)
"""
from __future__ import annotations

from datetime import datetime

LEVELS = ("L0", "L1", "L2", "L3")
VERDICTS = ("pass", "fail", "inconclusive")


def decide(
    stage: str,
    level: str,
    killed: bool,
    cooldown_until: datetime | None,
    budget_remaining: int,
    grant_approver: str | None,
    now: datetime,
) -> tuple[str, str]:
    """Return (decision, reason); decision in {proceed, require_approval, deny}."""
    if killed:
        return "deny", "kill switch engaged"
    if cooldown_until is not None and cooldown_until > now:
        return "deny", f"cooldown active until {cooldown_until.isoformat()}"
    if budget_remaining <= 0:
        return "deny", "daily budget exhausted"
    if level == "L0":
        if stage == "triage":
            return "proceed", "L0: triage allowed"
        return "deny", "L0 allows triage only"
    if level == "L1" and stage == "execute":
        if grant_approver:
            return "proceed", f"human approval granted by {grant_approver}"
        return "require_approval", "L1 requires human approval for execute"
    return "proceed", f"{level}: {stage} allowed"


def effective_verdict(
    verdict: str,
    maker_id: str,
    verifier_id: str,
    inconclusive_is_fail: bool,
    require_distinct_maker_checker: bool,
) -> str | None:
    """Return the effective verdict, or None if the contract is violated (403)."""
    if require_distinct_maker_checker and maker_id == verifier_id:
        return None
    v = verdict.lower()
    if v == "inconclusive" and inconclusive_is_fail:
        v = "fail"
    if v not in ("pass", "fail"):
        v = "fail"
    return v
