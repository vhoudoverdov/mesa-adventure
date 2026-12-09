"""Slash-command and emote registry/parser for interactive player chat.

Designed as an extensible registry so new emotes (e.g. `/sit`, `/wave`, `/kneel`)
can be added declaratively in `EMOTE_REGISTRY`.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class EmoteSpec:
    """Declarative definition of a player emote slash command."""

    command: str                  # primary slash command without leading '/' (e.g. "sit")
    emote_id: str                 # canonical emote identifier passed to ExplorerController
    start_text: str               # chat text when entering the emote
    end_text: str                 # chat text when toggling out of the emote
    description: str              # short help description
    aliases: tuple[str, ...] = () # optional alternative command names


EMOTE_REGISTRY: dict[str, EmoteSpec] = {
    "sit": EmoteSpec(
        command="sit",
        emote_id="sit",
        start_text="You sit down cross-legged.",
        end_text="You stand back up.",
        description="Sit cross-legged on the ground (great by a campfire).",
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
