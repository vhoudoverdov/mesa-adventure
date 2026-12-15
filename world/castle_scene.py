"""3D Ursina placeholder interior scene for Crownwatch Castle (batched blank stone room & exit door)."""
from __future__ import annotations

from ursina import AmbientLight, DirectionalLight, Entity, Vec4, color, destroy
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from world.castle_data import CASTLE_CEIL_Y, CASTLE_HALF_X, CASTLE_HALF_Z, CastleWorldData
from world.mesh_utils import destroy_scene_light, release_static_mesh_buffers
from world.door_props import emit_planked_door


class CastleScene:
    """Minimal batched blank dressed-stone castle chamber with a South exit gate back to Crownwatch Village."""

    def __init__(self, data: CastleWorldData) -> None:
        self.data = data
        self.root = Entity(enabled=False)
        self._lit_root = Entity(parent=self.root)
        self._unlit_root = Entity(parent=self.root)

        self._amb = AmbientLight(parent=self.root, color=Vec4(0.60, 0.62, 0.66, 1.0))
        self._dir = DirectionalLight(parent=self.root, shadows=False, color=Vec4(0.88, 0.86, 0.82, 1.0))
        self._dir.look_at((0.30, -1.0, 0.25))

        self._build_blank_room()
        release_static_mesh_buffers(self._lit_root.combine(auto_destroy=True))
        release_static_mesh_buffers(self._unlit_root.combine(auto_destroy=True))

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

    def _build_blank_room(self) -> None:
        hx, hz, cy = CASTLE_HALF_X, CASTLE_HALF_Z, CASTLE_CEIL_Y
        floor_stone = (144, 150, 158)
        wall_stone = (166, 172, 180)
        trim_stone = (128, 134, 144)
        ceil_stone = (118, 124, 132)
        oak_door = (86, 54, 34)
        iron = (42, 46, 54)
        gold = (224, 186, 76)
        torch_glow = (255, 214, 112)

        # Blank stone floor, four perimeter walls, and ceiling slab (zero coplanar overlapping faces)
        wall_t = 0.50
        self._box((0.0, -0.20, 0.0), (hx * 2.0 + 1.0, 0.40, hz * 2.0 + 1.0), floor_stone)
        self._box((0.0, cy * 0.5, hz + wall_t * 0.5), (hx * 2.0 + 1.0, cy, wall_t), wall_stone)
        self._box((0.0, cy * 0.5, -hz - wall_t * 0.5), (hx * 2.0 + 1.0, cy, wall_t), wall_stone)
        self._box((-hx - wall_t * 0.5, cy * 0.5, 0.0), (wall_t, cy, hz * 2.0), wall_stone)
        self._box((hx + wall_t * 0.5, cy * 0.5, 0.0), (wall_t, cy, hz * 2.0), wall_stone)
        self._box((0.0, cy + 0.20, 0.0), (hx * 2.0 + 1.0, 0.40, hz * 2.0 + 1.0), ceil_stone)

        # Framed South exit double-doors (stepped cleanly proud of the South wall at z = -hz)
        self._box((0.0, 1.80, -hz + 0.10), (2.90, 3.60, 0.20), trim_stone)
        emit_planked_door(
            lambda pos, sc, rgb: self._box(pos, sc, rgb),
            axis="z", u_c=0.0, y_c=1.62, n_ref=-hz + 0.20, out_s=1.0,
            door_w=2.20, door_h=3.18, wood_rgb=oak_door, batten_rgb=(58, 36, 20),
            iron_rgb=iron, hardware_rgb=gold, double_door=True, seed_tag=71,
        )
        for lx in (-1.92, 1.92):
            self._box((lx, 2.36, -hz + 0.14), (0.10, 0.10, 0.28), iron)
            self._box((lx, 2.54, -hz + 0.26), (0.24, 0.30, 0.24), torch_glow, emissive=True)

    def set_active(self, active: bool) -> None:
        self.root.enabled = active

    def destroy(self) -> None:
        """Detach interior lights and destroy the castle 3D root."""
        destroy_scene_light(self._amb)
        destroy_scene_light(self._dir)
        self._amb = None
        self._dir = None
        if self.root is not None:
            destroy(self.root)
            self.root = None
