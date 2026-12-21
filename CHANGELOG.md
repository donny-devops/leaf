# Changelog

## [Unreleased]

### Security
- `leaf-core` serializes every SQLite access and runs check-then-act endpoints
  (gate, approval, debit, verify, kill/resume) atomically, so concurrent requests
  can no longer overspend the daily budget or double-resolve a gate
- Bearer token compared in constant time; no hardcoded fallback token (fail closed)
- Service images run as non-root, are multi-stage, and ship a `HEALTHCHECK`
- n8n image pinned to `3.4.2` instead of `latest`; GitHub Actions pinned to commit SHAs

### Added
- Ruff lint job and Docker image build job in CI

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
