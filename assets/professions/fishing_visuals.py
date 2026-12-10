"""Ursina 3D blocky fish builder and in-world fishing rod, line, bobber, splash, and leap visuals."""
from __future__ import annotations

import math

from ursina import Entity, Vec3, color, destroy
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from assets.professions.fishing import FishSpecies, FishingSession


def create_fish_entity(
    species: FishSpecies,
    parent: Entity | None = None,
    scale: float = 1.0,
    is_shiny: bool = False,
    silhouette: bool = False,
) -> tuple[Entity, Entity, list[Entity]]:
    """Construct an articulated blocky 3D Ursina fish model.

    Returns `(root_entity, tail_pivot, shiny_body_parts)` so callers can animate tail
    wiggle and iridescent shimmer smoothly every frame.
    """
    root = Entity(parent=parent, scale=scale)
    shiny_parts: list[Entity] = []

    if silhouette:
        body_c = (28, 34, 48)
        belly_c = (22, 26, 38)
        fin_c = (36, 44, 62)
        eye_c = (56, 68, 92)
        use_unlit = False
    elif is_shiny:
        body_c = species.shiny_body_rgb
        belly_c = (248, 246, 224)
        fin_c = species.shiny_fin_rgb
        eye_c = (255, 250, 180)
        use_unlit = True
    else:
        body_c = species.body_rgb
        belly_c = species.belly_rgb
        fin_c = species.fin_rgb
        eye_c = (18, 22, 32)
        use_unlit = species.rarity == "mythic"

    def box(pos, sc, rgb, par=root, emissive=False):
        sh = unlit_shader if (emissive or use_unlit) else lit_with_shadows_shader
        ent = Entity(
            parent=par,
            model="cube",
            position=pos,
            scale=sc,
            color=color.rgb32(*rgb),
            shader=sh,
            unlit=(emissive or use_unlit),
        )
        return ent

    if species.body_shape == "plump":
        bl, bh, bw = 1.05, 0.58, 0.34
    elif species.body_shape == "sleek":
        bl, bh, bw = 1.45, 0.36, 0.26
    elif species.body_shape == "whisker":
        bl, bh, bw = 1.25, 0.40, 0.38
    else:  # "titan" sturgeon
        bl, bh, bw = 1.72, 0.46, 0.36

    # Body + belly + snout (oriented head at +X, tail at -X)
    b_top = box((0.0, bh * 0.14, 0.0), (bl, bh * 0.62, bw), body_c)
    box((0.02, -bh * 0.24, 0.0), (bl * 0.88, bh * 0.34, bw * 0.90), belly_c)
    b_head = box((bl * 0.52, -0.02, 0.0), (bl * 0.28, bh * 0.58, bw * 0.78), body_c)
    shiny_parts.extend([b_top, b_head])

    # Eyes
    box((bl * 0.46, bh * 0.14, bw * 0.42), (0.11, 0.11, 0.06), eye_c, emissive=is_shiny)
    box((bl * 0.46, bh * 0.14, -bw * 0.42), (0.11, 0.11, 0.06), eye_c, emissive=is_shiny)

    # Dorsal & pectoral fins
    box((-0.04, bh * 0.54, 0.0), (bl * 0.46, bh * 0.34, 0.08), fin_c)
    box((0.16, -bh * 0.18, bw * 0.56), (0.26, 0.12, 0.16), fin_c)
    box((0.16, -bh * 0.18, -bw * 0.56), (0.26, 0.12, 0.16), fin_c)

    # Articulated tail pivot at rear of body
    tail_piv = Entity(parent=root, position=(-bl * 0.46, 0.0, 0.0))
    t_base = box((-0.12, 0.0, 0.0), (0.24, bh * 0.42, bw * 0.45), body_c, par=tail_piv)
    shiny_parts.append(t_base)
    box((-0.30, bh * 0.20, 0.0), (0.26, bh * 0.32, 0.09), fin_c, par=tail_piv)
    box((-0.30, -bh * 0.20, 0.0), (0.26, bh * 0.32, 0.09), fin_c, par=tail_piv)

    # Species silhouette accents
    sid = species.id
    if species.body_shape == "whisker":
        box((bl * 0.64, -bh * 0.16, bw * 0.32), (0.28, 0.05, 0.05), fin_c)
        box((bl * 0.64, -bh * 0.16, -bw * 0.32), (0.28, 0.05, 0.05), fin_c)
    elif species.body_shape == "titan":
        for k in (-0.36, -0.10, 0.16, 0.38):
            box((k, bh * 0.46, 0.0), (0.14, 0.14, 0.12), fin_c, emissive=not silhouette)

    if sid == "blue_marlin":
        # Long needle-sharp bill + tall sweeping sail dorsal fin
        box((bl * 0.86, 0.02, 0.0), (0.64, 0.07, 0.07), fin_c)
        box((0.08, bh * 0.82, 0.0), (0.48, 0.44, 0.06), fin_c)
    elif sid == "channel_paddlefish":
        # Iconic long flat paddle rostrum extending ahead of snout
        box((bl * 0.88, -0.02, 0.0), (0.66, 0.06, 0.24), fin_c)
    elif sid == "crimson_lionfish":
        # Radiating fan of venomous dorsal & pectoral spines
        for sx in (-0.28, -0.10, 0.08, 0.26):
            box((sx, bh * 0.78, 0.0), (0.07, 0.44, 0.06), fin_c, emissive=not silhouette)
        for sz in (bw * 0.74, -bw * 0.74):
            box((0.10, -0.06, sz), (0.34, 0.16, 0.24), fin_c)
    elif sid == "sporefin_axolotl":
        # Feathery external gill frills behind cheeks + 4 tiny stubby amphibian legs
        for side in (1.0, -1.0):
            for gy in (-0.08, 0.08, 0.22):
                box((bl * 0.32, gy, side * (bw * 0.62)), (0.08, 0.08, 0.26), fin_c, emissive=not silhouette)
            box((bl * 0.18, -bh * 0.44, side * (bw * 0.48)), (0.14, 0.16, 0.12), body_c)
            box((-bl * 0.22, -bh * 0.44, side * (bw * 0.48)), (0.14, 0.16, 0.12), body_c)
    elif sid == "electric_knifefish":
        # Long glowing undulating ventral ribbon fin + lantern cheek nodes
        box((-0.08, -bh * 0.48, 0.0), (bl * 0.94, 0.14, 0.06), fin_c, emissive=not silhouette)
        for side in (1.0, -1.0):
            box((bl * 0.34, -0.06, side * (bw * 0.48)), (0.14, 0.10, 0.05), fin_c, emissive=not silhouette)
    elif sid == "coral_clownfish":
        # Crisp vertical white clownfish bands across its body
        band_c = (246, 248, 252) if not silhouette else (52, 60, 78)
        for bx in (-0.18, 0.22):
            box((bx, 0.02, 0.0), (0.16, bh * 0.96, bw * 1.06), band_c)
    elif sid == "sunburst_gar":
        # Extra-long narrow crocodilian snout
        box((bl * 0.80, -0.02, 0.0), (0.50, 0.12, 0.14), body_c)
    elif sid == "red_bellied_piranha":
        # Pronounced underbite lower jaw + deep fiery belly keel
        box((bl * 0.60, -bh * 0.22, 0.0), (0.20, 0.16, bw * 0.72), belly_c)
        box((0.0, -bh * 0.40, 0.0), (bl * 0.72, 0.16, bw * 0.78), belly_c)
    elif sid == "coelacanth_ancient":
        # Prehistoric lobed rear dorsal & pelvic fins
        box((-0.34, bh * 0.48, 0.0), (0.24, 0.22, 0.10), fin_c)
        box((-0.26, -bh * 0.46, 0.0), (0.24, 0.22, 0.10), fin_c)
    elif sid in ("mirage_koi", "moonlight_carp"):
        # Flowing veil-like comet tail streamers + dorsal calico patch
        box((-0.44, bh * 0.26, 0.0), (0.34, 0.16, 0.07), fin_c, par=tail_piv)
        box((-0.44, -bh * 0.26, 0.0), (0.34, 0.16, 0.07), fin_c, par=tail_piv)
        box((0.06, bh * 0.28, 0.0), (0.34, 0.18, bw * 1.04), fin_c)

    return root, tail_piv, shiny_parts


