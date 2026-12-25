"""RuneScape / Warcraft-inspired 5x5 (25-slot) Inventory UI with click-to-move and drag-to-swap."""
from __future__ import annotations

import time
from typing import Callable

from ursina import Entity, camera, color, destroy, held_keys, mouse, window

from assets.items.sword_catalog import get_sword_visual
from core.currency import Currency
from core.inventory import Inventory, InventoryItem, PendingSplit, is_paper_doll_item
from ui.character_screens import CHRONICLE_KEY, TAB_DEFS, CharacterTabStrip, EquipmentPage, QuestLogPage, StatsPage
from ui import theme as T
from ui.padlock_widget import CloseToggleButton, PadlockToggleButton
from ui.theme import ThemedText as Text


def _is_ctrl_held() -> bool:
    """Return True while either Left or Right Control is held."""
    return bool(
        held_keys.get("control")
        or held_keys.get("left control")
        or held_keys.get("right control")
    )


def _is_shift_held() -> bool:
    """Return True while either Left or Right Shift is held."""
    return bool(
        held_keys.get("shift")
        or held_keys.get("left shift")
        or held_keys.get("right shift")
    )


TOOLTIP_MAX_LINE_CHARS: int = 42
TOOLTIP_MIN_W: float = 0.36
TOOLTIP_MAX_W: float = 0.56
TOOLTIP_PAD_X: float = 0.036  # 0.018 left + 0.018 right padding


def wrap_tooltip_line(
    line: str,
    max_chars: int = TOOLTIP_MAX_LINE_CHARS,
    *,
    cont_indent: str = "  ",
    comma_aware: bool = False,
) -> list[str]:
    """Wrap a single tooltip line so it stays within `max_chars`, with optional comma-boundary packing."""
    if not line or len(line) <= max_chars:
        return [line]

    def _wrap_words(text: str, first_indent: str) -> list[str]:
        words = text.split()
        if not words:
            return [first_indent.rstrip()] if first_indent.strip() else [""]
        out: list[str] = []
        cur = first_indent + words[0]
        for w in words[1:]:
            if len(cur) + 1 + len(w) > max_chars:
                out.append(cur)
                cur = cont_indent + w
            else:
                cur = f"{cur} {w}"
        out.append(cur)
        return out

    if comma_aware and ", " in line:
        lead_len = len(line) - len(line.lstrip(" "))
        lead = line[:lead_len]
        raw_parts = line[lead_len:].split(", ")
        parts = [f"{p}," if idx < len(raw_parts) - 1 else p for idx, p in enumerate(raw_parts)]
        out: list[str] = []
        cur = ""
        for idx, part in enumerate(parts):
            indent = lead if (idx == 0 and not out) else cont_indent
            if not cur:
                cand = indent + part
                if len(cand) <= max_chars:
                    cur = cand
                else:
                    out.extend(_wrap_words(part, indent))
            elif len(cur) + 1 + len(part) <= max_chars:
                cur = f"{cur} {part}"
            else:
                out.append(cur)
                cand = cont_indent + part
                if len(cand) <= max_chars:
                    cur = cand
                else:
                    out.extend(_wrap_words(part, cont_indent))
                    cur = ""
        if cur:
            out.append(cur)
        return out

    lead_len = len(line) - len(line.lstrip(" "))
    return _wrap_words(line[lead_len:], line[:lead_len])


def _measure_text_entity_width(ent) -> float:
    """Return rendered camera.ui width of a Text entity, falling back to a char estimate if headless."""
    if ent is None:
        return 0.0
    txt = str(getattr(ent, "text", "") or "")
    if not txt:
        return 0.0
    sx = float(getattr(ent, "scale_x", 0.54) or 0.54)
    try:
        raw_w = float(ent.width)
        if raw_w > 0.0:
            return raw_w * sx
    except Exception:
        note_swallowed()
    max_len = max((len(ln) for ln in txt.split("\n")), default=0)
    return max_len * 0.0145 * sx


def compute_tooltip_width(
    *text_entities,
    min_w: float = TOOLTIP_MIN_W,
    max_w: float = TOOLTIP_MAX_W,
    pad_x: float = TOOLTIP_PAD_X,
) -> float:
    """Compute a tooltip card width that fits every Text element without horizontal overflow."""
    widest = 0.0
    for ent in text_entities:
        w = _measure_text_entity_width(ent)
        if w > widest:
            widest = w
    return max(min_w, min(max_w, widest + pad_x))


def format_item_tooltip_lines(
    item: InventoryItem,
    *,
    price_label: str = "Value",
    compare_hint: bool = False,
    owner_inventory=None,
) -> list[str]:
    """Build wrapped RPG stat, affix, requirement, price, and description lines for an item tooltip card.

    When `owner_inventory` has a requirement provider (player or mercenary), unmet level/stat requirements
    are flagged with `(!)`.
    """
    from assets.items.rolls import format_affix_label
    from core.currency import format_copper
    from core.item_requirements import requirement_tooltip_lines

    lines: list[str] = []

    def _add(text: str, *, cont_indent: str = "  ", comma_aware: bool = False) -> None:
        lines.extend(wrap_tooltip_line(text, TOOLTIP_MAX_LINE_CHARS, cont_indent=cont_indent, comma_aware=comma_aware))

    for k, v in item.stats.items():
        _add(f"{k}: {v}", comma_aware=True)
    for afx in getattr(item, "affixes", ()) or ():
        lbl = format_affix_label(afx)
        if lbl:
            _add(lbl, comma_aware=True)
    sock_n = int(getattr(item, "sockets", 0) or 0)
    if sock_n > 0:
        from assets.items.gem_catalog import GEM_CATALOG

        gems = list(getattr(item, "socketed_gems", ()) or ())
        for idx in range(sock_n):
            if idx < len(gems):
                g_cat = GEM_CATALOG.get(str(gems[idx]))
                g_lbl = f"{g_cat.name} ({g_cat.summary_text})" if g_cat is not None else str(gems[idx])
                _add(f"  [Gem] {g_lbl}", cont_indent="    ", comma_aware=True)
            else:
                _add("  [Empty Socket] (Drag Gem here)", cont_indent="    ")
    from core.item_sets import ITEM_SET_CATALOG, equipped_set_counts, set_id_for_item

    sid = set_id_for_item(item)
    if sid and sid in ITEM_SET_CATALOG:
        sspec = ITEM_SET_CATALOG[sid]
        eq_n = equipped_set_counts(owner_inventory).get(sid, 0) if owner_inventory is not None else 0
        _add(f"Set: {sspec.name} ({eq_n}/{len(sspec.item_ids)})")
        for tier in sspec.bonuses:
            mark = "*" if eq_n >= tier.pieces else "-"
            _add(f"  {mark} ({tier.pieces}pc) {tier.label}", cont_indent="      ", comma_aware=True)
    owner = None
    if owner_inventory is not None and not getattr(item, "equipped", False):
        owner = owner_inventory.owner_level_and_stats()
    lines.extend(
        requirement_tooltip_lines(item, owner[0], owner[1]) if owner is not None else requirement_tooltip_lines(item)
    )
    qty = int(getattr(item, "quantity", 1))
    if qty > 1:
        lines.append(f"Quantity: {qty}")
    if getattr(item, "value_copper", 0) > 0:
        from core.economy import vendor_buy_unit_price

        unit_c = vendor_buy_unit_price(item) if price_label == "Price" else int(item.value_copper)
        if qty > 1 and price_label == "Price":
            _add(f"{price_label}: {format_copper(unit_c * qty)} (bundle of {qty})")
        elif qty > 1:
            _add(f"{price_label}: {format_copper(unit_c)} each ({format_copper(unit_c * qty)} total)")
        else:
            _add(f"{price_label}: {format_copper(unit_c)}")
    if item.description:
        if lines:
            lines.append("")
        lines.extend(wrap_tooltip_line(item.description, 38, cont_indent=""))
    if compare_hint:
        if lines:
            lines.append("")
        lines.append("[Hold Ctrl to compare]")
    return lines


UNMET_REQ_RGB = (255, 84, 76)
UNMET_SLOT_BG_RGBA = (114, 40, 36, 248)
UNMET_SLOT_BG_HOVER_RGBA = (138, 52, 46, 250)
UNMET_SLOT_BG_SEL_RGBA = (154, 62, 48, 250)
_UNMET_BADGE_POS = (0.028, 0.027)


def item_has_unmet_requirements(item, owner_inventory=None, *, owner_state=None) -> bool:
    """True when `item` has level/stat requirements that `owner_inventory`'s owner does not meet.

    Pass precomputed `owner_state = owner_inventory.owner_level_and_stats()` inside slot-grid refresh
    loops so stat totals are computed once per refresh instead of once per slot.
    """
    if item is None:
        return False
    if owner_state is None:
        if owner_inventory is None or not hasattr(owner_inventory, "owner_level_and_stats"):
            return False
        owner_state = owner_inventory.owner_level_and_stats()
    if owner_state is None:
        return False
    from core.item_requirements import get_item_requirements, unmet_requirements

    return bool(unmet_requirements(get_item_requirements(item), owner_state[0], owner_state[1]))


def _attach_unmet_badge(root: Entity, bin_base: int) -> Entity:
    """Attach a crisp top-right red X chip to an item icon root for unmet level/stat requirements."""
    bx, by = _UNMET_BADGE_POS
    badge = Entity(parent=root, name="unmet_req_badge")
    _ui_layer(
        Entity(parent=badge, model="quad", position=(bx, by), scale=(0.017, 0.017), color=color.rgba32(42, 14, 14, 232)),
        bin_base + 7,
    )
    _ui_layer(
        Entity(parent=badge, model="quad", position=(bx, by), scale=(0.014, 0.0034), rotation_z=45, color=color.rgb32(*UNMET_REQ_RGB)),
        bin_base + 8,
    )
    _ui_layer(
        Entity(parent=badge, model="quad", position=(bx, by), scale=(0.014, 0.0034), rotation_z=-45, color=color.rgb32(*UNMET_REQ_RGB)),
        bin_base + 8,
    )
    return badge


def split_unmet_lines(lines: list[str]) -> tuple[str, str]:
    """Split tooltip lines into (normal body, red overlay body); both keep line count so rows align.

    Lines flagged `(!)` by `requirement_tooltip_lines` (unmet level/stat requirements) go to the overlay.
    """
    normal = ["" if ln.endswith("(!)") else ln for ln in lines]
    red = [ln if ln.endswith("(!)") else "" for ln in lines]
    return "\n".join(normal), "\n".join(red)


def make_unmet_overlay(body: Entity, order: int) -> Entity:
    """Red Text (tooltip body scale 0.54) sharing `body`'s parent/position; set `.text`/`.position` alongside it."""
    return _ui_layer(
        Text(parent=body.parent, text="", position=body.position, scale=0.54, color=color.rgb32(*UNMET_REQ_RGB), use_tags=False),
        order,
    )


from ui.theme import ui_layer as _ui_layer
from core.diagnostics import note_swallowed


def raise_ui_layers(root: Entity, delta: int) -> None:
    """Shift every fixed-bin descendant of `root` up by `delta` so the subtree draws above other windows."""
    stack = [root]
    while stack:
        ent = stack.pop()
        try:
            if ent.getBinName() == "fixed":
                ent.setBin("fixed", int(ent.getBinDrawOrder()) + delta)
        except Exception:
            note_swallowed()
        stack.extend(getattr(ent, "children", []) or [])


def raise_tooltip_layers_once(owner) -> None:
    """Lift an owner's hover/compare tooltip panes above every inventory, shop and merc window (once)."""
    if getattr(owner, "_tip_layers_raised", False):
        return
    owner._tip_layers_raised = True
    raise_ui_layers(owner._tip_root, TOOLTIP_LAYER_DELTA)
    raise_ui_layers(owner._cmp_root, TOOLTIP_LAYER_DELTA)


TOOLTIP_LAYER_DELTA = 120  # tooltips (~194-196) sit above shop confirm (132) and below the cursor ghost (200+)
MODAL_LAYER_DELTA = 100  # split-stack modal (~180-186) sits above all windows


def _attach_socket_pips(root: Entity, item, bin_base: int) -> None:
    """Draw 1–3 vertical socket diamonds along the left edge of a slot icon (empty = dark hollow, filled = gem color)."""
    sock_n = max(0, min(3, int(getattr(item, "sockets", 0) or 0)))
    if sock_n <= 0:
        return
    from assets.items.gem_catalog import GEM_CATALOG

    gems = list(getattr(item, "socketed_gems", ()) or ())
    y_offsets = (
        (-0.004,)
        if sock_n == 1
        else ((0.005, -0.013) if sock_n == 2 else (0.011, -0.004, -0.019))
    )
    x_pos = -0.029
    for idx, y_off in enumerate(y_offsets):
        # Outer shadow bezel + metallic rim
        _ui_layer(
            Entity(parent=root, model="quad", position=(x_pos, y_off), scale=(0.0118, 0.0118), rotation_z=45, color=color.rgb32(22, 24, 32)),
            bin_base + 7,
        )
        _ui_layer(
            Entity(parent=root, model="quad", position=(x_pos, y_off), scale=(0.0094, 0.0094), rotation_z=45, color=color.rgb32(168, 178, 196)),
            bin_base + 8,
        )
        if idx < len(gems):
            g_cat = GEM_CATALOG.get(str(gems[idx]))
            g_rgb = tuple(getattr(g_cat, "gem_rgb", (134, 198, 255))) if g_cat is not None else (134, 198, 255)
            _ui_layer(
                Entity(parent=root, model="quad", position=(x_pos, y_off), scale=(0.0068, 0.0068), rotation_z=45, color=color.rgb32(*g_rgb)),
                bin_base + 9,
            )
            _ui_layer(
                Entity(parent=root, model="quad", position=(x_pos - 0.0012, y_off + 0.0012), scale=(0.0028, 0.0028), rotation_z=45, color=color.rgb32(248, 252, 255)),
                bin_base + 10,
            )
        else:
            _ui_layer(
                Entity(parent=root, model="quad", position=(x_pos, y_off), scale=(0.0062, 0.0062), rotation_z=45, color=color.rgb32(18, 20, 28)),
                bin_base + 9,
            )


def _build_item_icon(parent: Entity, icon_key: str, bin_base: int = 58, *, unmet: bool = False, item=None) -> Entity:
    """Build a crisp blocky 2D icon inside an inventory slot (scaled for ~0.088 slot square)."""
    root = _build_item_icon_art(parent, icon_key, bin_base=bin_base)
    if item is not None:
        _attach_socket_pips(root, item, bin_base)
    if unmet:
        _attach_unmet_badge(root, bin_base)
    return root


_ICON_BOX_X: float = 0.036
_ICON_BOX_Y_MIN: float = -0.034
_ICON_BOX_Y_MAX: float = 0.033


