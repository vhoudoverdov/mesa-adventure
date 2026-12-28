"""Batched Ursina interior for the specialty shops (static geometry in 2 draw calls, shopkeeper as a live NPC).

One generic room, five themes (`ShopSite.theme`): cloth tailor (lavender plaster, bolts of cloth, mannequins),
tanner (hides, saddles, ranged kit), trapper's lodge (log walls, antlers, fur rugs, a hearth) and the Deepforge
(dressed stone, glowing hearth, anvil, shields and maces on the wall). The Crownwatch Bank swaps the banner for a
vault door and the wares for strongboxes.
"""
from __future__ import annotations

from ursina import Entity, camera, color, destroy
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from assets.npcs.townsfolk_visual import TownsfolkVisual
from world.door_props import emit_planked_door
from world.mesh_utils import batch_static_bucket
from world.shop_hall_data import COUNTER_HALF, COUNTER_Z, HALL_CEIL_Y, HALL_HALF_X, HALL_HALF_Z, ShopHallWorldData
from world.window_props import emit_pinecrest_window

# theme -> (wall, wainscot, beam, floor_a, floor_b, rug, trim, glow)
_THEMES: dict[str, dict[str, tuple[int, int, int]]] = {
    "tudor_cloth": dict(wall=(198, 178, 206), wain=(96, 62, 48), beam=(64, 42, 30), fa=(150, 106, 70), fb=(134, 94, 62),
                        rug=(112, 48, 108), trim=(236, 206, 120), glow=(255, 226, 150)),
    "tudor_leather": dict(wall=(190, 164, 120), wain=(102, 66, 40), beam=(62, 40, 26), fa=(140, 96, 58), fb=(124, 84, 50),
                          rug=(104, 64, 38), trim=(200, 150, 74), glow=(255, 214, 132)),
    "lodge": dict(wall=(104, 70, 44), wain=(78, 50, 32), beam=(54, 36, 24), fa=(122, 86, 54), fb=(108, 74, 46),
                  rug=(206, 200, 188), trim=(176, 190, 200), glow=(255, 190, 110)),
    "forge": dict(wall=(98, 100, 110), wain=(70, 72, 82), beam=(48, 40, 38), fa=(86, 88, 96), fb=(74, 76, 84),
                  rug=(72, 40, 34), trim=(214, 138, 54), glow=(255, 150, 60)),
    "bank": dict(wall=(206, 198, 176), wain=(74, 46, 32), beam=(50, 34, 26), fa=(156, 152, 144), fb=(134, 130, 124),
                 rug=(28, 78, 62), trim=(222, 182, 78), glow=(255, 222, 146)),
}


def _batch_bucket(bucket: Entity, emissive: bool = False) -> None:
    batch_static_bucket(bucket, emissive=emissive, name="shop_hall_batch")


