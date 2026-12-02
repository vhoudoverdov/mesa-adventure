"""Lightweight atomic JSON save/load persistence for mesa-adventure."""
from __future__ import annotations

import json
from pathlib import Path

from assets.professions.core import PlayerProfile


DEFAULT_SAVE_PATH = Path.home() / ".mesa-adventure" / "save.json"


def load_profile(path: Path | None = DEFAULT_SAVE_PATH) -> PlayerProfile:
    """Load saved player progression, returning a fresh profile if missing or unreadable."""
    if path is None or not path.exists():
        return PlayerProfile()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return PlayerProfile.from_dict(data)
    except (OSError, ValueError, TypeError):
        pass
    return PlayerProfile()


def save_profile(profile: PlayerProfile, path: Path | None = DEFAULT_SAVE_PATH) -> bool:
    """Persist player progression atomically to JSON. Returns True on success."""
    if path is None:
        return False
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(profile.to_dict(), indent=2), encoding="utf-8")
        tmp.replace(path)
        return True
    except OSError:
        return False
