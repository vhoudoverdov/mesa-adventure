"""Small yes/no "Throw this away?" modal shown when an item is dragged / click-dropped into the game world.

Discarding is permanent: the item is simply destroyed (nothing appears on the ground). The modal itself never
touches an inventory; it only reports the player's answer through `on_confirm(inv, slot, item)` / `on_cancel()`.
Keys: Y / Enter confirm, N / Escape cancel. Clicks on the Yes / No buttons work too.
"""
from __future__ import annotations

from typing import Callable

from ursina import Entity, Text, camera, color, destroy, mouse

from core.inventory import Inventory, InventoryItem
from ui.inventory_ui import MODAL_LAYER_DELTA, _build_item_icon, _ui_layer, item_has_unmet_requirements, raise_ui_layers


class DiscardConfirmModal:
    """RPG-styled confirmation dialog matching `StackSplitModal`'s visual language."""

    _PANEL_W: float = 0.52
    _PANEL_H: float = 0.28

    _DEFAULT_TITLE: str = "THROW AWAY?"

    def __init__(
        self,
        on_confirm: Callable[[Inventory, int, InventoryItem], None] | None = None,
        on_cancel: Callable[[], None] | None = None,
    ) -> None:
        self._on_confirm = on_confirm
        self._on_cancel = on_cancel
        self.is_open: bool = False
        self._inv: Inventory | None = None
        self._slot: int | None = None
        self._item: InventoryItem | None = None
        self._icon_ent: Entity | None = None
        self._built: bool = False
        self._btn_specs: dict[str, tuple[float, float, float, float, Entity, tuple[int, int, int, int], tuple[int, int, int, int]]] = {}

        self.root = Entity(parent=camera.ui, position=(0.0, 0.03), enabled=False)

    def _ensure_built(self) -> None:
        """Build the discard confirmation dialog on first use."""
        if self._built:
            return
        self._built = True
        _ui_layer(
            Entity(parent=self.root, model="quad", position=(0.0, -0.03), scale=(2.8, 2.0), color=color.rgba32(8, 10, 16, 128)),
            80,
        )
        _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                scale=(self._PANEL_W + 0.014, self._PANEL_H + 0.014),
                color=color.rgba32(168, 132, 76, 242),
            ),
            81,
        )
        _ui_layer(
            Entity(parent=self.root, model="quad", scale=(self._PANEL_W, self._PANEL_H), color=color.rgba32(18, 20, 28, 248)),
            82,
        )
        self._title_txt = _ui_layer(
            Text(
                parent=self.root,
                text=self._DEFAULT_TITLE,
                origin=(0, 0),
                position=(0.0, self._PANEL_H * 0.5 - 0.030),
                scale=0.82,
                color=color.rgb32(252, 220, 128),
                use_tags=False,
            ),
            85,
        )
        self._icon_slot_pos: tuple[float, float] = (-0.185, 0.024)
        _ui_layer(
            Entity(parent=self.root, model="quad", position=self._icon_slot_pos, scale=(0.072, 0.072), color=color.rgba32(96, 108, 134, 232)),
            83,
        )
        _ui_layer(
            Entity(parent=self.root, model="quad", position=self._icon_slot_pos, scale=(0.064, 0.064), color=color.rgba32(28, 32, 44, 244)),
            84,
        )
        self._item_name_txt = _ui_layer(
            Text(
                parent=self.root,
                text="",
                origin=(-0.5, 0),
                position=(-0.135, 0.044),
                scale=0.66,
                color=color.rgb32(246, 232, 186),
                use_tags=False,
            ),
            85,
        )
        self._prompt_txt = _ui_layer(
            Text(
                parent=self.root,
                text="It will be destroyed for good.",
                origin=(-0.5, 0.5),
                position=(-0.135, 0.020),
                scale=0.52,
                color=color.rgb32(246, 146, 132),
                use_tags=False,
            ),
            85,
        )

        btn_y = -0.086
        for name, label, cx, frame_rgba, base, hov, txt_rgb in (
            ("yes", "Yes  [Y]", -0.088, (146, 86, 86, 232), (118, 44, 48, 246), (168, 64, 68, 252), (252, 238, 238)),
            ("no", "No  [N]", 0.088, (118, 214, 146, 232), (38, 96, 58, 246), (56, 134, 82, 252), (242, 252, 244)),
        ):
            _ui_layer(
                Entity(parent=self.root, model="quad", position=(cx, btn_y), scale=(0.156, 0.048), color=color.rgba32(*frame_rgba)),
                83,
            )
            ent = _ui_layer(
                Entity(parent=self.root, model="quad", position=(cx, btn_y), scale=(0.150, 0.042), color=color.rgba32(*base)),
                84,
            )
            _ui_layer(
                Text(
                    parent=self.root,
                    text=label,
                    origin=(0, 0),
                    position=(cx, btn_y),
                    scale=0.66,
                    color=color.rgb32(*txt_rgb),
                    use_tags=False,
                ),
                86,
            )
            self._btn_specs[name] = (cx, btn_y, 0.079, 0.025, ent, base, hov)

        raise_ui_layers(self.root, MODAL_LAYER_DELTA)

    def _clear_icon(self) -> None:
        if self._icon_ent is not None:
            destroy(self._icon_ent)
            self._icon_ent = None

    def open(self, inv: Inventory, slot: int, item: InventoryItem, owner: str = "") -> None:
        """Ask whether to throw away `item` held at `(inv, slot)`; `owner` names a mercenary's bag, if any."""
        self._ensure_built()
        self._inv = inv
        self._slot = slot
        self._item = item
        self.is_open = True
        self.root.enabled = True
        self._clear_icon()
        self._icon_ent = _build_item_icon(
            self.root, item.icon_key, bin_base=85 + MODAL_LAYER_DELTA, unmet=item_has_unmet_requirements(item, inv), item=item
        )
        self._icon_ent.position = self._icon_slot_pos
        self._icon_ent.scale = (0.76, 0.76, 1.0)
        qty = int(getattr(item, "quantity", 1))
        self._item_name_txt.text = f"{item.name}" + (f"  (x{qty})" if qty > 1 else "")
        self._prompt_txt.text = "It will be destroyed for good." + (f"  ({owner}'s bag)" if owner else "")

    def close(self) -> None:
        self.is_open = False
        self.root.enabled = False
        self._inv = None
        self._slot = None
        self._item = None
        self._clear_icon()

    def cancel(self) -> None:
        if not self.is_open:
            return
        self.close()
        if self._on_cancel is not None:
            self._on_cancel()

    def confirm(self) -> bool:
        if not self.is_open or self._inv is None or self._slot is None or self._item is None:
            return False
        inv, slot, item = self._inv, self._slot, self._item
        self.close()
        if self._on_confirm is not None:
            self._on_confirm(inv, slot, item)
        return True

    def _button_at(self, mx: float, my: float) -> str | None:
        lx = mx - float(self.root.x)
        ly = my - float(self.root.y)
        for name, (cx, cy, hw, hh, _e, _b, _h) in self._btn_specs.items():
            if abs(lx - cx) <= hw and abs(ly - cy) <= hh:
                return name
        return None

    def click_at(self, mx: float, my: float) -> bool:
        if not self.is_open:
            return False
        hit = self._button_at(mx, my)
        if hit == "yes":
            self.confirm()
            return True
        if hit == "no":
            self.cancel()
            return True
        return False

    def update(self, dt: float = 0.016) -> None:
        if not self.is_open:
            return
        hov = self._button_at(float(mouse.x), float(mouse.y))
        for name, (_cx, _cy, _hw, _hh, ent, base, hov_rgba) in self._btn_specs.items():
            ent.color = color.rgba32(*(hov_rgba if name == hov else base))

    def handle_input(self, key: str) -> bool:
        """Consume all input while open; returns True."""
        if not self.is_open:
            return False
        if key in ("left mouse down", "double click"):
            self.click_at(float(mouse.x), float(mouse.y))
        elif key in ("y", "1", "enter", "return"):
            self.confirm()
        elif key in ("n", "2", "escape"):
            self.cancel()
        return True


