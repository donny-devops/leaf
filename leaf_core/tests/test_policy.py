"""Pure policy tests — the L0→L3 ladder and verifier contract."""
from datetime import timedelta

from policy import decide, effective_verdict
from store import utcnow

NOW = utcnow()


def d(stage, level, killed=False, cooldown=None, budget=1000, grant=None):
    return decide(stage, level, killed, cooldown, budget, grant, NOW)


def test_l0_allows_triage_only():
    assert d("triage", "L0")[0] == "proceed"
    assert d("execute", "L0")[0] == "deny"
    assert d("verify", "L0")[0] == "deny"


def test_l1_execute_requires_approval():
    decision, reason = d("execute", "L1")
    assert decision == "require_approval"
    assert "approval" in reason


def test_l1_execute_proceeds_with_grant():
    decision, reason = d("execute", "L1", grant="alice")
    assert decision == "proceed"
    assert "alice" in reason


def test_l1_other_stages_proceed():
    assert d("triage", "L1")[0] == "proceed"
    assert d("verify", "L1")[0] == "proceed"


def test_l2_proceeds():
    assert d("execute", "L2")[0] == "proceed"


def test_kill_switch_denies_everything():
    assert d("triage", "L3", killed=True)[0] == "deny"


def test_cooldown_denies_until_expired():
    future = NOW + timedelta(minutes=30)
    assert d("triage", "L2", cooldown=future)[0] == "deny"
    past = NOW - timedelta(minutes=1)
    assert d("triage", "L2", cooldown=past)[0] == "proceed"


def test_budget_exhaustion_denies():
    assert d("triage", "L2", budget=0)[0] == "deny"


def test_verifier_contract_maker_must_differ():
    assert effective_verdict("pass", "a", "a", True, True) is None
    assert effective_verdict("pass", "a", "b", True, True) == "pass"


def test_inconclusive_maps_to_fail():
    assert effective_verdict("inconclusive", "a", "b", True, True) == "fail"


def test_unknown_verdict_maps_to_fail():
    assert effective_verdict("maybe", "a", "b", True, True) == "fail"
