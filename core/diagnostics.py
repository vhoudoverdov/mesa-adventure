"""Report errors that are deliberately survived, so a broad `except` never hides a fault completely."""
from __future__ import annotations

import sys
import traceback

_reported: set[tuple[str, int]] = set()


def note_swallowed() -> None:
    """Call inside an `except` block that carries on: prints the traceback once per call site per run."""
    frame = sys._getframe(1)
    site = (frame.f_code.co_filename, frame.f_lineno)
    if site in _reported:
        return
    _reported.add(site)
    print(f"mesa-adventure: ignored an error at {site[0]}:{site[1]}", file=sys.stderr)
    traceback.print_exc()
