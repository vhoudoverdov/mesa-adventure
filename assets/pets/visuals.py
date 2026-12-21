"""Blocky 3D rigs for cosmetic familiars (Truffle Piglet, Pocket Dragonling).

`build_pet_rig(spec, parent)` returns a `PetRig` (root entity + `animate`). `PetVisual` drives a rig from a
`core.pets.CosmeticPet` in the overworld/interiors; the Catch Book Menagerie tab reuses `build_pet_rig` directly.
Forward is +Z (rig root `rotation_y = facing_deg`), feet/body origin at the pet's render position.
"""
from __future__ import annotations

import math

from ursina import Entity, color, destroy, scene
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from assets.items.pet_catalog import PetSpec

RGB = tuple[int, int, int]


def _cube(parent: Entity, pos, sc, rgb: RGB, rot=(0, 0, 0), emissive: bool = False) -> Entity:
    return Entity(
        parent=parent,
        model="cube",
        position=pos,
        scale=sc,
        rotation=rot,
        color=color.rgb32(*rgb),
        shader=unlit_shader if emissive else lit_with_shadows_shader,
        unlit=emissive,
    )


class PetRig:
    """A built pet: `root` plus the handful of pivots its idle/move animation drives."""

    def __init__(self, spec: PetSpec, parent: Entity, scale: float = 1.0, batch: bool = True) -> None:
        self.spec = spec
        self.root = Entity(parent=parent, scale=scale)
        self.body = Entity(parent=self.root)
        self.legs: list[Entity] = []
        self.wings: list[Entity] = []
        self.tail_parts: list[Entity] = []
        self.head: Entity | None = None
        self.ears: list[Entity] = []
        if spec.visual_shape == "pet_dragon":
            self._build_dragon()
        else:
            self._build_piglet()
        # Merge the static (non-animated) cubes under each pivot into one GeomNode per pivot: ~25 draw calls -> ~10.
        # Animated pivots (legs, wings, tail, head, ears, body) are referenced on `self`, so they are left intact.
        # No-op in headless mode (wiki export / geometry audits still see the original primitives).
        from world.mesh_utils import batch_rig_static_bones

        if batch:  # off for the Catch Book icon sprite, which reads the individual cubes back
            batch_rig_static_bones(self)

    # ------------------------------------------------------------------ piglet (pink with black markings)
    def _build_piglet(self) -> None:
        pink = (244, 168, 184)
        pink_d = (226, 132, 156)
        black = (28, 24, 30)
        b = self.body
        _cube(b, (0.0, 0.27, 0.0), (0.30, 0.26, 0.46), pink)
        _cube(b, (0.0, 0.355, -0.07), (0.315, 0.10, 0.20), black)             # black saddle patch (wider/higher = no z-fight)
        _cube(b, (-0.15, 0.20, 0.10), (0.02, 0.10, 0.12), black)              # flank spot (proud of the body side)
        # head pivot (nods while trotting)
        self.head = Entity(parent=b, position=(0.0, 0.33, 0.20))
        _cube(self.head, (0.0, 0.0, 0.10), (0.24, 0.22, 0.20), pink)
        _cube(self.head, (0.0, -0.03, 0.215), (0.14, 0.10, 0.06), pink_d)     # snout
        _cube(self.head, (-0.03, -0.03, 0.248), (0.025, 0.035, 0.02), black)  # nostrils
        _cube(self.head, (0.03, -0.03, 0.248), (0.025, 0.035, 0.02), black)
        _cube(self.head, (0.075, 0.045, 0.200), (0.085, 0.085, 0.02), black)   # black eye patch (right side)
        _cube(self.head, (-0.075, 0.045, 0.205), (0.04, 0.045, 0.02), black)  # left eye
        _cube(self.head, (0.075, 0.05, 0.214), (0.03, 0.03, 0.02), (250, 250, 252), emissive=True)  # eye glint on patch
        for sx in (-1.0, 1.0):
            ear = Entity(parent=self.head, position=(sx * 0.085, 0.11, 0.03))
            _cube(ear, (sx * 0.02, 0.0, 0.0), (0.08, 0.10, 0.07), black, rot=(0, 0, -sx * 24.0))
            self.ears.append(ear)
        # legs: pivot at hip so they can swing
        for lx, lz in ((-0.09, 0.15), (0.09, 0.15), (-0.09, -0.15), (0.09, -0.15)):
            hip = Entity(parent=b, position=(lx, 0.15, lz))
            _cube(hip, (0.0, -0.065, 0.0), (0.075, 0.13, 0.075), pink)
            _cube(hip, (0.0, -0.135, 0.0), (0.082, 0.045, 0.082), black)    # hoof
            self.legs.append(hip)
        # curly tail
        t1 = Entity(parent=b, position=(0.0, 0.36, -0.235))
        _cube(t1, (0.0, 0.0, -0.025), (0.045, 0.045, 0.06), pink_d)
        _cube(t1, (0.0, 0.035, -0.055), (0.045, 0.045, 0.045), pink_d)
        self.tail_parts.append(t1)

    # ------------------------------------------------------------------ dragonling (red, floating)
    def _build_dragon(self) -> None:
        red = (206, 40, 46)
        red_d = (150, 24, 36)
        wing_c = (178, 30, 44)
        cream = (246, 196, 112)
        b = self.body
        _cube(b, (0.0, 0.0, 0.0), (0.22, 0.22, 0.36), red)
        _cube(b, (0.0, -0.085, 0.02), (0.17, 0.08, 0.30), cream)              # belly plates
        for z in (-0.10, 0.0, 0.10):
            _cube(b, (0.0, 0.125, z), (0.04, 0.05, 0.05), cream)               # dorsal spikes
        self.head = Entity(parent=b, position=(0.0, 0.07, 0.17))
        _cube(self.head, (0.0, 0.0, 0.09), (0.20, 0.18, 0.20), red)
        _cube(self.head, (0.0, -0.03, 0.215), (0.12, 0.09, 0.10), red_d)      # snout
        _cube(self.head, (-0.03, -0.01, 0.268), (0.02, 0.02, 0.02), (24, 12, 14))
        _cube(self.head, (0.03, -0.01, 0.268), (0.02, 0.02, 0.02), (24, 12, 14))
        for sx in (-1.0, 1.0):
            _cube(self.head, (sx * 0.085, 0.035, 0.192), (0.045, 0.05, 0.02), (255, 224, 70), emissive=True)  # eyes
            _cube(self.head, (sx * 0.06, 0.135, 0.06), (0.04, 0.09, 0.04), cream, rot=(-20, 0, sx * 10.0))    # horns
        # wings: pivot at the shoulder; membrane + leading-edge spar
        for sx in (-1.0, 1.0):
            w = Entity(parent=b, position=(sx * 0.11, 0.09, 0.02))
            _cube(w, (sx * 0.16, 0.0, -0.02), (0.30, 0.02, 0.22), wing_c)
            _cube(w, (sx * 0.16, 0.012, 0.075), (0.30, 0.03, 0.035), red_d)
            _cube(w, (sx * 0.31, 0.012, -0.02), (0.035, 0.03, 0.17), red_d)
            self.wings.append(w)
        # tail: three tapering segments with a cream spade tip
        t1 = Entity(parent=b, position=(0.0, -0.01, -0.17))
        _cube(t1, (0.0, 0.0, -0.08), (0.12, 0.12, 0.17), red)
        t2 = Entity(parent=t1, position=(0.0, 0.0, -0.17))
        _cube(t2, (0.0, 0.0, -0.07), (0.085, 0.085, 0.15), red)
        t3 = Entity(parent=t2, position=(0.0, 0.0, -0.14))
        _cube(t3, (0.0, 0.0, -0.03), (0.10, 0.10, 0.06), cream)
        self.tail_parts = [t1, t2, t3]
        # tucked feet
        for sx in (-1.0, 1.0):
            _cube(b, (sx * 0.07, -0.135, 0.09), (0.05, 0.05, 0.07), red_d)

    # ------------------------------------------------------------------ animation
    def animate(self, t: float, moving: bool, speed: float = 0.0, sitting: bool = False) -> None:
        if self.spec.visual_shape == "pet_dragon":
            flap = math.sin(t * (13.0 if moving else 8.5)) * (34.0 if moving else 24.0)
            for i, w in enumerate(self.wings):
                w.rotation_z = flap if i == 1 else -flap
            sway = math.sin(t * 3.1)
            for i, seg in enumerate(self.tail_parts):
                seg.rotation_y = sway * (9.0 + 5.0 * i)
            self.body.rotation_x = (-8.0 if moving else 0.0) + math.sin(t * 2.6) * 2.5
            if self.head is not None:
                self.head.rotation_x = math.sin(t * 2.1) * 4.0
            return
        # piglet
        if sitting:
            self.body.rotation_x = -14.0
            self.body.y = -0.035
            for hip in self.legs:
                hip.rotation_x = 0.0
        else:
            self.body.rotation_x = 0.0
            self.body.y = abs(math.sin(t * 9.0)) * 0.03 if moving else 0.0
            swing = 34.0 if moving else 0.0
            for i, hip in enumerate(self.legs):
                phase = 0.0 if i in (0, 3) else math.pi
                hip.rotation_x = math.sin(t * 9.0 + phase) * swing
        if self.head is not None:
            self.head.rotation_x = (math.sin(t * 9.0) * 4.0) if moving else (math.sin(t * 1.7) * 5.0 + 3.0)
        for t1 in self.tail_parts:
            t1.rotation_z = math.sin(t * (10.0 if moving else 3.0)) * 12.0
        for i, ear in enumerate(self.ears):
            ear.rotation_z = math.sin(t * 7.0 + i * 1.6) * (7.0 if moving else 3.0)

    def set_enabled(self, enabled: bool) -> None:
        self.root.enabled = enabled

    def destroy(self) -> None:
        destroy(self.root)


