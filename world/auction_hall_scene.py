"""Batched Ursina interior for the Crownwatch Auction House hall (static geometry in 2 draw calls).

Live parts (a handful of entities): the parchment cards on the west-wall lot board take the rarity colour of the
listings currently on the block, and the two plinths glow with the dearest piece up for sale.
"""
from __future__ import annotations

import math

from ursina import Entity, camera, color, destroy
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from assets.npcs.townsfolk_visual import TownsfolkVisual
from world.auction_hall_data import (
    BOARD_Z,
    HALL_CEIL_Y,
    HALL_HALF_X,
    HALL_HALF_Z,
    ROSTRUM_POS,
    AuctionHallWorldData,
)
from world.door_props import emit_planked_door
from world.mesh_utils import release_static_mesh_buffers
from world.window_props import emit_pinecrest_window

_RARITY_RGB = {
    "common": (214, 208, 190),
    "magic": (98, 160, 238),
    "renowned": (238, 168, 64),
    "sacred": (236, 96, 120),
}
BOARD_SLOTS = 8
_REFRESH_S = 2.0


def _batch_bucket(bucket: Entity, emissive: bool = False) -> None:
    if not bucket.children:
        return
    mesh = bucket.combine(auto_destroy=True)
    bucket.shader = unlit_shader if emissive else lit_with_shadows_shader
    bucket.unlit = emissive
    release_static_mesh_buffers(mesh)


