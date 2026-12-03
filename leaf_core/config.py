"""LEAF configuration loading.

Gate thresholds, loop levels, budget cap and cooldowns live in a versioned
YAML file (config/leaf.config.yaml), not in code. `GET /state` echoes the
effective config so documentation and runtime cannot drift.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass
class VerifierConfig:
    inconclusive_is_fail: bool = True
    require_distinct_maker_checker: bool = True


@dataclass
class LoopConfig:
    level: str = "L1"
    cooldown_minutes: int = 60


@dataclass
class Config:
    daily_token_cap: int = 60000
    verifier: VerifierConfig = field(default_factory=VerifierConfig)
    loops: dict[str, LoopConfig] = field(default_factory=dict)


def load_config(path: str | None = None) -> Config:
    cfg_path = Path(path or os.environ.get("LEAF_CONFIG", "config/leaf.config.yaml"))
    if not cfg_path.exists():
        return Config()
    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    budget = raw.get("budget") or {}
    ver = raw.get("verifier") or {}
    loops = {
        name: LoopConfig(
            level=str((loop or {}).get("level", "L1")),
            cooldown_minutes=int((loop or {}).get("cooldown_minutes", 60)),
        )
        for name, loop in (raw.get("loops") or {}).items()
    }
    return Config(
        daily_token_cap=int(budget.get("daily_token_cap", 60000)),
        verifier=VerifierConfig(
            inconclusive_is_fail=bool(ver.get("inconclusive_is_fail", True)),
            require_distinct_maker_checker=bool(ver.get("require_distinct_maker_checker", True)),
        ),
        loops=loops,
    )
