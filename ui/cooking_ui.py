"""Campfire Cooking / Alchemy window: five inventory-style slots fed from the pack.

Two modes share one window and one set of slots (switch with the header tabs or `Tab`): **Cooking** takes
fish and herbs and makes dishes; **Alchemy** takes herbs, catalysts and at most one solvent and brews
potions (Empty Vials are drawn automatically from the pack). See `assets/professions/alchemy.py`.

Flow (opened with `[F]` at a campfire):
  * Drag a fish/herb from the Inventory onto the window (or right-click it in the pack) to add 1 unit.
  * Click a cooking slot to return its whole stack; right-click it to return 1 unit.
  * `Cook` consumes the placed ingredients and produces dishes (or ruined food).
  * `Cancel` / `Esc` / leaving the zone returns every placed ingredient to the pack.
Pure game logic lives in `assets/professions/cooking.py`; this module only owns the widgets and the transfers.
"""
from __future__ import annotations

import random
from typing import Callable

from ursina import Entity, Text, camera, color, destroy, mouse, window

from assets.professions import alchemy as alch
from ui.theme import wrap_to_width
from assets.professions import forgecraft as fc
from assets.professions.cooking import (
    MAX_COOK_SLOTS,
    cook,
    cook_success_chance,
    masterwork_chance,
    match_recipe,
    species_id_from_item_id,
)
from core.inventory import Inventory, InventoryItem
from core.spellbook import eligible_page_spells, page_item_id
from ui.inventory_ui import _build_item_icon, _ui_layer
from ui.padlock_widget import CloseToggleButton, PadlockToggleButton


