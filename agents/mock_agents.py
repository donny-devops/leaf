"""Mock LEAF agents — deterministic triage/execute/verify/commit/rollback.

These are honest mocks: no LLM calls, no network beyond the workspace volume.
They exist so the LEAF loop (gates, budgets, approval, verification, rollback)
can be demonstrated end to end without API keys. `sabotage: true` tasks make
/execute write a wrong version so /verify fails for real, not by scripting.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

WORKSPACE = Path(os.environ.get("WORKSPACE", "/workspace"))
SEED_DIR = Path(os.environ.get("SEED_DIR", "/seed"))
QUEUE = WORKSPACE / "queue.json"
PKG = WORKSPACE / "app" / "package.json"

MAKER_ID = "executor-a"
VERIFIER_ID = "verifier-b"


def git(*args: str) -> subprocess.CompletedProcess:
    # argv list, no shell: task fields and commit messages are never interpreted
    return subprocess.run(  # noqa: S603
        [  # noqa: S607 - git from PATH inside the container image
            "git",
            "-C",
            str(WORKSPACE),
            "-c",
            "user.name=leaf-demo",
            "-c",
            "user.email=demo@leaf.local",
            *args,
        ],
        capture_output=True,
        text=True,
    )


def init_workspace() -> None:
    if (WORKSPACE / ".git").exists():
        return
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    if SEED_DIR.exists():
        shutil.copytree(SEED_DIR, WORKSPACE, dirs_exist_ok=True)
    git("init", "-q")
    git("add", "-A")
    git("commit", "-q", "-m", "chore: seed demo workspace")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_workspace()
    yield


app = FastAPI(title="leaf-mock-agents", version="0.1.0", lifespan=lifespan)


def load_queue() -> list[dict]:
    return json.loads(QUEUE.read_text(encoding="utf-8"))


def save_queue(queue: list[dict]) -> None:
    QUEUE.write_text(json.dumps(queue, indent=2) + "\n", encoding="utf-8")


def find_task(task_id: str | None, status: str = "pending") -> dict | None:
    for task in load_queue():
        if task.get("status") != status:
            continue
        if task_id is None or task["task_id"] == task_id:
            return task
    return None


def find_any(task_id: str) -> dict | None:
    return next((t for t in load_queue() if t["task_id"] == task_id), None)


class TaskRef(BaseModel):
    task_id: str | None = None


class CommitRequest(BaseModel):
    message: str


@app.get("/health")
def health() -> dict:
    return {"ok": True}


@app.post("/triage")
def triage(_: TaskRef | None = None) -> dict:
    task = find_task(None)
    if task is None:
        return {"task_id": None, "summary": "queue empty", "est_tokens_triage": 0}
    return task


@app.post("/execute")
def execute(ref: TaskRef) -> dict:
    task = find_task(ref.task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="no pending task")
    pkg = json.loads(PKG.read_text(encoding="utf-8"))
    if task.get("sabotage"):
        new_version = "0.0.0-broken"  # a bad patch: verify will fail on the merits
    else:
        new_version = task["bump_to"]
    old_version = pkg["dependencies"][task["dep"]]
    pkg["dependencies"][task["dep"]] = new_version
    PKG.write_text(json.dumps(pkg, indent=2) + "\n", encoding="utf-8")
    queue = load_queue()
    for t in queue:
        if t["task_id"] == task["task_id"]:
            t["status"] = "executed"
    save_queue(queue)
    # The maker commits its own work as *pending verification* — this gives the
    # rollback path a clean commit to `git revert` if the checker fails it.
    git("add", "-A")
    git("commit", "-q", "-m", f"chore(deps): apply {task['task_id']} (pending verification)")
    return {
        "task_id": task["task_id"],
        "maker_id": MAKER_ID,
        "tokens": task.get("est_tokens_execute", 8500),
        "diff_summary": f"{task['dep']}: {old_version} -> {new_version}",
    }


@app.post("/verify")
def verify(ref: TaskRef) -> dict:
    if ref.task_id:
        task = find_any(ref.task_id)
    else:
        # no explicit task: verify the most recently executed one
        executed = [t for t in load_queue() if t.get("status") == "executed"]
        task = executed[-1] if executed else None
    if task is None:
        return {"verifier_id": VERIFIER_ID, "verdict": "inconclusive", "reason": "task not found"}
    pkg = json.loads(PKG.read_text(encoding="utf-8"))
    actual = pkg["dependencies"].get(task["dep"])
    verdict = "pass" if actual == task["bump_to"] else "fail"
    return {
        "task_id": task["task_id"],
        "verifier_id": VERIFIER_ID,
        "verdict": verdict,
        "checked": f"{task['dep']} == {task['bump_to']}",
        "observed": actual,
    }


@app.post("/commit")
def commit(req: CommitRequest) -> dict:
    # The apply commit already exists (made by /execute); approval is recorded
    # as an empty marker commit so the history reads apply → approve.
    result = git("commit", "-q", "--allow-empty", "-m", req.message)
    if result.returncode != 0:
        return {"committed": False, "reason": result.stderr.strip() or "nothing to commit"}
    sha = git("rev-parse", "--short", "HEAD").stdout.strip()
    return {"committed": True, "commit": sha}


@app.post("/rollback")
def rollback() -> dict:
    result = git("revert", "--no-edit", "HEAD")
    if result.returncode != 0:
        raise HTTPException(status_code=500, detail=result.stderr.strip())
    sha = git("rev-parse", "--short", "HEAD").stdout.strip()
    return {"reverted": True, "commit": sha}
