"""Batched Ursina interior for the specialty shops (static geometry in 2 draw calls, shopkeeper as a live NPC).

One generic room, four themes (`ShopSite.theme`): cloth tailor (lavender plaster, bolts of cloth, mannequins),
tanner (hides, saddles, ranged kit), trapper's lodge (log walls, antlers, fur rugs, a hearth) and the Deepforge
(dressed stone, glowing hearth, anvil, shields and maces on the wall).
"""
from __future__ import annotations

from ursina import Entity, camera, color, destroy
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from assets.npcs.townsfolk_visual import TownsfolkVisual
from world.door_props import emit_planked_door
from world.mesh_utils import release_static_mesh_buffers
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
}


def _batch_bucket(bucket: Entity, emissive: bool = False) -> None:
    if not bucket.children:
        return
    mesh = bucket.combine(auto_destroy=True)
    bucket.shader = unlit_shader if emissive else lit_with_shadows_shader
    bucket.unlit = emissive
    release_static_mesh_buffers(mesh)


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
        cz = COUNTER_Z
        box((0.0, 0.55, cz), (COUNTER_HALF[0] * 2, 1.10, COUNTER_HALF[1] * 2), th["wain"])
        box((0.0, 1.13, cz), (COUNTER_HALF[0] * 2 + 0.2, 0.08, COUNTER_HALF[1] * 2 + 0.16), th["fa"])
        box((0.0, 1.20, cz - COUNTER_HALF[1] + 0.02), (COUNTER_HALF[0] * 2 + 0.2, 0.05, 0.05), gold)
        box((1.5, 1.22, cz), (0.5, 0.05, 0.36), (238, 228, 200))        # ledger
        box((-1.6, 1.28, cz), (0.30, 0.16, 0.24), iron)                    # till
        # Banner on the north wall behind the keeper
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
        hx = HALL_HALF_X
        cols = ((176, 48, 74), (52, 92, 170), (230, 196, 70), (66, 150, 108), (150, 84, 170), (236, 232, 222))
        for side in (-1, 1):
            for i, rgb in enumerate(cols):                             # bolts of cloth stacked on the racks
                box((side * (hx - 0.55), 1.30 + (i // 3) * 0.34, -2.0 + (i % 3) * 0.95), (0.62, 0.30, 0.82), rgb)
            for k in range(2):                                         # mannequin: stand, torso, head
                mz = 3.2 + k * 0.7
                box((side * (hx - 0.55), 1.60, mz), (0.10, 0.85, 0.10), th["beam"])
                box((side * (hx - 0.55), 2.30, mz), (0.46, 0.62, 0.30), cols[(k + (side > 0) * 2) % 6])
                box((side * (hx - 0.55), 2.78, mz), (0.22, 0.24, 0.22), (226, 200, 172))

    def _dress_tudor_leather(self, box, glow, th) -> None:
        hx = HALL_HALF_X
        for side in (-1, 1):
            for i in range(4):                                         # hung hides (skip those over East windows)
                hz_p = -3.2 + i * 1.2
                if side > 0 and any(abs(hz_p - wz) < 1.7 for wz in (-2.6, 2.6)):
                    continue
                box((side * (hx - 0.12), 3.4, hz_p), (0.05, 2.0, 0.85), (112 + i * 14, 72 + i * 8, 44))
            for i in range(3):                                         # boots on the rack + a crossbow
                box((side * (hx - 0.55), 1.30, -2.0 + i * 0.95), (0.50, 0.30, 0.74), (84, 54, 34))
            box((side * (hx - 0.55), 2.25, 3.6), (0.12, 0.12, 1.4), (92, 60, 38))
            box((side * (hx - 0.55), 2.25, 3.6), (0.10, 0.9, 0.10), (92, 60, 38))
        box((0.0, 0.34, -3.6), (1.1, 0.5, 0.7), (96, 62, 38))             # saddle block
        box((0.0, 0.66, -3.6), (0.9, 0.16, 0.5), (120, 80, 48))

    def _dress_lodge(self, box, glow, th) -> None:
        hx, hz = HALL_HALF_X, HALL_HALF_Z
        for i in range(8):                                             # horizontal log courses on the walls
            box((0.0, 1.6 + i * 0.5, -hz + 0.05), (hx * 2, 0.06, 0.05), th["beam"])
        for z0 in (-2.4, 2.4):                                         # antler mounts
            box((-hx + 0.16, 4.6, z0), (0.10, 0.5, 0.6), (210, 196, 170))
        box((hx - 0.4, 0.36, -3.8), (0.9, 0.5, 1.6), (232, 232, 240))     # snowy fur rug stack
        for i in range(3):                                             # rods leaning on the rack
            box((-hx + 0.5, 1.55, -2.0 + i * 0.7), (0.05, 1.6, 0.05), (130, 94, 56), rot=(0.0, 0.0, 12.0))
        box((hx - 0.55, 1.30, -2.0), (0.7, 0.3, 0.8), (186, 130, 74))     # bundled pelts
        box((hx - 0.55, 1.30, -0.4), (0.7, 0.3, 0.8), (150, 108, 64))
        box((hx - 0.55, 1.30, 3.6), (0.7, 0.3, 0.8), (196, 196, 204))
        # stone hearth with a fire on the east wall (clear of East rack at z<=4.9)
        box((hx - 0.5, 1.0, 5.5), (0.8, 2.0, 1.2), (96, 100, 110))
        glow((hx - 0.915, 0.8, 5.5), (0.05, 0.9, 0.8), th["glow"])

    def _dress_forge(self, box, glow, th) -> None:
        hx, hz = HALL_HALF_X, HALL_HALF_Z
        box((-hx + 1.55, 0.46, -3.6), (0.9, 0.9, 1.4), (58, 60, 70))       # anvil block + horn
        box((-hx + 1.55, 1.0, -3.6), (0.7, 0.16, 1.6), (36, 38, 44))
        box((-hx + 1.55, 1.0, -4.5), (0.4, 0.14, 0.4), (36, 38, 44))
        box((hx - 1.2, 1.2, -4.6), (1.5, 2.4, 1.5), (84, 56, 48))          # forge hearth
        glow((hx - 1.2, 1.2, -3.84), (1.0, 0.8, 0.04), (255, 130, 40))
        for i, rgb in enumerate(((176, 60, 52), (60, 96, 176), (214, 176, 70), (96, 150, 96))):   # shields on the wall
            box((-hx + 0.14, 3.2 + (i % 2) * 1.5, -3.0 + (i // 2) * 2.4 + 0.0), (0.06, 1.1, 0.9), rgb)
            box((-hx + 0.19, 3.2 + (i % 2) * 1.5, -3.0 + (i // 2) * 2.4), (0.04, 0.5, 0.4), th["trim"])
        for i in range(4):                                             # maces on the east rack
            box((hx - 0.55, 1.30, -0.5 + i * 0.5), (0.7, 0.10, 0.12), (150, 156, 168))
            box((hx - 0.2, 1.30, -0.5 + i * 0.5), (0.14, 0.22, 0.22), (150, 156, 168))
        box((hx - 0.55, 1.30, 3.6), (0.7, 0.3, 0.9), (190, 150, 74))       # ingot stack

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
