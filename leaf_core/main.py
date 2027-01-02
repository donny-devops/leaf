"""leaf-core — the LEAF control plane.

Owns gate policy, the token budget ledger, one-shot human approval grants,
the kill switch, cooldowns, idempotency and the audit log. Orchestrators
(n8n, Make.com) call these endpoints at every stage transition; agents stay
dumb. Demo-grade auth: a single bearer token from LEAF_API_TOKEN.
"""
from __future__ import annotations

import functools
import hmac
import os
import uuid
from collections.abc import Callable
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

import store
from config import Config, load_config
from policy import LEVELS, decide, effective_verdict

CFG: Config = load_config()


@asynccontextmanager
async def lifespan(_: FastAPI):
    store.init()
    yield


app = FastAPI(title="leaf-core", version="0.1.0", lifespan=lifespan)


def auth(authorization: str = Header(default="")) -> None:
    # Fail closed: no token configured means no request is authorized. The demo
    # compose file supplies LEAF_API_TOKEN (default "demo-token") explicitly.
    token = os.environ.get("LEAF_API_TOKEN", "")
    expected = f"Bearer {token}"
    if not token or not hmac.compare_digest(authorization.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="invalid or missing bearer token")


def serialized[F: Callable[..., Any]](fn: F) -> F:
    """Run a check-then-act endpoint atomically with respect to other requests.

    Without this, two concurrent debits can both read the same remaining budget
    and overspend the daily cap, two gate calls with one idempotency key can both
    run, and one gate can be approved twice.
    """

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        with store.serialized():
            return fn(*args, **kwargs)

    return wrapper  # type: ignore[return-value]


class GateRequest(BaseModel):
    stage: str
    idempotency_key: str


class ApprovalRequest(BaseModel):
    gate_token: str
    approved: bool
    approver: str


class DebitRequest(BaseModel):
    loop: str
    tokens: int
    idempotency_key: str


class VerifyRequest(BaseModel):
    loop: str
    task_id: str
    maker_id: str
    verifier_id: str
    verdict: str
    idempotency_key: str


def _loop_cfg(loop: str):
    return CFG.loops.get(loop) or next(iter(CFG.loops.values()), None) or _default_loop()


def _default_loop():
    from config import LoopConfig

    return LoopConfig()


def _killed() -> bool:
    return store.kv_get("kill") == "1"


def _cooldown_until(loop: str):
    raw = store.kv_get(f"cooldown:{loop}")
    if not raw:
        return None
    from datetime import datetime

    return datetime.fromisoformat(raw)


@app.get("/health")
def health() -> dict:
    return {"ok": True}


@app.post("/loops/{loop}/gate", dependencies=[Depends(auth)])
@serialized
def gate(loop: str, req: GateRequest) -> dict:
    cached = store.idem_get(req.idempotency_key)
    if cached is not None:
        return cached
    now = store.utcnow()
    lc = _loop_cfg(loop)
    level = lc.level if lc.level in LEVELS else "L1"
    grant_key = f"grant:{loop}:{req.stage}"
    approver = store.kv_get(grant_key)
    remaining = CFG.daily_token_cap - store.spent_today(now)
    decision, reason = decide(
        stage=req.stage,
        level=level,
        killed=_killed(),
        cooldown_until=_cooldown_until(loop),
        budget_remaining=remaining,
        grant_approver=approver,
        now=now,
    )
    resp: dict = {"decision": decision, "reason": reason}
    if decision == "require_approval":
        token = uuid.uuid4().hex
        store.create_gate(loop, req.stage, decision, reason, token)
        resp["gate_token"] = token
    if decision == "proceed" and approver and level == "L1" and req.stage == "execute":
        store.kv_del(grant_key)  # one-shot grant consumed
    store.idem_set(req.idempotency_key, resp)
    store.audit(loop, "gate", {"stage": req.stage, "decision": decision, "reason": reason})
    return resp


@app.post("/loops/{loop}/approval", dependencies=[Depends(auth)])
@serialized
def approval(loop: str, req: ApprovalRequest) -> dict:
    g = store.get_gate(req.gate_token)
    if g is None or g["loop"] != loop:
        raise HTTPException(status_code=404, detail="unknown gate_token")
    if g["resolved"]:
        raise HTTPException(status_code=409, detail="gate already resolved")
    store.resolve_gate(req.gate_token, req.approved, req.approver)
    if req.approved:
        store.kv_set(f"grant:{loop}:{g['stage']}", req.approver)
    store.audit(
        loop,
        "approval",
        {"gate_token": req.gate_token, "approved": req.approved, "approver": req.approver},
    )
    return {"resolved": True, "approved": req.approved}