class CookingUI:
    is_open: bool = False

    _PANEL_POS: tuple[float, float] = (-0.30, 0.04)
    _PANEL_W: float = 0.56
    _TEXT_W: float = 0.52
    _PANEL_H: float = 0.62
    _SLOT_SZ: float = 0.088
    _SLOT_STEP: float = 0.100
    _SLOT_Y: float = 0.10
    _BTN_Y: float = -0.235
    _BTN_W: float = 0.22
    _BTN_H: float = 0.064
    _BTN_DX: float = 0.13
    _TAB_Y: float = 0.196
    _TAB_W: float = 0.128
    _TAB_H: float = 0.034

    def __init__(
        self,
        profile,
        on_inventory_changed: Callable[[], None] | None = None,
        on_status: Callable[[str], None] | None = None,
        on_closed: Callable[[], None] | None = None,
        on_crafted: Callable[[str, str, str, int], None] | None = None,
    ) -> None:
        self.profile = profile
        self._on_inventory_changed = on_inventory_changed
        self._on_status = on_status
        self._on_closed = on_closed
        self._on_crafted = on_crafted
        self.slots: list[InventoryItem | None] = [None] * MAX_COOK_SLOTS
        self._icons: list[Entity | None] = [None] * MAX_COOK_SLOTS
        self.last_result_text: str = ""
        self._hover: int | None = None
        self.mode: str = "cooking"  # "cooking" | "alchemy" | "forge"
        self.confirm_modal = None  # `DisenchantConfirmModal`, wired by the app; guards Magic+ and socketed gear
        self.brew_bonus_getter: Callable[[], float] | None = None  # world-pulse Quintessence bonus at the player's biome

        self.root = Entity(parent=camera.ui, position=self._PANEL_POS, enabled=False)
        self.panel_locked: bool = True
        self._dragging_panel: bool = False
        self._panel_drag_offset: tuple[float, float] = (0.0, 0.0)
        self._built: bool = False
        self._slot_centers: list[tuple[float, float]] = []
        self._slot_bgs: list[Entity] = []
        self._slot_qty: list[Text] = []

    def _ensure_built(self) -> None:
        """Lazily construct the Cooking/Alchemy/Forgecraft window on first open."""
        if self._built:
            return
        self._built = True
        self._unlock_frame = _ui_layer(
            Entity(parent=self.root, model="quad", scale=(self._PANEL_W + 0.024, self._PANEL_H + 0.024), color=color.rgba32(252, 206, 76, 235), enabled=False),
            98,
        )
        _ui_layer(Entity(parent=self.root, model="quad", scale=(self._PANEL_W + 0.012, self._PANEL_H + 0.012), color=color.rgba32(214, 150, 66, 235)), 100)
        _ui_layer(Entity(parent=self.root, model="quad", scale=(self._PANEL_W, self._PANEL_H), color=color.rgba32(26, 20, 18, 238)), 101)
        self._title = _ui_layer(Text(parent=self.root, text="CAMPFIRE COOKING", origin=(0, 0), position=(0.0, 0.272), scale=1.05, color=color.rgb32(255, 214, 120), use_tags=False), 140)
        self._sub = _ui_layer(
            Text(
                parent=self.root,
                text="Place fish and herbs here",
                origin=(0, 0),
                position=(0.0, 0.232),
                scale=0.62,
                color=color.rgb32(196, 180, 160),
                use_tags=False,
            ),
            140,
        )

        self._slot_centers: list[tuple[float, float]] = []
        self._slot_bgs: list[Entity] = []
        self._slot_qty: list[Text] = []
        x0 = -(MAX_COOK_SLOTS - 1) * 0.5 * self._SLOT_STEP
        for i in range(MAX_COOK_SLOTS):
            sx = x0 + i * self._SLOT_STEP
            self._slot_centers.append((sx, self._SLOT_Y))
            _ui_layer(Entity(parent=self.root, model="quad", position=(sx, self._SLOT_Y), scale=(self._SLOT_SZ + 0.008, self._SLOT_SZ + 0.008), color=color.rgb32(96, 70, 44)), 110)
            bg = _ui_layer(Entity(parent=self.root, model="quad", position=(sx, self._SLOT_Y), scale=(self._SLOT_SZ, self._SLOT_SZ), color=color.rgb32(46, 36, 30)), 112)
            self._slot_bgs.append(bg)
            self._slot_qty.append(
                _ui_layer(Text(parent=self.root, text="", origin=(0.5, -0.5), position=(sx + 0.040, self._SLOT_Y - 0.040), scale=0.72, color=color.white, use_tags=False), 150)
            )

        self._name_line = _ui_layer(Text(parent=self.root, text="", origin=(0, 0), position=(0.0, 0.020), scale=0.72, color=color.rgb32(236, 226, 206), use_tags=False), 140)
        self._recipe_line = _ui_layer(Text(parent=self.root, text="", origin=(0, 0), position=(0.0, -0.040), scale=0.78, color=color.rgb32(255, 232, 160), use_tags=False), 140)
        self._chance_line = _ui_layer(Text(parent=self.root, text="", origin=(0, 0), position=(0.0, -0.090), scale=0.70, color=color.rgb32(176, 214, 176), use_tags=False), 140)
        self._level_line = _ui_layer(Text(parent=self.root, text="", origin=(0, 0), position=(0.0, -0.140), scale=0.66, color=color.rgb32(176, 186, 206), use_tags=False), 140)
        self._result_line = _ui_layer(Text(parent=self.root, text="", origin=(0, 0), position=(0.0, -0.176), scale=0.58, color=color.rgb32(255, 244, 196), use_tags=False), 140)

        self._btn_cook_bg = _ui_layer(Entity(parent=self.root, model="quad", position=(-self._BTN_DX, self._BTN_Y), scale=(self._BTN_W, self._BTN_H), color=color.rgb32(170, 84, 36)), 112)
        self._cook_btn_text = _ui_layer(Text(parent=self.root, text="COOK", origin=(0, 0), position=(-self._BTN_DX, self._BTN_Y), scale=0.95, color=color.rgb32(255, 244, 214), use_tags=False), 150)
        self._btn_cancel_bg = _ui_layer(Entity(parent=self.root, model="quad", position=(self._BTN_DX, self._BTN_Y), scale=(self._BTN_W, self._BTN_H), color=color.rgb32(70, 62, 70)), 112)
        _ui_layer(Text(parent=self.root, text="CANCEL", origin=(0, 0), position=(self._BTN_DX, self._BTN_Y), scale=0.95, color=color.rgb32(230, 226, 236), use_tags=False), 150)
        _ui_layer(
            Text(parent=self.root, text="[Esc / F] Cancel  -  unused ingredients return to your pack", origin=(0, 0), position=(0.0, -0.288), scale=0.58, color=color.rgb32(150, 140, 128), use_tags=False),
            140,
        )

        # Mode tabs: Cooking | Alchemy | Forge (all share the campfire)
        self._tab_bgs: dict[str, Entity] = {}
        self._tab_xs: dict[str, float] = {"cooking": -0.136, "alchemy": 0.0, "forge": 0.136}
        for key, lbl in (("cooking", "Cooking"), ("alchemy", "Alchemy"), ("forge", "Forge [Tab]")):
            tx = self._tab_xs[key]
            self._tab_bgs[key] = _ui_layer(Entity(parent=self.root, model="quad", position=(tx, self._TAB_Y), scale=(self._TAB_W, self._TAB_H), color=color.rgb32(60, 50, 44)), 112)
            _ui_layer(Text(parent=self.root, text=lbl, origin=(0, 0), position=(tx, self._TAB_Y), scale=0.62, color=color.rgb32(240, 228, 206), use_tags=False), 150)

        self._lock_pos = (self._PANEL_W * 0.5 - 0.068, self._PANEL_H * 0.5 - 0.044)
        self._close_btn = CloseToggleButton(
            parent=self.root, position=(self._PANEL_W * 0.5 - 0.036, self._PANEL_H * 0.5 - 0.044), on_click=self.close, size=0.026, base_order=150
        )
        self._lock_btn = PadlockToggleButton(parent=self.root, position=self._lock_pos, on_click=self.toggle_lock, size=0.026, base_order=150, locked=True)

    def toggle_lock(self) -> bool:
        """Toggle whether the window is locked in place or draggable."""
        self._ensure_built()
        self.panel_locked = not self.panel_locked
        self._unlock_frame.enabled = not self.panel_locked
        if self.panel_locked:
            self._dragging_panel = False
        self._lock_btn.set_locked(self.panel_locked)
        return self.panel_locked

    # ------------------------------------------------------------------ helpers
    @property
    def inventory(self) -> Inventory:
        return self.profile.inventory

    def _say(self, msg: str) -> None:
        if self._on_status is not None:
            self._on_status(msg)

    def _changed(self) -> None:
        if self._on_inventory_changed is not None:
            self._on_inventory_changed()

    def contents(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for it in self.slots:
            if it is None:
                continue
            sid = species_id_from_item_id(it.item_id)
            if sid is not None:
                out[sid] = out.get(sid, 0) + int(it.quantity)
        return out

    def is_pointer_over(self) -> bool:
        if not self.is_open:
            return False
        mx = float(mouse.x) - float(self.root.x)
        my = float(mouse.y) - float(self.root.y)
        return abs(mx) <= self._PANEL_W * 0.5 and abs(my) <= self._PANEL_H * 0.5

    def _slot_at_cursor(self) -> int | None:
        mx = float(mouse.x) - float(self.root.x)
        my = float(mouse.y) - float(self.root.y)
        half = self._SLOT_SZ * 0.5 + 0.004
        for idx, (sx, sy) in enumerate(self._slot_centers):
            if abs(mx - sx) <= half and abs(my - sy) <= half:
                return idx
        return None

    def _over_button(self, bx: float) -> bool:
        mx = float(mouse.x) - float(self.root.x)
        my = float(mouse.y) - float(self.root.y)
        return abs(mx - bx) <= self._BTN_W * 0.5 and abs(my - self._BTN_Y) <= self._BTN_H * 0.5

    # ------------------------------------------------------------------ mode (Cooking / Alchemy)
    def _tab_at_cursor(self) -> str | None:
        mx = float(mouse.x) - float(self.root.x)
        my = float(mouse.y) - float(self.root.y)
        for key, tx in self._tab_xs.items():
            if abs(mx - tx) <= self._TAB_W * 0.5 and abs(my - self._TAB_Y) <= self._TAB_H * 0.5:
                return key
        return None

    def set_mode(self, mode: str) -> None:
        if mode not in ("cooking", "alchemy", "forge") or mode == self.mode:
            return
        self.return_all()
        self.mode = mode
        self.last_result_text = ""
        self.refresh()

    def toggle_mode(self) -> None:
        order = ("cooking", "alchemy", "forge")
        idx = order.index(self.mode) if self.mode in order else 0
        self.set_mode(order[(idx + 1) % len(order)])

    def forge_contents(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for it in self.slots:
            if it is None:
                continue
            if fc.is_forge_input(it.item_id):
                out[it.item_id] = out.get(it.item_id, 0) + int(it.quantity)
        return out

    def salvage_items(self) -> list[InventoryItem]:
        return [it for it in self.slots if it is not None and fc.is_salvageable(it)]

    def _count_in_pack(self, item_id: str) -> int:
        return sum(int(it.quantity) for it in self.inventory.active_bag.slots if it is not None and it.item_id == item_id)

    def _remove_from_pack(self, item_id: str, amount: int) -> None:
        bag = self.inventory.active_bag
        for idx, it in enumerate(bag.slots):
            if amount <= 0:
                break
            if it is None or it.item_id != item_id:
                continue
            take = min(amount, int(it.quantity))
            it.quantity -= take
            amount -= take
            if it.quantity <= 0:
                bag.remove(idx)

    def alchemy_contents(self) -> tuple[dict[str, int], str | None, int, bool]:
        """`(aspect ingredients, solvent id, solvent qty, shiny herb used)` from the placed slots."""
        mix: dict[str, int] = {}
        solvent: str | None = None
        solvent_qty = 0
        shiny = False
        for it in self.slots:
            if it is None:
                continue
            rg = alch.REAGENT_BY_ID.get(it.item_id)
            if rg is not None and rg.kind == "solvent":
                solvent, solvent_qty = rg.id, solvent_qty + int(it.quantity)
                continue
            key = alch.alchemy_key_from_item_id(it.item_id)
            if key is not None:
                mix[key] = mix.get(key, 0) + int(it.quantity)
                shiny = shiny or alch.is_shiny_herb_item(it.item_id)
        return mix, solvent, solvent_qty, shiny

    def _alchemy_accepts(self, item_id: str) -> str:
        """Empty string if the pack item may go in the alembic, else the reason it may not."""
        if alch.alchemy_key_from_item_id(item_id) is not None:
            return ""
        rg = alch.REAGENT_BY_ID.get(item_id)
        if rg is not None and rg.kind == "solvent":
            other = next((s for s in self.slots if s is not None and s.item_id != item_id and alch.REAGENT_BY_ID.get(s.item_id) is not None and alch.REAGENT_BY_ID[s.item_id].kind == "solvent"), None)
            return "Only one kind of solvent per brew." if other is not None else ""
        if rg is not None and rg.kind == "vial":
            return "Empty Vials are used automatically from your pack."
        return "Alchemy takes herbs, catalysts and a solvent."

    # ------------------------------------------------------------------ open / close
    def open(self) -> None:
        self._ensure_built()
        self.is_open = True
        self.last_result_text = ""
        self.root.enabled = True
        self.refresh()

    def close(self) -> None:
        """Return every placed ingredient to the pack and hide the window."""
        if self.confirm_modal is not None and self.confirm_modal.is_open:
            self.confirm_modal.close()
        if not self.is_open and not any(s is not None for s in self.slots):
            return
        self.return_all()
        self.is_open = False
        self.root.enabled = False
        if self._on_closed is not None:
            self._on_closed()

    cancel = close

    def return_all(self) -> None:
        returned = False
        for i in range(MAX_COOK_SLOTS):
            returned |= self._return_slot(i, all_units=True, quiet=True)
        if returned:
            self._changed()
        self.refresh()

    # ------------------------------------------------------------------ transfers
    def receive_from_player_slot(self, inv_slot_idx: int) -> bool:
        """Move 1 unit of a pack ingredient into the cooking slots (drag-drop or right-click)."""
        item = self.inventory.get_slot(inv_slot_idx)
        if item is None:
            return False
        if self.mode == "alchemy":
            why = self._alchemy_accepts(item.item_id)
            if why:
                self._say(why)
                return False
        elif self.mode == "forge":
            is_min = fc.is_forge_input(item.item_id)
            is_gear = fc.is_salvageable(item)
            if not is_min and not is_gear:
                self._say("Forge takes mined ores/gems, Lapidary Flux, essences, or unequipped gear.")
                return False
            if is_gear and self.forge_contents():
                self._say("Clear minerals first before salvaging gear.")
                return False
            if is_min and self.salvage_items():
                self._say("Clear gear first before forging minerals.")
                return False
        elif species_id_from_item_id(item.item_id) is None:
            self._say("Only fish and herbs can be cooked.")
            return False
        target = next((i for i, s in enumerate(self.slots) if s is not None and s.item_id == item.item_id), None)
        if target is None:
            target = next((i for i, s in enumerate(self.slots) if s is None), None)
        if target is None:
            self._say("All five cooking slots are full.")
            return False
        placed = self.slots[target]
        if placed is not None and placed.quantity >= 99:
            return False
        ok, _msg, consumed = self._take_one(inv_slot_idx)
        if not ok or consumed is None:
            return False
        if placed is None:
            self.slots[target] = consumed
        else:
            placed.quantity += 1
        self._changed()
        self.refresh()
        return True

    def _take_one(self, inv_slot_idx: int) -> tuple[bool, str, InventoryItem | None]:
        item = self.inventory.get_slot(inv_slot_idx)
        if item is None:
            return False, "No item.", None
        taken = InventoryItem.from_dict(item.to_dict())
        taken.quantity = 1
        taken.equipped = False
        if item.quantity > 1:
            item.quantity -= 1
        else:
            self.inventory.active_bag.remove(inv_slot_idx)
        return True, "", taken

    def _return_slot(self, idx: int, all_units: bool, quiet: bool = False) -> bool:
        it = self.slots[idx]
        if it is None:
            return False
        amount = it.quantity if all_units else 1
        back = InventoryItem.from_dict(it.to_dict())
        back.quantity = amount
        self.inventory.add_item(back)
        it.quantity -= amount
        if it.quantity <= 0:
            self.slots[idx] = None
        if not quiet:
            self._changed()
            self.refresh()
        return True

    # ------------------------------------------------------------------ input
    def handle_click(self) -> bool:
        """Handle a left click; returns True when the click was consumed by this window."""
        if not self.is_open:
            return False
        if self._close_btn.is_pointer_over() or self._lock_btn.is_pointer_over():
            return True  # handled by the icon's own on_click
        tab = self._tab_at_cursor()
        if tab is not None:
            self.set_mode(tab)
            return True
        idx = self._slot_at_cursor()
        if idx is not None:
            self._return_slot(idx, all_units=True)
            return True
        if self._over_button(-self._BTN_DX):
            self.do_cook()
            return True
        if self._over_button(self._BTN_DX):
            self.close()
            return True
        return self.is_pointer_over()

    def handle_right_click(self) -> bool:
        if not self.is_open:
            return False
        idx = self._slot_at_cursor()
        if idx is not None:
            self._return_slot(idx, all_units=False)
            return True
        return False

    # ------------------------------------------------------------------ cooking
    def do_brew(self) -> None:
        mix, solvent, solvent_qty, shiny = self.alchemy_contents()
        if not mix:
            self.last_result_text = "Place herbs or catalysts in the alembic first."
            self.refresh()
            return
        vials = self._count_in_pack(alch.VIAL_ID)
        bonus = float(self.brew_bonus_getter()) if self.brew_bonus_getter is not None else 0.0
        res = alch.brew(self.profile, mix, solvent_id=solvent, solvent_qty=solvent_qty, vials=vials, shiny_herb=shiny, quint_bonus=bonus)
        if res.no_vials:
            self.last_result_text = "You need at least one Empty Vial in your pack (apothecary)."
            self.refresh()
            return
        used_solvent = res.portions if (res.tier > 1 and res.spec is not None) else 0
        # Placed ingredients are consumed regardless of outcome; unused solvent is returned to the pack.
        leftover_solvent = max(0, solvent_qty - used_solvent) if solvent else 0
        for i, it in enumerate(self.slots):
            if it is not None and alch.REAGENT_BY_ID.get(it.item_id) is not None and alch.REAGENT_BY_ID[it.item_id].kind == "solvent":
                if leftover_solvent > 0:
                    back = InventoryItem.from_dict(it.to_dict())
                    back.quantity = leftover_solvent
                    self.inventory.add_item(back)
                    leftover_solvent = 0
        self.slots = [None] * MAX_COOK_SLOTS
        if res.spec is not None:
            self._remove_from_pack(alch.VIAL_ID, res.portions)

        from assets.items import make_inventory_item

        lost = 0
        for item_id, n in res.produced:
            if n > 0 and self.inventory.add_item(make_inventory_item(item_id, quantity=n)) is None:
                lost += n
        if res.spec is None:
            self.last_result_text = "That mix is unstable and curdles into murky sludge."
        else:
            parts: list[str] = []
            if res.normal:
                parts.append(f"{res.normal}x {res.spec.display_name(res.tier)}")
            if res.quintessence:
                parts.append(f"{res.quintessence}x {res.spec.display_name(res.tier, True)}!")
            if res.failed:
                parts.append(f"{res.failed} spoiled")
            self.last_result_text = "Brewed: " + ", ".join(parts) + f"  (+{res.xp_gained} XP)"
            if lost:
                self.last_result_text += f"  [{lost} lost - pack full]"
            made_n = int(res.normal) + int(res.quintessence)
            if made_n > 0 and self._on_crafted is not None:
                first_id = res.produced[0][0] if res.produced else res.spec.id
                self._on_crafted("alchemy", first_id, res.spec.display_name(res.tier), made_n)
        if res.leveled_up:
            self.last_result_text += f"  LEVEL UP! Alchemy Lv.{res.new_level}"
        self._say(self.last_result_text)
        self._changed()
        self.refresh()

    def do_forge(self) -> None:
        gear = self.salvage_items()
        if gear:
            risky = [it for it in gear if fc.needs_salvage_confirm(it)]
            if risky and self.confirm_modal is not None:
                odds = fc.page_odds_preview(gear, self.profile.spellbook)
                self.confirm_modal.ask(self.inventory, risky, lambda: self._salvage_if_unchanged(gear), note=odds)
            else:
                self._salvage(gear)
            return
        self._forge_minerals()

    def _salvage_if_unchanged(self, approved: list[InventoryItem]) -> None:
        """Run a confirmed break-down only if the tray still holds exactly what the player approved."""
        now = self.salvage_items()
        if self.is_open and self.mode == "forge" and len(now) == len(approved) and all(a is b for a, b in zip(now, approved)):
            self._salvage(now)

    def _outputs_fit(self, outputs: dict[str, int]) -> bool:
        """True when every recovered stack fits in the pack, so a returned gem or essence is never lost."""
        from assets.items import make_inventory_item

        trial = Inventory.from_dict(self.inventory.to_dict(), ensure_starters=False)

        def held(item_id: str) -> int:
            return sum(int(it.quantity) for bag in trial.bags for it in bag.slots if it is not None and it.item_id == item_id)

        for item_id, n in outputs.items():
            before = held(item_id)
            trial.add_item(make_inventory_item(item_id, quantity=n))
            if held(item_id) - before < n:
                return False
        return True

    def _salvage(self, gear: list[InventoryItem]) -> None:
        seed = random.getrandbits(32)  # same seed for the dry run and the real break-down
        level = self.profile.get_profession("mining").level
        book = self.profile.spellbook
        preview = fc.salvage_outputs(level, gear, random.Random(seed), book=book)
        for sid in eligible_page_spells(gear, book):
            preview[page_item_id(sid)] = 1  # hold room for every possible page, so a full pack can't reroll one
        if not self._outputs_fit(preview):
            self.last_result_text = "Make room in your pack first."
            self._say(self.last_result_text)
            self.refresh()
            return
        res = fc.salvage_gear(self.profile, gear, rng=random.Random(seed))
        self.slots = [None] * MAX_COOK_SLOTS
        from assets.items import make_inventory_item

        lost = 0
        made_names: list[str] = []
        for item_id, n in res.outputs:
            if n > 0:
                inv_it = make_inventory_item(item_id, quantity=n)
                made_names.append(f"{n}x {inv_it.name}")
                if self.inventory.add_item(inv_it) is None:
                    lost += n
        self.last_result_text = (
            ("Disenchanted: " if any(fc.is_disenchantable(it) for it in gear) else "Salvaged: ") + ", ".join(made_names) + f"  (+{res.xp_gained} Mining XP)"
            if made_names
            else "Nothing recovered from salvage."
        )
        if lost:
            self.last_result_text += f"  [{lost} lost - pack full]"
        if res.leveled_up:
            self.last_result_text += f"  LEVEL UP! Mining Lv.{res.new_level}"
        self._say(self.last_result_text)
        self._changed()
        self.refresh()

    def _forge_minerals(self) -> None:
        from assets.items import make_inventory_item

        items = self.forge_contents()
        if not items:
            self.last_result_text = "Place mined ores or gemstones first."
            self.refresh()
            return
        res = fc.forge(self.profile, items)
        self.slots = [None] * MAX_COOK_SLOTS

        from assets.items import make_inventory_item

        lost = 0
        for item_id, n in res.outputs:
            if n > 0 and self.inventory.add_item(make_inventory_item(item_id, quantity=n)) is None:
                lost += n
        if res.recipe is None:
            self.last_result_text = "No forge recipe matches that mineral mix - ore wasted."
        else:
            parts: list[str] = []
            if res.normal:
                parts.append(f"{res.normal}x {res.recipe.name}")
            if res.masterwork:
                parts.append(f"{res.masterwork}x Masterwork {res.recipe.name}!")
            if res.failed:
                parts.append(f"{res.failed} cracked")
            self.last_result_text = "Forged: " + ", ".join(parts) + f"  (+{res.xp_gained} Mining XP)"
            if lost:
                self.last_result_text += f"  [{lost} lost - pack full]"
            made_n = int(res.normal) + int(res.masterwork)
            if made_n > 0 and self._on_crafted is not None:
                first_id = res.outputs[0][0] if res.outputs else res.recipe.id
                self._on_crafted("forge", first_id, res.recipe.name, made_n)
        if res.leveled_up:
            self.last_result_text += f"  LEVEL UP! Mining Lv.{res.new_level}"
        self._say(self.last_result_text)
        self._changed()
        self.refresh()

    def do_cook(self) -> None:
        if self.mode == "alchemy":
            self.do_brew()
            return
        if self.mode == "forge":
            self.do_forge()
            return
        contents = self.contents()
        if not contents:
            self.last_result_text = "Place some fish and herbs first."
            self.refresh()
            return
        res = cook(self.profile, contents)
        # Ingredients are consumed no matter the outcome.
        self.slots = [None] * MAX_COOK_SLOTS

        from assets.items import make_inventory_item

        lost = 0
        if res.dish is None:
            self.last_result_text = "That combination makes an inedible mess - ingredients ruined."
        else:
            for item_id, n in ((res.dish.item_id, res.normal), (res.dish.masterwork_item_id, res.masterwork)):
                if n > 0 and self.inventory.add_item(make_inventory_item(item_id, quantity=n)) is None:
                    lost += n
            parts: list[str] = []
            if res.normal:
                parts.append(f"{res.normal}x {res.dish.name}")
            if res.masterwork:
                parts.append(f"{res.masterwork}x {res.dish.masterwork_name}!")
            if res.failed:
                parts.append(f"{res.failed} burnt")
            self.last_result_text = "Cooked: " + ", ".join(parts) + f"  (+{res.xp_gained} XP)"
            if lost:
                self.last_result_text += f"  [{lost} lost - pack full]"
            made_n = int(res.normal) + int(res.masterwork)
            if made_n > 0 and self._on_crafted is not None:
                self._on_crafted("cooking", res.dish.item_id, res.dish.name, made_n)
        if res.leveled_up:
            self.last_result_text += f"  LEVEL UP! Cooking Lv.{res.new_level}"
        self._say(self.last_result_text)
        self._changed()
        self.refresh()

    # ------------------------------------------------------------------ view
    def refresh(self) -> None:
        if not self._built:
            return
        for i in range(MAX_COOK_SLOTS):
            if self._icons[i] is not None:
                destroy(self._icons[i])
                self._icons[i] = None
            it = self.slots[i]
            if it is not None:
                holder = Entity(parent=self.root, position=self._slot_centers[i])
                _build_item_icon(holder, it.icon_key, bin_base=120)
                self._icons[i] = holder
            self._slot_qty[i].text = str(it.quantity) if it is not None and it.quantity > 1 else ""

        if self.mode == "alchemy":
            self._title.text = "CAMPFIRE ALEMBIC"
            self._sub.text = "Place herbs, catalysts and a solvent here"
            self._cook_btn_text.text = "BREW"
        elif self.mode == "forge":
            self._title.text = "CAMPFIRE FORGE"
            self._sub.text = "Place mined ores and gemstones here"
            self._cook_btn_text.text = "FORGE"
        else:
            self._title.text = "CAMPFIRE COOKING"
            self._sub.text = "Place fish and herbs here"
            self._cook_btn_text.text = "COOK"
        for key, bg in self._tab_bgs.items():
            bg.color = color.rgb32(170, 84, 36) if key == self.mode else color.rgb32(60, 50, 44)
        if self.mode == "alchemy":
            self._refresh_alchemy()
            return
        if self.mode == "forge":
            self._refresh_forge()
            return
        prof = self.profile.get_profession("cooking")
        self._level_line.text = f"Cooking Lv.{prof.level}   XP {prof.xp}/{prof.next_level_xp}"
        contents = self.contents()
        matched = match_recipe(contents) if contents else None
        if not contents:
            self._recipe_line.text = "Add ingredients to begin"
            self._chance_line.text = ""
        elif matched is None:
            # One ingredient type (however many units) is not a recipe yet; only mixes can be "unknown".
            self._recipe_line.text = "Unknown recipe - cooking it will ruin the food" if len(contents) > 1 else "Add another ingredient"
            self._chance_line.text = ""
        else:
            dish, k = matched
            rec = self.profile.get_record(dish.id)
            known = rec.discovered
            self._recipe_line.text = (f"Recipe: {dish.name}" if known else "Recipe: ??? (new dish)") + (f"  x{k}" if k > 1 else "")
            lv = prof.level
            self._chance_line.text = (
                f"Success {cook_success_chance(lv, dish) * 100:.0f}%   Masterwork {masterwork_chance(lv, dish) * 100:.0f}%"
                f"   (Masterwork needs Lv.{dish.min_level})"
            )
        self._result_line.text = wrap_to_width(self._result_line, self.last_result_text, self._TEXT_W)
        self._name_line.text = ""

    def _refresh_forge(self) -> None:
        prof = self.profile.get_profession("mining")
        gear = self.salvage_items()
        if gear:
            prof_book = self.profile.spellbook
            self._cook_btn_text.text = "DISENCHANT" if any(fc.is_disenchantable(it) for it in gear) else "SALVAGE"
            self._level_line.text = f"Mining Lv.{prof.level}   XP {prof.xp}/{prof.next_level_xp}"
            self._recipe_line.text = wrap_to_width(self._recipe_line, fc.salvage_preview(gear), self._TEXT_W)
            odds = fc.page_odds_preview(gear, prof_book)
            self._chance_line.text = odds or "Breaks down gear into ore, reagents & essences"
            self._result_line.text = wrap_to_width(self._result_line, self.last_result_text, self._TEXT_W)
            self._name_line.text = ""
            return
        items = self.forge_contents()
        pool, has_shiny = fc.deposit_counts_from_items(items)
        self._level_line.text = f"Mining Lv.{prof.level}   XP {prof.xp}/{prof.next_level_xp}"
        if not pool:
            self._recipe_line.text = "Add mined ores or gems to begin"
            self._chance_line.text = "Minerals: -"
        else:
            matched = fc.match_forge_recipe(items)
            if matched is None:
                self._recipe_line.text = "No forge recipe matches this mix"
                self._chance_line.text = "Minerals: " + fc.format_deposit_pool(pool)
            else:
                recipe, batches, shiny = matched
                self._recipe_line.text = f"Recipe: {recipe.name}" + (f"  x{batches}" if batches > 1 else "")
                lv = prof.level
                succ = fc.forge_success_chance(lv, recipe) * 100.0
                mw = fc.forge_masterwork_chance(lv, recipe, has_shiny=shiny) * 100.0
                self._chance_line.text = f"Success {succ:.0f}%   Masterwork {mw:.0f}%   (Lv.{recipe.min_level}+)"
        self._result_line.text = wrap_to_width(self._result_line, self.last_result_text, self._TEXT_W)
        self._name_line.text = ""

    def _refresh_alchemy(self) -> None:
        prof = self.profile.get_profession("alchemy")
        mix, solvent, solvent_qty, shiny = self.alchemy_contents()
        vials = self._count_in_pack(alch.VIAL_ID)
        self._level_line.text = f"Alchemy Lv.{prof.level}   XP {prof.xp}/{prof.next_level_xp}   Vials: {vials}"
        pool = alch.aspect_pool(mix)
        if not pool:
            self._recipe_line.text = "Add herbs or catalysts to begin"
            self._chance_line.text = "Aspects: -"
        else:
            self._chance_line.text = "Aspects: " + "  ".join(f"{alch.ASPECT_LABEL[a]} {n}" for a, n in sorted(pool.items(), key=lambda kv: -kv[1]))
            matched = alch.match_potion(mix)
            if matched is None:
                self._recipe_line.text = "No recipe fits - brewing it makes sludge"
            else:
                spec, kmax, contam = matched
                tier = alch.solvent_tier_of(solvent)
                k = min(kmax, vials) if vials else kmax
                if tier > 1:
                    k = min(k, solvent_qty)
                known = self.profile.get_record(spec.id).discovered
                nm = spec.display_name(tier) if known else f"??? ({alch.TIER_NAMES[tier]})"
                self._recipe_line.text = f"{nm}  x{max(1, k)}"
                lv = prof.level
                self._level_line.text = (
                    f"Success {alch.brew_success_chance(lv, spec, contam / max(1, k)) * 100:.0f}%  "
                    f"Quintessence {alch.quintessence_chance(lv, spec, shiny) * 100:.0f}% (Lv.{spec.min_level}+)  Vials: {vials}"
                )
        self._result_line.text = wrap_to_width(self._result_line, self.last_result_text, self._TEXT_W)
        self._name_line.text = ""

    def update(self, dt: float = 0.0) -> None:
        if not self.is_open:
            self._dragging_panel = False
            return
        self._update_drag()
        hov = self._slot_at_cursor()
        for i, bg in enumerate(self._slot_bgs):
            bg.color = color.rgb32(74, 58, 44) if i == hov else color.rgb32(46, 36, 30)
        if hov is not None and self.slots[hov] is not None:
            it = self.slots[hov]
            self._name_line.text = f"{it.name} x{it.quantity}"
        else:
            self._name_line.text = ""
        self._btn_cook_bg.color = color.rgb32(206, 104, 46) if self._over_button(-self._BTN_DX) else color.rgb32(170, 84, 36)
        self._btn_cancel_bg.color = color.rgb32(98, 88, 98) if self._over_button(self._BTN_DX) else color.rgb32(70, 62, 70)

    def _update_drag(self) -> None:
        if self.panel_locked or not mouse.left:
            self._dragging_panel = False
            return
        mx, my = float(mouse.position.x), float(mouse.position.y)
        if not self._dragging_panel:
            if self.is_pointer_over() and not (self._close_btn.is_pointer_over() or self._lock_btn.is_pointer_over()):
                self._dragging_panel = True
                self._panel_drag_offset = (float(self.root.x) - mx, float(self.root.y) - my)
        if self._dragging_panel:
            ar = float(getattr(window, "aspect_ratio", 16.0 / 9.0) or (16.0 / 9.0))
            max_x = max(0.25, ar * 0.5 - self._PANEL_W * 0.5 - 0.02)
            max_y = max(0.08, 0.5 - self._PANEL_H * 0.5 - 0.02)
            self.root.x = max(-max_x, min(max_x, mx + self._panel_drag_offset[0]))
            self.root.y = max(-max_y, min(max_y, my + self._panel_drag_offset[1]))
