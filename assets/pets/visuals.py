"""Blocky 3D rigs for cosmetic familiars (piglet, dragonling, whelp, penguin chick, owlet, wyrdling).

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

# The two winged familiars share one rig; `trim` covers belly, spikes, horns and tail tip.
DRAGON_PALETTES: dict[str, dict] = {
    "pet_dragon": {
        "body": (206, 40, 46), "shade": (150, 24, 36), "wing": (178, 30, 44), "trim": (246, 196, 112),
        "nostril": (24, 12, 14), "eye": (255, 224, 70),
    },
    "pet_whelp": {
        "body": (44, 104, 214), "shade": (26, 60, 142), "wing": (34, 82, 178), "trim": (184, 198, 220), "sheen": True,
        "nostril": (10, 16, 32), "eye": (168, 244, 255),
    },
}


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
        self.orbit: Entity | None = None
        self._orbit_t = 0.0
        if spec.visual_shape == "pet_piglet":
            self._build_piglet()
        elif spec.visual_shape == "pet_chick":
            self._build_chick()
        elif spec.visual_shape == "pet_owlet":
            self._build_owlet()
        elif spec.visual_shape == "pet_wyrdling":
            self._build_wyrdling()
        else:
            self._build_dragon(DRAGON_PALETTES[spec.visual_shape])
            if spec.visual_shape == "pet_whelp":
                self._add_silver_trim(DRAGON_PALETTES[spec.visual_shape]["trim"])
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

    # ------------------------------------------------------------------ dragonling / whelp (floating)
    def _build_dragon(self, palette: dict) -> None:
        body, shade, wing_c, trim = (palette[k] for k in ("body", "shade", "wing", "trim"))
        sheen = bool(palette.get("sheen"))           # silver keeps its own colour; warm light would turn it beige
        b = self.body
        _cube(b, (0.0, 0.0, 0.0), (0.22, 0.22, 0.36), body)
        _cube(b, (0.0, -0.085, 0.02), (0.17, 0.08, 0.30), trim, emissive=sheen)              # belly plates
        for z in (-0.10, 0.0, 0.10):
            _cube(b, (0.0, 0.125, z), (0.04, 0.05, 0.05), trim, emissive=sheen)               # dorsal spikes
        self.head = Entity(parent=b, position=(0.0, 0.07, 0.17))
        _cube(self.head, (0.0, 0.0, 0.09), (0.20, 0.18, 0.20), body)
        _cube(self.head, (0.0, -0.03, 0.215), (0.12, 0.09, 0.10), shade)      # snout
        _cube(self.head, (-0.03, -0.01, 0.268), (0.02, 0.02, 0.02), palette["nostril"])
        _cube(self.head, (0.03, -0.01, 0.268), (0.02, 0.02, 0.02), palette["nostril"])
        for sx in (-1.0, 1.0):
            _cube(self.head, (sx * 0.085, 0.035, 0.192), (0.045, 0.05, 0.02), palette["eye"], emissive=True)  # eyes
            _cube(self.head, (sx * 0.06, 0.135, 0.06), (0.04, 0.09, 0.04), trim, rot=(-20, 0, sx * 10.0), emissive=sheen)    # horns
        # wings: pivot at the shoulder; membrane + leading-edge spar
        for sx in (-1.0, 1.0):
            w = Entity(parent=b, position=(sx * 0.11, 0.09, 0.02))
            _cube(w, (sx * 0.16, 0.0, -0.02), (0.30, 0.02, 0.22), wing_c)
            _cube(w, (sx * 0.16, 0.012, 0.075), (0.30, 0.03, 0.035), shade)
            _cube(w, (sx * 0.31, 0.012, -0.02), (0.035, 0.03, 0.17), shade)
            self.wings.append(w)
        # tail: three tapering segments with a trim spade tip
        t1 = Entity(parent=b, position=(0.0, -0.01, -0.17))
        _cube(t1, (0.0, 0.0, -0.08), (0.12, 0.12, 0.17), body)
        t2 = Entity(parent=t1, position=(0.0, 0.0, -0.17))
        _cube(t2, (0.0, 0.0, -0.07), (0.085, 0.085, 0.15), body)
        t3 = Entity(parent=t2, position=(0.0, 0.0, -0.14))
        _cube(t3, (0.0, 0.0, -0.03), (0.10, 0.10, 0.06), trim, emissive=sheen)
        self.tail_parts = [t1, t2, t3]
        # tucked feet
        for sx in (-1.0, 1.0):
            _cube(b, (sx * 0.07, -0.135, 0.09), (0.05, 0.05, 0.07), shade)

    def _add_silver_trim(self, silver: RGB) -> None:
        """The whelp's extra silver: brow ridge, wing claws and edge, tail blade and toe claws."""
        _cube(self.head, (0.0, 0.097, 0.13), (0.14, 0.022, 0.07), silver, emissive=True)
        for sx, wing in zip((-1.0, 1.0), self.wings):
            _cube(wing, (sx * 0.335, 0.014, 0.085), (0.045, 0.04, 0.06), silver, emissive=True)     # claw at the wing tip
            _cube(wing, (sx * 0.16, 0.0, -0.138), (0.26, 0.024, 0.02), silver, emissive=True)       # trailing edge
        _cube(self.tail_parts[-1], (0.0, 0.0, -0.08), (0.05, 0.05, 0.05), silver, emissive=True)
        for sx in (-1.0, 1.0):
            _cube(self.body, (sx * 0.07, -0.145, 0.133), (0.04, 0.025, 0.022), silver, emissive=True)

    # ------------------------------------------------------------------ penguin chick (ground)
    def _build_chick(self) -> None:
        down, dark, white = (150, 160, 176), (52, 56, 70), (238, 240, 244)
        orange, red, gold = (240, 146, 40), (214, 48, 56), (240, 196, 70)
        b = self.body
        _cube(b, (0.0, 0.215, 0.0), (0.28, 0.29, 0.23), down)
        _cube(b, (0.0, 0.19, 0.118), (0.19, 0.20, 0.02), white)                  # belly
        _cube(b, (0.0, 0.372, 0.01), (0.248, 0.055, 0.225), red)                  # scarf
        _cube(b, (0.08, 0.305, 0.132), (0.055, 0.11, 0.022), red)                 # scarf end
        _cube(b, (-0.025, 0.318, 0.135), (0.055, 0.055, 0.04), gold, emissive=True)   # brass bell
        self.head = Entity(parent=b, position=(0.0, 0.39, 0.02))
        _cube(self.head, (0.0, 0.09, 0.0), (0.23, 0.18, 0.20), down)
        _cube(self.head, (0.0, 0.185, -0.005), (0.19, 0.03, 0.18), dark)          # cap
        _cube(self.head, (0.0, 0.08, 0.102), (0.18, 0.13, 0.015), white)          # face
        for sx in (-1.0, 1.0):
            _cube(self.head, (sx * 0.048, 0.105, 0.114), (0.032, 0.038, 0.014), dark)
        _cube(self.head, (0.0, 0.06, 0.135), (0.06, 0.038, 0.06), orange)         # beak
        for sx in (-1.0, 1.0):                                                    # flippers
            w = Entity(parent=b, position=(sx * 0.15, 0.31, 0.0))
            _cube(w, (sx * 0.015, -0.08, 0.0), (0.035, 0.17, 0.10), dark)
            self.wings.append(w)
        for sx in (-1.0, 1.0):
            hip = Entity(parent=b, position=(sx * 0.07, 0.075, 0.02))
            _cube(hip, (0.0, -0.035, 0.0), (0.05, 0.05, 0.05), orange)
            _cube(hip, (0.0, -0.062, 0.035), (0.085, 0.026, 0.12), orange)        # webbed foot
            self.legs.append(hip)
        tail = Entity(parent=b, position=(0.0, 0.11, -0.115))
        _cube(tail, (0.0, 0.0, -0.025), (0.08, 0.05, 0.07), dark)
        self.tail_parts.append(tail)

    # ------------------------------------------------------------------ owlet (floating)
    def _build_owlet(self) -> None:
        navy, ink, parchment = (48, 56, 112), (18, 18, 30), (232, 218, 182)
        amber, gold = (255, 176, 36), (222, 156, 52)
        b = self.body
        _cube(b, (0.0, -0.04, 0.0), (0.22, 0.22, 0.19), navy)
        _cube(b, (0.0, -0.055, 0.098), (0.15, 0.15, 0.02), parchment)             # breast
        for x, y in ((-0.035, -0.03), (0.035, -0.03), (0.0, -0.085)):
            _cube(b, (x, y, 0.112), (0.022, 0.016, 0.012), navy)                  # breast flecks
        self.head = Entity(parent=b, position=(0.0, 0.07, 0.01))
        _cube(self.head, (0.0, 0.085, 0.0), (0.27, 0.20, 0.21), navy)
        _cube(self.head, (0.0, 0.078, 0.108), (0.225, 0.14, 0.018), parchment)    # face disc
        for sx in (-1.0, 1.0):
            _cube(self.head, (sx * 0.056, 0.09, 0.122), (0.076, 0.076, 0.014), amber, emissive=True)
            _cube(self.head, (sx * 0.05, 0.09, 0.134), (0.034, 0.042, 0.012), ink)
            ear = Entity(parent=self.head, position=(sx * 0.10, 0.19, 0.0))
            _cube(ear, (sx * 0.008, 0.018, 0.0), (0.05, 0.08, 0.05), ink, rot=(0, 0, sx * 26.0))
            self.ears.append(ear)
        _cube(self.head, (0.0, 0.042, 0.133), (0.032, 0.048, 0.035), gold)        # beak
        for sx in (-1.0, 1.0):
            w = Entity(parent=b, position=(sx * 0.11, 0.035, -0.01))
            _cube(w, (sx * 0.11, 0.0, 0.0), (0.20, 0.035, 0.16), navy)
            _cube(w, (sx * 0.25, 0.0, -0.01), (0.09, 0.028, 0.12), ink)           # ink-dipped tips
            self.wings.append(w)
            _cube(b, (sx * 0.055, -0.168, 0.04), (0.04, 0.04, 0.055), gold)       # talons
        tail = Entity(parent=b, position=(0.0, -0.10, -0.10))
        _cube(tail, (0.0, -0.01, -0.035), (0.13, 0.035, 0.11), ink, rot=(-18, 0, 0))
        self.tail_parts.append(tail)

    # ------------------------------------------------------------------ comet wyrdling (floating shard)
    def _build_wyrdling(self) -> None:
        core, shade, glow = (64, 196, 112), (26, 96, 76), (196, 255, 140)
        rock, ink = (74, 68, 84), (12, 24, 20)
        b = self.body
        _cube(b, (0.0, 0.0, 0.0), (0.20, 0.24, 0.17), core, emissive=True)
        _cube(b, (0.0, 0.13, -0.01), (0.12, 0.12, 0.11), shade, rot=(0, 0, 45))   # upper point
        _cube(b, (0.0, -0.13, -0.01), (0.12, 0.12, 0.11), shade, rot=(0, 0, 45))  # lower point
        _cube(b, (-0.105, 0.03, -0.02), (0.07, 0.11, 0.09), shade, rot=(0, 0, 24))
        _cube(b, (0.108, -0.035, -0.015), (0.07, 0.10, 0.08), shade, rot=(0, 0, 24))
        self.head = Entity(parent=b, position=(0.0, 0.01, 0.087))                 # the single eye
        _cube(self.head, (0.0, 0.0, 0.006), (0.12, 0.10, 0.016), glow, emissive=True)
        _cube(self.head, (0.0, 0.0, 0.019), (0.038, 0.07, 0.012), ink)
        self.orbit = Entity(parent=b)
        for i, size in enumerate((0.085, 0.065, 0.05)):
            a = math.tau * i / 3.0
            stone = Entity(parent=self.orbit, position=(math.cos(a) * 0.27, (i - 1) * 0.06, math.sin(a) * 0.27))
            _cube(stone, (0.0, 0.0, 0.0), (size, size, size), rock, rot=(30, 45, 0))
            _cube(stone, (0.0, size * 0.62, 0.0), (size * 0.34, size * 0.34, size * 0.34), glow, emissive=True)

    # ------------------------------------------------------------------ animation
    def animate(self, t: float, moving: bool, speed: float = 0.0, sitting: bool = False) -> None:
        if self.spec.visual_shape in DRAGON_PALETTES:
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
        if self.spec.visual_shape == "pet_chick":
            self._animate_chick(t, moving, speed, sitting)
            return
        if self.spec.visual_shape == "pet_owlet":
            beat = math.sin(t * (7.0 if moving else 4.0)) * (30.0 if moving else 16.0)    # slow owl wingbeat
            for i, w in enumerate(self.wings):
                w.rotation_z = beat if i == 1 else -beat
            tilt = max(0.0, math.sin(t * 0.7) - 0.72) / 0.28                             # the odd curious head tilt
            self.head.rotation_z = tilt * 28.0
            self.head.rotation_y = math.sin(t * 0.45) * 12.0
            self.body.rotation_x = 8.0 if moving else 0.0
            return
        if self.spec.visual_shape == "pet_wyrdling":
            dt = max(0.0, min(0.1, t - self._orbit_t))
            self._orbit_t = t
            self.orbit.rotation_y += dt * (260.0 if moving else 70.0)
            want = 1.0 if moving else 0.78                                               # rocks draw in at rest
            k = self.orbit.scale_x + (want - self.orbit.scale_x) * min(1.0, dt * 4.0)
            self.orbit.scale = (k, k, k)
            self.body.rotation_z = math.sin(t * 1.9) * 6.0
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

    def _animate_chick(self, t: float, moving: bool, speed: float, sitting: bool) -> None:
        hurrying = speed > self.spec.walk_speed * 1.15
        if sitting:  # flop onto its belly
            self.body.rotation_x, self.body.rotation_z, self.body.y = 72.0, 0.0, 0.11
        else:
            self.body.rotation_x = 0.0
            self.body.rotation_z = math.sin(t * 8.0) * 11.0 if moving else 0.0           # side-to-side waddle
            self.body.y = 0.025 if moving else 0.0
        for i, hip in enumerate(self.legs):
            hip.rotation_x = math.sin(t * 8.0 + i * math.pi) * 28.0 if moving else 0.0
        flap = 30.0 + math.sin(t * 16.0) * 30.0 if hurrying else (8.0 if moving else 3.0 + math.sin(t * 2.0) * 3.0)
        for i, w in enumerate(self.wings):
            w.rotation_z = -flap if i == 1 else flap
        self.head.rotation_x = -55.0 if sitting else math.sin(t * 1.6) * 4.0             # keeps its chin up
        for tail in self.tail_parts:
            tail.rotation_y = math.sin(t * 8.0) * (14.0 if moving else 4.0)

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
