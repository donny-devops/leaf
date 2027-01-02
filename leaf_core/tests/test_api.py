"""API tests — every safeguard exercised end to end against the app."""

LOOP = "dependency-sweeper"


def gate(client, h, stage, key):
    return client.post(f"/loops/{LOOP}/gate", json={"stage": stage, "idempotency_key": key}, headers=h)


def test_health_needs_no_auth(client):
    assert client.get("/health").json() == {"ok": True}


def test_auth_required(client):
    assert client.get("/state").status_code == 401
    assert client.post(f"/loops/{LOOP}/gate", json={"stage": "triage", "idempotency_key": "x"}).status_code == 401


def test_gate_l1_execute_requires_approval_and_appears_pending(client, headers):
    r = gate(client, headers, "execute", "g1")
    body = r.json()
    assert body["decision"] == "require_approval"
    assert body["gate_token"]
    state = client.get("/state", headers=headers).json()
    assert any(g["gate_token"] == body["gate_token"] for g in state["pending_gates"])


def test_approval_grant_is_one_shot(client, headers):
    token = gate(client, headers, "execute", "g2").json()["gate_token"]
    r = client.post(
        f"/loops/{LOOP}/approval",
        json={"gate_token": token, "approved": True, "approver": "alice"},
        headers=headers,
    )
    assert r.json() == {"resolved": True, "approved": True}
    assert gate(client, headers, "execute", "g3").json()["decision"] == "proceed"
    # grant consumed — next execute needs a fresh approval
    assert gate(client, headers, "execute", "g4").json()["decision"] == "require_approval"


def test_rejected_approval_grants_nothing(client, headers):
    token = gate(client, headers, "execute", "g5").json()["gate_token"]
    client.post(
        f"/loops/{LOOP}/approval",
        json={"gate_token": token, "approved": False, "approver": "alice"},
        headers=headers,
    )
    assert gate(client, headers, "execute", "g6").json()["decision"] == "require_approval"


def test_approval_unknown_and_double_resolve(client, headers):
    r = client.post(
        f"/loops/{LOOP}/approval",
        json={"gate_token": "nope", "approved": True, "approver": "a"},
        headers=headers,
    )
    assert r.status_code == 404
    token = gate(client, headers, "execute", "g7").json()["gate_token"]
    payload = {"gate_token": token, "approved": True, "approver": "a"}
    client.post(f"/loops/{LOOP}/approval", json=payload, headers=headers)
    assert client.post(f"/loops/{LOOP}/approval", json=payload, headers=headers).status_code == 409


def test_gate_status_endpoint(client, headers):
    token = gate(client, headers, "execute", "g8").json()["gate_token"]
    s = client.get(f"/loops/{LOOP}/gates/{token}", headers=headers).json()
    assert s == {"stage": "execute", "resolved": False, "approved": None, "approver": None}
    client.post(f"/loops/{LOOP}/approval", json={"gate_token": token, "approved": True, "approver": "bo"}, headers=headers)
    s = client.get(f"/loops/{LOOP}/gates/{token}", headers=headers).json()
    assert s["resolved"] is True and s["approved"] is True and s["approver"] == "bo"


def test_debit_and_idempotent_replay(client, headers):
    payload = {"loop": LOOP, "tokens": 1000, "idempotency_key": "d1"}
    r1 = client.post("/budget/debit", json=payload, headers=headers).json()
    assert r1 == {"ok": True, "remaining": 59000}
    r2 = client.post("/budget/debit", json=payload, headers=headers).json()
    assert r2 == r1  # replay, not double-debit
    assert client.get("/state", headers=headers).json()["spent_today"] == 1000


def test_budget_cap_hard_stop(client, headers):
    r = client.post("/budget/debit", json={"loop": LOOP, "tokens": 60000, "idempotency_key": "d2"}, headers=headers)
    assert r.json()["ok"] is True
    r = client.post("/budget/debit", json={"loop": LOOP, "tokens": 1, "idempotency_key": "d3"}, headers=headers)
    assert r.json() == {"ok": False, "remaining": 0}
    g = gate(client, headers, "triage", "g9").json()
    assert g["decision"] == "deny" and "budget" in g["reason"]


def test_gate_idempotent_replay_returns_same_token(client, headers):
    b1 = gate(client, headers, "execute", "g10").json()
    b2 = gate(client, headers, "execute", "g10").json()
    assert b1 == b2


def test_verify_maker_checker_must_differ(client, headers):
    r = client.post(
        "/verify/result",
        json={"loop": LOOP, "task_id": "t1", "maker_id": "x", "verifier_id": "x", "verdict": "pass", "idempotency_key": "v1"},
        headers=headers,
    )
    assert r.status_code == 403


def test_verify_inconclusive_fails_and_sets_cooldown(client, headers):
    r = client.post(
        "/verify/result",
        json={"loop": LOOP, "task_id": "t2", "maker_id": "a", "verifier_id": "b", "verdict": "inconclusive", "idempotency_key": "v2"},
        headers=headers,
    )
    body = r.json()
    assert body == {"recorded": True, "effective_verdict": "fail", "rollback_required": True}
    g = gate(client, headers, "triage", "g11").json()
    assert g["decision"] == "deny" and "cooldown" in g["reason"]
    assert LOOP in client.get("/state", headers=headers).json()["cooldowns"]


def test_verify_pass_no_cooldown(client, headers):
    r = client.post(
        "/verify/result",
        json={"loop": LOOP, "task_id": "t3", "maker_id": "a", "verifier_id": "b", "verdict": "pass", "idempotency_key": "v3"},
        headers=headers,
    )
    assert r.json()["effective_verdict"] == "pass"
    assert gate(client, headers, "triage", "g12").json()["decision"] == "proceed"


def test_kill_switch_and_resume(client, headers):
    client.post("/kill", headers=headers)
    assert gate(client, headers, "triage", "g13").json()["decision"] == "deny"
    assert client.get("/state", headers=headers).json()["killed"] is True
    client.post("/resume", headers=headers)
    assert gate(client, headers, "triage", "g14").json()["decision"] == "proceed"


def test_audit_log_records_events(client, headers):
    gate(client, headers, "triage", "g15")
    entries = client.get("/audit?tail=10", headers=headers).json()["entries"]
    assert any(e["event"] == "gate" for e in entries)


def test_auth_fails_closed_without_configured_token(client, monkeypatch):
    monkeypatch.delenv("LEAF_API_TOKEN", raising=False)
    # neither the old hardcoded default nor an empty bearer may get in
    for value in ("Bearer demo-token", "Bearer ", ""):
        assert client.get("/state", headers={"Authorization": value}).status_code == 401


def test_concurrent_debits_never_exceed_daily_cap(client, headers):
    """Budget check and debit are one atomic step: racing requests cannot overspend."""
    from concurrent.futures import ThreadPoolExecutor

    import main

    def spend(i: int) -> dict:
        return main.debit(main.DebitRequest(loop=LOOP, tokens=7000, idempotency_key=f"race-{i}"))

    with ThreadPoolExecutor(max_workers=16) as pool:
        results = list(pool.map(spend, range(32)))
    granted = sum(1 for r in results if r["ok"])
    assert granted == 60000 // 7000
    assert client.get("/state", headers=headers).json()["spent_today"] == granted * 7000
