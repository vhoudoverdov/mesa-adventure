"""Slash-command and emote registry/parser for interactive player chat.

Designed as an extensible registry so new emotes (e.g. `/sit`, `/wave`, `/kneel`)
can be added declaratively in `EMOTE_REGISTRY`.
"""
from __future__ import annotations

from dataclasses import dataclass
import math

SIT_TRANSITION_DURATION: float = 1.0
SIT_STAND_DURATION: float = 0.35
BOW_DURATION: float = 2.0
WAVE_DURATION: float = 2.0
EMOTE_RECIPROCATE_CHANCE: float = 0.70


def _smoothstep(u: float) -> float:
    c = max(0.0, min(1.0, float(u)))
    return c * c * (3.0 - 2.0 * c)


def compute_sit_progress(prev_progress: float, sitting_active: bool, dt: float) -> float:
    """Advance smooth 1.0s sitting transition progress (`0.0` standing -> `1.0` seated)."""
    step = max(0.0, float(dt))
    if sitting_active:
        return min(1.0, float(prev_progress) + step / SIT_TRANSITION_DURATION)
    return max(0.0, float(prev_progress) - step / SIT_STAND_DURATION)


def compute_bow_amount(timer: float, duration: float = BOW_DURATION) -> float:
    """Return normalized bow bend `0.0 -> 1.0 -> 0.0` (slowly bow forward, brief pause, stand straight)."""
    dur = max(0.1, float(duration))
    u = max(0.0, min(1.0, float(timer) / dur))
    if u < 0.42:
        return _smoothstep(u / 0.42)
    if u <= 0.58:
        return 1.0
    return 1.0 - _smoothstep((u - 0.58) / 0.42)


def compute_wave_pose(timer: float, duration: float = WAVE_DURATION) -> tuple[float, float]:
    """Return `(raise_envelope, side_osc_deg)` for a natural raised-arm wave and smooth return."""
    dur = max(0.1, float(duration))
    u = max(0.0, min(1.0, float(timer) / dur))
    if u < 0.20:
        env = _smoothstep(u / 0.20)
        osc = 0.0
    elif u <= 0.80:
        env = 1.0
        osc = math.sin(((u - 0.20) / 0.60) * math.pi * 4.0) * 24.0
    else:
        env = 1.0 - _smoothstep((u - 0.80) / 0.20)
        osc = 0.0
    return env, osc


@dataclass(frozen=True)
class EmoteSpec:
    """Declarative definition of a player emote slash command."""

    command: str                  # primary slash command without leading '/' (e.g. "sit")
    emote_id: str                 # canonical emote identifier passed to ExplorerController
    start_text: str               # chat text when entering the emote
    end_text: str                 # chat text when toggling out of the emote
    description: str              # short help description
    aliases: tuple[str, ...] = () # optional alternative command names
    looping: bool = False         # True for persistent poses (/sit), False for timed one-shots (/bow, /wave)
    duration_s: float = 0.0       # transition duration (if looping) or full emote duration (if one-shot)
    reciprocate_chance: float = 0.0


EMOTE_REGISTRY: dict[str, EmoteSpec] = {
    "sit": EmoteSpec(
        command="sit",
        emote_id="sit",
        start_text="You sit down cross-legged.",
        end_text="You stand back up.",
        description="Sit cross-legged on the ground (great by a campfire).",
        looping=True,
        duration_s=SIT_TRANSITION_DURATION,
    ),
    "bow": EmoteSpec(
        command="bow",
        emote_id="bow",
        start_text="You bow respectfully.",
        end_text="You straighten up.",
        description="Perform a respectful standing bow.",
        looping=False,
        duration_s=BOW_DURATION,
        reciprocate_chance=EMOTE_RECIPROCATE_CHANCE,
    ),
    "wave": EmoteSpec(
        command="wave",
        emote_id="wave",
        start_text="You wave in greeting.",
        end_text="You lower your hand.",
        description="Wave cheerfully to nearby explorers.",
        looping=False,
        duration_s=WAVE_DURATION,
        reciprocate_chance=EMOTE_RECIPROCATE_CHANCE,
    ),
}

# Build lookup table including primary commands and aliases
_COMMAND_LOOKUP: dict[str, EmoteSpec] = {}
for _spec in EMOTE_REGISTRY.values():
    _COMMAND_LOOKUP[_spec.command.lower()] = _spec
    for _al in _spec.aliases:
        _COMMAND_LOOKUP[_al.lower()] = _spec


@dataclass(frozen=True)
class ChatSubmission:
    """Parsed result of submitting a line of text in the chat input bar."""

    kind: str               # "empty" | "chat" | "emote" | "error"
    text: str = ""
    emote_id: str | None = None
    command: str | None = None


def list_emote_commands() -> list[str]:
    """Return sorted list of primary slash commands (e.g. `['/sit']`)."""
    return [f"/{spec.command}" for spec in EMOTE_REGISTRY.values()]


def parse_chat_input(raw_text: str) -> ChatSubmission:
    """Parse raw player chat input into a normal chat message or a slash-command emote."""
    cleaned = (raw_text or "").strip()
    if not cleaned:
        return ChatSubmission(kind="empty")

    if cleaned.startswith("/"):
        body = cleaned[1:].strip()
        if not body:
            cmds = ", ".join(list_emote_commands())
            return ChatSubmission(kind="error", text=f"Enter a command after '/'. Available emotes: {cmds}")
        parts = body.split(None, 1)
        cmd = parts[0].lower()
        spec = _COMMAND_LOOKUP.get(cmd)
        if spec is not None:
            return ChatSubmission(
                kind="emote",
                text=spec.start_text,
                emote_id=spec.emote_id,
                command=spec.command,
            )
        cmds = ", ".join(list_emote_commands())
        return ChatSubmission(
            kind="error",
            text=f"Unknown command '/{cmd}'. Available emotes: {cmds}",
            command=cmd,
        )

    return ChatSubmission(kind="chat", text=cleaned)