@app.get("/loops/{loop}/gates/{gate_token}", dependencies=[Depends(auth)])
def gate_status(loop: str, gate_token: str) -> dict:
    g = store.get_gate(gate_token)
    if g is None or g["loop"] != loop:
        raise HTTPException(status_code=404, detail="unknown gate_token")
    return {
        "stage": g["stage"],
        "resolved": bool(g["resolved"]),
        "approved": bool(g["approved"]) if g["resolved"] else None,
        "approver": g["approver"],
    }


@app.post("/budget/debit", dependencies=[Depends(auth)])
@serialized
def debit(req: DebitRequest) -> dict:
    if req.tokens <= 0:
        raise HTTPException(status_code=400, detail="tokens must be positive")
    cached = store.idem_get(req.idempotency_key)
    if cached is not None:
        return cached
    now = store.utcnow()
    remaining = CFG.daily_token_cap - store.spent_today(now)
    if req.tokens > remaining:
        resp = {"ok": False, "remaining": remaining}
        store.idem_set(req.idempotency_key, resp)
        store.audit(req.loop, "budget_denied", {"requested": req.tokens, "remaining": remaining})
        return resp
    store.insert_debit(req.loop, req.tokens, req.idempotency_key, now)
    resp = {"ok": True, "remaining": remaining - req.tokens}
    store.idem_set(req.idempotency_key, resp)
    store.audit(req.loop, "debit", {"tokens": req.tokens, "remaining": resp["remaining"]})
    return resp


@app.post("/verify/result", dependencies=[Depends(auth)])
@serialized
def verify_result(req: VerifyRequest) -> dict:
    cached = store.idem_get(req.idempotency_key)
    if cached is not None:
        return cached
    verdict = effective_verdict(
        req.verdict,
        req.maker_id,
        req.verifier_id,
        CFG.verifier.inconclusive_is_fail,
        CFG.verifier.require_distinct_maker_checker,
    )
    if verdict is None:
        store.audit(
            req.loop,
            "verify_contract_violation",
            {"maker_id": req.maker_id, "verifier_id": req.verifier_id},
        )
        raise HTTPException(status_code=403, detail="maker and verifier must be distinct")
    lc = _loop_cfg(req.loop)
    rollback_required = verdict == "fail"
    if rollback_required:
        until = store.utcnow() + timedelta(minutes=lc.cooldown_minutes)
        store.kv_set(f"cooldown:{req.loop}", until.isoformat())
    resp = {"recorded": True, "effective_verdict": verdict, "rollback_required": rollback_required}
    store.idem_set(req.idempotency_key, resp)
    store.audit(
        req.loop,
        "verify",
        {"task_id": req.task_id, "verdict_in": req.verdict, "effective": verdict},
    )
    return resp


@app.post("/kill", dependencies=[Depends(auth)])
@serialized
def kill() -> dict:
    store.kv_set("kill", "1")
    store.audit("system", "kill", {})
    return {"killed": True}


@app.post("/resume", dependencies=[Depends(auth)])
@serialized
def resume() -> dict:
    store.kv_set("kill", "0")
    store.audit("system", "resume", {})
    return {"killed": False}


@app.get("/state", dependencies=[Depends(auth)])
def state() -> dict:
    now = store.utcnow()
    spent = store.spent_today(now)
    return {
        "config": {
            "daily_token_cap": CFG.daily_token_cap,
            "loops": {
                name: {"level": lc.level, "cooldown_minutes": lc.cooldown_minutes}
                for name, lc in CFG.loops.items()
            },
            "verifier": {
                "inconclusive_is_fail": CFG.verifier.inconclusive_is_fail,
                "require_distinct_maker_checker": CFG.verifier.require_distinct_maker_checker,
            },
        },
        "spent_today": spent,
        "remaining_today": CFG.daily_token_cap - spent,
        "killed": _killed(),
        "cooldowns": store.cooldowns(now),
        "pending_gates": store.pending_gates(),
    }


@app.get("/audit", dependencies=[Depends(auth)])
def audit_log(tail: int = 50) -> dict:
    return {"entries": store.list_audit(max(1, min(tail, 500)))}