class FishingVisuals:
    """Manages live 3D Ursina entities for the explorer's rod, bobber, splash, bite alert, and caught fish."""

    def __init__(self) -> None:
        self.root = Entity(enabled=False)

        # Connected staff-like wooden fishing rod (handle grip, brass ferrule/reel, straight shaft & slightly crooked tapered tip)
        self.rod_pivot = Entity(parent=self.root)
        rod_grip = Entity(
            parent=self.rod_pivot,
            model="cube",
            position=(0.0, 0.0, 0.14),
            scale=(0.072, 0.072, 0.28),
            color=color.rgb32(94, 58, 36),
            shader=lit_with_shadows_shader,
        )
        rod_ferrule = Entity(
            parent=self.rod_pivot,
            model="cube",
            position=(0.0, 0.0, 0.29),
            scale=(0.084, 0.084, 0.052),
            color=color.rgb32(198, 164, 78),
            shader=lit_with_shadows_shader,
        )
        rod_reel = Entity(
            parent=self.rod_pivot,
            model="cube",
            position=(0.0, -0.058, 0.27),
            scale=(0.052, 0.072, 0.072),
            color=color.rgb32(168, 138, 68),
            shader=lit_with_shadows_shader,
        )
        rod_shaft = Entity(
            parent=self.rod_pivot,
            model="cube",
            position=(0.0, 0.0, 0.77),
            scale=(0.054, 0.054, 0.94),
            color=color.rgb32(156, 104, 58),
            shader=lit_with_shadows_shader,
        )
        self.rod_tip_piv = Entity(parent=self.rod_pivot, position=(0.0, 0.0, 1.22), rotation_x=6.5)
        rod_tip = Entity(
            parent=self.rod_tip_piv,
            model="cube",
            position=(0.0, 0.0, 0.20),
            scale=(0.038, 0.038, 0.44),
            color=color.rgb32(174, 120, 68),
            shader=lit_with_shadows_shader,
        )
        self.rod_eyelet = Entity(
            parent=self.rod_tip_piv,
            model="cube",
            position=(0.0, -0.026, 0.41),
            scale=(0.028, 0.028, 0.028),
            color=color.rgb32(212, 178, 86),
            shader=lit_with_shadows_shader,
        )
        self.rod_segs = [rod_grip, rod_ferrule, rod_reel, rod_shaft, rod_tip, self.rod_eyelet]
        # Arching fishing line segments
        self.line_dots = [
            Entity(parent=self.root, model="cube", scale=0.05, color=color.rgb32(236, 244, 252), shader=unlit_shader, unlit=True)
            for _ in range(7)
        ]

        # Iconic red-top / white-bottom blocky bobber
        self.bobber_piv = Entity(parent=self.root)
        Entity(parent=self.bobber_piv, model="cube", position=(0, 0.07, 0), scale=(0.18, 0.12, 0.18), color=color.rgb32(242, 66, 66), shader=unlit_shader, unlit=True)
        Entity(parent=self.bobber_piv, model="cube", position=(0, -0.04, 0), scale=(0.18, 0.10, 0.18), color=color.rgb32(246, 248, 252), shader=unlit_shader, unlit=True)

        # Gentle waiting ripple + dramatic bite splash cubes
        self.ripples = [
            Entity(parent=self.root, model="cube", scale=(0.12, 0.03, 0.12), color=color.rgb32(172, 236, 255), shader=unlit_shader, unlit=True)
            for _ in range(6)
        ]
        # Floating golden "!" beacon above bobber on BITE
        self.bite_alert = Entity(parent=self.root, enabled=False)
        Entity(parent=self.bite_alert, model="cube", position=(0, 0.96, 0), scale=(0.14, 0.42, 0.14), color=color.rgb32(255, 224, 68), shader=unlit_shader, unlit=True)
        Entity(parent=self.bite_alert, model="cube", position=(0, 0.58, 0), scale=(0.14, 0.14, 0.14), color=color.rgb32(255, 224, 68), shader=unlit_shader, unlit=True)

        # Celebratory caught fish entity (created on catch)
        self._caught_fish_root: Entity | None = None
        self._caught_fish_tail: Entity | None = None
        self._caught_result_id: int = -1
        self.sparkles = [
            Entity(
                parent=self.root,
                model="cube",
                scale=0.11,
                color=color.rgb32(255, 226, 88) if i % 2 == 0 else color.rgb32(238, 128, 255),
                shader=unlit_shader,
                unlit=True,
                enabled=False,
            )
            for i in range(6)
        ]

    def _clear_caught_fish(self) -> None:
        if self._caught_fish_root is not None:
            destroy(self._caught_fish_root)
            self._caught_fish_root = None
            self._caught_fish_tail = None
        self._caught_result_id = -1
        for sp in self.sparkles:
            sp.enabled = False

    def update(self, session: FishingSession, px: float, py: float, pz: float, time_s: float) -> None:
        if not session.is_active:
            self.root.enabled = False
            self._clear_caught_fish()
            return

        self.root.enabled = True
        yaw_rad = math.radians(session.cast_deg)
        s, c = math.sin(yaw_rad), math.cos(yaw_rad)

        # Rod handle at explorer's right hand -> continuous staff-like shaft aimed forward & upward
        rx0 = px + 0.34 * c + 0.25 * s
        ry0 = py + 0.88
        rz0 = pz - 0.34 * s + 0.25 * c
        bend = 0.22 if session.state == FishingSession.BITE else 0.0
        aim_pt = Vec3(rx0 + 1.18 * s, ry0 + 1.06 - bend, rz0 + 1.18 * c)
        self.rod_pivot.position = Vec3(rx0, ry0, rz0)
        self.rod_pivot.look_at(aim_pt)
        self.rod_tip_piv.rotation_x = 16.0 if session.state == FishingSession.BITE else 6.5
        tip = Vec3(self.rod_eyelet.world_position)

        show_bobber = session.state in (FishingSession.WAITING, FishingSession.BITE)
        self.bobber_piv.enabled = show_bobber
        for d in self.line_dots:
            d.enabled = show_bobber
        for rp in self.ripples:
            rp.enabled = show_bobber
        self.bite_alert.enabled = session.state == FishingSession.BITE

        if show_bobber:
            self._clear_caught_fish()
            dip = (-0.18 - 0.10 * abs(math.sin(time_s * 18.0))) if session.state == FishingSession.BITE else (0.04 * math.sin(time_s * 3.6))
            bpos = Vec3(session.bobber_x, session.bobber_y + 0.08 + dip, session.bobber_z)
            self.bobber_piv.position = bpos
            self.bite_alert.position = Vec3(session.bobber_x, session.bobber_y, session.bobber_z)

            for k, dot in enumerate(self.line_dots):
                t = (k + 1) / (len(self.line_dots) + 1)
                sag = -0.24 * t * (1.0 - t)
                dot.position = Vec3(
                    tip.x + (bpos.x - tip.x) * t,
                    tip.y + (bpos.y - tip.y) * t + sag,
                    tip.z + (bpos.z - tip.z) * t,
                )

            if session.state == FishingSession.BITE:
                for i, rp in enumerate(self.ripples):
                    ang = i * (math.pi / 3.0) + time_s * 5.0
                    rad = 0.32 + 0.26 * ((time_s * 3.5 + i * 0.2) % 1.0)
                    sh = 0.18 + 0.36 * math.sin(((time_s * 6.0 + i) % 1.0) * math.pi)
                    rp.scale = (0.12, 0.12, 0.12)
                    rp.position = Vec3(session.bobber_x + math.cos(ang) * rad, session.bobber_y + sh, session.bobber_z + math.sin(ang) * rad)
            else:
                ring_r = 0.28 + 0.45 * ((time_s * 0.65) % 1.0)
                for i, rp in enumerate(self.ripples):
                    ang = i * (math.pi / 3.0) + time_s * 0.4
                    rp.scale = (0.12, 0.03, 0.12)
                    rp.position = Vec3(session.bobber_x + math.cos(ang) * ring_r, session.bobber_y + 0.03, session.bobber_z + math.sin(ang) * ring_r)

        elif session.state == FishingSession.CAUGHT and session.last_result is not None:
            res = session.last_result
            if self._caught_result_id != id(res):
                self._clear_caught_fish()
                sc = 0.48 + 0.28 * min(1.0, (res.size_cm - 14.0) / 90.0)
                self._caught_fish_root, self._caught_fish_tail, _ = create_fish_entity(
                    res.species,
                    parent=self.root,
                    scale=sc,
                    is_shiny=res.is_shiny,
                )
                self._caught_result_id = id(res)

            t = min(1.0, session.timer / 1.45)
            fx = session.bobber_x + (px - session.bobber_x) * (t * 0.65)
            fz = session.bobber_z + (pz - session.bobber_z) * (t * 0.65)
            fy = session.bobber_y + 0.40 + math.sin(t * math.pi) * 2.15
            if self._caught_fish_root is not None:
                self._caught_fish_root.position = Vec3(fx, fy, fz)
                self._caught_fish_root.rotation_y = session.cast_deg + time_s * 220.0
                self._caught_fish_root.rotation_z = math.degrees(0.35 * math.cos(t * math.pi))
            if self._caught_fish_tail is not None:
                self._caught_fish_tail.rotation_y = math.sin(time_s * 14.0) * 24.0

            for i, sp in enumerate(self.sparkles):
                sp.enabled = res.is_shiny
                if res.is_shiny:
                    ang = time_s * 5.0 + i * (math.pi / 3.0)
                    sp.position = Vec3(
                        fx + math.cos(ang) * 0.65,
                        fy + 0.28 * math.sin(time_s * 7.0 + i),
                        fz + math.sin(ang) * 0.65,
                    )
