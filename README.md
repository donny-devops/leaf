# LEAF — Loop-Engineered Agent Framework

[![CI](https://github.com/donny-devops/leaf/actions/workflows/ci.yml/badge.svg)](https://github.com/donny-devops/leaf/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**A multi-agent orchestration platform for human-in-the-loop automation on n8n and Make.com.**
Graduated autonomy (L0→L3), maker/checker verification, enforced token budgets, and
git-revert rollback — with a runnable demo that needs no LLM keys.

---

## The operational problem

Teams want agent loops doing real ops work — dependency bumps, triage, remediation —
but the two obvious operating modes both fail:

- **Full autonomy** fails silently. A loop with no gates drifts, burns budget, and
  merges its own mistakes. You find out from the incident, not the dashboard.
- **Full supervision** doesn't scale. If a human must babysit every step, the
  automation is a queue with extra latency.

The workable answer is **graduated autonomy with machine-enforced gates**: loops earn
independence through a readiness ladder (L0 observe → L1 supervised → L2/L3 autonomous),
every stage transition is decided by policy, humans approve exactly the steps that need
them, and every safeguard is enforced in code — not written in a wiki.
[Read the full framing →](docs/operational-problem.md)

## Architecture

n8n orchestrates. **leaf-core** decides. Agents execute.

```
┌─────────────┐   stage transitions (HTTP)   ┌──────────────┐
│  n8n        │ ───────────────────────────▶ │  leaf-core   │
│ (orchestr.) │ ◀── proceed / require_approval│  (FastAPI +  │
│             │      / deny + reason          │   SQLite)    │
└──────┬──────┘                              └──────┬───────┘
       │ HTTP                                       │ gate policy · budget ledger
       ▼                                            │ idempotency · kill switch
┌─────────────┐                                     │ audit log · cooldowns
│ agents      │  (demo: deterministic mocks)        │
└─────────────┘                                     │
```

The orchestrator is deliberately thin: every "may I proceed?" is an HTTP call to
`leaf-core`, so the same policy serves n8n, the included Make.com blueprint, or any
runner that can POST JSON. Gate thresholds, loop levels, and the budget cap live in
versioned [`config/leaf.config.yaml`](config/leaf.config.yaml) — and `GET /state`
echoes the effective config, so docs and runtime cannot drift.
[Architecture deep-dive →](docs/architecture.md)

## Safeguards

Every safeguard is enforced in code and demonstrated live:

| Safeguard | Enforced in | See it |
|---|---|---|
| Human approval gate (L1) | leaf-core gate + one-shot grants | `demo.sh happy` |
| Daily token budget (60k) | leaf-core ledger, hard deny | `demo.sh runaway` |
| Maker ≠ checker | `/verify/result` rejects same identity | `pytest` + `demo.sh reject` |
| Inconclusive verification = fail | verifier contract | `pytest` |
| Idempotency keys | every mutating endpoint | `pytest` |
| Kill switch | checked at every gate | `demo.sh kill` |
| Rollback = `git revert` + cooldown | workspace + leaf-core | `demo.sh reject` |
| Secrets hygiene | no secrets in any file; CI grep gate | `ci.yml` |

[Safeguards in detail →](docs/safeguards.md)

## Working demonstration

Prerequisites: Docker + Docker Compose, `curl`, `python3`. No LLM keys — the demo
agents are honest, deterministic mocks so the *orchestration* is what's on display.

```bash
./scripts/up.sh      # build + start leaf-core, mock-agents, n8n
./scripts/seed.sh    # import + activate the n8n workflow

./scripts/demo.sh happy     # loop runs, PAUSES for your approval
./scripts/demo.sh approve   # you approve → execute → verify → git commit
./scripts/demo.sh reject    # sabotaged patch → verify fails → git revert + cooldown
./scripts/demo.sh kill      # kill switch freezes every gate (resume to undo)
./scripts/demo.sh runaway   # budget cap hard-stops a runaway loop (run last)
./scripts/demo.sh reset     # wipe volumes and reseed from scratch
```

Watch the workflow pause and resume in the n8n UI at `http://localhost:5678`, and
inspect enforcement evidence any time with `./scripts/demo.sh state` and
`./scripts/demo.sh logs`. [Step-by-step walkthrough →](docs/demo-walkthrough.md)

## Development

Run the same checks CI runs (Python 3.12):

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r leaf_core/requirements.txt pytest httpx ruff
python -m pytest leaf_core -q        # every safeguard has a test
ruff check leaf_core agents          # lint (config in pyproject.toml)
N8N_ENCRYPTION_KEY=x docker compose config -q   # compose file is valid
```

`leaf-core` refuses every authenticated request when `LEAF_API_TOKEN` is unset
(fail closed). The compose file sets it to `demo-token` unless you override it in `.env`.
`N8N_ENCRYPTION_KEY` has no default: `./scripts/up.sh` writes a random one to `.env`
(mode 600) on first run; if you call `docker compose` directly, set it yourself (see
`.env.example`). If an older build already created the n8n volume, `up.sh` stops rather
than replace the key that volume was encrypted with; `./scripts/demo.sh reset` starts
fresh (it deletes the stored n8n workflows and credentials, which the demo re-seeds).
Both service images run as a non-root user; if you have volumes from an older build,
run `./scripts/demo.sh reset` once so `/data` and `/workspace` get the new ownership.

## Make.com

[`make/leaf-scenario.blueprint.json`](make/leaf-scenario.blueprint.json) implements the
same loop against the same `leaf-core` API. Import via **Make → Scenarios → Import
Blueprint**, then map the `LEAF_CORE_URL` / `LEAF_API_TOKEN` / `MOCK_AGENTS_URL`
variables to your reachable services. It is structurally validated in CI; module
mappings may need a reconnect on import (Make re-links connections per account).

## Repository layout

```
leaf_core/         control plane: FastAPI + SQLite (gate policy, budget, audit, kill switch)
leaf_core/tests/   pytest suite — every safeguard has a test
agents/            deterministic mock agents (triage / execute / verify / commit / rollback)
demo-workspace/    seeded git repo the agents operate on
n8n/workflows/     the thin orchestrator workflow (importable JSON)
make/              Make.com blueprint of the same loop
config/            leaf.config.yaml — levels, thresholds, budget cap (versioned policy)
scripts/           up.sh · seed.sh · demo.sh
docs/              problem · architecture · safeguards · walkthrough
```

## Honest scope

- Demo agents are **mocks**: no LLM calls. Replace `/triage` `/execute` `/verify` with
  real agent services and the platform is unchanged — that's the point of the design.
- Auth is a single bearer token (`LEAF_API_TOKEN`, compared in constant time, fail
  closed when unset). Put a real identity layer in front before any non-local use.
- L3 (full autonomy with per-category grants) is modeled in policy but the demo loop
  runs at L1 — the interesting human-in-the-loop case.

## License

MIT. See [LICENSE](LICENSE).
