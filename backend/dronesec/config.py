"""Loads config/*.yaml and .env into plain dicts and typed mission objects."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = Path(os.environ.get("DRONESEC_CONFIG_DIR", REPO_ROOT / "config"))


def _load_env_file(path: Path) -> None:
    """Minimal .env loader so python-dotenv is not a hard dependency."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def load_yaml(name: str) -> dict[str, Any]:
    path = CONFIG_DIR / name
    with path.open() as f:
        return yaml.safe_load(f) or {}


def load_settings() -> dict[str, Any]:
    _load_env_file(REPO_ROOT / ".env")
    settings = load_yaml("settings.yaml")
    if os.environ.get("DRONESEC_MODE"):
        settings["mode"] = os.environ["DRONESEC_MODE"]
    return settings


class Checkpoint(BaseModel):
    id: str
    name: str
    zone: str
    restricted: bool = False
    priority: float = 1.0
    scan_s: float | None = None  # explicit override; otherwise derived from priority
    approach: list[str] = Field(default_factory=list)
    marker_id: int | None = None


class Mission(BaseModel):
    name: str
    takeoff_height_cm: int = 80
    checkpoints: list[Checkpoint]


def load_mission(name: str) -> Mission:
    return Mission(**load_yaml(f"missions/{name}.yaml"))


def resolve_path(p: str) -> Path:
    path = Path(p)
    return path if path.is_absolute() else REPO_ROOT / path