class AuctionHallScene:
    """Warm timber salesroom: gallery benches, rostrum, lot board, display plinths, Perrin and three regulars."""

    def __init__(self, data: AuctionHallWorldData) -> None:
        self.data = data
        self.root = Entity(enabled=False)
        self.ui_root = Entity(parent=camera.ui, enabled=False)
        lit_b = Entity(parent=self.root)
        unlit_b = Entity(parent=self.root)
        self._build(lit_b, unlit_b)
        _batch_bucket(lit_b, emissive=False)
        _batch_bucket(unlit_b, emissive=True)
        self._cards: list[Entity] = []
        self._gems: list[Entity] = []
        self._build_live_parts()
        self._refresh_accum = _REFRESH_S
        self._npc_visuals: list[TownsfolkVisual] = [TownsfolkVisual(npc, self.root, self.ui_root) for npc in self.data.npcs]

    def _box(self, parent: Entity, pos, scale, rgb, rot=(0.0, 0.0, 0.0), emissive: bool = False) -> Entity:
        return Entity(
            parent=parent, model="cube", position=pos, scale=scale, rotation=rot, color=color.rgb32(*rgb),
            shader=unlit_shader if emissive else lit_with_shadows_shader, unlit=emissive,
        )

    # --- static geometry ---------------------------------------------------------------------------------------
    def _build(self, lit_b: Entity, unlit_b: Entity) -> None:
        hx, hz, cy = HALL_HALF_X, HALL_HALF_Z, HALL_CEIL_Y
        plaster, oak_dark, oak_mid, oak_warm = (178, 152, 118), (68, 44, 28), (114, 76, 46), (150, 100, 58)
        blue, gold, iron, glow = (40, 62, 120), (226, 182, 74), (44, 46, 54), (255, 214, 120)
        box = lambda pos, sc, rgb, **k: self._box(lit_b, pos, sc, rgb, **k)  # noqa: E731

        # Floor: dark slab + alternating plank strips running toward the rostrum + carpet runner
        box((0.0, -0.25, 0.0), (hx * 2 + 1.0, 0.50, hz * 2 + 1.0), (58, 40, 28))
        n = 14
        pitch = (hx * 2 - 0.24) / n
        for i in range(n):
            tone = (146, 100, 62) if i % 2 == 0 else (130, 88, 54)
            box((-hx + 0.12 + (i + 0.5) * pitch, 0.012, 0.0), (pitch - 0.03, 0.024, hz * 2 - 0.24), tone)
        box((0.0, 0.034, -0.4), (2.84, 0.020, 15.4), (112, 34, 40))
        box((0.0, 0.046, -0.4), (2.2, 0.016, 14.9), gold)
        box((0.0, 0.056, -0.4), (1.9, 0.016, 14.5), (128, 38, 44))

        # Walls (inner faces at +-hx / +-hz), ceiling, beams
        box((0.0, cy * 0.5, hz + 0.3), (hx * 2 + 1.2, cy + 0.4, 0.6), plaster)
        box((0.0, cy * 0.5, -hz - 0.3), (hx * 2 + 1.2, cy + 0.4, 0.6), plaster)
        box((hx + 0.3, cy * 0.5, 0.0), (0.6, cy + 0.4, hz * 2 + 1.2), plaster)
        box((-hx - 0.3, cy * 0.5, 0.0), (0.6, cy + 0.4, hz * 2 + 1.2), plaster)
        box((0.0, cy + 0.25, 0.0), (hx * 2 + 1.4, 0.5, hz * 2 + 1.4), oak_dark)
        for bz in (-7.5, -3.8, -0.1, 3.6, 7.3):
            box((0.0, cy - 0.22, bz), (hx * 2, 0.36, 0.32), oak_mid)
        # Dark wainscot and chair rail on all four walls (rail rests flush on top of wainscot)
        for sgn in (-1, 1):
            box((0.0, 0.70, sgn * (hz - 0.03)), (hx * 2, 1.40, 0.06), oak_mid)
            box((0.0, 1.45, sgn * (hz - 0.05)), (hx * 2, 0.10, 0.10), oak_dark)
            box((sgn * (hx - 0.03), 0.70, 0.0), (0.06, 1.40, hz * 2 - 0.12), oak_mid)
            box((sgn * (hx - 0.05), 1.45, 0.0), (0.10, 0.10, hz * 2 - 0.20), oak_dark)

        # South exit door
        box((0.0, 1.55, -hz + 0.09), (2.4, 3.1, 0.18), oak_dark)
        emit_planked_door(
            lambda pos, sc, rgb: self._box(lit_b, pos, sc, rgb),
            axis="z", u_c=0.0, y_c=1.46, n_ref=-hz + 0.18, out_s=1.0, door_w=1.92, door_h=2.86,
            wood_rgb=(96, 60, 36), batten_rgb=(62, 38, 22), iron_rgb=iron, hardware_rgb=gold, double_door=True, seed_tag=41,
        )
        self._box(unlit_b, (0.0, 3.30, -hz + 0.30), (0.52, 0.28, 0.20), glow, emissive=True)

        # East windows (Pinecrest-Inn style square leaded casements)
        for wz in (-5.2, 0.0, 5.2):
            emit_pinecrest_window(
                lambda pos, sc, rgb, emissive=False: self._box(
                    unlit_b if emissive else lit_b, pos, sc, rgb, emissive=emissive
                ),
                wall_x=hx, wz=wz, wy=3.1, size=1.7, out_x=-1.0,
            )

        # North wall: royal-blue banner with a gilt gavel emblem behind the rostrum
        box((0.0, 4.6, hz - 0.08), (5.6, 5.2, 0.08), blue)
        box((0.0, 4.6, hz - 0.14), (5.9, 0.16, 0.06), gold)
        box((0.0, 7.30, hz - 0.14), (5.9, 0.16, 0.06), gold)
        box((0.0, 4.9, hz - 0.16), (1.9, 0.52, 0.06), gold, rot=(0.0, 0.0, 28.0))          # gavel head
        box((0.0, 4.2, hz - 0.16), (0.20, 2.0, 0.06), gold, rot=(0.0, 0.0, 28.0))          # gavel haft
        box((0.0, 3.0, hz - 0.16), (1.4, 0.30, 0.06), gold)                                # sounding block

        # Rostrum: desk, front panel, gilt trim, gavel and block
        rz = ROSTRUM_POS[1]
        box((0.0, 0.55, rz + 0.20), (2.7, 1.10, 0.70), oak_mid)
        box((0.0, 0.55, rz - 0.165), (2.5, 0.90, 0.03), oak_dark)
        box((0.0, 1.13, rz + 0.20), (2.9, 0.08, 0.88), oak_warm)
        box((0.0, 1.20, rz - 0.20), (2.9, 0.05, 0.05), gold)
        box((0.0, 0.90, rz - 0.19), (1.3, 0.34, 0.02), gold)
        box((0.35, 1.22, rz + 0.15), (0.22, 0.10, 0.22), oak_dark)                         # sounding block
        box((0.22, 1.30, rz + 0.15), (0.34, 0.09, 0.09), (150, 104, 62), rot=(0.0, 30.0, 0.0))  # gavel
        box((-0.5, 1.22, rz + 0.20), (0.5, 0.05, 0.36), (238, 228, 200))                   # lot ledger

        # Gallery benches
        for bx, bz, hw, hd in self.data.benches:
            box((bx, 0.46, bz), (hw * 2, 0.10, hd * 2), oak_warm)
            box((bx, 0.82, bz - hd + 0.03), (hw * 2, 0.62, 0.06), oak_mid)                    # backrest rests flush on seat top
            for lx in (-hw + 0.18, hw - 0.18):
                box((bx + lx, 0.22, bz), (0.12, 0.44, hd * 2 - 0.1), oak_dark)

        # West-wall lot board frame (cards are live entities)
        box((-hx + 0.08, 2.35, BOARD_Z), (0.10, 2.9, 6.6), oak_dark)
        box((-hx + 0.14, 2.35, BOARD_Z), (0.04, 2.6, 6.3), (86, 58, 36))
        for k in range(1, 4):
            box((-hx + 0.18, 2.35, BOARD_Z - 3.15 + k * 1.575), (0.03, 2.6, 0.05), oak_dark)
        box((-hx + 0.10, 3.95, BOARD_Z), (0.16, 0.20, 6.8), gold)

        # Plinths (display gems are live entities on top)
        for px, pz, h in self.data.plinths:
            box((px, 0.55, pz), (h * 2 - 0.1, 1.10, h * 2 - 0.1), (200, 196, 184))
            box((px, 1.14, pz), (h * 2 + 0.06, 0.08, h * 2 + 0.06), gold)
            box((px, 0.12, pz), (h * 2 + 0.06, 0.24, h * 2 + 0.06), oak_dark)

        # Chandelier + sconces (emissive flames)
        box((0.0, cy - 2.2, 0.0), (2.6, 0.12, 0.12), iron)
        box((0.0, cy - 2.2, 0.0), (0.12, 0.12, 2.6), iron)
        box((0.0, cy - 1.2, 0.0), (0.10, 2.0, 0.10), iron)
        for dx, dz in ((-1.3, 0.0), (1.3, 0.0), (0.0, -1.3), (0.0, 1.3)):
            box((dx, cy - 1.99, dz), (0.10, 0.30, 0.10), (232, 222, 196))
            self._box(unlit_b, (dx, cy - 1.76, dz), (0.08, 0.16, 0.08), glow, emissive=True)
        for sx, sz in ((-hx + 0.30, -7.0), (-hx + 0.30, 8.0), (hx - 0.30, -7.0), (hx - 0.30, 8.0)):
            box((sx, 3.2, sz), (0.18, 0.38, 0.18), iron)
            self._box(unlit_b, (sx, 3.52, sz), (0.12, 0.16, 0.12), glow, emissive=True)

    # --- live parts --------------------------------------------------------------------------------------------
    def _build_live_parts(self) -> None:
        hx = HALL_HALF_X
        for i in range(BOARD_SLOTS):
            col, row = i % 4, i // 4
            z = BOARD_Z - 2.36 + col * 1.575
            y = 3.05 - row * 1.15
            self._cards.append(Entity(
                parent=self.root, model="cube", position=(-hx + 0.215, y, z), scale=(0.02, 0.85, 1.05),
                color=color.rgb32(*_RARITY_RGB["common"]), shader=lit_with_shadows_shader, enabled=False,
            ))
        for px, pz, h in self.data.plinths:
            self._gems.append(Entity(
                parent=self.root, model="cube", position=(px, 1.62, pz), scale=(0.34, 0.34, 0.34), rotation=(0.0, 45.0, 0.0),
                color=color.rgb32(*_RARITY_RGB["common"]), shader=unlit_shader, unlit=True, enabled=False,
            ))

    def refresh_listings(self, auction) -> None:
        """Tint the board cards and plinth gems from the live listings (rarest first)."""
        rank = {"common": 0, "magic": 1, "renowned": 2, "sacred": 3}
        rows = sorted(getattr(auction, "listings", []) or [], key=lambda l: (-rank.get(l.rarity, 0), -l.fair, l.uid))
        for i, card in enumerate(self._cards):
            if i < len(rows):
                card.color = color.rgb32(*_RARITY_RGB.get(rows[i].rarity, _RARITY_RGB["common"]))
                card.enabled = True
            else:
                card.enabled = False
        for i, gem in enumerate(self._gems):
            if i < len(rows):
                gem.color = color.rgb32(*_RARITY_RGB.get(rows[i].rarity, _RARITY_RGB["common"]))
                gem.enabled = True
            else:
                gem.enabled = False

    def update(self, time_s: float, time_of_day: float = 12.0, show_ui: bool = True, auction=None, dt: float = 0.016) -> None:
        self._refresh_accum += dt
        if auction is not None and self._refresh_accum >= _REFRESH_S:
            self._refresh_accum = 0.0
            self.refresh_listings(auction)
        for gem in self._gems:
            gem.rotation_y = (time_s * 50.0) % 360.0
            gem.y = 1.62 + 0.06 * math.sin(time_s * 2.0)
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
        self._cards.clear()
        self._gems.clear()
        if self.ui_root is not None:
            destroy(self.ui_root)
            self.ui_root = None
        if self.root is not None:
            destroy(self.root)
            self.root = None
