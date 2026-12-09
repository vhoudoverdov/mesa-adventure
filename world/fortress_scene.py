"""3D Ursina interior scene for the Hollow Tree Fortress (batched hollow-bark hideout, treasure chest & explorer notes)."""
from __future__ import annotations

from ursina import AmbientLight, DirectionalLight, Entity, Vec4, color
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from world.candle_props import add_votive_candle_cluster
from world.fortress_data import (
    FORTRESS_CEIL_Y,
    FORTRESS_CHEST_POS,
    FORTRESS_HALF_X,
    FORTRESS_HALF_Z,
    FORTRESS_NOTES_BOARD_POS,
    FortressWorldData,
)


class FortressScene:
    """Cozy hollow-tree woodland hideout with batched bark walls, Forestmen treasure chest, and explorer notes board."""

    def __init__(self, data: FortressWorldData) -> None:
        self.data = data
        self.root = Entity(enabled=False)
        self._lit_root = Entity(parent=self.root)
        self._unlit_root = Entity(parent=self.root)

        self._amb = AmbientLight(parent=self.root, color=Vec4(0.56, 0.52, 0.46, 1.0))
        self._dir = DirectionalLight(parent=self.root, shadows=False, color=Vec4(0.86, 0.78, 0.64, 1.0))
        self._dir.look_at((0.35, -1.0, 0.25))

        self._chest_lid: Entity | None = None
        self._chest_gold_glow: Entity | None = None
        self._build_architecture()
        self._lit_root.combine(auto_destroy=True)
        self._unlit_root.combine(auto_destroy=True)
        self._build_dynamic_chest()

    def _box(
        self,
        pos: tuple[float, float, float],
        scale: tuple[float, float, float],
        rgb: tuple[int, int, int],
        *,
        rot: tuple[float, float, float] = (0.0, 0.0, 0.0),
        emissive: bool = False,
    ) -> Entity:
        return Entity(
            parent=self._unlit_root if emissive else self._lit_root,
            model="cube",
            position=pos,
            scale=scale,
            rotation=rot,
            color=color.rgb32(*rgb),
            shader=unlit_shader if emissive else lit_with_shadows_shader,
            unlit=emissive,
        )

    def _build_architecture(self) -> None:
        hx, hz, cy = FORTRESS_HALF_X, FORTRESS_HALF_Z, FORTRESS_CEIL_Y
        bark = (86, 52, 30)
        bark_dark = (62, 36, 20)
        timber = (128, 86, 48)
        floor_plank = (104, 72, 44)
        stone = (118, 122, 128)
        moss_green = (44, 108, 54)
        forest_rug = (38, 92, 48)
        gold = (228, 188, 72)
        iron = (44, 48, 56)
        lantern_glow = (255, 212, 118)
        parchment = (238, 224, 188)
        wax_red = (196, 44, 44)

        # Floor planks & woven Sherwood green runner rug
        self._box((0.0, -0.18, 0.0), (hx * 2.0 + 0.6, 0.36, hz * 2.0 + 0.6), floor_plank)
        self._box((0.0, 0.015, -0.8), (2.6, 0.03, 13.6), forest_rug)
        self._box((0.0, 0.022, -0.8), (2.1, 0.02, 13.1), (52, 122, 62))

        # Hollow-tree bark perimeter walls + mossy stone base wainscoting
        wall_t = 0.45
        self._box((0.0, cy * 0.5, hz + wall_t * 0.5), (hx * 2.0 + 1.0, cy, wall_t), bark)
        self._box((0.0, cy * 0.5, -hz - wall_t * 0.5), (hx * 2.0 + 1.0, cy, wall_t), bark)
        self._box((-hx - wall_t * 0.5, cy * 0.5, 0.0), (wall_t, cy, hz * 2.0 + 1.0), bark)
        self._box((hx + wall_t * 0.5, cy * 0.5, 0.0), (wall_t, cy, hz * 2.0 + 1.0), bark)
        # Mossy stone dado around lower walls
        self._box((0.0, 0.45, hz - 0.08), (hx * 2.0, 0.90, 0.22), stone)
        self._box((-hx + 0.08, 0.45, 0.0), (0.22, 0.90, hz * 2.0), stone)
        self._box((hx - 0.08, 0.45, 0.0), (0.22, 0.90, hz * 2.0), stone)

        # Flared interior tree-root buttresses & overhead timber rafters
        for rx in (-hx + 0.55, hx - 0.55):
            for rz in (-5.5, 0.0, 5.5):
                self._box((rx, cy * 0.5, rz), (0.85, cy, 0.95), bark_dark)
                self._box((rx * 0.90, 0.35, rz), (1.15, 0.70, 1.25), moss_green)
        for rz in (-5.5, 0.0, 5.5):
            self._box((0.0, cy - 0.35, rz), (hx * 2.0, 0.38, 0.44), bark_dark)
        self._box((0.0, cy + 0.16, 0.0), (hx * 2.0 + 0.8, 0.32, hz * 2.0 + 0.8), bark_dark)

        # South Exit Oak Doorway (clean Z separation from wall & stone surround)
        self._box((0.0, 1.45, -hz + 0.08), (2.25, 2.90, 0.20), stone)
        self._box((0.0, 1.32, -hz + 0.24), (1.58, 2.48, 0.12), bark_dark)
        self._box((0.52, 1.28, -hz + 0.33), (0.12, 0.12, 0.06), gold)

        # North Root Dais (where the Forestmen Treasure Chest sits)
        cx, cz = FORTRESS_CHEST_POS
        self._box((cx, 0.22, cz), (3.0, 0.44, 1.85), bark_dark)
        self._box((cx, 0.45, cz), (2.6, 0.06, 1.55), moss_green)

        # West Wall: Pinned Explorer Notes Board (3 parchments with red wax seals!)
        nx, nz = FORTRESS_NOTES_BOARD_POS
        self._box((-hx + 0.22, 1.68, nz), (0.16, 1.48, 2.45), bark_dark)
        self._box((-hx + 0.30, 1.68, nz), (0.08, 1.26, 2.20), timber)
        for noff, nh in ((-0.68, 0.54), (0.02, 0.62), (0.68, 0.52)):
            self._box((-hx + 0.36, 1.70 + (noff * 0.08), nz + noff), (0.04, nh, 0.48), parchment)
            self._box((-hx + 0.39, 1.70 + (noff * 0.08) + nh * 0.38, nz + noff), (0.04, 0.09, 0.09), wax_red)

        # East Planning Table, candles, stool, & archery target
        self._box((4.6, 0.86, 0.5), (1.9, 0.16, 3.1), timber)
        for lx in (3.85, 5.35):
            for lz in (-0.85, 1.85):
                self._box((lx, 0.42, lz), (0.18, 0.84, 0.18), bark_dark)
        # Map scroll & melty votive candle cluster on planning table
        self._box((4.55, 0.96, 0.4), (0.95, 0.03, 1.35), parchment)
        add_votive_candle_cluster(
            self._lit_root,
            self._unlit_root,
            (4.85, 0.94, 1.35),
            variant="trio_stub",
            scale=0.95,
            yaw_deg=28.0,
            phase_seed=5.0,
        )
        # Archery target leaning against East wall
        self._box((hx - 0.35, 1.25, -4.6), (0.24, 1.20, 1.20), (212, 182, 108))
        self._box((hx - 0.48, 1.25, -4.6), (0.06, 0.72, 0.72), (236, 232, 224))
        self._box((hx - 0.52, 1.25, -4.6), (0.06, 0.36, 0.36), wax_red)

        # Corner supply barrels
        for bx, bz in ((-6.0, 6.7), (6.0, 6.7), (-5.8, -6.5), (5.8, -6.5)):
            self._box((bx, 0.52, bz), (0.86, 1.04, 0.86), timber)
            self._box((bx, 0.78, bz), (0.90, 0.10, 0.90), iron)
            self._box((bx, 0.28, bz), (0.90, 0.10, 0.90), iron)

        # Warm hanging Forestmen amber lanterns
        for lx, lz in ((-3.4, -3.5), (3.4, -3.5), (-3.4, 3.8), (3.4, 3.8)):
            self._box((lx, cy - 0.95, lz), (0.06, 0.95, 0.06), iron)
            self._box((lx, cy - 1.52, lz), (0.34, 0.42, 0.34), lantern_glow, emissive=True)

    def _build_dynamic_chest(self) -> None:
        """Build the interactive Forestmen Treasure Chest whose lid opens when looted."""
        cx, cz = FORTRESS_CHEST_POS
        wood = color.rgb32(94, 56, 28)
        gold = color.rgb32(236, 196, 68)
        iron = color.rgb32(48, 52, 62)

        chest_root = Entity(parent=self.root, position=(cx, 0.48, cz))
        Entity(parent=chest_root, model="cube", position=(0.0, 0.32, 0.0), scale=(1.32, 0.64, 0.82), color=wood, shader=lit_with_shadows_shader)
        Entity(parent=chest_root, model="cube", position=(0.0, 0.32, -0.42), scale=(1.36, 0.12, 0.06), color=iron, shader=lit_with_shadows_shader)
        Entity(parent=chest_root, model="cube", position=(0.0, 0.42, -0.44), scale=(0.24, 0.22, 0.08), color=gold, shader=lit_with_shadows_shader)

        # Lid pivot at rear top edge so opening swings it cleanly back
        self._chest_lid = Entity(parent=chest_root, position=(0.0, 0.64, 0.40))
        Entity(parent=self._chest_lid, model="cube", position=(0.0, 0.14, -0.40), scale=(1.34, 0.28, 0.84), color=wood, shader=lit_with_shadows_shader)
        Entity(parent=self._chest_lid, model="cube", position=(0.0, 0.16, -0.40), scale=(1.38, 0.10, 0.88), color=gold, shader=lit_with_shadows_shader)

        # Glowing coin pile inside the chest
        self._chest_gold_glow = Entity(
            parent=chest_root,
            model="cube",
            position=(0.0, 0.56, 0.0),
            scale=(1.08, 0.16, 0.62),
            color=color.rgb32(252, 214, 78),
            shader=unlit_shader,
            unlit=True,
        )

    def sync_chest(self) -> None:
        if self._chest_lid is not None:
            self._chest_lid.rotation_x = -68.0 if self.data.chest_looted else 0.0
        if self._chest_gold_glow is not None:
            self._chest_gold_glow.enabled = not self.data.chest_looted

    def set_active(self, active: bool) -> None:
        self.root.enabled = active
        if active:
            self.sync_chest()