def build_pet_rig(spec: PetSpec, parent: Entity, scale: float = 1.0, batch: bool = True) -> PetRig:
    return PetRig(spec, parent, scale, batch)


class PetVisual:
    """Renders a `core.pets.CosmeticPet` (rig + soft ground shadow). One instance at a time."""

    def __init__(self, pet, world_parent: Entity | None = None) -> None:
        self.pet = pet
        parent = world_parent if world_parent is not None else scene
        self.rig = PetRig(pet.spec, parent)
        self.shadow = Entity(
            parent=parent,
            model="quad",
            rotation_x=90,
            scale=(0.5, 0.5, 1.0),
            color=color.rgba32(10, 14, 24, 80),
            shader=unlit_shader,
            unlit=True,
        )
        self.update(0.0, 0.0, visible=True)

    def update(self, dt: float, time_s: float, visible: bool = True) -> None:
        p = self.pet
        self.rig.set_enabled(visible)
        self.shadow.enabled = visible
        if not visible:
            return
        self.rig.root.position = (p.x, p.y, p.z)
        self.rig.root.rotation_y = p.facing_deg
        self.rig.animate(p.phase, p.moving, p.speed_now, sitting=p.is_sitting)
        lift = max(0.0, p.y - p.ground_y)
        self.shadow.position = (p.x, p.ground_y + 0.03, p.z)
        k = max(0.55, 1.0 - lift * 0.28)
        base = 0.62 if p.is_hover else 0.52
        self.shadow.scale = (base * k, base * k, 1.0)

    def destroy(self) -> None:
        self.rig.destroy()
        destroy(self.shadow)
