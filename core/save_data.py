"""Lightweight atomic JSON save/load persistence for mesa-adventure."""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

from assets.professions.core import PlayerProfile


DEFAULT_SAVE_PATH = Path.home() / ".mesa-adventure" / "save.json"


def load_profile(path: Path | None = DEFAULT_SAVE_PATH) -> PlayerProfile:
    """Load saved player progression, returning a fresh profile if missing or unreadable.

    An unreadable save is copied aside before anything can overwrite it, and `load_warning` says where. If even
    the copy fails, `save_blocked` keeps `save_profile` from writing over the only remaining original.
    """
    if path is None or not path.exists():
        return PlayerProfile()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("save root is not an object")
        return PlayerProfile.from_dict(data)
    except Exception as exc:  # any failure here must preserve the file, whatever its cause
        print(f"mesa-adventure: could not load {path}: {type(exc).__name__}: {exc}")
    profile = PlayerProfile()
    backup = path.with_name(f"{path.stem}.unreadable-{time.strftime('%Y%m%d-%H%M%S')}{path.suffix}")
    try:
        shutil.copy2(path, backup)
        profile.load_warning = f"Your save could not be read. A copy was kept as {backup.name}; starting fresh."
    except OSError:
        profile.save_blocked = True
        profile.load_warning = "Your save could not be read or copied. Progress will not be saved this session."
    return profile


def save_profile(profile: PlayerProfile, path: Path | None = DEFAULT_SAVE_PATH) -> bool:
    """Persist player progression atomically to JSON. Returns True on success."""
    if path is None or profile.save_blocked:
        return False
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(profile.to_dict(), separators=(",", ":")), encoding="utf-8")
        tmp.replace(path)
        return True
    except OSError:
        return False
