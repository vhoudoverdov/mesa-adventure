"""Hollow Tree Fortress Explorer Notes modal & Forestman 'Toll of the Greenwood' encounter UI."""
from __future__ import annotations


from ursina import Entity, Text, camera, color

from core.economy import FOREST_TOLL_COPPER
from ui.theme import wrap_to_width


from ui.theme import ui_layer as _ui_layer


class ExplorerNotesModalUI:
    """Parchment overlay displaying 3 dynamic explorer notes pinned inside the Hollow Tree Fortress."""

    def __init__(self) -> None:
        self.is_open: bool = False
        self.root = Entity(parent=camera.ui, enabled=False)
        self._built: bool = False
        self._cards: list[tuple[Text, Text]] = []

    def _ensure_built(self) -> None:
        """Build the explorers' notes window on first use."""
        if self._built:
            return
        self._built = True
        _ui_layer(Entity(parent=self.root, model="quad", scale=(2.2, 1.4), color=color.rgba32(8, 12, 10, 165)), 120)
        _ui_layer(Entity(parent=self.root, model="quad", scale=(1.06, 0.74), color=color.rgba32(34, 26, 18, 248)), 122)
        _ui_layer(Entity(parent=self.root, model="quad", position=(0, 0.33), scale=(1.06, 0.068), color=color.rgba32(38, 66, 36, 250)), 124)

        _ui_layer(
            Text(
                parent=self.root,
                text="HOLLOW TREE FORTRESS  —  EXPLORER NOTES",
                origin=(0, 0),
                position=(0, 0.33),
                scale=0.80,
                color=color.rgb32(236, 244, 198),
                use_tags=False,
            ),
            126,
        )

        for cy in (0.17, -0.02, -0.21):
            _ui_layer(Entity(parent=self.root, model="quad", position=(0, cy), scale=(0.96, 0.156), color=color.rgba32(52, 42, 30, 242)), 124)
            t_head = _ui_layer(
                Text(
                    parent=self.root,
                    text="",
                    origin=(-0.5, 0),
                    position=(-0.45, cy + 0.048),
                    scale=0.68,
                    color=color.rgb32(252, 224, 138),
                    use_tags=False,
                ),
                126,
            )
            t_body = _ui_layer(
                Text(
                    parent=self.root,
                    text="",
                    origin=(-0.5, 0.5),
                    position=(-0.45, cy + 0.020),
                    scale=0.56,
                    color=color.rgb32(232, 224, 206),
                    use_tags=False,
                ),
                126,
            )
            self._cards.append((t_head, t_body))

        _ui_layer(
            Text(
                parent=self.root,
                text="[F] or [Esc] Close Notes",
                origin=(0, 0),
                position=(0, -0.33),
                scale=0.64,
                color=color.rgb32(188, 212, 184),
                use_tags=False,
            ),
            126,
        )

    def open(self, notes: list[tuple[str, str, str]]) -> None:
        self._ensure_built()
        self.is_open = True
        self.root.enabled = True
        for i, (t_head, t_body) in enumerate(self._cards):
            if i < len(notes):
                author, title, body = notes[i]
                t_head.text = f"{title}  —  signed by {author}"
                t_body.text = wrap_to_width(t_body, body, 0.91)
            else:
                t_head.text = ""
                t_body.text = ""

    def close(self) -> None:
        self.is_open = False
        self.root.enabled = False


