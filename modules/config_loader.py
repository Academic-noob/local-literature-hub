"""Shared configuration loader with zero hardcoded user paths."""
from __future__ import annotations

import json
import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
EXAMPLE_CONFIG = REPO_ROOT / "config.example.json"
DEFAULT_LOCAL_CONFIG = REPO_ROOT / "config.local.json"


def _deep_merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def config_path() -> Path:
    env_p = os.environ.get("LIT_HUB_CONFIG")
    return Path(env_p).expanduser().resolve() if env_p else DEFAULT_LOCAL_CONFIG


def load_config() -> dict:
    cfg = json.loads(EXAMPLE_CONFIG.read_text(encoding="utf-8"))
    local = config_path()
    if local.exists():
        cfg = _deep_merge(cfg, json.loads(local.read_text(encoding="utf-8")))
    return cfg


def resolve_path(val: str | None) -> Path | None:
    if not val:
        return None
    return Path(os.path.expandvars(val)).expanduser()