class DisenchantConfirmModal(DiscardConfirmModal):
    """Same dialog, asked before the Forge destroys Magic-or-better or socketed gear."""

    _DEFAULT_TITLE: str = "BREAK DOWN?"

    def __init__(self) -> None:
        super().__init__()
        self._on_yes: Callable[[], None] | None = None

    def ask(self, inv: Inventory, items: list[InventoryItem], on_yes: Callable[[], None], *, note: str = "") -> None:
        """Show the most valuable of `items`; `on_yes` runs only if the player confirms."""
        best = max(items, key=lambda it: int(getattr(it, "value_copper", 0)))
        self.open(inv, -1, best)
        self._on_yes = on_yes
        if len(items) > 1:
            self._item_name_txt.text = f"{best.name}  (+{len(items) - 1} more)"
        gems = sum(len(it.socketed_gems) for it in items)
        lines = ["Gear is destroyed for good."] + ([f"Socketed gems return ({gems})."] if gems else [])
        self._prompt_txt.text = "\n".join(lines + note.split("\n")[:2] if note else lines)

    def close(self) -> None:
        super().close()
        self._on_yes = None

    def confirm(self) -> bool:
        if not self.is_open or self._on_yes is None:
            return False
        on_yes = self._on_yes
        self.close()
        on_yes()
        return True