def _fit_icon_art_to_slot(
    art: Entity,
    bx: float = _ICON_BOX_X,
    ymin: float = _ICON_BOX_Y_MIN,
    ymax: float = _ICON_BOX_Y_MAX,
) -> None:
    """Uniformly scale down (never up) and nudge `art` so every drawn quad/circle stays inside the slot safe box."""
    import math

    x0 = y0 = float("inf")
    x1 = y1 = float("-inf")
    found = False

    def _walk(node, px: float, py: float, psx: float, psy: float, prot: float) -> None:
        nonlocal x0, y0, x1, y1, found
        rad = math.radians(-prot)  # Ursina rotation_z is clockwise-positive
        cp, sp = math.cos(rad), math.sin(rad)
        for ch in list(getattr(node, "children", ()) or ()):
            if isinstance(ch, Text):
                continue
            lx, ly = float(ch.x) * psx, float(ch.y) * psy
            wx = px + lx * cp - ly * sp
            wy = py + lx * sp + ly * cp
            wsx = abs(float(ch.scale_x)) * psx
            wsy = abs(float(ch.scale_y)) * psy
            wrot = prot + float(ch.rotation_z)
            if getattr(ch, "model", None) is not None:
                a = math.radians(wrot)
                ca, sa = abs(math.cos(a)), abs(math.sin(a))
                hw = ca * wsx * 0.5 + sa * wsy * 0.5
                hh = sa * wsx * 0.5 + ca * wsy * 0.5
                x0 = min(x0, wx - hw)
                x1 = max(x1, wx + hw)
                y0 = min(y0, wy - hh)
                y1 = max(y1, wy + hh)
                found = True
            if getattr(ch, "children", None):
                _walk(ch, wx, wy, wsx, wsy, wrot)

    _walk(art, 0.0, 0.0, 1.0, 1.0, 0.0)
    if not found:
        return
    span_x = max(x1 - x0, 1e-6)
    span_y = max(y1 - y0, 1e-6)
    s = min(1.0, (2.0 * bx) / span_x, (ymax - ymin) / span_y)
    sx0, sx1, sy0, sy1 = x0 * s, x1 * s, y0 * s, y1 * s
    dx = dy = 0.0
    if sx1 > bx:
        dx = bx - sx1
    elif sx0 < -bx:
        dx = -bx - sx0
    if sy1 > ymax:
        dy = ymax - sy1
    elif sy0 < ymin:
        dy = ymin - sy0
    art.scale = (s, s)
    art.position = (dx, dy)


def _chain_blade(root, layer, start, length, width, rgb, bend=0.0, wave=0.0, steps=9, across=0.0):
    """One continuous blade: a chain of overlapping quads walked along a diagonal centreline (bottom-left -> top-right).

    `bend` curves the blade upward (scimitar / sabre sweep); `wave` adds a flame ripple. Every quad is tangent to the
    centreline and overlaps its neighbours so there are no gaps or stair-steps.
    `across` offsets the whole chain perpendicular to the blade (used for a highlight along one edge).
    """
    import math

    k = math.sqrt(0.5)
    dx, dy, nx, ny = k, k, -k, k

    def pt(t):
        off = bend * t * t + wave * math.sin(t * 6.2832 * 1.5) * min(1.0, t * 3.0) + across
        return start[0] + dx * length * t + nx * off, start[1] + dy * length * t + ny * off

    for i in range(steps):
        a, c = pt(i / steps), pt((i + 1) / steps)
        mx, my = (a[0] + c[0]) * 0.5, (a[1] + c[1]) * 0.5
        ang = math.degrees(math.atan2(c[1] - a[1], c[0] - a[0]))
        seg = math.hypot(c[0] - a[0], c[1] - a[1])
        _ui_layer(Entity(parent=root, model="quad", position=(mx, my), scale=(seg + width * 0.9 if steps > 1 else seg, width), rotation_z=-ang, color=color.rgb32(*rgb)), layer)