class FenceDoorFeeUI:
    """Night-time door-fee prompt put to the player by the hooded thieves of the Greenwood Fence."""

    def __init__(self, fee_copper: int, on_pay, on_refuse) -> None:
        self.fee_copper = int(fee_copper)  # the fee quoted by the open prompt, and what paying it costs
        self._prompt: Text | None = None
        self._pay_label: Text | None = None
        self._on_pay = on_pay
        self._on_refuse = on_refuse
        self.is_open: bool = False
        self.root = Entity(parent=camera.ui, enabled=False)
        self._built: bool = False

    def _ensure_built(self) -> None:
        if self._built:
            return
        self._built = True
        _ui_layer(Entity(parent=self.root, model="quad", scale=(2.2, 1.4), color=color.rgba32(6, 8, 6, 170)), 132)
        _ui_layer(Entity(parent=self.root, model="quad", scale=(0.86, 0.42), color=color.rgba32(26, 24, 20, 248)), 134)
        _ui_layer(Entity(parent=self.root, model="quad", position=(0, 0.175), scale=(0.86, 0.064), color=color.rgba32(62, 52, 34, 250)), 136)
        _ui_layer(
            Text(parent=self.root, text="THE GREENWOOD FENCE  —  HOODED THIEVES", origin=(0, 0), position=(0, 0.175),
                 scale=0.72, color=color.rgb32(238, 224, 176), use_tags=False),
            138,
        )
        self._prompt = _ui_layer(
            Text(
                parent=self.root,
                text="",
                origin=(0, 0), position=(0, 0.06), scale=0.60, color=color.rgb32(228, 226, 214), use_tags=False,
            ),
            138,
        )
        _ui_layer(Entity(parent=self.root, model="quad", position=(0, -0.055), scale=(0.76, 0.062), color=color.rgba32(62, 56, 36, 240)), 136)
        self._pay_label = _ui_layer(
            Text(parent=self.root, text="", origin=(0, 0),
                 position=(0, -0.055), scale=0.60, color=color.rgb32(238, 226, 160), use_tags=False),
            138,
        )
        _ui_layer(Entity(parent=self.root, model="quad", position=(0, -0.135), scale=(0.76, 0.062), color=color.rgba32(60, 40, 36, 240)), 136)
        _ui_layer(
            Text(parent=self.root, text="[2]  Back away", origin=(0, 0), position=(0, -0.135), scale=0.60,
                 color=color.rgb32(232, 196, 184), use_tags=False),
            138,
        )

    def open(self, fee_copper: int | None = None, prompt: str | None = None) -> None:
        """Quote `fee_copper` at the door; `prompt` replaces the thieves' usual greeting."""
        self._ensure_built()
        if fee_copper is not None:
            self.fee_copper = int(fee_copper)
        self._prompt.text = prompt or (
            '"Quiet now. We don\'t know you, and you don\'t know us.\n'
            f'{self.fee_copper}c for the door, and we\'ll show you what fell off the wagons tonight."'
        )
        self._pay_label.text = f"[1]  Pay {self.fee_copper}c  (browse and barter until dawn)"
        self.is_open = True
        self.root.enabled = True
        # Ursina offsets every line by the first one's width; re-centre the block on its widest line.
        self._prompt.x = 0.0
        lo, hi = self._prompt.getTightBounds(self.root)
        self._prompt.x = -(lo[0] + hi[0]) / 2.0

    def close(self) -> None:
        self.is_open = False
        self.root.enabled = False

    def handle_input(self, key: str) -> None:
        if not self.is_open:
            return
        if key == "1":
            self.close()
            self._on_pay()
        elif key in ("2", "escape"):
            self.close()
            self._on_refuse()


class ForestmanTollUI:
    """Dusk/Night 'Toll of the Greenwood' encounter modal triggered by Forestmen in Dark Forest."""

    TOLL_COPPER: int = FOREST_TOLL_COPPER

    def __init__(self, on_pay, on_refuse) -> None:
        self._on_pay = on_pay
        self._on_refuse = on_refuse
        self.is_open: bool = False
        self.root = Entity(parent=camera.ui, enabled=False)
        self._built: bool = False

    def _ensure_built(self) -> None:
        """Build the Forestman toll dialog on first use."""
        if self._built:
            return
        self._built = True
        _ui_layer(Entity(parent=self.root, model="quad", scale=(2.2, 1.4), color=color.rgba32(6, 12, 8, 158)), 132)
        _ui_layer(Entity(parent=self.root, model="quad", scale=(0.86, 0.42), color=color.rgba32(24, 34, 24, 248)), 134)
        _ui_layer(Entity(parent=self.root, model="quad", position=(0, 0.175), scale=(0.86, 0.064), color=color.rgba32(36, 78, 42, 250)), 136)

        _ui_layer(
            Text(
                parent=self.root,
                text="TOLL OF THE GREENWOOD  —  FORESTMAN SCOUT",
                origin=(0, 0),
                position=(0, 0.175),
                scale=0.72,
                color=color.rgb32(236, 246, 188),
                use_tags=False,
            ),
            138,
        )
        self._prompt = _ui_layer(
            Text(
                parent=self.root,
                text=(
                    '"Hold, traveler! Your purse clinks loud beneath our canopy.\n'
                    f'A modest {self.TOLL_COPPER}c toll for the poor of Crownwatch keeps the Greenwood friendly."'
                ),
                origin=(0, 0),
                position=(0, 0.06),
                scale=0.60,
                color=color.rgb32(228, 236, 222),
                use_tags=False,
            ),
            138,
        )
        _ui_layer(Entity(parent=self.root, model="quad", position=(0, -0.055), scale=(0.76, 0.062), color=color.rgba32(38, 72, 42, 240)), 136)
        _ui_layer(
            Text(
                parent=self.root,
                text=f"[1]  Pay {self.TOLL_COPPER}c Toll  (Gain Greenwood Favor: +15% Speed, 5 min)",
                origin=(0, 0),
                position=(0, -0.055),
                scale=0.60,
                color=color.rgb32(174, 246, 178),
                use_tags=False,
            ),
            138,
        )
        _ui_layer(Entity(parent=self.root, model="quad", position=(0, -0.135), scale=(0.76, 0.062), color=color.rgba32(84, 34, 30, 240)), 136)
        _ui_layer(
            Text(
                parent=self.root,
                text="[2]  Refuse & Draw Steel  (Forestmen turn hostile!)",
                origin=(0, 0),
                position=(0, -0.135),
                scale=0.60,
                color=color.rgb32(252, 188, 178),
                use_tags=False,
            ),
            138,
        )

    def open(self) -> None:
        self._ensure_built()
        self.is_open = True
        self.root.enabled = True

    def close(self) -> None:
        self.is_open = False
        self.root.enabled = False

    def handle_input(self, key: str) -> None:
        if not self.is_open:
            return
        if key == "1":
            self.close()
            self._on_pay()
        elif key in ("2", "escape"):
            self.close()
            self._on_refuse()