class ShopHallScene:
    """A single themed shop room with its shopkeeper."""

    def __init__(self, data: ShopHallWorldData) -> None:
        self.data = data
        self.root = Entity(enabled=False)
        self.ui_root = Entity(parent=camera.ui, enabled=False)
        lit_b = Entity(parent=self.root)
        unlit_b = Entity(parent=self.root)
        self._build(lit_b, unlit_b)
        _batch_bucket(lit_b, emissive=False)
        _batch_bucket(unlit_b, emissive=True)
        self._npc_visuals: list[TownsfolkVisual] = [TownsfolkVisual(npc, self.root, self.ui_root) for npc in self.data.npcs]

    def _box(self, parent: Entity, pos, scale, rgb, rot=(0.0, 0.0, 0.0), emissive: bool = False) -> Entity:
        return Entity(
            parent=parent, model="cube", position=pos, scale=scale, rotation=rot, color=color.rgb32(*rgb),
            shader=unlit_shader if emissive else lit_with_shadows_shader, unlit=emissive,
        )

    def _build(self, lit_b: Entity, unlit_b: Entity) -> None:
        """Build the shop's shell, counter and windows, then dress it for the shop's theme."""
        th = _THEMES.get(self.data.site.theme, _THEMES["tudor_cloth"])
        hx, hz, cy = HALL_HALF_X, HALL_HALF_Z, HALL_CEIL_Y
        iron, gold = (44, 46, 54), th["trim"]
        box = lambda pos, sc, rgb, **k: self._box(lit_b, pos, sc, rgb, **k)  # noqa: E731
        glow = lambda pos, sc, rgb=th["glow"]: self._box(unlit_b, pos, sc, rgb, emissive=True)  # noqa: E731

        # Floor: dark slab, alternating plank strips and a runner to the counter
        box((0.0, -0.25, 0.0), (hx * 2 + 1.0, 0.50, hz * 2 + 1.0), (52, 38, 28))
        n = 10
        pitch = (hx * 2 - 0.24) / n
        for i in range(n):
            box((-hx + 0.12 + (i + 0.5) * pitch, 0.012, 0.0), (pitch - 0.03, 0.024, hz * 2 - 0.24), th["fa"] if i % 2 == 0 else th["fb"])
        box((0.0, 0.034, -0.8), (2.2, 0.020, 8.6), th["rug"])
        box((0.0, 0.046, -0.8), (1.8, 0.016, 8.2), gold)
        box((0.0, 0.056, -0.8), (1.5, 0.016, 7.9), th["rug"])

        # Walls, ceiling, beams, wainscot
        box((0.0, cy * 0.5, hz + 0.3), (hx * 2 + 1.2, cy + 0.4, 0.6), th["wall"])
        box((0.0, cy * 0.5, -hz - 0.3), (hx * 2 + 1.2, cy + 0.4, 0.6), th["wall"])
        box((hx + 0.3, cy * 0.5, 0.0), (0.6, cy + 0.4, hz * 2 + 1.2), th["wall"])
        box((-hx - 0.3, cy * 0.5, 0.0), (0.6, cy + 0.4, hz * 2 + 1.2), th["wall"])
        box((0.0, cy + 0.25, 0.0), (hx * 2 + 1.4, 0.5, hz * 2 + 1.4), th["beam"])
        for bz in (-4.4, -1.4, 1.6, 4.6):
            box((0.0, cy - 0.22, bz), (hx * 2, 0.34, 0.30), th["beam"])
        for sgn in (-1, 1):
            box((0.0, 0.62, sgn * (hz - 0.03)), (hx * 2, 1.24, 0.06), th["wain"])
            box((0.0, 1.29, sgn * (hz - 0.05)), (hx * 2, 0.10, 0.10), th["beam"])
            box((sgn * (hx - 0.03), 0.62, 0.0), (0.06, 1.24, hz * 2 - 0.12), th["wain"])
            box((sgn * (hx - 0.05), 1.29, 0.0), (0.10, 0.10, hz * 2 - 0.20), th["beam"])

        # South door
        box((0.0, 1.45, -hz + 0.09), (2.2, 2.9, 0.18), th["beam"])
        emit_planked_door(
            lambda pos, sc, rgb: self._box(lit_b, pos, sc, rgb),
            axis="z", u_c=0.0, y_c=1.36, n_ref=-hz + 0.18, out_s=1.0, door_w=1.74, door_h=2.66,
            wood_rgb=(96, 60, 36), batten_rgb=(62, 38, 22), iron_rgb=iron, hardware_rgb=gold, double_door=False, seed_tag=57,
        )
        glow((0.0, 3.10, -hz + 0.30), (0.46, 0.26, 0.20))

        # East windows (Pinecrest-Inn style square leaded casements)
        for wz in (-2.6, 2.6):
            emit_pinecrest_window(
                lambda pos, sc, rgb, emissive=False: self._box(
                    unlit_b if emissive else lit_b, pos, sc, rgb, emissive=emissive
                ),
                wall_x=hx, wz=wz, wy=3.0, size=1.7, out_x=-1.0,
            )

        # Counter across the middle, with a till and a ledger
        cz, chx = COUNTER_Z, self.data.counter_half_x
        box((0.0, 0.55, cz), (chx * 2, 1.10, COUNTER_HALF[1] * 2), th["wain"])
        box((0.0, 1.13, cz), (chx * 2 + 0.2, 0.08, COUNTER_HALF[1] * 2 + 0.16), th["fa"])
        box((0.0, 1.20, cz - COUNTER_HALF[1] + 0.02), (chx * 2 + 0.2, 0.05, 0.05), gold)
        box((1.5, 1.22, cz), (0.5, 0.05, 0.36), (238, 228, 200))        # ledger
        box((-1.6, 1.28, cz), (0.30, 0.16, 0.24), iron)                    # till
        # Banner on the north wall behind the keeper
        if self.data.site.theme != "bank":  # the bank has its vault door there
            box((0.0, 4.4, hz - 0.08), (4.6, 4.4, 0.08), th["rug"])
            box((0.0, 2.25, hz - 0.14), (4.9, 0.14, 0.06), gold)
            box((0.0, 6.55, hz - 0.14), (4.9, 0.14, 0.06), gold)
            glow((0.0, 4.4, hz - 0.18), (1.1, 1.1, 0.04), gold)

        # Display racks along the side walls
        for rx, rz, rhx, rhz in self.data.racks:
            box((rx, 0.55, rz), (rhx * 2, 1.10, rhz * 2), th["wain"])
            box((rx, 1.14, rz), (rhx * 2 + 0.06, 0.07, rhz * 2 + 0.06), th["fa"])

        getattr(self, f"_dress_{self.data.site.theme}", self._dress_tudor_cloth)(box, glow, th)

        # Hanging lamps
        for lx, lz in ((-2.2, -1.0), (2.2, -1.0), (0.0, 3.8)):
            box((lx, cy - 1.60, lz), (0.06, 2.80, 0.06), iron)
            box((lx, cy - 3.3, lz), (0.30, 0.20, 0.30), iron)
            glow((lx, cy - 3.12, lz), (0.20, 0.16, 0.20))

    # --- per-theme dressing ------------------------------------------------------------------------------------
    def _dress_tudor_cloth(self, box, glow, th) -> None:
        hx, hz, cz = HALL_HALF_X, HALL_HALF_Z, COUNTER_Z
        iron, gold, cream = (44, 46, 54), th["trim"], (236, 232, 222)
        cols = ((176, 48, 74), (52, 92, 170), (230, 196, 70), (66, 150, 108), (150, 84, 170), cream)
        wood_d, wood_m = th["beam"], (138, 92, 54)

        # Counter wares: folded plum caster mantle, colorful thread spools, pincushion & brass shears
        box((-0.35, 1.24, cz), (0.76, 0.14, 0.50), (118, 46, 128))
        box((-0.35, 1.325, cz), (0.64, 0.03, 0.14), gold)
        for si, sc_rgb in enumerate(((186, 48, 66), (52, 102, 178), (66, 156, 108))):
            sx_p = 0.28 + si * 0.22
            box((sx_p, 1.26, cz - 0.10), (0.08, 0.14, 0.08), sc_rgb)
            box((sx_p, 1.18, cz - 0.10), (0.11, 0.02, 0.11), wood_m)
            box((sx_p, 1.34, cz - 0.10), (0.11, 0.02, 0.11), wood_m)
        box((0.52, 1.23, cz + 0.16), (0.18, 0.12, 0.18), (186, 44, 62))     # pincushion
        box((0.88, 1.19, cz + 0.06), (0.34, 0.025, 0.05), gold, rot=(0.0, 22.0, 0.0))   # brass shears
        box((0.88, 1.215, cz + 0.06), (0.34, 0.025, 0.05), gold, rot=(0.0, -22.0, 0.0))

        # Front racks: stacked cloth bolts with wooden cores + folded mitts & slippers
        for side in (-1, 1):
            rx = side * (hx - 0.55)
            for i, rgb in enumerate(cols):
                by = 1.33 + (i // 3) * 0.34
                bz = -2.0 + (i % 3) * 0.96
                box((rx, by, bz), (0.58, 0.30, 0.78), rgb)
                box((rx, by, bz), (0.14, 0.14, 0.88), wood_m)               # wooden bolt core
            # Rear racks: 2 dressed tailor mannequins per side (robe + gold sash + mantle + wizard cowl/hat)
            for k in range(2):
                mz = 2.95 + k * 1.25
                robe_c = cols[(k + (side > 0) * 2) % 6]
                trim_c = gold if k == 0 else cream
                box((rx, 1.23, mz), (0.36, 0.10, 0.36), wood_d)
                box((rx, 1.66, mz), (0.10, 0.76, 0.10), wood_d)
                box((rx, 2.34, mz), (0.48, 0.64, 0.30), robe_c)
                box((rx, 2.26, mz), (0.52, 0.09, 0.34), trim_c)             # sash
                box((rx, 2.68, mz), (0.56, 0.12, 0.36), trim_c)             # shoulder mantle
                box((rx, 2.88, mz), (0.22, 0.24, 0.22), (226, 200, 172))    # head form
                box((rx, 3.04, mz), (0.44, 0.06, 0.44), robe_c)             # hat brim
                box((rx, 3.22, mz), (0.24, 0.30, 0.24), robe_c)             # pointed caster crown

        # West wall (window-free): hanging jewel-tone silk tapestries + thread-spool wall shelf
        for ti, (tz, tcol) in enumerate(((-2.2, (164, 46, 78)), (0.2, (52, 86, 162)), (3.0, (62, 138, 98)))):
            box((-hx + 0.08, 3.85, tz), (0.04, 2.40, 1.15), tcol)
            box((-hx + 0.12, 5.10, tz), (0.07, 0.08, 1.38), wood_d)
            box((-hx + 0.12, 2.66, tz), (0.06, 0.08, 1.20), gold)
        box((-hx + 0.18, 2.20, -1.0), (0.28, 0.07, 1.24), wood_d)
        for si, sc_rgb in enumerate(cols[:5]):
            box((-hx + 0.20, 2.33, -1.44 + si * 0.22), (0.10, 0.18, 0.10), sc_rgb)

        # South corners: wicker fabric baskets filled with rolled cloth bolts
        for side in (-1, 1):
            bx, bz = side * 3.6, -hz + 0.85
            box((bx, 0.34, bz), (0.86, 0.68, 0.86), (166, 126, 72))
            box((bx, 0.70, bz), (0.94, 0.08, 0.94), (132, 94, 52))
            box((bx - 0.16, 0.92, bz - 0.12), (0.22, 0.50, 0.22), cols[0 if side < 0 else 1], rot=(12.0, 0.0, -10.0))
            box((bx + 0.16, 0.90, bz + 0.14), (0.22, 0.46, 0.22), cols[2 if side < 0 else 4], rot=(-10.0, 0.0, 12.0))

    def _dress_tudor_leather(self, box, glow, th) -> None:
        """Furnish the tannery: jerkins, leather rolls, boots and bow rack."""
        hx, hz, cz = HALL_HALF_X, HALL_HALF_Z, COUNTER_Z
        iron, gold = (44, 46, 54), th["trim"]
        l_dk, l_mid, l_lt, l_tan = (74, 46, 28), (112, 70, 40), (146, 98, 56), (182, 134, 82)
        wood_d = th["beam"]

        # Counter wares: folded leather jerkin with brass buckle, leather gloves & display crossbow
        box((-0.42, 1.24, cz), (0.72, 0.14, 0.48), l_mid)
        box((-0.42, 1.325, cz), (0.18, 0.03, 0.48), l_dk)
        box((-0.42, 1.355, cz), (0.10, 0.03, 0.10), gold)
        box((0.28, 1.22, cz - 0.06), (0.18, 0.09, 0.26), l_lt)              # pair of leather gloves
        box((0.52, 1.22, cz - 0.06), (0.18, 0.09, 0.26), l_lt)
        box((0.96, 1.22, cz + 0.04), (0.52, 0.06, 0.08), wood_d)            # display crossbow stock
        box((0.80, 1.27, cz + 0.04), (0.07, 0.04, 0.58), iron)              # crossbow prod

        # West front rack: pyramid of rolled tanned leather hides + stitched belt pouches
        wx = -hx + 0.55
        for i, col in enumerate((l_mid, l_lt, l_tan)):
            box((wx, 1.30, -2.0 + i * 0.96), (0.54, 0.24, 0.78), col)
            box((wx, 1.30, -2.0 + i * 0.96), (0.34, 0.14, 0.84), l_dk)      # rolled hide core
        for i, col in enumerate((l_dk, l_mid)):
            box((wx, 1.54, -1.52 + i * 0.96), (0.50, 0.22, 0.74), col)

        # East front rack: 3 pairs of stepped leather boots + leather coif helms
        ex = hx - 0.55
        for i in range(3):
            bz = -2.0 + i * 0.96
            for dz_b in (-0.17, 0.17):
                box((ex + 0.04, 1.22, bz + dz_b), (0.36, 0.09, 0.17), l_dk)     # boot sole
                box((ex - 0.06, 1.38, bz + dz_b), (0.18, 0.24, 0.13), l_mid)    # boot shaft
                box((ex - 0.06, 1.515, bz + dz_b), (0.21, 0.05, 0.16), l_lt)    # boot cuff

        # West rear rack: bow & quiver stand (2 recurve bows + arrow-filled quivers)
        for k in range(2):
            bz = 2.95 + k * 1.25
            box((wx, 1.65, bz), (0.12, 0.92, 0.12), wood_d)
            box((wx + 0.12, 1.90, bz), (0.06, 1.15, 0.07), l_lt)            # bow stave
            box((wx + 0.08, 2.48, bz), (0.06, 0.24, 0.06), l_lt, rot=(0.0, 0.0, 26.0))
            box((wx + 0.08, 1.32, bz), (0.06, 0.24, 0.06), l_lt, rot=(0.0, 0.0, -26.0))
            box((wx - 0.12, 1.48, bz + 0.28), (0.20, 0.60, 0.20), l_dk)     # leather quiver
            box((wx - 0.12, 1.84, bz + 0.28), (0.14, 0.14, 0.14), (236, 232, 220))  # fletching

        # East rear rack: 2 leather armor stands (Faire-style wooden stands with studded leather jerkins)
        for k, col in enumerate((l_mid, (84, 96, 62))):
            mz = 2.95 + k * 1.25
            box((ex, 1.66, mz), (0.10, 0.96, 0.10), wood_d)
            box((ex, 2.28, mz), (0.30, 0.66, 0.56), col)
            box((ex, 2.24, mz), (0.34, 0.08, 0.60), l_dk)                   # leather belt
            box((ex, 2.74, mz), (0.26, 0.26, 0.26), l_dk)                   # leather helm

        # West wall (window-free): 3 stretched cured animal hides on wooden tanning frames
        for i, col in enumerate((l_mid, l_lt, l_tan)):
            hz_p = -2.4 + i * 2.4
            box((-hx + 0.09, 3.35, hz_p), (0.05, 1.85, 1.15), wood_d)       # frame
            box((-hx + 0.14, 3.35, hz_p), (0.04, 1.40, 0.78), col)          # stretched hide
            for dy_c, dz_c in ((-0.74, -0.42), (-0.74, 0.42), (0.74, -0.42), (0.74, 0.42)):
                box((-hx + 0.14, 3.35 + dy_c, hz_p + dz_c), (0.04, 0.18, 0.18), col)

        # South corners: wooden saddle horse (SW) & tanning barrel with hides (SE)
        box((-3.5, 0.42, -hz + 1.05), (1.15, 0.46, 0.62), wood_d)
        box((-3.5, 0.72, -hz + 1.05), (0.94, 0.14, 0.50), l_mid)            # stitched saddle
        box((-3.92, 0.84, -hz + 1.05), (0.14, 0.16, 0.44), l_dk)            # pommel
        box((3.6, 0.42, -hz + 0.95), (0.78, 0.84, 0.78), l_mid)             # tanning barrel
        box((3.6, 0.22, -hz + 0.95), (0.82, 0.07, 0.82), iron)
        box((3.6, 0.62, -hz + 0.95), (0.82, 0.07, 0.82), iron)
        box((3.6, 0.94, -hz + 0.95), (0.36, 0.36, 0.24), l_tan, rot=(14.0, 20.0, 0.0))

    def _dress_lodge(self, box, glow, th) -> None:
        """Furnish the trapper's lodge: log walls, balm flasks, field tools and pelts."""
        hx, hz, cz = HALL_HALF_X, HALL_HALF_Z, COUNTER_Z
        iron, wood_d, wood_m = (44, 46, 54), th["beam"], (132, 92, 54)
        fur_fox, fur_wolf, fur_snow = (182, 114, 62), (118, 116, 122), (228, 228, 236)

        # Horizontal log courses on south wall
        for i in range(8):
            box((0.0, 1.6 + i * 0.5, -hz + 0.05), (hx * 2, 0.06, 0.05), wood_d)

        # Counter wares: glowing hardy-balm flasks, trapper's dagger on fur cloth & coiled rope
        box((-0.55, 1.19, cz), (0.62, 0.04, 0.40), fur_fox)
        box((-0.55, 1.24, cz), (0.42, 0.04, 0.05), (176, 182, 194))         # dagger blade
        box((-0.80, 1.24, cz), (0.14, 0.07, 0.08), wood_d)                  # dagger grip
        for fi, fcol in enumerate(((96, 232, 134), (242, 188, 72), (124, 214, 246))):
            glow((0.12 + fi * 0.26, 1.29, cz - 0.04), (0.12, 0.22, 0.12), fcol)
            box((0.12 + fi * 0.26, 1.42, cz - 0.04), (0.07, 0.04, 0.07), wood_m)
        box((0.96, 1.23, cz + 0.04), (0.30, 0.12, 0.30), (178, 148, 96))    # coiled rope

        # West front rack: field tools (fishing rods, iron pickaxe, herbalist sickle)
        wx = -hx + 0.55
        for i in range(3):
            box((wx - 0.05, 1.98, -2.1 + i * 0.68), (0.05, 1.65, 0.05), wood_m, rot=(0.0, 0.0, 12.0))
        box((wx + 0.05, 1.23, 0.08), (0.10, 0.06, 0.78), wood_m)            # pickaxe haft
        box((wx + 0.05, 1.25, 0.38), (0.56, 0.08, 0.10), iron)              # pickaxe head
        box((wx + 0.02, 1.22, -0.58), (0.28, 0.06, 0.06), wood_d)           # sickle grip
        box((wx + 0.14, 1.22, -0.44), (0.20, 0.03, 0.26), (172, 178, 190))  # sickle blade

        # East front rack: bundled winter pelts (fox, wolf, snow stoat) with leather straps
        ex = hx - 0.55
        for i, col in enumerate((fur_fox, fur_wolf, fur_snow)):
            bz = -2.0 + i * 0.96
            box((ex, 1.32, bz), (0.64, 0.28, 0.76), col)
            box((ex, 1.32, bz), (0.68, 0.32, 0.10), wood_d)                 # leather binding strap

        # West rear rack: trapper's bow, quiver & provision crate with glowing balm jar
        box((wx, 1.48, 2.95), (0.62, 0.60, 0.62), wood_m)
        glow((wx, 1.90, 2.95), (0.16, 0.22, 0.16), (112, 238, 142))
        box((wx, 1.65, 4.10), (0.12, 0.92, 0.12), wood_d)
        box((wx + 0.12, 1.92, 4.10), (0.06, 1.15, 0.07), wood_m)            # recurve bow

        # East rear rack: snowy pelts + trapper's rucksack with bedroll
        box((ex, 1.32, 3.0), (0.64, 0.28, 0.76), fur_snow)
        box((ex, 1.46, 4.15), (0.52, 0.56, 0.44), (118, 82, 48))            # rucksack
        box((ex, 1.78, 4.15), (0.58, 0.16, 0.22), (62, 126, 94))            # rolled bedroll

        # West wall (window-free): 2 antler trophy mounts on carved oak plaques
        for z0 in (-2.0, 2.4):
            box((-hx + 0.09, 4.35, z0), (0.06, 0.76, 0.62), wood_d)         # oak shield plaque
            box((-hx + 0.18, 4.30, z0), (0.18, 0.28, 0.22), (222, 212, 192))  # skull
            for sgn in (-1.0, 1.0):
                box((-hx + 0.22, 4.58, z0 + sgn * 0.26), (0.06, 0.44, 0.06), (210, 196, 170), rot=(sgn * 34.0, 0.0, 0.0))
                box((-hx + 0.22, 4.78, z0 + sgn * 0.46), (0.05, 0.30, 0.05), (210, 196, 170), rot=(sgn * 58.0, 0.0, 0.0))

        # Stone hearth with fire on the north-east wall (clear of East rack at z<=4.9)
        box((hx - 0.55, 1.20, 5.55), (0.90, 2.40, 1.20), (96, 100, 110))
        box((hx - 0.55, 4.40, 5.55), (0.72, 4.00, 0.92), (82, 86, 96))      # chimney flue
        glow((hx - 1.015, 0.85, 5.55), (0.05, 0.90, 0.78), th["glow"])

        # South corners: firewood stack (SW) & rolled snowy fur rugs (SE)
        for li in range(3):
            box((-3.6, 0.16 + li * 0.22, -hz + 0.95), (0.96, 0.18, 0.52), wood_m if li % 2 == 0 else wood_d)
        box((3.6, 0.26, -hz + 1.05), (0.88, 0.52, 1.38), fur_snow)
        box((3.6, 0.64, -hz + 1.05), (0.54, 0.24, 1.24), fur_wolf)

    def _dress_forge(self, box, glow, th) -> None:
        """Furnish the forge: helms, plate stands, maces and coal bin."""
        hx, hz, cz = HALL_HALF_X, HALL_HALF_Z, COUNTER_Z
        iron, steel, steel_hi = (42, 44, 52), (128, 134, 148), (174, 180, 196)
        gold, bronze, wood_d = th["trim"], (196, 148, 68), (82, 54, 34)

        # Counter wares: Steel Great Helm with brass cross, stacked gold/steel ingots & flanged mace
        box((-0.65, 1.36, cz), (0.34, 0.38, 0.34), steel)                   # Great Helm
        box((-0.65, 1.38, cz - 0.185), (0.28, 0.05, 0.03), iron)            # eye slit
        box((-0.65, 1.36, cz - 0.205), (0.05, 0.32, 0.025), gold)           # brass cross
        for ii, icol in enumerate((gold, steel_hi, bronze)):
            box((0.05 + ii * 0.22, 1.22, cz - 0.06), (0.16, 0.09, 0.32), icol)
        box((0.76, 1.22, cz + 0.04), (0.58, 0.07, 0.07), wood_d)            # display mace haft
        box((1.06, 1.25, cz + 0.04), (0.18, 0.18, 0.18), steel_hi)          # mace flange head

        # West front rack: 2 dwarf-forged plate armor stands (cuirass, pauldrons, crested helm)
        wx = -hx + 0.55
        for k, (pl_c, acc_c) in enumerate(((steel, gold), ((94, 100, 114), (186, 56, 48)))):
            mz = -1.85 + k * 1.55
            box((wx, 1.66, mz), (0.10, 0.96, 0.10), wood_d)
            box((wx, 2.30, mz), (0.34, 0.68, 0.56), pl_c)                   # cuirass
            box((wx, 2.58, mz - 0.36), (0.38, 0.20, 0.16), steel_hi)        # left pauldron
            box((wx, 2.58, mz + 0.36), (0.38, 0.20, 0.16), steel_hi)        # right pauldron
            box((wx, 2.82, mz), (0.32, 0.32, 0.32), pl_c)                   # helm
            box((wx, 3.04, mz), (0.08, 0.14, 0.36), acc_c)                  # helm crest

        # East front rack: 3 dwarven maces + 1 iron pickaxe laid neatly across the rack
        ex = hx - 0.55
        for i in range(3):
            bz = -2.1 + i * 0.72
            box((ex, 1.24, bz), (0.64, 0.08, 0.08), wood_d)
            box((ex - 0.32, 1.27, bz), (0.18, 0.20, 0.20), steel_hi)
        box((ex, 1.24, 0.16), (0.68, 0.08, 0.08), wood_d)                   # mining pickaxe
        box((ex - 0.32, 1.25, 0.16), (0.10, 0.12, 0.56), iron)

        # West rear rack: glowing coal bin & forged steel gauntlets
        box((wx, 1.38, 2.95), (0.64, 0.40, 0.78), iron)
        glow((wx, 1.60, 2.95), (0.50, 0.05, 0.62), (255, 118, 36))
        box((wx, 1.28, 4.15), (0.48, 0.20, 0.68), steel)

        # East rear rack: pyramid of bronze, iron & gold ingots + iron buckler
        for i, col in enumerate((bronze, steel, gold)):
            box((ex, 1.25, 2.75 + i * 0.36), (0.56, 0.14, 0.26), col)
        for i, col in enumerate((gold, bronze)):
            box((ex, 1.40, 2.93 + i * 0.36), (0.52, 0.14, 0.24), col)
        box((ex, 1.25, 4.25), (0.58, 0.12, 0.58), iron)                     # iron buckler
        box((ex, 1.33, 4.25), (0.20, 0.06, 0.20), gold)                     # shield boss

        # West wall (window-free): 4 heraldic shields with stepped rims & raised emblems
        for i, (rgb, em_c) in enumerate((
            ((176, 60, 52), gold),
            ((60, 96, 176), steel_hi),
            ((66, 138, 86), gold),
            ((74, 78, 90), bronze),
        )):
            sy = 3.2 + (i % 2) * 1.65
            sz = -2.4 + (i // 2) * 2.8
            box((-hx + 0.10, sy, sz), (0.06, 1.16, 0.96), iron)             # shield rim
            box((-hx + 0.15, sy, sz), (0.04, 1.02, 0.82), rgb)              # shield plate
            box((-hx + 0.19, sy, sz), (0.03, 0.46, 0.36), em_c)             # central emblem

        # SW corner: dwarven anvil on stone plinth + quench barrel
        box((-3.55, 0.44, -4.1), (0.86, 0.88, 1.28), (64, 66, 76))          # stone plinth
        box((-3.55, 0.96, -4.1), (0.64, 0.16, 1.36), iron)                  # anvil face
        box((-3.55, 0.96, -4.92), (0.32, 0.12, 0.28), iron)                 # anvil horn
        box((-3.55, 1.08, -4.05), (0.44, 0.07, 0.07), wood_d)               # smithing hammer
        box((-3.32, 1.09, -4.05), (0.12, 0.14, 0.20), steel)
        box((-2.45, 0.42, -4.65), (0.72, 0.84, 0.72), wood_d)               # quench barrel
        box((-2.45, 0.86, -4.65), (0.58, 0.04, 0.58), (52, 118, 168))       # quench water

        # SE corner: glowing dwarven forge hearth & chimney hood
        box((hx - 1.20, 1.15, -4.85), (1.50, 2.30, 1.45), (84, 56, 48))
        box((hx - 1.20, 4.10, -4.85), (1.16, 3.60, 1.12), (70, 52, 48))     # chimney hood
        glow((hx - 1.20, 1.15, -4.10), (1.02, 0.82, 0.05), (255, 130, 40))

    def _dress_bank(self, box, glow, th) -> None:
        """Furnish the bank: vault door, teller grille, strongbox cabinets, coin scales and a waiting bench."""
        hx, hz, cz = HALL_HALF_X, HALL_HALF_Z, COUNTER_Z
        iron, steel, steel_hi = (44, 46, 54), (118, 126, 138), (170, 178, 192)
        gold, wood_d, wood_m = th["trim"], th["beam"], (124, 80, 48)
        parchment = (238, 228, 200)

        # North wall: round vault door (each disc is six turned bars, a 12-gon) in a riveted iron frame, spoked brass wheel
        vy = 2.95
        box((0.0, vy, hz - 0.08), (4.30, 4.30, 0.14), iron)
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                box((sx * 1.88, vy + sy * 1.88, hz - 0.17), (0.24, 0.24, 0.06), gold)
        for r, z0, rgb in ((1.80, hz - 0.18, steel), (1.62, hz - 0.28, iron), (1.48, hz - 0.38, steel_hi)):
            for i in range(6):                                              # stepped 0.012 so the bars never z-fight
                box((0.0, vy, z0 - i * 0.012), (r * 2.0, r * 0.536, 0.08), rgb, rot=(0.0, 0.0, i * 30.0))
        for i, ang in enumerate((0.0, 60.0, 120.0)):
            box((0.0, vy, hz - 0.52 - i * 0.015), (1.70, 0.12, 0.08), gold, rot=(0.0, 0.0, ang))
        box((0.0, vy, hz - 0.60), (0.42, 0.42, 0.10), iron, rot=(0.0, 0.0, 45.0))
        for sy in (-1.0, 1.0):                                              # hinges
            box((1.76, vy + sy * 0.70, hz - 0.24), (0.50, 0.34, 0.20), gold)
        box((0.0, 5.40, hz - 0.10), (4.60, 0.46, 0.10), th["rug"])          # green lintel band with gilt edges
        for y in (5.14, 5.66):
            box((0.0, y, hz - 0.14), (4.70, 0.08, 0.08), gold)

        # Counter: brass teller grille with an open window in the middle, coin scales and coin stacks
        for side in (-1.0, 1.0):
            x0, x1 = 0.78, self.data.counter_half_x - 0.10
            for k in range(15):
                gx = side * (x0 + k * (x1 - x0) / 14)
                box((gx, 1.72, cz + 0.26), (0.05, 1.10, 0.05), gold)
            box((side * (x0 + x1) * 0.5, 2.30, cz + 0.26), (x1 - x0 + 0.14, 0.09, 0.10), gold)
        box((-0.62, 1.20, cz - 0.10), (0.26, 0.05, 0.22), wood_d)           # scales: foot, post, beam, two pans
        box((-0.62, 1.44, cz - 0.10), (0.05, 0.46, 0.05), gold)
        box((-0.62, 1.68, cz - 0.10), (0.62, 0.05, 0.05), gold)
        for side in (-1.0, 1.0):
            box((-0.62 + side * 0.28, 1.55, cz - 0.10), (0.02, 0.22, 0.02), gold)
            box((-0.62 + side * 0.28, 1.43, cz - 0.10), (0.22, 0.03, 0.22), gold)
        for i, n in enumerate((3, 5, 2)):
            box((0.28 + i * 0.20, 1.17 + n * 0.025, cz - 0.14), (0.13, n * 0.05, 0.13), gold)

        # Side cabinets: walls of numbered strongbox drawers (front racks) and ledgers and coffers (rear racks)
        for side in (-1.0, 1.0):
            rx = side * (hx - 0.55)
            box((rx, 1.98, -1.0), (0.70, 1.60, 3.00), iron)
            for r in range(3):
                for c in range(5):
                    dz_, dy_ = -2.16 + c * 0.58, 1.48 + r * 0.50
                    box((rx - side * 0.36, dy_, dz_), (0.06, 0.42, 0.50), steel if (r + c) % 2 else steel_hi)
                    box((rx - side * 0.40, dy_ - 0.06, dz_), (0.05, 0.07, 0.07), gold)
            box((rx, 2.83, -1.0), (0.80, 0.10, 3.10), wood_d)
            for i, col in enumerate(((120, 36, 40), (38, 62, 116), (34, 92, 70), (150, 110, 52), (86, 48, 104))):
                box((rx, 1.41, 3.08 + i * 0.17), (0.44, 0.46, 0.13), col)   # bound account books
            box((rx, 1.36, 4.70), (0.56, 0.36, 0.70), wood_m)               # small open coffer of coin
            box((rx, 1.56, 4.70), (0.44, 0.06, 0.58), gold)
            for dz_ in (-0.22, 0.22):
                box((rx, 1.36, 4.70 + dz_), (0.60, 0.40, 0.07), iron)

        # West wall (window-free): framed charters with wax seals
        for sz in (-2.6, -0.6, 3.4):
            box((-hx + 0.08, 4.20, sz), (0.06, 1.40, 1.10), wood_d)
            box((-hx + 0.13, 4.20, sz), (0.04, 1.20, 0.90), parchment)
            for k in range(4):
                box((-hx + 0.16, 4.58 - k * 0.17, sz), (0.02, 0.04, 0.66), (110, 92, 70))
            box((-hx + 0.17, 3.76, sz + 0.24), (0.03, 0.18, 0.18), (176, 44, 48))

        # South corners: iron-bound strongbox (SW) and a waiting bench (SE)
        zf = -hz + 0.90
        box((-3.6, 0.36, zf), (1.10, 0.66, 0.70), wood_m)
        box((-3.6, 0.76, zf), (1.16, 0.18, 0.76), wood_d)
        for dx_ in (-0.36, 0.36):
            box((-3.6 + dx_, 0.45, zf), (0.12, 0.84, 0.82), iron)
        box((-3.6, 0.62, zf + 0.40), (0.20, 0.24, 0.08), gold)
        box((3.6, 0.46, -hz + 0.85), (1.16, 0.10, 0.54), wood_m)
        for dx_ in (-0.46, 0.46):
            box((3.6 + dx_, 0.21, -hz + 0.85), (0.12, 0.40, 0.46), wood_d)
        box((3.6, 0.54, -hz + 0.85), (1.02, 0.06, 0.44), th["rug"])

    # --- lifecycle ---------------------------------------------------------------------------------------------
    def update(self, time_s: float, time_of_day: float = 12.0, show_ui: bool = True, dt: float = 0.016) -> None:
        for nv in self._npc_visuals:
            nv.update(time_s, show_ui=show_ui)

    def set_active(self, active: bool) -> None:
        self.root.enabled = active
        self.ui_root.enabled = active
        if not active:
            for nv in self._npc_visuals:
                nv.set_ui_enabled(False)

    def destroy(self) -> None:
        for nv in self._npc_visuals:  # plates are world-space entities, not children of ui_root: free them explicitly
            nv.destroy_all()
        self._npc_visuals.clear()
        if self.ui_root is not None:
            destroy(self.ui_root)
            self.ui_root = None
        if self.root is not None:
            destroy(self.root)
            self.root = None