def _build_item_icon_art(parent: Entity, icon_key: str, bin_base: int = 58) -> Entity:
    """Build the item's 2D icon geometry without status badges."""
    outer = Entity(parent=parent)
    root = Entity(parent=outer)
    from core.icon_variants import split_icon_tint, split_icon_variant, variant_family
    from ui.item_icon_variants import build_variant_icon

    if icon_key.startswith("quest_"):
        def quad(pos, scale, rgb, order=0, rot=0.0):
            _ui_layer(Entity(parent=root, model="quad", position=pos, scale=scale, rotation_z=rot,
                             color=color.rgb32(*rgb)), bin_base + order)

        from assets.items.quest_items import QUEST_ITEM_SPECS

        spec = next((q for q in QUEST_ITEM_SPECS if q.id == icon_key), None)
        shape, tint = (spec.shape, spec.rgb) if spec is not None else ("page", (226, 208, 164))
        dark = tuple(int(c * 0.62) for c in tint)
        if shape == "satchel":
            quad((0.0, -0.008), (0.050, 0.038), tint)
            quad((0.0, 0.008), (0.054, 0.016), (88, 56, 32), 1)
            quad((0.0, 0.0), (0.008, 0.012), (222, 184, 86), 2)
            quad((0.0, 0.022), (0.034, 0.006), (88, 56, 32), 1)
        elif shape == "letter":
            quad((0.0, 0.0), (0.056, 0.038), tint)
            quad((-0.012, 0.008), (0.033, 0.003), dark, 1, 30)
            quad((0.012, 0.008), (0.033, 0.003), dark, 1, -30)
            quad((0.0, -0.002), (0.012, 0.012), (170, 44, 40), 2, 45)
        elif shape == "shard":
            quad((0.0, 0.0), (0.022, 0.052), dark, 0, 24)
            quad((-0.002, 0.002), (0.012, 0.040), tint, 1, 24)
            quad((0.015, -0.012), (0.012, 0.026), tint, 1, -30)
        elif shape == "lens":
            quad((0.0, 0.0), (0.042, 0.042), (176, 138, 76), 0, 45)
            quad((0.0, 0.0), (0.030, 0.030), tint, 1, 45)
            quad((-0.006, 0.007), (0.010, 0.004), (248, 252, 255), 2, 45)
        elif shape == "wrap":
            quad((0.0, 0.0), (0.048, 0.034), tint, 0, -12)
            quad((0.0, 0.0), (0.052, 0.007), (112, 76, 46), 1, -12)
            quad((0.0, 0.0), (0.009, 0.040), (112, 76, 46), 1, -12)
        elif shape == "page":
            quad((0.0, 0.0), (0.038, 0.052), tint)
            for dy in (0.014, 0.002, -0.010):
                quad((0.0, dy), (0.026, 0.004), (74, 66, 92), 1)
        elif shape == "box":
            quad((0.0, -0.006), (0.050, 0.034), (88, 56, 32))
            quad((0.0, 0.014), (0.054, 0.012), tint, 1)
            quad((0.0, -0.002), (0.010, 0.012), tint, 1)
        elif shape == "heart":
            quad((-0.011, 0.008), (0.024, 0.024), tint, 0, 45)
            quad((0.011, 0.008), (0.024, 0.024), tint, 0, 45)
            quad((0.0, -0.006), (0.028, 0.028), tint, 1, 45)
        else:  # torn star chart, east or west half
            side = 1.0 if shape == "chart_east" else -1.0
            quad((0.0, 0.0), (0.040, 0.052), (226, 208, 164))
            quad((0.020 * side, 0.0), (0.007, 0.056), (170, 146, 104), 1)
            for px, py in ((-0.008, 0.012), (0.006, -0.002), (-0.004, -0.016)):
                quad((px * side, py), (0.007, 0.007), (74, 66, 92), 2, 45)
        return outer

    if icon_key.startswith("spell_page:"):
        from ui.spell_art import page_texture

        _ui_layer(Entity(parent=root, model="quad", scale=(0.064, 0.064), texture=page_texture(icon_key.partition(":")[2])), bin_base + 1)
        return outer
    if icon_key.startswith("alch_"):
        from ui.alchemy_icons import build_alchemy_icon

        if build_alchemy_icon(root, icon_key, bin_base):
            _fit_icon_art_to_slot(root)
            return outer
    if icon_key.startswith("forge_"):
        from ui.ingredient_icons import build_ingredient_icon

        if build_ingredient_icon(root, icon_key, bin_base):
            _fit_icon_art_to_slot(root)
            return outer
    if ":" in icon_key:
        from ui.ingredient_icons import build_ingredient_icon

        if build_ingredient_icon(root, icon_key, bin_base):
            _fit_icon_art_to_slot(root)
            return outer
        icon_key = icon_key.partition(":")[0]
    _icon_tint = split_icon_tint(icon_key)
    icon_key, _icon_variant = split_icon_variant(icon_key)
    if (_icon_variant or _icon_tint is not None or variant_family(icon_key) in ("staff", "mace")) and build_variant_icon(
        root, icon_key, _icon_variant, bin_base, _icon_tint
    ):
        _fit_icon_art_to_slot(root)
        return outer
    if icon_key.startswith("armor_") and icon_key.endswith(("_hands", "_feet")) and build_variant_icon(root, icon_key, 1, bin_base):
        _fit_icon_art_to_slot(root)
        return outer  # un-varianted gloves/boots (legacy flat art has no hand/foot silhouette)
    if icon_key == "short_sword":
        # Angled steel blade + bright edge + gold crossguard + brown leather hilt
        _ui_layer(Entity(parent=root, model="quad", position=(0.008, 0.008), scale=(0.052, 0.011), rotation_z=-45, color=color.rgb32(188, 202, 222)), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(0.011, 0.011), scale=(0.044, 0.0045), rotation_z=-45, color=color.rgb32(236, 244, 255)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.009, -0.009), scale=(0.009, 0.028), rotation_z=-45, color=color.rgb32(236, 186, 62)), bin_base + 2)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.019, -0.019), scale=(0.018, 0.0075), rotation_z=-45, color=color.rgb32(126, 78, 44)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.026, -0.026), scale=(0.010, 0.010), rotation_z=-45, color=color.rgb32(246, 204, 78)), bin_base + 2)
    elif icon_key == "twin_daggers":
        # Crossed pair of shadow-steel rogue daggers (staggered fixed bins so upper blade crosses cleanly)
        # Dagger 1 (tilted top-right)
        _ui_layer(Entity(parent=root, model="quad", position=(0.008, 0.007), scale=(0.046, 0.0085), rotation_z=-38, color=color.rgb32(186, 198, 218)), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(0.010, 0.009), scale=(0.038, 0.0035), rotation_z=-38, color=color.rgb32(236, 244, 255)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.009, -0.007), scale=(0.006, 0.022), rotation_z=-38, color=color.rgb32(118, 128, 146)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.018, -0.014), scale=(0.015, 0.0065), rotation_z=-38, color=color.rgb32(62, 46, 38)), bin_base)
        # Dagger 2 (tilted top-left, crossing cleanly over Dagger 1)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.008, 0.007), scale=(0.046, 0.0085), rotation_z=-142, color=color.rgb32(198, 212, 232)), bin_base + 2)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.010, 0.009), scale=(0.038, 0.0035), rotation_z=-142, color=color.rgb32(244, 250, 255)), bin_base + 3)
        _ui_layer(Entity(parent=root, model="quad", position=(0.009, -0.007), scale=(0.006, 0.022), rotation_z=-142, color=color.rgb32(138, 148, 166)), bin_base + 3)
        _ui_layer(Entity(parent=root, model="quad", position=(0.018, -0.014), scale=(0.015, 0.0065), rotation_z=-142, color=color.rgb32(62, 46, 38)), bin_base + 2)
    elif icon_key == "tundra_gothic_axe":
        # Diagonal oversized gothic double-bitted battle-axe with brass finial & flared crescent blades
        _ui_layer(Entity(parent=root, model="quad", position=(-0.004, -0.004), scale=(0.064, 0.009), rotation_z=-45, color=color.rgb32(118, 84, 54)), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.018, -0.018), scale=(0.022, 0.011), rotation_z=-45, color=color.rgb32(78, 52, 34)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(0.012, 0.012), scale=(0.016, 0.018), rotation_z=-45, color=color.rgb32(142, 150, 164)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(0.024, 0.024), scale=(0.009, 0.009), rotation_z=-45, color=color.rgb32(224, 178, 58)), bin_base + 2)
        # Dual flared dark-etched inner cheeks + bright silver crescent edges
        _ui_layer(Entity(parent=root, model="quad", position=(-0.002, 0.024), scale=(0.026, 0.018), rotation_z=-45, color=color.rgb32(92, 96, 108)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(0.024, -0.002), scale=(0.026, 0.018), rotation_z=-45, color=color.rgb32(92, 96, 108)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.007, 0.030), scale=(0.032, 0.007), rotation_z=-45, color=color.rgb32(226, 234, 246)), bin_base + 2)
        _ui_layer(Entity(parent=root, model="quad", position=(0.030, -0.007), scale=(0.032, 0.007), rotation_z=-45, color=color.rgb32(226, 234, 246)), bin_base + 2)
    elif icon_key == "crossbow":
        # Angled walnut-stock one-handed crossbow with bowed steel prod limbs, taut bowstring & loaded bolt
        _ui_layer(Entity(parent=root, model="quad", position=(-0.005, -0.005), scale=(0.056, 0.010), rotation_z=-45, color=color.rgb32(118, 76, 44)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.020, -0.012), scale=(0.016, 0.0075), rotation_z=-8, color=color.rgb32(76, 48, 32)), bin_base)
        # Bowed steel prod limbs spanning top-left to bottom-right
        _ui_layer(Entity(parent=root, model="quad", position=(0.011, 0.011), scale=(0.014, 0.014), rotation_z=-45, color=color.rgb32(214, 170, 64)), bin_base + 2)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.006, 0.020), scale=(0.032, 0.0075), rotation_z=22, color=color.rgb32(198, 212, 232)), bin_base + 2)
        _ui_layer(Entity(parent=root, model="quad", position=(0.020, -0.006), scale=(0.0075, 0.032), rotation_z=-22, color=color.rgb32(198, 212, 232)), bin_base + 2)
        # Taut bowstring V + loaded steel-tipped bolt
        _ui_layer(Entity(parent=root, model="quad", position=(-0.011, 0.006), scale=(0.028, 0.0028), rotation_z=-72, color=color.rgb32(228, 218, 188)), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(0.006, -0.011), scale=(0.028, 0.0028), rotation_z=-18, color=color.rgb32(228, 218, 188)), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(0.006, 0.006), scale=(0.042, 0.0042), rotation_z=-45, color=color.rgb32(174, 132, 82)), bin_base + 3)
        _ui_layer(Entity(parent=root, model="quad", position=(0.023, 0.023), scale=(0.012, 0.009), rotation_z=-45, color=color.rgb32(236, 244, 255)), bin_base + 4)
    elif icon_key == "bolts":
        # Bundle of 3 iron-tipped fletched crossbow bolts bound with a leather strap
        for off_x, off_y, b_off in ((-0.011, 0.007, 0), (0.0, 0.0, 1), (0.011, -0.007, 0)):
            _ui_layer(Entity(parent=root, model="quad", position=(off_x, off_y), scale=(0.052, 0.0052), rotation_z=-45, color=color.rgb32(168, 124, 74)), bin_base + b_off)
            _ui_layer(Entity(parent=root, model="quad", position=(off_x + 0.019, off_y + 0.019), scale=(0.012, 0.009), rotation_z=-45, color=color.rgb32(224, 236, 250)), bin_base + 2)
            _ui_layer(Entity(parent=root, model="quad", position=(off_x - 0.017, off_y - 0.017), scale=(0.011, 0.009), rotation_z=-45, color=color.rgb32(176, 52, 46)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.002, -0.002), scale=(0.012, 0.036), rotation_z=-45, color=color.rgb32(96, 58, 36)), bin_base + 3)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.002, -0.002), scale=(0.007, 0.010), rotation_z=-45, color=color.rgb32(224, 182, 72)), bin_base + 4)
    elif icon_key == "slingshot":
        # Forked ashwood slingshot: leather grip, splayed prongs, taut bands to a pouch holding a clay pellet
        wood_c, band_c, pouch_c = color.rgb32(132, 92, 54), color.rgb32(188, 148, 96), color.rgb32(84, 54, 36)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.012, -0.012), scale=(0.030, 0.009), rotation_z=-45, color=wood_c), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.021, -0.021), scale=(0.014, 0.0095), rotation_z=-45, color=pouch_c), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(0.006, 0.006), scale=(0.013, 0.011), rotation_z=-45, color=wood_c), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(0.011, 0.019), scale=(0.028, 0.007), rotation_z=-70, color=wood_c), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(0.019, 0.011), scale=(0.028, 0.007), rotation_z=-20, color=wood_c), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0158, 0.0328), scale=(0.009, 0.009), rotation_z=-45, color=pouch_c), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0328, 0.0158), scale=(0.009, 0.009), rotation_z=-45, color=pouch_c), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0158, 0.0242), scale=(0.0028, 0.0165), color=band_c), bin_base + 2)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0241, 0.0158), scale=(0.0165, 0.0028), color=band_c), bin_base + 2)
        _ui_layer(Entity(parent=root, model="quad", position=(0.016, 0.016), scale=(0.011, 0.008), rotation_z=-45, color=pouch_c), bin_base + 3)
        _ui_layer(Entity(parent=root, model="quad", position=(0.016, 0.016), scale=(0.006, 0.006), rotation_z=-45, color=color.rgb32(204, 126, 90)), bin_base + 4)
    elif icon_key == "pellets":
        # Leather pouch heaped with round fired-clay slingshot pellets
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.011), scale=(0.046, 0.016), color=color.rgb32(96, 58, 36)), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.005), scale=(0.046, 0.004), color=color.rgb32(150, 100, 62)), bin_base + 3)
        for px_, py_ in ((-0.011, 0.0), (0.011, 0.0), (0.0, 0.013)):
            _ui_layer(Entity(parent=root, model="quad", position=(px_, py_), scale=(0.019, 0.019), rotation_z=-45, color=color.rgb32(196, 120, 84)), bin_base + 1)
            _ui_layer(Entity(parent=root, model="quad", position=(px_ - 0.003, py_ + 0.003), scale=(0.007, 0.007), rotation_z=-45, color=color.rgb32(236, 176, 138)), bin_base + 2)
    elif icon_key == "bow":
        # Curved wooden bow stave + taut string + grip
        wood_c = color.rgb32(146, 94, 52)
        str_c = color.rgb32(236, 232, 218)
        _ui_layer(Entity(parent=root, model="quad", position=(0.010, 0.014), scale=(0.036, 0.007), rotation_z=52, color=wood_c), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(0.010, -0.014), scale=(0.036, 0.007), rotation_z=-52, color=wood_c), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(0.018, 0.0), scale=(0.010, 0.016), color=color.rgb32(92, 58, 34)), bin_base + 2)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.006, 0.0), scale=(0.0035, 0.056), color=str_c), bin_base)
    elif icon_key == "arrows":
        # Bundle of 3 fletched arrows bound with a leather wrap
        for off_x, off_y, b_off in ((-0.011, 0.007, 0), (0.0, 0.0, 1), (0.011, -0.007, 0)):
            _ui_layer(Entity(parent=root, model="quad", position=(off_x, off_y), scale=(0.058, 0.0044), rotation_z=-45, color=color.rgb32(174, 132, 78)), bin_base + b_off)
            _ui_layer(Entity(parent=root, model="quad", position=(off_x + 0.021, off_y + 0.021), scale=(0.012, 0.009), rotation_z=-45, color=color.rgb32(224, 236, 250)), bin_base + 2)
            _ui_layer(Entity(parent=root, model="quad", position=(off_x - 0.019, off_y - 0.019), scale=(0.012, 0.009), rotation_z=-45, color=color.rgb32(236, 232, 220)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.002, -0.002), scale=(0.011, 0.034), rotation_z=-45, color=color.rgb32(96, 58, 36)), bin_base + 3)
    elif icon_key == "dagger":
        # Compact single finesse dagger
        _ui_layer(Entity(parent=root, model="quad", position=(0.008, 0.008), scale=(0.044, 0.009), rotation_z=-45, color=color.rgb32(204, 216, 234)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.010, -0.010), scale=(0.007, 0.024), rotation_z=-45, color=color.rgb32(196, 162, 74)), bin_base + 2)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.018, -0.018), scale=(0.018, 0.007), rotation_z=-45, color=color.rgb32(104, 68, 42)), bin_base)
    elif icon_key == "sickle":
        # Curved crescent botanical sickle blade + timber handle
        _ui_layer(Entity(parent=root, model="quad", position=(-0.014, -0.016), scale=(0.024, 0.009), rotation_z=-48, color=color.rgb32(132, 88, 52)), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.002, 0.006), scale=(0.024, 0.008), rotation_z=-75, color=color.rgb32(206, 218, 234)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(0.012, 0.018), scale=(0.026, 0.008), rotation_z=-18, color=color.rgb32(220, 232, 246)), bin_base + 2)
    elif icon_key == "gem":
        # Brilliant-cut octagonal gemstone with bright facet highlight
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.0), scale=(0.036, 0.036), rotation_z=45, color=color.rgb32(126, 184, 246)), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.0), scale=(0.022, 0.022), rotation_z=45, color=color.rgb32(198, 232, 255)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.006, 0.007), scale=(0.009, 0.009), rotation_z=45, color=color.rgb32(246, 252, 255)), bin_base + 2)
    elif icon_key == "estoc":
        # Long, needle-narrow thrusting blade + compact iron crossguard
        _ui_layer(Entity(parent=root, model="quad", position=(0.010, 0.010), scale=(0.064, 0.0065), rotation_z=-45, color=color.rgb32(204, 218, 236)), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(0.012, 0.012), scale=(0.056, 0.0028), rotation_z=-45, color=color.rgb32(244, 250, 255)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.011, -0.011), scale=(0.007, 0.026), rotation_z=-45, color=color.rgb32(138, 152, 174)), bin_base + 2)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.021, -0.021), scale=(0.018, 0.006), rotation_z=-45, color=color.rgb32(84, 58, 42)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.028, -0.028), scale=(0.009, 0.009), rotation_z=-45, color=color.rgb32(166, 178, 196)), bin_base + 2)
    elif icon_key == "falchion":
        # Single-edged European chopping sword with flared cleaver-like tip
        _chain_blade(root, bin_base, (-0.009, -0.009), 0.058, 0.012, (176, 190, 210), bend=0.005)
        _chain_blade(root, bin_base + 1, (0.013, 0.015), 0.024, 0.018, (206, 220, 238), bend=0.003, steps=3)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.011, -0.011), scale=(0.009, 0.028), rotation_z=-45, color=color.rgb32(198, 152, 62)), bin_base + 2)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.020, -0.020), scale=(0.017, 0.008), rotation_z=-45, color=color.rgb32(114, 70, 38)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.027, -0.027), scale=(0.010, 0.010), rotation_z=-45, color=color.rgb32(198, 152, 62)), bin_base + 2)
    elif icon_key == "tulwar":
        # Curved Indian sabre + brass disc pommel & knuckle-bow
        _chain_blade(root, bin_base, (-0.009, -0.009), 0.062, 0.010, (196, 210, 228), bend=0.018)
        _chain_blade(
            root, bin_base + 1, (-0.006, -0.006), 0.054, 0.0038, (226, 238, 252),
            bend=0.018 * (0.054 / 0.062) ** 2, across=-0.0022,
        )
        _ui_layer(Entity(parent=root, model="quad", position=(-0.012, -0.012), scale=(0.008, 0.026), rotation_z=-45, color=color.rgb32(226, 178, 64)), bin_base + 2)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.020, -0.020), scale=(0.016, 0.007), rotation_z=-45, color=color.rgb32(138, 38, 44)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.028, -0.028), scale=(0.012, 0.012), rotation_z=-45, color=color.rgb32(238, 194, 74)), bin_base + 2)
    elif icon_key == "shamshir":
        # Deeply curved crescent Persian scimitar + pistol-grip pommel
        _chain_blade(root, bin_base, (-0.009, -0.009), 0.064, 0.0095, (198, 214, 232), bend=0.024)
        _chain_blade(
            root, bin_base + 1, (-0.006, -0.006), 0.056, 0.0035, (240, 248, 255),
            bend=0.024 * (0.056 / 0.064) ** 2, across=-0.0022,
        )
        _ui_layer(Entity(parent=root, model="quad", position=(-0.012, -0.012), scale=(0.007, 0.024), rotation_z=-45, color=color.rgb32(226, 178, 64)), bin_base + 2)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.021, -0.021), scale=(0.017, 0.007), rotation_z=-56, color=color.rgb32(96, 54, 34)), bin_base + 1)
    elif icon_key == "longsword":
        # Long balanced two-handed cruciform blade + wide steel crossguard
        _ui_layer(Entity(parent=root, model="quad", position=(0.010, 0.010), scale=(0.060, 0.010), rotation_z=-45, color=color.rgb32(194, 208, 228)), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(0.012, 0.012), scale=(0.052, 0.004), rotation_z=-45, color=color.rgb32(240, 248, 255)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.009, -0.009), scale=(0.008, 0.036), rotation_z=-45, color=color.rgb32(174, 186, 204)), bin_base + 2)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.021, -0.021), scale=(0.022, 0.0075), rotation_z=-45, color=color.rgb32(96, 60, 36)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.030, -0.030), scale=(0.011, 0.011), rotation_z=-45, color=color.rgb32(214, 174, 72)), bin_base + 2)
    elif icon_key == "claymore":
        # Towering Scottish Highland greatsword with forward-sloping V-quillons
        _ui_layer(Entity(parent=root, model="quad", position=(0.010, 0.010), scale=(0.064, 0.012), rotation_z=-45, color=color.rgb32(188, 204, 224)), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(0.012, 0.012), scale=(0.056, 0.0045), rotation_z=-45, color=color.rgb32(238, 246, 255)), bin_base + 1)
        # Forward-sloping V-quillons
        _ui_layer(Entity(parent=root, model="quad", position=(-0.013, 0.002), scale=(0.007, 0.022), rotation_z=-20, color=color.rgb32(172, 184, 202)), bin_base + 2)
        _ui_layer(Entity(parent=root, model="quad", position=(0.002, -0.013), scale=(0.022, 0.007), rotation_z=-25, color=color.rgb32(172, 184, 202)), bin_base + 2)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.022, -0.022), scale=(0.024, 0.008), rotation_z=-45, color=color.rgb32(118, 66, 38)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.031, -0.031), scale=(0.011, 0.011), rotation_z=-45, color=color.rgb32(198, 208, 222)), bin_base + 2)
    elif icon_key == "zweihander":
        # Colossal greatsword with wide guard + jutting parrying hooks (Parierhaken)
        _ui_layer(Entity(parent=root, model="quad", position=(0.011, 0.011), scale=(0.068, 0.013), rotation_z=-45, color=color.rgb32(196, 212, 232)), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(0.013, 0.013), scale=(0.060, 0.005), rotation_z=-45, color=color.rgb32(246, 252, 255)), bin_base + 1)
        # Main crossguard + secondary Parierhaken parrying hooks further up the blade
        _ui_layer(Entity(parent=root, model="quad", position=(-0.010, -0.010), scale=(0.008, 0.040), rotation_z=-45, color=color.rgb32(224, 178, 68)), bin_base + 2)
        _ui_layer(Entity(parent=root, model="quad", position=(0.003, 0.003), scale=(0.006, 0.024), rotation_z=-45, color=color.rgb32(214, 168, 62)), bin_base + 2)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.022, -0.022), scale=(0.024, 0.008), rotation_z=-45, color=color.rgb32(124, 34, 42)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.032, -0.032), scale=(0.012, 0.012), rotation_z=-45, color=color.rgb32(236, 192, 74)), bin_base + 2)
    elif get_sword_visual(icon_key) is not None:
        # Spec-driven catalog sword: blade length/width/curve, guard & colours come from its `SwordVisual`
        vis = get_sword_visual(icon_key)
        blade_c = color.rgb32(*vis.blade_rgb)
        edge_c = color.rgb32(*tuple(min(255, int(c * 1.12 + 22)) for c in vis.blade_rgb))
        trim_c = color.rgb32(*vis.trim_rgb)
        pommel_c = color.rgb32(*(vis.pommel_rgb if vis.pommel_rgb is not None else vis.trim_rgb))
        grip_c = color.rgb32(*vis.grip_rgb)
        blen = 0.040 + 0.030 * min(1.0, max(0.0, (vis.blade_len - 0.6) / 1.0))   # 0.040 .. 0.070 icon blade length
        bwid = 0.006 + 0.016 * min(1.0, vis.blade_w / 0.25)
        bl_rgb = tuple(vis.blade_rgb)
        ed_rgb = tuple(min(255, int(c * 1.12 + 22)) for c in vis.blade_rgb)
        bend = (blen * min(0.32, vis.curve * 1.4)) if vis.curve > 0.0 else 0.0
        wave = 0.0045 if vis.wavy else 0.0
        edge_across = (-bwid * 0.18) if bend > 0.0 else (bwid * 0.18)
        _chain_blade(root, bin_base, (-0.009, -0.009), blen, bwid, bl_rgb, bend, wave)
        _chain_blade(
            root, bin_base + 1, (-0.007, -0.007), blen * 0.88, max(0.0026, bwid * 0.36), ed_rgb,
            bend * (0.88 ** 2), wave, across=edge_across,
        )
        if vis.glow_rgb is not None:
            _chain_blade(
                root, bin_base + 2, (-0.004, -0.004), blen * 0.74, 0.0032, tuple(vis.glow_rgb),
                bend * (0.74 ** 2), wave, steps=6,
            )
        guard_w = {"short": 0.020, "cross": 0.028, "wide": 0.040, "winged": 0.036, "disc": 0.026, "basket": 0.032}.get(vis.guard, 0.028)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.011, -0.011), scale=(0.0075, guard_w), rotation_z=-45, color=trim_c), bin_base + 2)
        if vis.guard in ("basket", "winged"):
            _ui_layer(Entity(parent=root, model="quad", position=(-0.004, -0.018), scale=(0.0050, 0.016), rotation_z=-45, color=trim_c), bin_base + 2)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.021, -0.021), scale=(0.020, 0.0075), rotation_z=-45, color=grip_c), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.030, -0.030), scale=(0.011, 0.011), rotation_z=-45, color=pommel_c), bin_base + 2)
    elif icon_key in ("singing_steel_blade", "rune_etched_longsword", "starforged_claymore"):
        # Enchanted Magic/Renowned swords with luminous arcane fuller & gilded crossguard
        blade_rgb = (168, 212, 252) if icon_key == "singing_steel_blade" else ((196, 214, 240) if icon_key == "rune_etched_longsword" else (126, 134, 174))
        glow_rgb = (242, 216, 112) if icon_key == "starforged_claymore" else (112, 224, 255)
        _ui_layer(Entity(parent=root, model="quad", position=(0.009, 0.009), scale=(0.060, 0.011), rotation_z=-45, color=color.rgb32(*blade_rgb)), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(0.011, 0.011), scale=(0.048, 0.0042), rotation_z=-45, color=color.rgb32(*glow_rgb)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.011, -0.011), scale=(0.0075, 0.034), rotation_z=-45, color=color.rgb32(236, 194, 74)), bin_base + 2)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.022, -0.022), scale=(0.020, 0.007), rotation_z=-45, color=color.rgb32(52, 42, 96)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.030, -0.030), scale=(0.011, 0.011), rotation_z=-45, color=color.rgb32(*glow_rgb)), bin_base + 2)
    elif icon_key == "simple_wooden_staff":
        # Diagonal seasoned ashwood stick with dark leather grip wrap & brass end caps
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.0), scale=(0.068, 0.0085), rotation_z=-45, color=color.rgb32(150, 106, 62)), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(0.002, 0.002), scale=(0.064, 0.0032), rotation_z=-45, color=color.rgb32(182, 134, 84)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.006, -0.006), scale=(0.016, 0.0105), rotation_z=-45, color=color.rgb32(92, 56, 34)), bin_base + 2)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.024, -0.024), scale=(0.006, 0.0095), rotation_z=-45, color=color.rgb32(198, 162, 74)), bin_base + 2)
        _ui_layer(Entity(parent=root, model="quad", position=(0.024, 0.024), scale=(0.006, 0.0095), rotation_z=-45, color=color.rgb32(198, 162, 74)), bin_base + 2)
    elif icon_key == "cantors_apprentice_stave" or icon_key.endswith("_staff") or icon_key.endswith("_stave"):
        # Diagonal walnut arcane stave with blue wrap, gold collar & glowing sapphire crystal tip
        _ui_layer(Entity(parent=root, model="quad", position=(-0.004, -0.004), scale=(0.062, 0.0085), rotation_z=-45, color=color.rgb32(92, 58, 36)), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.010, -0.010), scale=(0.015, 0.0105), rotation_z=-45, color=color.rgb32(42, 74, 152)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.026, -0.026), scale=(0.006, 0.0095), rotation_z=-45, color=color.rgb32(224, 182, 72)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(0.016, 0.016), scale=(0.008, 0.015), rotation_z=-45, color=color.rgb32(232, 190, 76)), bin_base + 2)
        _ui_layer(Entity(parent=root, model="quad", position=(0.023, 0.023), scale=(0.016, 0.016), rotation_z=45, color=color.rgb32(84, 208, 255)), bin_base + 3)
        _ui_layer(Entity(parent=root, model="quad", position=(0.023, 0.023), scale=(0.008, 0.008), rotation_z=45, color=color.rgb32(218, 248, 255)), bin_base + 4)
    elif icon_key == "pickaxe":
        # Classic blocky mining pickaxe with one continuous forged steel arch head
        _ui_layer(Entity(parent=root, model="quad", position=(-0.006, -0.006), scale=(0.056, 0.0085), rotation_z=-45, color=color.rgb32(142, 88, 48)), bin_base)
        # Main continuous steel head bar spanning perpendicularly across the handle top
        _ui_layer(Entity(parent=root, model="quad", position=(0.011, 0.011), scale=(0.044, 0.011), rotation_z=45, color=color.rgb32(154, 172, 198)), bin_base + 1)
        # Center iron collar socket where head joins handle
        _ui_layer(Entity(parent=root, model="quad", position=(0.012, 0.012), scale=(0.014, 0.014), rotation_z=45, color=color.rgb32(84, 98, 120)), bin_base + 2)
        # Slightly curved, overlapping bright steel pick tips on both ends
        _ui_layer(Entity(parent=root, model="quad", position=(-0.008, 0.023), scale=(0.016, 0.0095), rotation_z=18, color=color.rgb32(204, 222, 242)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(0.023, -0.008), scale=(0.0095, 0.016), rotation_z=-18, color=color.rgb32(204, 222, 242)), bin_base + 1)
    elif icon_key == "fishing_rod":
        _ui_layer(Entity(parent=root, model="quad", position=(-0.006, 0.002), scale=(0.054, 0.007), rotation_z=-42, color=color.rgb32(142, 88, 48)), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(0.016, 0.004), scale=(0.003, 0.030), color=color.rgb32(118, 206, 242)), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(0.016, -0.011), scale=(0.014, 0.008), color=color.rgb32(228, 56, 52)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(0.016, -0.018), scale=(0.014, 0.007), color=color.rgb32(242, 246, 252)), bin_base + 1)
    elif icon_key.startswith("armor_"):
        # Distinct 2D blocky humanoid armor icons by class (caster/leather/fighter) & slot (head/chest/legs)
        _, acls, aslot = (icon_key.split("_") + ["caster", "chest"])[:3]
        pal = {
            "caster": ((88, 108, 178), (226, 188, 82)),
            "leather": ((142, 92, 54), (206, 168, 86)),
            "fighter": ((176, 188, 206), (222, 184, 76)),
        }.get(acls, ((130, 140, 160), (210, 180, 90)))
        c_main, c_acc = color.rgb32(*pal[0]), color.rgb32(*pal[1])
        if aslot == "head":
            if acls == "caster":
                # Hood / Crown / Circlet silhouette
                _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.004), scale=(0.044, 0.032), color=c_main), bin_base)
                _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.012), scale=(0.052, 0.010), color=c_acc), bin_base + 1)
                _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.022), scale=(0.020, 0.012), color=c_acc), bin_base + 1)
            elif acls == "leather":
                _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.004), scale=(0.046, 0.034), color=c_main), bin_base)
                _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.010), scale=(0.052, 0.010), color=c_acc), bin_base + 1)
            else:
                # Steel Fighter Helm with visor slit
                _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.002), scale=(0.046, 0.046), color=c_main), bin_base)
                _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.004), scale=(0.034, 0.007), color=color.rgb32(22, 26, 36)), bin_base + 1)
                _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.024), scale=(0.010, 0.010), color=c_acc), bin_base + 1)
        elif aslot == "chest":
            _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.0), scale=(0.038, 0.050), color=c_main), bin_base)
            _ui_layer(Entity(parent=root, model="quad", position=(-0.024, 0.010), scale=(0.014, 0.026), color=c_main), bin_base)
            _ui_layer(Entity(parent=root, model="quad", position=(0.024, 0.010), scale=(0.014, 0.026), color=c_main), bin_base)
            _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.004), scale=(0.040, 0.008), color=c_acc), bin_base + 1)
        else:
            # Pants / Greaves twin-leg silhouette
            _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.018), scale=(0.044, 0.014), color=c_acc), bin_base + 1)
            _ui_layer(Entity(parent=root, model="quad", position=(-0.012, -0.006), scale=(0.017, 0.042), color=c_main), bin_base)
            _ui_layer(Entity(parent=root, model="quad", position=(0.012, -0.006), scale=(0.017, 0.042), color=c_main), bin_base)
    elif icon_key.startswith("shield_"):
        # Distinct 2D medieval shield icons (Forestman's stag shield, buckler, targe, rondache, kite, pavise, winged, heater)
        sh_kind = icon_key[len("shield_"):]
        if sh_kind == "forestman":
            # Greenwood heater shield with dark oak border & stylized brown stag
            _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.004), scale=(0.048, 0.052), color=color.rgb32(74, 46, 26)), bin_base)
            _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.022), scale=(0.028, 0.016), color=color.rgb32(74, 46, 26)), bin_base)
            _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.005), scale=(0.038, 0.042), color=color.rgb32(36, 118, 52)), bin_base + 1)
            _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.018), scale=(0.020, 0.012), color=color.rgb32(36, 118, 52)), bin_base + 1)
            # Stylized brown stag torso + neck + antlers
            _ui_layer(Entity(parent=root, model="quad", position=(-0.002, -0.004), scale=(0.018, 0.010), color=color.rgb32(132, 78, 38)), bin_base + 2)
            _ui_layer(Entity(parent=root, model="quad", position=(0.006, 0.006), scale=(0.007, 0.014), color=color.rgb32(132, 78, 38)), bin_base + 2)
            _ui_layer(Entity(parent=root, model="quad", position=(0.010, 0.013), scale=(0.010, 0.006), color=color.rgb32(132, 78, 38)), bin_base + 2)
            _ui_layer(Entity(parent=root, model="quad", position=(-0.008, -0.013), scale=(0.0045, 0.010), color=color.rgb32(132, 78, 38)), bin_base + 2)
            _ui_layer(Entity(parent=root, model="quad", position=(0.004, -0.013), scale=(0.0045, 0.010), color=color.rgb32(132, 78, 38)), bin_base + 2)
            _ui_layer(Entity(parent=root, model="quad", position=(0.004, 0.019), scale=(0.004, 0.010), rotation_z=22, color=color.rgb32(176, 114, 58)), bin_base + 3)
            _ui_layer(Entity(parent=root, model="quad", position=(0.010, 0.019), scale=(0.004, 0.009), rotation_z=-18, color=color.rgb32(176, 114, 58)), bin_base + 3)
        elif sh_kind in ("buckler", "targe", "rondache", "boss_round"):
            r_sz = 0.038 if sh_kind == "buckler" else 0.048
            c_rim = color.rgb32(104, 114, 130) if sh_kind in ("buckler", "rondache") else color.rgb32(92, 58, 32)
            c_face = color.rgb32(168, 182, 204) if sh_kind in ("buckler", "rondache") else color.rgb32(142, 94, 52)
            _ui_layer(Entity(parent=root, model="circle", position=(0.0, 0.0), scale=(r_sz, r_sz), color=c_rim), bin_base)
            _ui_layer(Entity(parent=root, model="circle", position=(0.0, 0.0), scale=(r_sz - 0.008, r_sz - 0.008), color=c_face), bin_base + 1)
            _ui_layer(Entity(parent=root, model="circle", position=(0.0, 0.0), scale=(0.013, 0.013), color=color.rgb32(236, 196, 78)), bin_base + 2)
        elif sh_kind == "kite":
            _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.008), scale=(0.044, 0.042), color=color.rgb32(182, 192, 208)), bin_base)
            _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.016), scale=(0.028, 0.022), color=color.rgb32(182, 192, 208)), bin_base)
            _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.008), scale=(0.036, 0.034), color=color.rgb32(42, 82, 158)), bin_base + 1)
            _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.015), scale=(0.020, 0.018), color=color.rgb32(42, 82, 158)), bin_base + 1)
            _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.002), scale=(0.007, 0.038), color=color.rgb32(236, 196, 76)), bin_base + 2)
            _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.008), scale=(0.026, 0.007), color=color.rgb32(236, 196, 76)), bin_base + 3)
        elif sh_kind == "pavise":
            _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.0), scale=(0.044, 0.060), color=color.rgb32(156, 164, 178)), bin_base)
            _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.0), scale=(0.036, 0.052), color=color.rgb32(138, 44, 42)), bin_base + 1)
            _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.0), scale=(0.009, 0.054), color=color.rgb32(228, 214, 178)), bin_base + 2)
        elif sh_kind == "winged":
            _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.004), scale=(0.044, 0.046), color=color.rgb32(218, 178, 68)), bin_base)
            _ui_layer(Entity(parent=root, model="quad", position=(0.010, 0.018), scale=(0.024, 0.020), color=color.rgb32(218, 178, 68)), bin_base)
            _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.004), scale=(0.036, 0.038), color=color.rgb32(158, 38, 46)), bin_base + 1)
            _ui_layer(Entity(parent=root, model="quad", position=(0.009, 0.016), scale=(0.018, 0.016), color=color.rgb32(158, 38, 46)), bin_base + 1)
            _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.0), scale=(0.012, 0.024), rotation_z=-24, color=color.rgb32(242, 232, 204)), bin_base + 2)
        else:
            # Heater / Strapped shield
            _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.004), scale=(0.046, 0.048), color=color.rgb32(172, 182, 198)), bin_base)
            _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.020), scale=(0.026, 0.016), color=color.rgb32(172, 182, 198)), bin_base)
            _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.005), scale=(0.036, 0.038), color=color.rgb32(48, 92, 168)), bin_base + 1)
            _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.017), scale=(0.018, 0.012), color=color.rgb32(48, 92, 168)), bin_base + 1)
            _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.002), scale=(0.014, 0.014), rotation_z=45, color=color.rgb32(238, 196, 76)), bin_base + 2)
    elif icon_key == "trinket_necklace":
        # Golden chain loop + glowing sapphire/gold amulet pendant
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.016), scale=(0.036, 0.006), color=color.rgb32(236, 194, 78)), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.016, 0.004), scale=(0.006, 0.026), color=color.rgb32(236, 194, 78)), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(0.016, 0.004), scale=(0.006, 0.026), color=color.rgb32(236, 194, 78)), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.014), scale=(0.024, 0.024), rotation_z=45, color=color.rgb32(242, 198, 72)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.014), scale=(0.014, 0.014), rotation_z=45, color=color.rgb32(68, 178, 224)), bin_base + 2)
    elif icon_key == "trinket_charm":
        # Lucky pocket charm / talisman pouch with bright magenta-gold seal
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.004), scale=(0.034, 0.038), color=color.rgb32(198, 62, 128)), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.018), scale=(0.022, 0.010), color=color.rgb32(242, 198, 72)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.004), scale=(0.016, 0.016), rotation_z=45, color=color.rgb32(252, 222, 92)), bin_base + 2)
    elif icon_key == "trinket_pet_piglet":
        # Pink piglet figurine with black ears, eye patch and hooves
        pink = color.rgb32(244, 168, 184)
        blk = color.rgb32(28, 24, 30)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.004), scale=(0.040, 0.022), color=pink), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.004, 0.0), scale=(0.016, 0.022), color=blk), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(0.022, 0.006), scale=(0.018, 0.020), color=pink), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(0.030, 0.003), scale=(0.008, 0.009), color=color.rgb32(226, 132, 156)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(0.018, 0.017), scale=(0.008, 0.010), color=blk), bin_base + 1)
        for lx in (-0.014, 0.012):
            _ui_layer(Entity(parent=root, model="quad", position=(lx, -0.017), scale=(0.008, 0.012), color=blk), bin_base)
    elif icon_key in ("trinket_pet_dragon", "trinket_pet_whelp"):
        # Winged familiar with spread wings: scarlet with a cream belly, or azure with silver
        whelp = icon_key == "trinket_pet_whelp"
        red = color.rgb32(44, 104, 214) if whelp else color.rgb32(206, 40, 46)
        wing = color.rgb32(26, 60, 142) if whelp else color.rgb32(150, 24, 36)
        belly = color.rgb32(206, 216, 232) if whelp else color.rgb32(246, 196, 112)
        eye = color.rgb32(168, 244, 255) if whelp else color.rgb32(255, 224, 70)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.020, 0.010), scale=(0.022, 0.016), rotation_z=24, color=wing), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(0.020, 0.010), scale=(0.022, 0.016), rotation_z=-24, color=wing), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.0), scale=(0.022, 0.030), color=red), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.004), scale=(0.012, 0.018), color=belly), bin_base + 2)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.020), scale=(0.018, 0.014), color=red), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.004, 0.022), scale=(0.004, 0.004), color=eye), bin_base + 2)
        _ui_layer(Entity(parent=root, model="quad", position=(0.004, 0.022), scale=(0.004, 0.004), color=eye), bin_base + 2)
        if whelp:  # silver horns and wing tips
            for sx in (-1.0, 1.0):
                _ui_layer(Entity(parent=root, model="quad", position=(sx * 0.007, 0.030), scale=(0.004, 0.009), rotation_z=sx * 18, color=belly), bin_base + 2)
                _ui_layer(Entity(parent=root, model="quad", position=(sx * 0.030, 0.016), scale=(0.007, 0.007), rotation_z=45, color=belly), bin_base + 1)
    elif icon_key == "trinket_pet_chick":
        # Brass bell on a scarlet ribbon
        gold = color.rgb32(240, 196, 70)
        red = color.rgb32(214, 48, 56)
        for sx in (-1.0, 1.0):
            _ui_layer(Entity(parent=root, model="quad", position=(sx * 0.010, 0.022), scale=(0.022, 0.008), rotation_z=sx * 28, color=red), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.016), scale=(0.010, 0.010), color=red), bin_base + 2)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.002), scale=(0.024, 0.022), color=gold), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.011), scale=(0.038, 0.009), color=gold), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.020), scale=(0.010, 0.010), rotation_z=45, color=color.rgb32(176, 132, 40)), bin_base)
    elif icon_key == "trinket_pet_owlet":
        # Midnight quill with a parchment shaft and ink-black tip
        for i, (w, c) in enumerate(((0.020, (48, 56, 112)), (0.024, (62, 72, 138)), (0.018, (48, 56, 112)))):
            _ui_layer(Entity(parent=root, model="quad", position=(-0.008 + i * 0.011, -0.004 + i * 0.011), scale=(w, w), rotation_z=45, color=color.rgb32(*c)), bin_base + i)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.002, -0.001), scale=(0.004, 0.058), rotation_z=45, color=color.rgb32(232, 218, 182)), bin_base + 3)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.022, -0.021), scale=(0.008, 0.008), rotation_z=45, color=color.rgb32(18, 18, 30)), bin_base + 4)
    elif icon_key == "trinket_pet_wyrdling":
        # Glowing green wyrdstone shard with orbiting pebbles
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.010), scale=(0.022, 0.022), rotation_z=45, color=color.rgb32(196, 255, 140)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.004), scale=(0.022, 0.030), color=color.rgb32(64, 196, 112)), bin_base + 2)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.019), scale=(0.015, 0.015), rotation_z=45, color=color.rgb32(26, 96, 76)), bin_base)
        for x, y in ((-0.024, 0.008), (0.024, -0.006), (0.018, 0.022)):
            _ui_layer(Entity(parent=root, model="quad", position=(x, y), scale=(0.009, 0.009), rotation_z=30, color=color.rgb32(120, 110, 136)), bin_base + 1)
    elif icon_key == "trinket_instrument":
        # Golden bardic lyre silhouette (soundbox base, twin arms, crossbar, gleaming strings)
        wood = color.rgb32(188, 132, 62)
        gold = color.rgb32(246, 208, 86)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.016), scale=(0.034, 0.016), color=wood), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.014, 0.002), scale=(0.006, 0.030), color=wood), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(0.014, 0.002), scale=(0.006, 0.030), color=wood), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.016), scale=(0.034, 0.006), color=gold), bin_base + 1)
        for sx in (-0.006, 0.0, 0.006):
            _ui_layer(Entity(parent=root, model="quad", position=(sx, 0.001), scale=(0.0022, 0.028), color=gold), bin_base + 2)
    elif icon_key in ("archmage_stop", "analog_clock"):
        # Tiny white-and-black analog clock block with 12/3/6/9 numbers and two frozen hands
        clk_blk = color.rgb32(18, 20, 26)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.0), scale=(0.056, 0.056), color=clk_blk), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.031), scale=(0.014, 0.007), color=clk_blk), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.0), scale=(0.046, 0.046), color=color.rgb32(250, 252, 255)), bin_base + 1)
        for num_txt, nx, ny in (("12", 0.0, 0.016), ("3", 0.0165, 0.0), ("6", 0.0, -0.016), ("9", -0.0165, 0.0)):
            _ui_layer(
                Text(parent=root, text=num_txt, origin=(0, 0), position=(nx, ny), scale=0.33, color=clk_blk, use_tags=False),
                bin_base + 2,
            )
        _ui_layer(Entity(parent=root, model="quad", position=(-0.005, 0.003), scale=(0.012, 0.0032), rotation_z=-30.0, color=clk_blk), bin_base + 3)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0065, 0.0038), scale=(0.017, 0.0024), rotation_z=30.0, color=clk_blk), bin_base + 3)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.0), scale=(0.0045, 0.0045), color=clk_blk), bin_base + 4)
    elif icon_key == "ingredient_fish":
        # Silver fish: oval body, forked tail, dark eye, bright belly stripe
        _ui_layer(Entity(parent=root, model="circle", position=(-0.004, 0.0), scale=(0.050, 0.030), color=color.rgb32(120, 164, 200)), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(0.030, 0.0), scale=(0.016, 0.016), rotation_z=45, color=color.rgb32(92, 132, 172)), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.004, -0.004), scale=(0.040, 0.008), color=color.rgb32(226, 238, 248)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.020, 0.005), scale=(0.006, 0.006), color=color.rgb32(24, 30, 44)), bin_base + 2)
    elif icon_key == "ingredient_herb":
        # Green sprig: curved stem with paired leaves
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.002), scale=(0.006, 0.050), color=color.rgb32(64, 132, 70)), bin_base)
        for ly, lx, rz in ((0.014, -0.012, 40), (0.014, 0.012, -40), (-0.004, -0.012, 40), (-0.004, 0.012, -40)):
            _ui_layer(Entity(parent=root, model="circle", position=(lx, ly), scale=(0.020, 0.010), rotation_z=rz, color=color.rgb32(108, 200, 104)), bin_base + 1)
    elif icon_key in ("dish", "dish_masterwork"):
        gold = icon_key == "dish_masterwork"
        # Wooden stew bowl brimming with broth, fish chunk & herb garnish (gilded rim for Masterwork)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.012), scale=(0.050, 0.024), color=color.rgb32(132, 88, 52)), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.028), scale=(0.030, 0.008), color=color.rgb32(100, 64, 38)), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.002), scale=(0.058, 0.007), color=color.rgb32(250, 208, 84) if gold else color.rgb32(176, 124, 74)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.008), scale=(0.046, 0.009), color=color.rgb32(222, 150, 70)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.010, 0.010), scale=(0.014, 0.006), color=color.rgb32(240, 214, 190)), bin_base + 2)
        _ui_layer(Entity(parent=root, model="quad", position=(0.012, 0.011), scale=(0.010, 0.005), rotation_z=20, color=color.rgb32(96, 188, 92)), bin_base + 2)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.008, 0.026), scale=(0.005, 0.016), color=color.rgb32(255, 236, 160) if gold else color.rgb32(220, 226, 236)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(0.010, 0.022), scale=(0.005, 0.012), color=color.rgb32(255, 236, 160) if gold else color.rgb32(220, 226, 236)), bin_base + 1)
    elif icon_key == "healing_potion" or icon_key.endswith("_potion"):
        # Round ruby-red glass potion vial with brass neck collar, flared stopper & top ring
        _ui_layer(Entity(parent=root, model="circle", position=(0.0, -0.009), scale=(0.044, 0.044), color=color.rgb32(214, 228, 240)), bin_base)
        _ui_layer(Entity(parent=root, model="circle", position=(0.0, -0.011), scale=(0.038, 0.038), color=color.rgb32(196, 28, 34)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.009, -0.003), scale=(0.008, 0.014), rotation_z=22, color=color.rgb32(255, 168, 168)), bin_base + 2)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.016), scale=(0.014, 0.014), color=color.rgb32(196, 152, 62)), bin_base + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.024), scale=(0.020, 0.006), color=color.rgb32(226, 184, 78)), bin_base + 2)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.030), scale=(0.011, 0.008), color=color.rgb32(214, 170, 70)), bin_base + 2)
    else:
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.0), scale=(0.036, 0.036), rotation_z=45, color=color.rgb32(236, 188, 72)), bin_base)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.0), scale=(0.020, 0.020), rotation_z=45, color=color.rgb32(255, 232, 138)), bin_base + 1)
    _fit_icon_art_to_slot(root)
    return outer


