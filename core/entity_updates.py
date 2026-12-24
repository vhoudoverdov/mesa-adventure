"""The per-frame entity pass, cheapest test first.

Ursina 7.0 walks every entity's parent chain (`has_disabled_ancestor`) before asking whether it has anything to
run. Nearly all of the overworld's ~2,000 entities are static, so that walk cost several ms a frame. This is the
same loop with the two questions swapped; `world.mesh_utils.install_idle_entity_skip_fix` installs it.
"""
from __future__ import annotations

from typing import Any, Iterable


def run_entity_updates(entities: Iterable[Any], paused: bool) -> None:
    """Call `update()` on each live entity and its scripts, as `ursina.main.Ursina._update` does."""
    for e in entities:
        update = getattr(e, "update", None)
        scripts = getattr(e, "scripts", None)
        if update is None and not scripts:
            continue
        if not e.enabled or e.ignore:
            continue
        if paused and e.ignore_paused is False:
            continue
        if e.has_disabled_ancestor():
            continue

        if hasattr(e, "update") and callable(e.update):
            e.update()

        for script in getattr(e, "scripts", None) or ():
            if script.enabled and hasattr(script, "update") and callable(script.update):
                script.update()
