# Changelog

## [0.1.0] - 2026-12-03

Initial release.

- `leaf-core` control plane: L0→L3 gate policy, one-shot human approval grants,
  daily token budget ledger, maker/checker verifier contract, kill switch,
  cooldowns, idempotency, JSONL audit log (FastAPI + SQLite)
- Thin n8n orchestrator workflow (`n8n/workflows/leaf-loop.json`)
- Make.com blueprint of the same loop (`make/leaf-scenario.blueprint.json`)
- Deterministic mock agents + seeded demo workspace (no LLM keys required)
- Docker Compose demo stack with scripted scenarios: happy path, budget runaway,
  verifier rejection with auto-revert, kill switch
- CI: pytest, compose/JSON/YAML validation, shellcheck, secrets grep gate