class InventoryUI:
    """5x5 (25-slot) RPG Inventory overlay supporting both click-move/swap and drag-and-drop."""

    _COLS: int = 5
    _ROWS: int = 5
    _PANEL_POS: tuple[float, float] = (0.44, 0.02)
    _PANEL_W: float = 0.56
    _PANEL_H: float = 0.76
    _SLOT_SZ: float = 0.088
    _SLOT_STEP: float = 0.100
    _TOOLTIP_DELAY_S: float = 1.0

    def __init__(
        self,
        inventory: Inventory,
        currency: Currency | None = None,
        on_changed: Callable[[], None] | None = None,
        on_equip: Callable[[int, str], None] | None = None,
        on_consume: Callable[[int], None] | None = None,
        on_use_charge: Callable[[int], None] | None = None,
        on_drop_outside: Callable[[int, tuple[float, float]], bool] | None = None,
        on_double_click_override: Callable[[int], bool] | None = None,
        on_spend_stat_point: Callable[[str], None] | None = None,
    ) -> None:
        self.inventory: Inventory = inventory
        # Gear shown on the Equipment page leaves the grid (the E-badge / green-outline code remains for other equipped items).
        self.inventory.set_paper_doll(True)
        self.currency: Currency = currency if currency is not None else Currency()
        self._on_changed = on_changed
        self._on_equip = on_equip
        self._on_consume = on_consume
        self._on_use_charge = on_use_charge
        self.on_right_click_transfer: Callable[[int], bool] | None = None
        self.on_read_item: Callable[[int], bool] | None = None  # letters and notes; True if it opened
        self.on_use_pet: Callable[[int], bool] | None = None  # click-to-summon cosmetic familiar charms
        self.on_shift_click_slot: Callable[[int], bool] | None = None
        self.on_split_cancel: Callable[[], None] | None = None
        self.pending_split: PendingSplit | None = None
        self._on_drop_outside = on_drop_outside
        self._on_double_click_override = on_double_click_override
        self._on_spend_stat_point = on_spend_stat_point
        self.is_open: bool = False
        self._tabs_locked: bool = False
        self.selected_slot: int | None = None
        self._drag_src: int | None = None
        self._drag_started: bool = False
        self._was_mouse_left: bool = False
        self._last_click_slot: int | None = None
        self._last_click_time: float = 0.0
        self._last_dbl_time: float = 0.0
        self._input_driven: bool = False
        self._hovered_slot: int | None = None
        self._hover_timer_slot: int | None = None
        self._hover_timer: float = 0.0
        self._last_info_str: str = ""
        self.panel_locked: bool = True
        self._dragging_panel: bool = False
        self._panel_drag_offset: tuple[float, float] = (0.0, 0.0)
        self.on_open_chronicle: Callable[[], None] | None = None
        self._tab: str = "inventory"
        self.quest_log = None  # core.quests.QuestLog (assigned by the game)
        self._player_effects = None
        self._last_stats_args: tuple | None = None
        self._quest_errand_cb: Callable[[], None] | None = None
        self._quest_errand_state: tuple[bool, bool, str] | None = None
        self._rent_errand_cb: Callable[[], None] | None = None
        self._rent_errand_state: tuple[bool, bool, str] = (False, False, "")
        self._built: bool = False

        px, py = self._PANEL_POS
        self.root = Entity(parent=camera.ui, position=(px, py), enabled=False)

    @property
    def equipment_page(self) -> EquipmentPage:
        self._ensure_built()
        return self._equipment_page

    @property
    def stats_page(self) -> StatsPage:
        self._ensure_built()
        return self._stats_page

    @property
    def quest_page(self) -> QuestLogPage:
        self._ensure_built()
        return self._quest_page

    @property
    def tab_strip(self) -> CharacterTabStrip:
        self._ensure_built()
        return self._tab_strip

    def set_quest_errand_callback(self, cb: Callable[[], None] | None) -> None:
        """Register the mercenary errand button callback without eagerly building the UI."""
        self._quest_errand_cb = cb
        if self._built:
            self._quest_page.on_errand = cb

    def set_quest_errand_state(self, *, visible: bool, enabled: bool, label: str) -> None:
        """Update the mercenary errand button state without forcing eager UI construction."""
        self._quest_errand_state = (visible, enabled, label)
        if self._built:
            self._quest_page.set_errand(visible=visible, enabled=enabled, label=label)

    def set_rent_errand_callback(self, cb: Callable[[], None] | None) -> None:
        self._rent_errand_cb = cb
        if self._built:
            self._quest_page.on_rent_errand = cb

    def set_rent_errand_state(self, *, visible: bool, enabled: bool, label: str) -> None:
        self._rent_errand_state = (visible, enabled, label)
        if self._built:
            self._quest_page.set_rent_errand(visible=visible, enabled=enabled, label=label)

    def _ensure_built(self) -> None:
        """Lazily construct the Inventory/Equipment/Stats/Quest UI tree on first open."""
        if self._built:
            return
        self._built = True

        # Glowing gold unlock border (visible only when Move: ON) + bronze frame + dark RPG slate backing
        self._unlock_frame = _ui_layer(
            Entity(
                parent=self.root,
                model="quad",
                position=(0.0, 0.0),
                scale=(self._PANEL_W + 0.024, self._PANEL_H + 0.024),
                color=T.rgba(T.TRIM_GOLD, 235),
                enabled=False,
            ),
            47,
        )
        _ui_layer(Entity(parent=self.root, model="quad", position=(0.0, 0.0), scale=(self._PANEL_W + 0.014, self._PANEL_H + 0.014), color=T.rgba(T.LEATHER_DEEP, 250)), 48)
        _ui_layer(Entity(parent=self.root, model="quad", position=(0.0, 0.0), scale=(self._PANEL_W + 0.004, self._PANEL_H + 0.004), color=T.rgba(T.TRIM_BRONZE, 250)), 48)
        _ui_layer(Entity(parent=self.root, model="quad", position=(0.0, 0.0), scale=(self._PANEL_W, self._PANEL_H), color=T.rgba(T.TAN_PAGE, 252)), 49)

        # Header
        self._title = _ui_layer(
            Text(
                parent=self.root,
                text="INVENTORY  (0/25)",
                position=(-self._PANEL_W * 0.5 + 0.03, self._PANEL_H * 0.5 - 0.032),
                scale=0.80,
                color=T.rgb(T.GOLD_TEXT),
                use_tags=False,
            ),
            55,
        )
        # Clickable Padlock toggle icon in top-right corner of the Inventory header
        self._lock_pos: tuple[float, float] = (self._PANEL_W * 0.5 - 0.068, self._PANEL_H * 0.5 - 0.044)
        self._close_btn = CloseToggleButton(
            parent=self.root,
            position=(self._PANEL_W * 0.5 - 0.036, self._PANEL_H * 0.5 - 0.044),
            on_click=self.close,
            size=0.026,
            base_order=54,
        )
        self._lock_size: tuple[float, float] = (0.028, 0.028)
        self._lock_btn = PadlockToggleButton(
            parent=self.root,
            position=self._lock_pos,
            on_click=self.toggle_lock,
            size=0.026,
            base_order=54,
            locked=True,
        )
        # Character-management pages (tabs): Inventory (this grid), Equipment, Character Stats, Quest Log
        self._inv_page = Entity(parent=self.root)
        self._equipment_page = EquipmentPage(self.root)
        self._stats_page = StatsPage(self.root)
        self._stats_page.effects = self._player_effects
        self._quest_page = QuestLogPage(self.root)
        if self._quest_errand_cb is not None:
            self._quest_page.on_errand = self._quest_errand_cb
        if self._quest_errand_state is not None:
            vis, ok, lbl = self._quest_errand_state
            self._quest_page.set_errand(visible=vis, enabled=ok, label=lbl)
        self._quest_page.on_rent_errand = self._rent_errand_cb
        vis, ok, lbl = self._rent_errand_state
        self._quest_page.set_rent_errand(visible=vis, enabled=ok, label=lbl)
        self._tab_strip = CharacterTabStrip(self.root, self._PANEL_W, self._PANEL_H)
        self._pages: dict[str, Entity] = {
            "inventory": self._inv_page,
            "equipment": self._equipment_page.root,
            "stats": self._stats_page.root,
            "quests": self._quest_page.root,
        }

        # 5x5 slot grid
        self._slot_centers: list[tuple[float, float]] = []
        self._slot_borders: list[Entity] = []
        self._slot_equip_frames: list[Entity] = []
        self._slot_bgs: list[Entity] = []
        self._slot_icons: list[Entity | None] = [None] * (self._COLS * self._ROWS)
        self._slot_unmet: list[bool] = [False] * (self._COLS * self._ROWS)
        self._slot_qty_texts: list[Text] = []
        self._slot_equip_badges: list[Text] = []

        grid_top_y = 0.254
        grid_left_x = -((self._COLS - 1) * 0.5) * self._SLOT_STEP
        for idx in range(self._COLS * self._ROWS):
            r = idx // self._COLS
            c = idx % self._COLS
            sx = grid_left_x + c * self._SLOT_STEP
            sy = grid_top_y - r * self._SLOT_STEP
            self._slot_centers.append((sx, sy))

            border = _ui_layer(
                Entity(
                    parent=self._inv_page,
                    model="quad",
                    position=(sx, sy),
                    scale=(self._SLOT_SZ + 0.008, self._SLOT_SZ + 0.008),
                    color=T.rgba(T.SLOT_BORDER, 235),
                ),
                51,
            )
            eq_frame = _ui_layer(
                Entity(
                    parent=self._inv_page,
                    model="quad",
                    position=(sx, sy),
                    scale=(self._SLOT_SZ + 0.011, self._SLOT_SZ + 0.011),
                    color=color.rgba32(94, 232, 142, 245),
                    enabled=False,
                ),
                51,
            )
            bg = _ui_layer(
                Entity(
                    parent=self._inv_page,
                    model="quad",
                    position=(sx, sy),
                    scale=(self._SLOT_SZ, self._SLOT_SZ),
                    color=T.rgba(T.SLOT_BG, 245),
                ),
                52,
            )
            qty = _ui_layer(
                Text(
                    parent=self._inv_page,
                    text="",
                    origin=(1, -1),
                    position=(sx + self._SLOT_SZ * 0.44, sy - self._SLOT_SZ * 0.44),
                    scale=0.54,
                    color=T.rgb(T.QTY_TEXT),
                    use_tags=False,
                ),
                62,
            )
            eq_badge = _ui_layer(
                Text(
                    parent=self._inv_page,
                    text="E",
                    origin=(-0.5, 0.5),
                    position=(sx - self._SLOT_SZ * 0.42, sy + self._SLOT_SZ * 0.42),
                    scale=0.50,
                    color=color.rgb32(118, 250, 162),
                    use_tags=False,
                    enabled=False,
                ),
                63,
            )
            self._slot_borders.append(border)
            self._slot_equip_frames.append(eq_frame)
            self._slot_bgs.append(bg)
            self._slot_qty_texts.append(qty)
            self._slot_equip_badges.append(eq_badge)

        # Item Inspector footer box
        _ui_layer(Entity(parent=self._inv_page, model="quad", position=(0.0, -0.236), scale=(self._PANEL_W - 0.044, 0.072), color=T.rgba(T.TAN_PANEL, 245)), 51)
        self._info_title = _ui_layer(
            Text(
                parent=self._inv_page,
                text="",
                position=(-self._PANEL_W * 0.5 + 0.036, -0.212),
                scale=0.64,
                color=T.rgb(T.GOLD_TEXT),
                use_tags=False,
            ),
            56,
        )
        self._info_desc = _ui_layer(
            Text(
                parent=self._inv_page,
                text="Click/drag to move  |  Double-click equip  |  Right-click charges",
                position=(-self._PANEL_W * 0.5 + 0.036, -0.240),
                scale=0.52,
                color=T.rgb(T.CREAM_DIM),
                use_tags=False,
            ),
            56,
        )

        # Currency Pouch Bar (Platinum / Gold / Silver / Copper — takes 0 inventory slots!)
        bar_y = -0.334
        _ui_layer(Entity(parent=self._inv_page, model="quad", position=(0.0, bar_y), scale=(self._PANEL_W - 0.044, 0.048), color=T.rgba(T.TAN_PANEL, 245)), 51)
        self._currency_texts: dict[str, Text] = {}
        coin_specs = (
            ("platinum", -0.205, (186, 240, 255), "p"),
            ("gold",     -0.075, (252, 206, 56),  "g"),
            ("silver",    0.055, (212, 224, 238), "s"),
            ("copper",    0.185, (226, 132, 68),  "c"),
        )
        for key, cx, rgb, suffix in coin_specs:
            # Shiny coin dot + bright inner glint
            _ui_layer(Entity(parent=self._inv_page, model="quad", position=(cx - 0.022, bar_y), scale=(0.017, 0.017), color=color.rgb32(*rgb)), 54)
            _ui_layer(Entity(parent=self._inv_page, model="quad", position=(cx - 0.024, bar_y + 0.002), scale=(0.006, 0.006), color=color.rgb32(255, 255, 255)), 55)
            self._currency_texts[key] = _ui_layer(
                Text(
                    parent=self._inv_page,
                    text=f"0{suffix}",
                    origin=(-0.5, 0.0),
                    position=(cx - 0.006, bar_y),
                    scale=0.62,
                    color=color.rgb32(*rgb),
                    use_tags=False,
                ),
                56,
            )

        # Cursor ghost icon shown while dragging an item or placing a split stack
        self._ghost_root = Entity(parent=camera.ui, enabled=False)
        self._ghost_icon: Entity | None = None
        self._ghost_qty_txt = _ui_layer(
            Text(
                parent=self._ghost_root,
                text="",
                origin=(1, -1),
                position=(0.038, -0.038),
                scale=0.58,
                color=T.rgb(T.QTY_TEXT),
                use_tags=False,
            ),
            215,
        )
        # Keep the whole cursor ghost above every window (shop, merc, tooltips).
        self._ghost_root.setBin("fixed", 200)

        # Ephemeral floating RPG item tooltip pane (appears next to cursor on hover!)
        self._tip_w: float = 0.36
        self._tip_h: float = 0.20
        self._tip_root = Entity(parent=camera.ui, enabled=False)
        self._tip_border = _ui_layer(
            Entity(parent=self._tip_root, model="quad", position=(0.0, 0.0), scale=(self._tip_w + 0.010, self._tip_h + 0.010), color=T.rgba(T.TRIM_GOLD, 240)),
            74,
        )
        self._tip_bg = _ui_layer(
            Entity(parent=self._tip_root, model="quad", position=(0.0, 0.0), scale=(self._tip_w, self._tip_h), color=T.rgba(T.TIP_BG, 250)),
            75,
        )
        self._tip_title = _ui_layer(
            Text(parent=self._tip_root, text="", position=(-self._tip_w * 0.5 + 0.018, self._tip_h * 0.5 - 0.018), scale=0.68, color=T.rgb(T.GOLD_TEXT), use_tags=False),
            76,
        )
        self._tip_cat = _ui_layer(
            Text(parent=self._tip_root, text="", position=(-self._tip_w * 0.5 + 0.018, self._tip_h * 0.5 - 0.044), scale=0.52, color=T.rgb(T.CREAM_DIM), use_tags=False),
            76,
        )
        self._tip_body = _ui_layer(
            Text(parent=self._tip_root, text="", position=(-self._tip_w * 0.5 + 0.018, self._tip_h * 0.5 - 0.072), scale=0.54, color=T.rgb(T.CREAM), use_tags=False),
            76,
        )
        self._tip_body_red = make_unmet_overlay(self._tip_body, 76)
        self._last_tip_key: str = ""

        # Companion Ctrl-Compare tooltip pane (shows currently equipped item for the hovered slot)
        self._cmp_w: float = 0.36
        self._cmp_h: float = 0.22
        self._cmp_root = Entity(parent=camera.ui, enabled=False)
        self._cmp_border = _ui_layer(
            Entity(parent=self._cmp_root, model="quad", position=(0.0, 0.0), scale=(self._cmp_w + 0.010, self._cmp_h + 0.010), color=T.rgba(T.TRIM_BRONZE, 240)),
            74,
        )
        self._cmp_bg = _ui_layer(
            Entity(parent=self._cmp_root, model="quad", position=(0.0, 0.0), scale=(self._cmp_w, self._cmp_h), color=T.rgba(T.TIP_BG, 250)),
            75,
        )
        self._cmp_tag = _ui_layer(
            Text(parent=self._cmp_root, text="CURRENTLY EQUIPPED", position=(-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.014), scale=0.46, color=color.rgb32(142, 224, 178), use_tags=False),
            76,
        )
        self._cmp_title = _ui_layer(
            Text(parent=self._cmp_root, text="", position=(-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.036), scale=0.66, color=T.rgb(T.GOLD_TEXT), use_tags=False),
            76,
        )
        self._cmp_cat = _ui_layer(
            Text(parent=self._cmp_root, text="", position=(-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.062), scale=0.50, color=T.rgb(T.CREAM_DIM), use_tags=False),
            76,
        )
        self._cmp_body = _ui_layer(
            Text(parent=self._cmp_root, text="", position=(-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.090), scale=0.54, color=T.rgb(T.CREAM), use_tags=False),
            76,
        )
        self._last_cmp_key: str = ""
        if self._tabs_locked:
            self._tab_strip.set_visible(False)
        if self._last_stats_args is not None:
            self._stats_page.refresh_stats(*self._last_stats_args)

    def open(self) -> None:
        self._ensure_built()
        self.is_open = True
        self.root.enabled = True
        self.selected_slot = None
        self._drag_src = None
        self._drag_started = False
        self._was_mouse_left = bool(mouse.left)
        self._clear_ghost()
        self._apply_tab()
        self.refresh()

    def close(self) -> None:
        self.is_open = False
        self.root.enabled = False
        self.selected_slot = None
        self._drag_src = None
        self._drag_started = False
        if not self._built:
            return
        self._tip_root.enabled = False
        self._cmp_root.enabled = False
        self.quest_page.close_detail()
        if self.pending_split is not None and self.on_split_cancel is not None:
            self.on_split_cancel()
        else:
            self.pending_split = None
            self._clear_ghost()

    def toggle(self) -> bool:
        if self.is_open:
            self.close()
        else:
            self.open()
        return self.is_open

    def is_pointer_over(self) -> bool:
        if not self.is_open:
            return False
        mx, my = float(mouse.x) - float(self.root.x), float(mouse.y) - float(self.root.y)
        if self.tab_strip.contains(mx, my):
            return True
        return abs(mx) <= self._PANEL_W * 0.5 + 0.01 and abs(my) <= self._PANEL_H * 0.5 + 0.01

    # -- character-management tabs ----------------------------------------------------------
    @property
    def current_tab(self) -> str:
        return self._tab

    def set_tab(self, name: str) -> bool:
        """Switch to `inventory` | `equipment` | `stats` | `quests`. Returns False if unknown or tabs are locked."""
        if name not in ("inventory", "equipment", "stats", "quests"):
            return False
        if self._tabs_locked and name != "inventory":
            return False
        if name == self._tab:
            return True
        self._tab = name
        if not self._built:
            return True
        self.selected_slot = None
        self._drag_src = None
        self._drag_started = False
        self._hovered_slot = None
        self.quest_page.close_detail()
        if self.pending_split is not None and self.on_split_cancel is not None:
            self.on_split_cancel()
        else:
            self._clear_ghost()
        self._apply_tab()
        self.refresh()
        return True

    @property
    def has_tabs(self) -> bool:
        """True while the window is open with its tab strip available."""
        return self.is_open and not self._tabs_locked

    def cycle_tab(self) -> None:
        order = [key for key, _label, _rgb in TAB_DEFS if key != CHRONICLE_KEY]
        self.set_tab(order[(order.index(self._tab) + 1) % len(order)])

    def set_tabs_locked(self, locked: bool) -> None:
        """Hide the tab strip and force the Inventory page (used for side-by-side shop / mercenary trading)."""
        self._tabs_locked = bool(locked)
        if not self._built:
            if self._tabs_locked:
                self._tab = "inventory"
            return
        self.tab_strip.set_visible(not self._tabs_locked)
        if self._tabs_locked and self._tab != "inventory":
            self.set_tab("inventory")

    def _apply_tab(self) -> None:
        for key, page in self._pages.items():
            page.enabled = key == self._tab
        self.tab_strip.set_active(self._tab)
        self._tip_root.enabled = False
        self._cmp_root.enabled = False

    def _handle_tab_input(self, key: str) -> bool:
        """Process clicks on the tab strip and non-inventory pages. Returns True if consumed."""
        mx, my = float(mouse.x) - float(self.root.x), float(mouse.y) - float(self.root.y)
        if key == "left mouse down":
            tab = self.tab_strip.tab_at(mx, my)
            if tab == CHRONICLE_KEY:  # action button, not a page
                if self.on_open_chronicle is not None:
                    self.on_open_chronicle()
                return True
            if tab is not None:
                self.set_tab(tab)
                return True
            if self._tab == "stats":
                stat_key = self.stats_page.plus_button_at(mx, my)
                if stat_key is not None:
                    if self._on_spend_stat_point is not None:
                        self._on_spend_stat_point(stat_key)
                    return True
            if self._tab == "quests" and self.quest_page.handle_input(key, mx, my):
                return True
            return self.is_pointer_over()
        if key == "left mouse up":
            if self._tab == "quests" and self.quest_page.handle_input(key, mx, my):
                return True
            return self.is_pointer_over()
        if key in ("scroll up", "scroll down") and self._tab == "quests":
            if self.is_pointer_over():
                return self.quest_page.handle_input(key, mx, my)
            return False
        if key == "double click" and self._tab == "equipment":
            item = self.equipment_page.hovered_item()
            if item is not None:
                for idx, it in enumerate(self.inventory.active_bag.slots):
                    if it is item:
                        self._handle_slot_double_click(idx, from_equipment_page=True)
                        break
                return True
        return False

    def _visible_item(self, idx: int | None) -> InventoryItem | None:
        """Item shown in grid slot `idx` (None for empty slots and for gear living on the Equipment page)."""
        if idx is None:
            return None
        it = self.inventory.get_slot(idx)
        if it is not None and idx < self.inventory.visible_capacity and not is_paper_doll_item(it):
            return it
        return None

    def _slot_at_cursor(self) -> int | None:
        if self._tab != "inventory":
            return None
        mx = float(mouse.x) - float(self.root.x)
        my = float(mouse.y) - float(self.root.y)
        half = self._SLOT_SZ * 0.5 + 0.004
        for idx, (sx, sy) in enumerate(self._slot_centers):
            if abs(mx - sx) <= half and abs(my - sy) <= half:
                return idx
        return None

    def _clear_ghost(self) -> None:
        if self._ghost_icon is not None:
            destroy(self._ghost_icon)
            self._ghost_icon = None
        self._ghost_qty_txt.text = ""
        self._ghost_root.enabled = False

    def _set_ghost(self, icon_key: str, qty: int = 0, *, unmet: bool = False) -> None:
        self._clear_ghost()
        self._ghost_icon = _build_item_icon(self._ghost_root, icon_key, bin_base=205, unmet=unmet)
        self._ghost_qty_txt.text = str(qty) if qty > 0 else ""
        self._ghost_root.enabled = True

    def set_pending_split(self, pending: PendingSplit | None) -> None:
        """Show or clear a split stack currently held on the cursor awaiting placement."""
        self.pending_split = pending
        if pending is not None:
            self._ensure_built()
            self.selected_slot = None
            self._drag_src = None
            self._drag_started = False
            self._last_click_slot = None
            self._set_ghost(pending.icon_key, qty=pending.amount)
            self._ghost_root.position = (float(mouse.x), float(mouse.y))
        elif self._built and not self._drag_started:
            self._clear_ghost()
        if self.is_open and self._built:
            self._refresh_highlights()

    def refresh(self) -> None:
        """Rebuild slot icons, quantities, and header count from `self.inventory`."""
        self.inventory.normalize_equipment()
        if not self._built:
            return
        if self._tab == "inventory":
            self._title.text = f"INVENTORY  ({self.inventory.used_slots}/{self.inventory.visible_capacity})"
        else:
            self._title.text = {"equipment": "EQUIPMENT", "stats": "CHARACTER", "quests": "QUEST LOG"}[self._tab]
        self.equipment_page.refresh(self.inventory)
        self.quest_page.refresh(self.quest_log)
        owner_state = self.inventory.owner_level_and_stats()
        for idx in range(self._COLS * self._ROWS):
            if self._slot_icons[idx] is not None:
                destroy(self._slot_icons[idx])
                self._slot_icons[idx] = None
            item = self._visible_item(idx)
            if item is not None:
                sx, sy = self._slot_centers[idx]
                unmet = item_has_unmet_requirements(item, self.inventory, owner_state=owner_state)
                self._slot_unmet[idx] = unmet
                icon_ent = _build_item_icon(self._inv_page, item.icon_key, bin_base=58, unmet=unmet, item=item)
                icon_ent.position = (sx, sy)
                self._slot_icons[idx] = icon_ent
                self._slot_qty_texts[idx].text = str(item.quantity) if item.quantity > 1 else ""
                is_eq = bool(getattr(item, "equipped", False))
                self._slot_equip_frames[idx].enabled = is_eq
                self._slot_equip_badges[idx].enabled = is_eq
            else:
                self._slot_unmet[idx] = False
                self._slot_qty_texts[idx].text = ""
                self._slot_equip_frames[idx].enabled = False
                self._slot_equip_badges[idx].enabled = False
        self.refresh_currency()
        self._refresh_highlights()

    def refresh_currency(self) -> None:
        """Update the Platinum / Gold / Silver / Copper pouch readout."""
        if not self._built:
            return
        self._currency_texts["platinum"].text = f"{self.currency.platinum}p"
        self._currency_texts["gold"].text = f"{self.currency.gold}g"
        self._currency_texts["silver"].text = f"{self.currency.silver}s"
        self._currency_texts["copper"].text = f"{self.currency.copper}c"

    def refresh_stats(self, char_stats, profile=None) -> None:
        """Update the Character page level/XP bar, attribute / combat readouts, and stat buttons."""
        self._last_stats_args = (char_stats, profile)
        if not self._built:
            return
        self._stats_page.refresh_stats(char_stats, profile)

    @property
    def player_effects(self):
        return self._stats_page.effects if self._built else self._player_effects

    @player_effects.setter
    def player_effects(self, effects) -> None:
        self._player_effects = effects
        if self._built:
            self._stats_page.effects = effects

    def _update_hover_tooltip(self, dt: float = 0.0, cursor_pos: tuple[float, float] | None = None) -> None:
        """Show an ephemeral RPG tooltip pane ~1s after hovering an occupied slot."""
        show_item: InventoryItem | None = None
        raise_tooltip_layers_once(self)
        focus_key: object = None
        if self.is_open and self.panel_locked and not self._drag_started and self.pending_split is None:
            if self._tab == "inventory" and self._hovered_slot is not None:
                focus_key = self._hovered_slot
                show_item = self._visible_item(self._hovered_slot)
            elif self._tab == "equipment" and self.equipment_page.hovered_key is not None:
                focus_key = ("eq", self.equipment_page.hovered_key)
                show_item = self.equipment_page.hovered_item()

        if show_item is None:
            self._hover_timer_slot = None
            self._hover_timer = 0.0
            if self._tip_root.enabled:
                self._tip_root.enabled = False
            if self._cmp_root.enabled:
                self._cmp_root.enabled = False
            return

        if self._hover_timer_slot != focus_key:
            self._hover_timer_slot = focus_key
            self._hover_timer = 0.0
        else:
            self._hover_timer += max(0.0, dt)

        if self._hover_timer < self._TOOLTIP_DELAY_S:
            if self._tip_root.enabled:
                self._tip_root.enabled = False
            if self._cmp_root.enabled:
                self._cmp_root.enabled = False
            return

        # Format stats + value + wrapped description cleanly
        from assets.items import parse_item_rarity

        eq_item = self.inventory.get_equipped_for_item(show_item)
        ctrl_held = _is_ctrl_held()
        rar = parse_item_rarity(getattr(show_item, "rarity", "common"))
        lines = format_item_tooltip_lines(
            show_item,
            price_label="Value",
            compare_hint=(eq_item is not None and not ctrl_held),
            owner_inventory=self.inventory,
        )

        body_s = "\n".join(lines)
        sub_raw = getattr(show_item, "subtype", "")
        sub_lbl = f" > {sub_raw.replace('_', ' ').title()}" if sub_raw else ""
        eq_lbl = " · Equipped" if getattr(show_item, "equipped", False) else ""
        cat_s = f"{rar.label} · {show_item.category.replace('_', ' ').title()}{sub_lbl}{eq_lbl}"
        tip_key = f"{show_item.item_id}|{show_item.name}|{rar.id}|{cat_s}|{body_s}"
        if self._last_tip_key != tip_key:
            self._last_tip_key = tip_key
            self._tip_title.text = show_item.name
            self._tip_title.color = color.rgb32(*rar.color_rgb)
            self._tip_border.color = color.rgba32(*rar.color_rgb, 235)
            self._tip_cat.text = cat_s
            self._tip_body.text, self._tip_body_red.text = split_unmet_lines(lines)
            n_lines = max(2, len(lines))
            self._tip_w = compute_tooltip_width(self._tip_title, self._tip_cat, self._tip_body, self._tip_body_red)
            self._tip_h = max(0.15, 0.088 + n_lines * 0.024)
            self._tip_border.scale = (self._tip_w + 0.010, self._tip_h + 0.010)
            self._tip_bg.scale = (self._tip_w, self._tip_h)
            self._tip_title.position = (-self._tip_w * 0.5 + 0.018, self._tip_h * 0.5 - 0.018)
            self._tip_cat.position = (-self._tip_w * 0.5 + 0.018, self._tip_h * 0.5 - 0.044)
            self._tip_body.position = (-self._tip_w * 0.5 + 0.018, self._tip_h * 0.5 - 0.072)
            self._tip_body_red.position = self._tip_body.position

        mx, my = cursor_pos if cursor_pos is not None else (float(mouse.x), float(mouse.y))
        half_screen_w = float(getattr(window, "aspect_ratio", 16.0 / 9.0)) * 0.5
        # Prefer placing tooltip to the left of the cursor; flip right if near left screen edge
        tx = mx - self._tip_w * 0.5 - 0.026
        if tx - self._tip_w * 0.5 < -half_screen_w + 0.015:
            tx = mx + self._tip_w * 0.5 + 0.026
        ty = max(-0.5 + 0.06 + self._tip_h * 0.5, min(0.5 - 0.065 - self._tip_h * 0.5, my - 0.015))
        self._tip_root.position = (tx, ty)
        if not self._tip_root.enabled:
            self._tip_root.enabled = True

        # Optional Ctrl-Compare card showing currently equipped gear for this slot
        if eq_item is not None and ctrl_held:
            eq_rar = parse_item_rarity(getattr(eq_item, "rarity", "common"))
            eq_lines = format_item_tooltip_lines(eq_item, price_label="Value", compare_hint=False)
            eq_body = "\n".join(eq_lines)
            eq_sub = getattr(eq_item, "subtype", "")
            eq_sub_lbl = f" > {eq_sub.replace('_', ' ').title()}" if eq_sub else ""
            eq_cat = f"{eq_rar.label} · {eq_item.category.replace('_', ' ').title()}{eq_sub_lbl} · Equipped"
            cmp_key = f"{eq_item.item_id}|{eq_item.name}|{eq_rar.id}|{eq_cat}|{eq_body}"
            if self._last_cmp_key != cmp_key:
                self._last_cmp_key = cmp_key
                self._cmp_title.text = eq_item.name
                self._cmp_title.color = color.rgb32(*eq_rar.color_rgb)
                self._cmp_border.color = color.rgba32(*eq_rar.color_rgb, 235)
                self._cmp_cat.text = eq_cat
                self._cmp_body.text = eq_body
                n_eq = max(2, len(eq_lines))
                self._cmp_w = compute_tooltip_width(self._cmp_tag, self._cmp_title, self._cmp_cat, self._cmp_body)
                self._cmp_h = max(0.17, 0.106 + n_eq * 0.024)
                self._cmp_border.scale = (self._cmp_w + 0.010, self._cmp_h + 0.010)
                self._cmp_bg.scale = (self._cmp_w, self._cmp_h)
                self._cmp_tag.position = (-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.014)
                self._cmp_title.position = (-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.036)
                self._cmp_cat.position = (-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.062)
                self._cmp_body.position = (-self._cmp_w * 0.5 + 0.018, self._cmp_h * 0.5 - 0.090)

            # Place companion card beside primary tooltip (prefer left of primary; flip right if off-screen)
            cx = tx - self._tip_w * 0.5 - self._cmp_w * 0.5 - 0.018
            if cx - self._cmp_w * 0.5 < -half_screen_w + 0.015:
                cx = tx + self._tip_w * 0.5 + self._cmp_w * 0.5 + 0.018
            cy = ty + (self._tip_h - self._cmp_h) * 0.5
            cy = max(-0.5 + 0.06 + self._cmp_h * 0.5, min(0.5 - 0.065 - self._cmp_h * 0.5, cy))
            self._cmp_root.position = (cx, cy)
            if not self._cmp_root.enabled:
                self._cmp_root.enabled = True
        elif self._cmp_root.enabled:
            self._cmp_root.enabled = False

    def _refresh_highlights(self) -> None:
        from assets.items import ItemRarity, parse_item_rarity

        for idx in range(self._COLS * self._ROWS):
            is_split_src = (
                self.pending_split is not None
                and self.pending_split.source_inv is self.inventory
                and idx == self.pending_split.source_slot
            )
            is_sel = idx == self.selected_slot or is_split_src or (self._drag_started and idx == self._drag_src)
            is_hov = idx == self._hovered_slot
            slot_item = self._visible_item(idx)
            has_item = slot_item is not None
            is_unmet = has_item and self._slot_unmet[idx]
            rar = parse_item_rarity(getattr(slot_item, "rarity", "common")) if has_item else ItemRarity.COMMON
            has_rar_outline = has_item and rar > ItemRarity.COMMON
            if is_sel:
                self._slot_borders[idx].color = T.rgba(T.TRIM_GOLD, 255)
                self._slot_bgs[idx].color = color.rgba32(*(UNMET_SLOT_BG_SEL_RGBA if is_unmet else (120, 90, 48, 250)))
            elif is_hov:
                if has_rar_outline:
                    self._slot_borders[idx].color = color.rgba32(*rar.color_rgb, 255)
                else:
                    self._slot_borders[idx].color = T.rgba((236, 200, 120), 245)
                self._slot_bgs[idx].color = color.rgba32(*(UNMET_SLOT_BG_HOVER_RGBA if is_unmet else (98, 72, 48, 250)))
            elif has_item:
                if has_rar_outline:
                    self._slot_borders[idx].color = color.rgba32(*rar.color_rgb, 238)
                else:
                    self._slot_borders[idx].color = T.rgba(T.TRIM_BRONZE, 240)
                self._slot_bgs[idx].color = color.rgba32(*UNMET_SLOT_BG_RGBA) if is_unmet else T.rgba(T.SLOT_BG, 248)
            else:
                self._slot_borders[idx].color = T.rgba(T.SLOT_BORDER, 215)
                self._slot_bgs[idx].color = color.rgba32(64, 46, 31, 240)

        # Update footer inspector text (dirty-checked)
        focus_idx = self._hovered_slot if (self._hovered_slot is not None and self._visible_item(self._hovered_slot) is not None) else self.selected_slot
        item: InventoryItem | None = self._visible_item(focus_idx) if focus_idx is not None else None
        if self.pending_split is not None:
            title_s = f"Splitting: {self.pending_split.amount}x {self.pending_split.item_name}"
            desc_s = "Left-click available slot (Player/Merc) | Right-click cancel"
        elif self.selected_slot is not None and self._visible_item(self.selected_slot) is not None:
            sel_item = self._visible_item(self.selected_slot)
            title_s = f"Moving: {sel_item.name}  [{sel_item.category.title()}]"
            desc_s = "Click any slot to move or swap  |  Right-click to cancel"
        elif item is not None:
            eq_tag = " [Equipped]" if getattr(item, "equipped", False) else ""
            title_s = f"{item.name}{eq_tag}  [{item.category.title()}]"
            desc_s = item.description[:52]
        else:
            title_s = "Backpack"
            desc_s = "Click/drag move  |  Shift-click split  |  Dbl-click equip"

        combined = f"{title_s}|{desc_s}"
        if self._last_info_str != combined:
            self._last_info_str = combined
            self._info_title.text = title_s
            self._info_title.scale = min(0.72, 0.72 * (38.0 / max(38.0, float(len(title_s)))))
            self._info_desc.text = desc_s

    def handle_right_click(self) -> None:
        """Cancel a held split, or apply the right-click action of the slot under the pointer."""
        if self.pending_split is not None:
            if self.on_split_cancel is not None:
                self.on_split_cancel()
            else:
                self.set_pending_split(None)
            return
        if self._drag_src is not None or self._drag_started:
            self.selected_slot = None
            self._drag_src = None
            self._drag_started = False
            self._clear_ghost()
            self._refresh_highlights()
            return
        if not self.is_open:
            return
        if self._tab == "equipment":
            eq_item = self.equipment_page.hovered_item()
            if eq_item is None:
                rel_x = float(mouse.x) - float(self.root.x)
                rel_y = float(mouse.y) - float(self.root.y)
                eq_item = self.equipment_page.item_for(self.equipment_page.slot_at(rel_x, rel_y))
            if eq_item is not None and (
                getattr(eq_item, "has_usable_spell_charges", False)
                or (getattr(eq_item, "max_charges", 0) > 0 and bool(getattr(eq_item, "spell_id", "")))
            ):
                for idx, it in enumerate(self.inventory.active_bag.slots):
                    if it is eq_item:
                        if self._on_use_charge is not None:
                            self._on_use_charge(idx)
                        break
            return
        hov = self._slot_at_cursor()
        if hov is not None:
            if self.on_read_item is not None and self.on_read_item(hov):
                self.selected_slot = None
                self._refresh_highlights()
                return
            if self.on_right_click_transfer is not None and self.on_right_click_transfer(hov):
                self.selected_slot = None
                self.refresh()
                return
            item = self._visible_item(hov)
            if (
                item is not None
                and (item.subtype or "") == "pet"
                and self.on_use_pet is not None
                and self.on_use_pet(hov)
            ):
                self.selected_slot = None
                self.refresh()
                return
            if item is not None and (
                getattr(item, "has_usable_spell_charges", False)
                or (getattr(item, "max_charges", 0) > 0 and bool(getattr(item, "spell_id", "")))
            ):
                if self.selected_slot is not None:
                    self.selected_slot = None
                    self._refresh_highlights()
                if self._on_use_charge is not None:
                    self._on_use_charge(hov)
                return
        if self.selected_slot is not None:
            self.selected_slot = None
            self._refresh_highlights()

    def _perform_move(self, src: int, dst: int) -> None:
        bag = self.inventory.active_bag
        src_item = bag.get(src)
        dst_item = bag.get(dst)
        if src != dst and src_item is not None and dst_item is not None and dst_item.can_socket_gem(src_item):
            if dst_item.socket_gem(src_item):
                if src_item.quantity > 1:
                    src_item.quantity -= 1
                else:
                    bag.remove(src)
                if self._on_changed is not None:
                    self._on_changed()
                self.selected_slot = None
                self.refresh()
                return
        if self.inventory.move_or_swap(src, dst):
            if self._on_changed is not None:
                self._on_changed()
        self.selected_slot = None
        self.refresh()

    def toggle_lock(self) -> bool:
        """Toggle whether the inventory window is locked in place or unlocked for dragging."""
        self._ensure_built()
        self.panel_locked = not self.panel_locked
        self._dragging_panel = False
        self.selected_slot = None
        self._drag_src = None
        self._drag_started = False
        if self.pending_split is not None and self.on_split_cancel is not None:
            self.on_split_cancel()
        else:
            self._clear_ghost()
        if self.panel_locked:
            self._unlock_frame.enabled = False
        else:
            self._unlock_frame.enabled = True
        self._lock_btn.set_locked(self.panel_locked)
        self._refresh_highlights()
        return self.panel_locked

    def _pointer_over_lock_btn(self) -> bool:
        return self._lock_btn.is_pointer_over() or self._close_btn.is_pointer_over()

    def _clamp_panel_pos(self, x: float, y: float) -> tuple[float, float]:
        half_screen_w = float(getattr(window, "aspect_ratio", 16.0 / 9.0)) * 0.5
        half_w = self._PANEL_W * 0.5
        half_h = self._PANEL_H * 0.5
        bottom_pad = 0.0 if self._tabs_locked else CharacterTabStrip.HEIGHT + 0.03
        cx = max(-half_screen_w + half_w + 0.015, min(half_screen_w - half_w - 0.015, x))
        cy = max(-0.5 + 0.010 + half_h + bottom_pad, min(0.5 - 0.010 - half_h, y))
        return (cx, cy)

    def _on_left_press(self, hov: int | None, now_t: float) -> None:
        if hov is not None:
            if (
                self.selected_slot is None
                and self.pending_split is None
                and _is_shift_held()
                and self.on_shift_click_slot is not None
            ):
                slot_item = self._visible_item(hov)
                if slot_item is not None and slot_item.quantity > 1:
                    if self.on_shift_click_slot(hov):
                        self._drag_src = None
                        self._drag_started = False
                        self._last_click_slot = None
                        return
            is_dbl = self._last_click_slot == hov and (now_t - self._last_click_time) <= 0.50
            if is_dbl and self._visible_item(hov) is not None:
                self.selected_slot = None
                self._last_click_slot = None
                self._drag_src = None
                self._drag_started = False
                self._clear_ghost()
                if (now_t - self._last_dbl_time) > 0.15:
                    self._last_dbl_time = now_t
                    self._handle_slot_double_click(hov)
                return

            if self.selected_slot is not None:
                if hov == self.selected_slot:
                    self.selected_slot = None
                    self._last_click_slot = hov
                    self._last_click_time = now_t
                else:
                    self._perform_move(self.selected_slot, hov)
                    self._last_click_slot = None
                self._drag_src = None
                self._drag_started = False
            elif self._visible_item(hov) is not None:
                self._drag_src = hov
                self._drag_started = False
                self._last_click_slot = hov
                self._last_click_time = now_t
        else:
            if self.selected_slot is not None and self._on_drop_outside is not None:
                src = self.selected_slot
                self.selected_slot = None
                self._on_drop_outside(src, (float(mouse.x), float(mouse.y)))
            else:
                self.selected_slot = None
            self._drag_src = None
            self._drag_started = False
            self._last_click_slot = None

    def _on_left_release(self, hov: int | None) -> None:
        if self._drag_src is not None:
            if self._drag_started and hov is not None and hov != self._drag_src:
                self._perform_move(self._drag_src, hov)
                self._last_click_slot = None
            elif self._drag_started and hov is None and self._on_drop_outside is not None:
                self._on_drop_outside(self._drag_src, (float(mouse.x), float(mouse.y)))
                self._last_click_slot = None
            elif not self._drag_started and hov == self._drag_src:
                # Short click on an occupied slot -> enter click-to-move selection mode & record for double-click!
                self.selected_slot = self._drag_src
                self._last_click_slot = self._drag_src
                self._last_click_time = time.monotonic()
            self._drag_src = None
            self._drag_started = False
            self._clear_ghost()

    def handle_input(self, key: str) -> bool:
        """Synchronously handle mouse click/double-click events so rapid double-clicks are never dropped between frames."""
        if not self.is_open or not self.panel_locked:
            return False
        if key not in ("left mouse down", "left mouse up", "double click", "scroll up", "scroll down"):
            return False
        if key in ("scroll up", "scroll down") and self._tab != "quests":
            return False
        if self._pointer_over_lock_btn():
            return False
        if self._tab != "inventory" or (
            key == "left mouse down" and self.tab_strip.tab_at(float(mouse.x) - float(self.root.x), float(mouse.y) - float(self.root.y)) is not None
        ):
            return self._handle_tab_input(key)
        self._input_driven = True
        hov = self._slot_at_cursor()
        self._hovered_slot = hov
        now_t = time.monotonic()
        if key == "double click":
            if hov is not None and self._visible_item(hov) is not None:
                self.selected_slot = None
                self._last_click_slot = None
                self._drag_src = None
                self._drag_started = False
                self._clear_ghost()
                if (now_t - self._last_dbl_time) > 0.15:
                    self._last_dbl_time = now_t
                    self._handle_slot_double_click(hov)
                self._refresh_highlights()
                return True
            return False
        if key == "left mouse down":
            if not self.is_pointer_over() and self.selected_slot is None:
                return False
            self._on_left_press(hov, now_t)
            self._was_mouse_left = True
            self._refresh_highlights()
            return True
        if key == "left mouse up":
            if self._drag_src is None and not self._was_mouse_left:
                return False
            self._on_left_release(hov)
            self._was_mouse_left = False
            self._refresh_highlights()
            return True
        return False

    def update(self, dt: float = 0.016) -> None:
        """Process panel drag (when unlocked) or hover/click/drag item moves (when locked)."""
        if self.pending_split is not None:
            self._ghost_root.position = (float(mouse.x), float(mouse.y))
        if not self.is_open:
            return

        left_now = bool(mouse.left)

        if not self.panel_locked:
            if left_now:
                if not self._dragging_panel:
                    if self.is_pointer_over() and not self._pointer_over_lock_btn():
                        self._dragging_panel = True
                        self._panel_drag_offset = (
                            float(self.root.x) - float(mouse.x),
                            float(self.root.y) - float(mouse.y),
                        )
                if self._dragging_panel:
                    nx, ny = self._clamp_panel_pos(
                        float(mouse.x) + self._panel_drag_offset[0],
                        float(mouse.y) + self._panel_drag_offset[1],
                    )
                    self.root.x = nx
                    self.root.y = ny
            else:
                self._dragging_panel = False
            self._was_mouse_left = left_now
            self._hovered_slot = None
            self.tab_strip.update(-9.0, -9.0)
            self._refresh_highlights()
            self._update_hover_tooltip(dt)
            return

        rel_x, rel_y = float(mouse.x) - float(self.root.x), float(mouse.y) - float(self.root.y)
        self.tab_strip.update(rel_x, rel_y)
        if self._tab != "inventory":
            self._hovered_slot = None
            self._was_mouse_left = left_now
            if self._tab == "equipment":
                self.equipment_page.update(rel_x, rel_y)
            elif self._tab == "stats":
                self.stats_page.update(rel_x, rel_y)
            elif self._tab == "quests":
                self.quest_page.update(rel_x, rel_y)
            self._update_hover_tooltip(dt)
            return

        hov = self._slot_at_cursor()
        self._hovered_slot = hov

        if not self._input_driven:
            if left_now and not self._was_mouse_left:
                self._on_left_press(hov, time.monotonic())
            elif not left_now and self._was_mouse_left:
                self._on_left_release(hov)

        if left_now and self._drag_src is not None:
            # Held down: if cursor moved off source slot, activate visual drag ghost
            if hov != self._drag_src and not self._drag_started:
                src_item = self._visible_item(self._drag_src)
                if src_item is not None:
                    self._drag_started = True
                    self._set_ghost(src_item.icon_key, unmet=self._slot_unmet[self._drag_src])
            if self._drag_started:
                self._ghost_root.position = (float(mouse.x), float(mouse.y))

        self._was_mouse_left = left_now
        self._refresh_highlights()
        self._update_hover_tooltip(dt)

    def _handle_slot_double_click(self, slot_idx: int, from_equipment_page: bool = False) -> None:
        """Handle double-click on an inventory slot: sell if shop open, consume if consumable, else equip/unequip."""
        item = self.inventory.get_slot(slot_idx) if from_equipment_page else self._visible_item(slot_idx)
        if item is None:
            return
        if (
            not from_equipment_page
            and self._on_double_click_override is not None
            and self._on_double_click_override(slot_idx)
        ):
            return
        if (item.category or "").strip().lower() == "consumable":
            if self._on_consume is not None:
                self._on_consume(slot_idx)
            else:
                ok, _msg, _consumed = self.inventory.consume_slot(slot_idx)
                self.refresh()
                if ok and self._on_changed is not None:
                    self._on_changed()
            return
        if (item.subtype or "") == "pet" and self.on_use_pet is not None and self.on_use_pet(slot_idx):
            self.refresh()
            return
        ok, msg = self.inventory.equip_slot(slot_idx)
        self.refresh()  # normalises: unequipped gear returns to the grid (equip_slot only flips the flag)
        if ok and self._on_changed is not None:
            self._on_changed()
        if self._on_equip is not None:
            self._on_equip(slot_idx, msg)
