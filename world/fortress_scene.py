"""3D Ursina interior scene for the Hollow Tree Fortress (batched hollow-bark hideout, treasure chest & explorer notes)."""
from __future__ import annotations

from ursina import AmbientLight, DirectionalLight, Entity, Vec4, color, destroy
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from assets.npcs.townsfolk import EYE_SCLERA_RGB
from world.candle_props import add_votive_candle_cluster
from world.door_props import emit_planked_door
from world.mesh_utils import batch_static_bucket, destroy_scene_light
from world.fortress_data import (
    FORTRESS_CEIL_Y,
    FORTRESS_CHEST_POS,
    FORTRESS_HALF_X,
    FORTRESS_HALF_Z,
    FORTRESS_NOTES_BOARD_POS,
    FortressWorldData,
)


# The Greenwood Fence crew (see `core.black_market.THIEVES`): Vex's dark leather, cowl and eyes-only facemask, recoloured
# per thief. `dx`/`dz` offset from `fence_pos`; `prop` picks the gear that matches each thief's shelf.
_FENCE_THIEVES: tuple[dict, ...] = (
    {  # Sallow Wren, the cutpurse: Vex's own red-trimmed black, gaunt and a head shorter, daggers drawn
        "dx": -1.0, "dz": -0.35, "scale": 0.94, "prop": "daggers", "hood_peak": False, "arms_tucked": False,
        "leather": (30, 32, 38), "leather_dk": (20, 22, 28), "bandana": (24, 26, 34), "trim": (78, 30, 38), "eye": (126, 84, 42),
    },
    {  # Bristle Tamsin, the magpie: plum leathers, gold-trimmed scarf, swag satchel
        "dx": 0.0, "dz": 0.0, "scale": 1.0, "prop": "gems", "hood_peak": False, "arms_tucked": False,
        "leather": (40, 30, 46), "leather_dk": (28, 20, 34), "bandana": (34, 24, 42), "trim": (150, 112, 44), "eye": (88, 112, 150),
    },
    {  # Hush, the quiet one: moss-black leathers, drawn hood, hands tucked, bandolier of unlabeled bottles
        "dx": 1.0, "dz": -0.35, "scale": 1.04, "prop": "bottles", "hood_peak": True, "arms_tucked": True,
        "leather": (28, 40, 36), "leather_dk": (18, 28, 26), "bandana": (22, 32, 30), "trim": (40, 92, 78), "eye": (76, 128, 88),
    },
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
        batch_static_bucket(self._lit_root, emissive=False, apply_shader=False, double_sided=False, name="fortress_lit")
        batch_static_bucket(self._unlit_root, emissive=True, apply_shader=False, double_sided=False, name="fortress_unlit")
        self._build_dynamic_chest()
        self._fence_root: Entity | None = None
        self._build_fence_corner()

    def _build_fence_corner(self) -> None:
        """Night-only Greenwood Fence: a crate table and three Vex-style cowled thieves (toggled by `set_fence_open`)."""
        fx, fz = self.data.fence_pos
        root = Entity(parent=self.root, enabled=False)
        self._fence_root = root

        def cube(pos, scale, rgb, *, emissive=False):
            Entity(
                parent=root,
                model="cube",
                position=pos,
                scale=scale,
                color=color.rgb32(*rgb),
                shader=unlit_shader if emissive else lit_with_shadows_shader,
                unlit=emissive,
            )

        # Crate table with a few wrapped bundles and a shuttered lantern
        cube((fx, 0.45, fz + 1.4), (3.0, 0.90, 0.9), (68, 46, 28))
        cube((fx, 0.93, fz + 1.4), (3.1, 0.06, 1.0), (96, 68, 40))
        for bx, bw in ((-0.9, 0.5), (-0.2, 0.42), (0.6, 0.56)):
            cube((fx + bx, 1.12, fz + 1.4), (bw, 0.32, 0.44), (118, 98, 72))
            cube((fx + bx, 1.12, fz + 1.4), (bw + 0.02, 0.05, 0.46), (60, 52, 46))
        cube((fx + 1.1, 1.08, fz + 1.35), (0.22, 0.26, 0.22), (240, 190, 96), emissive=True)

        # Three cowled cutpurses cut from Vex's Shadow-Rogue model (`RogueMercenaryVisual`): dark leather jerkin, cross-chest
        # strap, belt pouches, shoulder capelet, ninja cowl with a bandana facemask leaving only the eyes visible, and trailing
        # scarf tails. Each takes the gear of the `core.black_market` thief who works that shelf. They face -Z (the door).
        for thief in _FENCE_THIEVES:
            self._build_fence_thief(root, fx + thief["dx"], fz + thief["dz"], thief)

    @staticmethod
    def _build_fence_thief(root: Entity, x: float, z: float, spec: dict) -> None:
        """One Vex-style cowled rogue. Authored in Vex's +Z-forward frame, then mirrored so the thief faces -Z."""
        pivot = Entity(parent=root, position=(x, 0.0, z), scale=spec["scale"])
        black, dark, brown = spec["leather"], spec["leather_dk"], (58, 46, 38)
        bandana, trim, skin = spec["bandana"], spec["trim"], (224, 186, 154)
        buckle = (146, 154, 168)

        def part(pos, scl, rgb, *, par=None, rot=(0.0, 0.0, 0.0), emissive=False) -> Entity:
            return Entity(
                parent=par if par is not None else pivot,
                model="cube",
                position=(pos[0], pos[1], -pos[2]),
                scale=scl,
                rotation=(-rot[0], -rot[1], rot[2]),
                color=color.rgb32(*rgb),
                shader=unlit_shader if emissive else lit_with_shadows_shader,
                unlit=emissive,
            )

        # Legs, shin-wrapped stealth boots
        for sx in (-0.15, 0.15):
            part((sx, 0.32, 0.0), (0.19, 0.46, 0.21), dark)
            part((sx, 0.10, 0.02), (0.215, 0.16, 0.27), brown)
            part((sx, 0.22, 0.0), (0.22, 0.07, 0.24), brown)

        # Jerkin, scarf collar, belt, buckle, belt pouches, cross-chest strap and back panel
        part((0.0, 0.94, 0.0), (0.56, 0.68, 0.34), black)
        part((0.0, 1.24, 0.0), (0.60, 0.12, 0.38), trim)
        part((0.0, 0.68, 0.0), (0.59, 0.12, 0.375), brown)
        part((0.0, 0.68, 0.205), (0.13, 0.10, 0.04), buckle)
        part((-0.25, 0.68, 0.195), (0.12, 0.14, 0.08), dark)
        part((0.25, 0.68, 0.195), (0.12, 0.14, 0.08), dark)
        part((0.0, 0.96, 0.210), (0.10, 0.62, 0.022), brown, rot=(0, 0, -28))
        part((0.0, 0.90, -0.215), (0.48, 0.58, 0.07), dark)
        # Shoulder capelet (the "cloaked" read from Vex's silhouette)
        part((0.0, 1.30, -0.02), (0.74, 0.10, 0.44), black)
        part((0.0, 1.07, -0.24), (0.62, 0.52, 0.05), black, rot=(8, 0, 0))

        # Head: cowl, eyes-only facemask, brow band, scarf tails
        head = Entity(parent=pivot, position=(0.0, 1.32, 0.0))
        part((0.0, 0.21, 0.0), (0.42, 0.38, 0.40), black, par=head)
        part((0.0, 0.245, 0.204), (0.34, 0.10, 0.024), skin, par=head)
        # Eyes as on the upgraded merchants: white sclera, natural iris, dark pupil + catchlight, heavy lid line (each layer
        # stacked a distinct depth forward so nothing is coplanar)
        for sgn in (-1.0, 1.0):
            part((sgn * 0.092, 0.245, 0.224), (0.082, 0.058, 0.016), EYE_SCLERA_RGB, par=head)
            part((sgn * 0.090, 0.245, 0.237), (0.046, 0.046, 0.014), spec["eye"], par=head)
            part((sgn * 0.090, 0.245, 0.247), (0.022, 0.022, 0.012), (14, 14, 18), par=head)
            part((sgn * 0.099, 0.253, 0.256), (0.010, 0.010, 0.010), (255, 255, 255), par=head)
            part((sgn * 0.092, 0.281, 0.228), (0.092, 0.020, 0.024), (18, 16, 20), par=head)
        part((0.0, 0.09, 0.10), (0.445, 0.20, 0.27), bandana, par=head)
        part((0.0, 0.185, 0.242), (0.47, 0.034, 0.022), trim, par=head)
        part((-0.07, 0.16, -0.25), (0.07, 0.26, 0.05), trim, par=head, rot=(18, 0, 12))
        part((0.07, 0.14, -0.25), (0.07, 0.22, 0.05), bandana, par=head, rot=(22, 0, -14))
        part((0.0, 0.365, 0.01), (0.46, 0.12, 0.46), dark, par=head)
        part((0.0, 0.45, -0.02), (0.38, 0.08, 0.38), black, par=head)
        if spec["hood_peak"]:  # Hush: a drawn-up cloth hood over the cowl
            part((0.0, 0.50, -0.06), (0.44, 0.16, 0.46), black, par=head)
            part((0.0, 0.34, 0.20), (0.46, 0.06, 0.06), dark, par=head)

        # Arms with leather bracers; the held prop tells you which shelf the thief minds
        for sx, rx in ((-0.40, -20.0), (0.40, -22.0)):
            arm = Entity(parent=pivot, position=(sx, 1.15, 0.0), rotation=(-rx * (0.4 if spec["arms_tucked"] else 1.0), 0, 0))
            part((0.0, -0.22, 0.0), (0.18, 0.48, 0.20), black, par=arm)
            part((0.0, -0.38, 0.0), (0.20, 0.14, 0.22), brown, par=arm)
            part((0.0, -0.46, 0.0), (0.15, 0.13, 0.15), dark, par=arm)
            if spec["prop"] == "daggers":
                part((0.0, -0.49, 0.19), (0.045, 0.045, 0.34), (190, 198, 210), par=arm)  # blade out of the fist
                part((0.0, -0.49, 0.09), (0.17, 0.03, 0.04), buckle, par=arm)  # crossguard

        if spec["prop"] == "daggers":  # sheathed spares across the small of the back
            part((-0.18, 0.80, -0.27), (0.05, 0.36, 0.05), (190, 198, 210), rot=(0, 0, 38))
            part((0.18, 0.80, -0.27), (0.05, 0.36, 0.05), (190, 198, 210), rot=(0, 0, -38))
        elif spec["prop"] == "gems":  # swag satchel with glints spilling out
            # Satchel top (0.67) sits below the belt pouch top (0.75) and its front (0.27) clears the pouch front (0.235)
            part((0.36, 0.56, 0.12), (0.18, 0.22, 0.30), brown)
            part((0.36, 0.672, 0.12), (0.20, 0.03, 0.32), dark)  # flap
            for gx, gy, rgb in ((0.33, 0.70, (255, 120, 150)), (0.39, 0.71, (120, 220, 255)), (0.36, 0.73, (255, 214, 96))):
                part((gx, gy, 0.20), (0.05, 0.05, 0.05), rgb, rot=(0, 45, 0), emissive=True)
            # stolen chain draped on the collar, proud of both collar (z .19) and bandana (z .235) faces
            part((0.0, 1.21, 0.215), (0.24, 0.04, 0.05), (255, 214, 96), emissive=True)
        elif spec["prop"] == "bottles":  # bandolier of unlabeled glass
            for bx, rgb in ((-0.20, (96, 220, 170)), (0.0, (170, 120, 230)), (0.20, (120, 200, 255))):
                part((bx, 0.62, 0.252), (0.08, 0.18, 0.08), rgb, emissive=True)
                part((bx, 0.74, 0.252), (0.04, 0.05, 0.04), brown)

    def set_fence_open(self, is_open: bool) -> None:
        if self._fence_root is not None and bool(self._fence_root.enabled) != bool(is_open):
            self._fence_root.enabled = bool(is_open)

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

    def _add_wall_courses(
        self,
        *,
        axis: str,
        wall_plane: float,
        inward_s: float,
        u0: float,
        u1: float,
        y0: float,
        y1: float,
        n_rows: int,
        n_cols: int,
        shades: tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]],
        seed_tag: int,
        gap_u: float = 0.030,
        gap_y: float = 0.028,
        d_std: float = 0.024,
        d_boss: float = 0.038,
    ) -> None:
        row_pitch = (y1 - y0) / float(n_rows)
        blk_h = max(0.06, row_pitch - gap_y)
        for r in range(n_rows):
            yc = y0 + (r + 0.5) * row_pitch
            is_odd = (r % 2 == 1)
            span_u = u1 - u0
            if span_u <= 0.14:
                continue
            weights = ([0.5] + [1.0] * (n_cols - 1) + [0.5]) if (is_odd and n_cols > 1) else ([1.0] * n_cols)
            pitch_u = span_u / float(n_cols)
            u_cur = u0
            prev_sh = -1
            for c_i, wt in enumerate(weights):
                seg_w = wt * pitch_u
                blk_u = max(0.08, seg_w - gap_u)
                uc = u_cur + 0.5 * seg_w
                u_cur += seg_w
                sh_i = (seed_tag * 13 + r * 7 + c_i * 11) % 4
                if c_i > 0 and sh_i == prev_sh:
                    sh_i = (sh_i + 1 + ((r + c_i) % 2)) % 4
                prev_sh = sh_i
                bossed = ((seed_tag * 5 + r * 3 + c_i * 7) % 4 == 2)
                d_in = 0.014 if bossed else 0.010
                d_out = d_boss if bossed else d_std
                thick = d_in + d_out
                nc = wall_plane + inward_s * (0.5 * (d_out - d_in))
                if axis == "z":
                    self._box((uc, yc, nc), (blk_u, blk_h, thick), shades[sh_i])
                else:
                    self._box((nc, yc, uc), (thick, blk_h, blk_u), shades[sh_i])

    def _build_architecture(self) -> None:
        """Build the hollow-tree hall: floor, bark walls, stone dado and timbering."""
        hx, hz, cy = FORTRESS_HALF_X, FORTRESS_HALF_Z, FORTRESS_CEIL_Y
        bark = (86, 52, 30)
        bark_dark = (62, 36, 20)
        bark_crevice = (44, 24, 14)
        timber = (128, 86, 48)
        floor_plank = (104, 72, 44)
        stone = (118, 122, 128)
        stone_mortar = (58, 62, 68)
        moss_green = (44, 108, 54)
        forest_rug = (38, 92, 48)
        gold = (228, 188, 72)
        iron = (44, 48, 56)
        lantern_glow = (255, 212, 118)
        parchment = (238, 224, 188)
        wax_red = (196, 44, 44)

        bark_shades = (bark, (98, 60, 36), (72, 42, 24), (80, 50, 28))
        stone_shades = (stone, (132, 136, 142), (102, 106, 114), (86, 112, 82))
        floor_shades = bark_shades  # floor planks share the walls' dark bark browns

        # 1. Recessed dark sub-floor joists, running-bond staggered oak floor planks & woven Sherwood runner rug
        self._box((0.0, -0.20, 0.0), (hx * 2.0 + 0.6, 0.36, hz * 2.0 + 0.6), (48, 30, 18))
        n_fz, n_fx = 14, 6
        fz0, fz1 = -hz + 0.06, hz - 0.06
        fx0, fx1 = -hx + 0.06, hx - 0.06
        pz_f = (fz1 - fz0) / float(n_fz)
        for r in range(n_fz):
            zc = fz0 + (r + 0.5) * pz_f
            is_odd = (r % 2 == 1)
            wts = ([0.5] + [1.0] * (n_fx - 1) + [0.5]) if is_odd else ([1.0] * n_fx)
            px_f = (fx1 - fx0) / float(n_fx)
            x_cur = fx0
            prev_sh = -1
            for c_i, wt in enumerate(wts):
                seg_w = wt * px_f
                xc = x_cur + 0.5 * seg_w
                x_cur += seg_w
                sh_i = (23 + r * 7 + c_i * 11) % 4
                if c_i > 0 and sh_i == prev_sh:
                    sh_i = (sh_i + 1 + ((r + c_i) % 2)) % 4
                prev_sh = sh_i
                proud = ((r * 3 + c_i * 5) % 4 == 1)
                yt = 0.014 if proud else 0.008
                self._box((xc, 0.5 * (-0.020 + yt), zc), (max(0.14, seg_w - 0.026), yt + 0.020, pz_f - 0.028), floor_shades[sh_i])

        self._box((0.0, 0.028, -0.8), (2.64, 0.020, 13.6), forest_rug)
        self._box((0.0, 0.042, -0.8), (2.32, 0.016, 13.3), gold)
        self._box((0.0, 0.054, -0.8), (2.06, 0.016, 13.04), (52, 122, 62))

        # 2. Hollow-tree bark perimeter walls (recessed dark crevice backing + furrowed bark plates)
        wall_t = 0.45
        self._box((0.0, cy * 0.5, hz + wall_t * 0.5), (hx * 2.0 + 1.0, cy, wall_t), bark_crevice)
        self._box((0.0, cy * 0.5, -hz - wall_t * 0.5), (hx * 2.0 + 1.0, cy, wall_t), bark_crevice)
        self._box((-hx - wall_t * 0.5, cy * 0.5, 0.0), (wall_t, cy, hz * 2.0 + 1.0), bark_crevice)
        self._box((hx + wall_t * 0.5, cy * 0.5, 0.0), (wall_t, cy, hz * 2.0 + 1.0), bark_crevice)

        # Furrowed bark courses above dado wainscoting (y in [1.10, cy - 0.38])
        self._add_wall_courses(
            axis="z", wall_plane=hz, inward_s=-1.0, u0=-hx + 0.30, u1=hx - 0.30, y0=1.10, y1=cy - 0.38,
            n_rows=5, n_cols=8, shades=bark_shades, seed_tag=11, gap_u=0.034, gap_y=0.026, d_std=0.026, d_boss=0.044,
        )
        self._add_wall_courses(
            axis="z", wall_plane=-hz, inward_s=1.0, u0=-hx + 0.30, u1=-1.30, y0=1.10, y1=cy - 0.38,
            n_rows=5, n_cols=3, shades=bark_shades, seed_tag=12, gap_u=0.034, gap_y=0.026, d_std=0.026, d_boss=0.044,
        )
        self._add_wall_courses(
            axis="z", wall_plane=-hz, inward_s=1.0, u0=1.30, u1=hx - 0.30, y0=1.10, y1=cy - 0.38,
            n_rows=5, n_cols=3, shades=bark_shades, seed_tag=13, gap_u=0.034, gap_y=0.026, d_std=0.026, d_boss=0.044,
        )
        self._add_wall_courses(
            axis="z", wall_plane=-hz, inward_s=1.0, u0=-1.24, u1=1.24, y0=3.08, y1=cy - 0.38,
            n_rows=2, n_cols=2, shades=bark_shades, seed_tag=14, gap_u=0.034, gap_y=0.026, d_std=0.026, d_boss=0.044,
        )
        for s_idx, (wx_p, in_s) in enumerate(((-hx, 1.0), (hx, -1.0))):
            for b_i, (zu0, zu1) in enumerate(((-hz + 0.30, -6.10), (-4.90, -0.60), (0.60, 4.90), (6.10, hz - 0.30))):
                self._add_wall_courses(
                    axis="x", wall_plane=wx_p, inward_s=in_s, u0=zu0, u1=zu1, y0=1.10, y1=cy - 0.38,
                    n_rows=5, n_cols=3, shades=bark_shades, seed_tag=20 + s_idx * 4 + b_i,
                    gap_u=0.034, gap_y=0.026, d_std=0.026, d_boss=0.044,
                )

        # 3. Staggered Mossy-Stone Dado Wainscoting (y in [0.02, 0.94]) + Cut-Stone Cap Rail
        self._box((0.0, 0.48, hz - 0.09), (hx * 2.0, 0.94, 0.18), stone_mortar)
        self._box((0.0, 0.99, hz - 0.11), (hx * 2.0, 0.08, 0.22), (138, 142, 148))
        self._add_wall_courses(
            axis="z", wall_plane=hz - 0.18, inward_s=-1.0, u0=-hx + 0.26, u1=hx - 0.26, y0=0.05, y1=0.92,
            n_rows=3, n_cols=8, shades=stone_shades, seed_tag=31, gap_u=0.028, gap_y=0.024, d_std=0.020, d_boss=0.032,
        )
        for s_idx, (wx_d, in_s) in enumerate(((-hx + 0.09, 1.0), (hx - 0.09, -1.0))):
            self._box((wx_d, 0.48, 0.0), (0.18, 0.94, hz * 2.0 - 0.38), stone_mortar)
            self._box((wx_d + in_s * 0.02, 0.99, 0.0), (0.22, 0.08, hz * 2.0 - 0.38), (138, 142, 148))
            for b_i, (zu0, zu1) in enumerate(((-hz + 0.28, -6.10), (-4.90, -0.60), (0.60, 4.90), (6.10, hz - 0.28))):
                self._add_wall_courses(
                    axis="x", wall_plane=wx_d + in_s * 0.09, inward_s=in_s, u0=zu0, u1=zu1, y0=0.05, y1=0.92,
                    n_rows=3, n_cols=3, shades=stone_shades, seed_tag=34 + s_idx * 4 + b_i,
                    gap_u=0.028, gap_y=0.024, d_std=0.020, d_boss=0.032,
                )
        for u_idx, (xu0, xu1) in enumerate(((-hx + 0.26, -1.30), (1.30, hx - 0.26))):
            self._box((0.5 * (xu0 + xu1), 0.48, -hz + 0.09), (xu1 - xu0, 0.94, 0.18), stone_mortar)
            self._box((0.5 * (xu0 + xu1), 0.99, -hz + 0.11), (xu1 - xu0, 0.08, 0.22), (138, 142, 148))
            self._add_wall_courses(
                axis="z", wall_plane=-hz + 0.18, inward_s=1.0, u0=xu0 + 0.04, u1=xu1 - 0.04, y0=0.05, y1=0.92,
                n_rows=3, n_cols=4, shades=stone_shades, seed_tag=44 + u_idx,
                gap_u=0.028, gap_y=0.024, d_std=0.020, d_boss=0.032,
            )

        # 4. Flared interior tree-root buttresses, bark ribs, mossy knees & planked timber ceiling
        for rx in (-hx + 0.55, hx - 0.55):
            in_rx = -1.0 if rx > 0 else 1.0
            for rz in (-5.5, 0.0, 5.5):
                self._box((rx, (cy - 0.08) * 0.5, rz), (0.86, cy - 0.08, 0.96), bark_dark)
                self._box((rx + in_rx * 0.46, cy * 0.5, rz - 0.22), (0.10, cy - 0.8, 0.24), bark)
                self._box((rx + in_rx * 0.46, cy * 0.5, rz + 0.22), (0.10, cy - 0.8, 0.24), (74, 44, 26))
                self._box((rx + in_rx * 0.52, 0.34, rz), (0.48, 0.64, 1.14), bark_dark)
                self._box((rx + in_rx * 0.54, 0.70, rz), (0.40, 0.08, 1.02), moss_green)
                self._box((rx + in_rx * 0.74, cy - 0.86, rz), (1.08, 0.22, 0.30), timber, rot=(0.0, 0.0, in_rx * -32.0))
        for rz in (-5.5, 0.0, 5.5):
            self._box((0.0, cy - 0.24, rz), (hx * 2.0, 0.36, 0.42), bark_dark)
        self._box((0.0, cy + 0.16, 0.0), (hx * 2.0 + 0.8, 0.32, hz * 2.0 + 0.8), bark_crevice)
        for cp_i in range(10):
            cz_p = -hz + 0.8 + cp_i * ((hz * 2.0 - 1.6) / 9.0)
            self._box((0.0, cy - 0.02, cz_p), (hx * 2.0 - 0.2, 0.05, 1.38), bark if cp_i % 2 == 0 else bark_dark)

        # 5. South Exit Oak Doorway (dressed stone surround & keystone + planked oak door)
        self._box((0.0, 1.48, -hz + 0.10), (2.36, 2.96, 0.20), stone)
        self._box((0.0, 2.98, -hz + 0.14), (1.42, 0.22, 0.24), (142, 146, 152))
        emit_planked_door(
            lambda pos, sc, rgb: self._box(pos, sc, rgb),
            axis="z", u_c=0.0, y_c=1.30, n_ref=-hz + 0.20, out_s=1.0,
            door_w=1.64, door_h=2.52, wood_rgb=(82, 50, 28), batten_rgb=(52, 32, 18),
            iron_rgb=iron, hardware_rgb=gold, seed_tag=79,
        )

        # 6. North Root Dais (stepped bark curb + staggered wood planks + mossy velvet pad)
        cx, cz = FORTRESS_CHEST_POS
        self._box((cx, 0.22, cz), (3.04, 0.44, 1.88), bark_dark)
        for dp_i, dp_x in enumerate((-1.02, -0.34, 0.34, 1.02)):
            self._box((cx + dp_x, 0.452, cz), (0.62, 0.026, 1.74), timber if dp_i % 2 == 0 else floor_plank)
        self._box((cx, 0.480, cz), (2.42, 0.030, 1.44), moss_green)

        # 7. West Wall: Pinned Explorer Notes Board (framed oak board, iron corner brackets & 3 wax-sealed parchments)
        nx, nz = FORTRESS_NOTES_BOARD_POS
        self._box((-hx + 0.24, 1.68, nz), (0.12, 1.52, 2.50), bark_dark)
        self._box((-hx + 0.32, 1.68, nz), (0.05, 1.28, 2.24), timber)
        for sy_b in (-0.68, 0.68):
            for sz_b in (-1.16, 1.16):
                self._box((-hx + 0.34, 1.68 + sy_b, nz + sz_b), (0.04, 0.14, 0.14), iron)
        for noff, nh in ((-0.68, 0.54), (0.02, 0.62), (0.68, 0.52)):
            py_n = 1.70 + (noff * 0.08)
            self._box((-hx + 0.365, py_n, nz + noff), (0.026, nh, 0.48), parchment)
            self._box((-hx + 0.392, py_n + nh * 0.36, nz + noff), (0.028, 0.09, 0.09), wax_red)

        # 8. East Planning Table (planked tabletop + trestle stretchers + stool), candles & archery target
        self._box((4.6, 0.80, 0.5), (1.82, 0.08, 3.02), bark_dark)
        for tp_i, tp_x in enumerate((3.92, 4.37, 4.83, 5.28)):
            self._box((tp_x, 0.865, 0.5), (0.41, 0.05, 3.12), timber if tp_i % 2 == 0 else floor_plank)
        for lx in (3.85, 5.35):
            for lz in (-0.85, 1.85):
                self._box((lx, 0.40, lz), (0.18, 0.80, 0.18), bark_dark)
        self._box((4.6, 0.24, 0.5), (0.14, 0.12, 2.66), bark_dark)
        # Wooden mapmaker's stool beside the planning table
        self._box((3.32, 0.48, 0.45), (0.52, 0.07, 0.52), timber)
        for sx_st in (-0.18, 0.18):
            for sz_st in (-0.18, 0.18):
                self._box((3.32 + sx_st, 0.23, 0.45 + sz_st), (0.08, 0.44, 0.08), bark_dark)
        # Map scroll & melty votive candle cluster on planning table
        self._box((4.55, 0.908, 0.4), (0.95, 0.026, 1.35), parchment)
        add_votive_candle_cluster(
            self._lit_root,
            self._unlit_root,
            (4.85, 0.89, 1.35),
            variant="trio_stub",
            scale=0.95,
            yaw_deg=28.0,
            phase_seed=5.0,
        )
        # Layered straw-and-bullseye archery target leaning against East wall
        self._box((hx - 0.36, 1.25, -4.6), (0.20, 1.20, 1.20), (212, 182, 108))
        self._box((hx - 0.485, 1.25, -4.6), (0.036, 0.84, 0.84), (236, 232, 224))
        self._box((hx - 0.518, 1.25, -4.6), (0.030, 0.54, 0.54), (44, 96, 184))
        self._box((hx - 0.546, 1.25, -4.6), (0.026, 0.30, 0.30), wax_red)
        self._box((hx - 0.570, 1.25, -4.6), (0.024, 0.14, 0.14), gold)

        # 9. Staved & iron-hooped corner supply barrels
        for bx, bz in ((-6.0, 6.7), (6.0, 6.7), (-5.8, -6.5), (5.8, -6.5)):
            self._box((bx, 0.52, bz), (0.84, 1.04, 0.84), timber)
            self._box((bx, 0.52, bz), (0.80, 1.02, 0.80), floor_plank, rot=(0.0, 45.0, 0.0))
            self._box((bx, 0.80, bz), (0.90, 0.09, 0.90), iron)
            self._box((bx, 0.24, bz), (0.90, 0.09, 0.90), iron)
            self._box((bx, 1.055, bz), (0.76, 0.03, 0.76), bark_dark)

        # Warm hanging Forestmen amber lanterns
        for lx, lz in ((-3.4, -3.5), (3.4, -3.5), (-3.4, 3.8), (3.4, 3.8)):
            self._box((lx, cy - 0.95, lz), (0.06, 0.95, 0.06), iron)
            self._box((lx, cy - 1.30, lz), (0.40, 0.06, 0.40), iron)
            self._box((lx, cy - 1.54, lz), (0.34, 0.42, 0.34), lantern_glow, emissive=True)

    def _build_dynamic_chest(self) -> None:
        """Build the interactive Forestmen Treasure Chest with planked oak staves & iron bands."""
        cx, cz = FORTRESS_CHEST_POS
        wood = color.rgb32(94, 56, 28)
        wood_hi = color.rgb32(114, 70, 36)
        gold = color.rgb32(236, 196, 68)
        iron = color.rgb32(48, 52, 62)

        chest_root = Entity(parent=self.root, position=(cx, 0.50, cz))
        Entity(parent=chest_root, model="cube", position=(0.0, 0.30, 0.0), scale=(1.28, 0.58, 0.78), color=color.rgb32(52, 30, 16), shader=lit_with_shadows_shader)
        for r_i, ry_c in enumerate((0.12, 0.32, 0.52)):
            Entity(
                parent=chest_root,
                model="cube",
                position=(0.0, ry_c, 0.0),
                scale=(1.32, 0.17, 0.82),
                color=wood_hi if r_i == 1 else wood,
                shader=lit_with_shadows_shader,
            )
        for sx_b in (-0.48, 0.48):
            Entity(parent=chest_root, model="cube", position=(sx_b, 0.31, 0.0), scale=(0.10, 0.62, 0.86), color=iron, shader=lit_with_shadows_shader)
        Entity(parent=chest_root, model="cube", position=(0.0, 0.56, -0.43), scale=(1.36, 0.08, 0.04), color=iron, shader=lit_with_shadows_shader)
        Entity(parent=chest_root, model="cube", position=(0.0, 0.46, -0.455), scale=(0.22, 0.22, 0.05), color=gold, shader=lit_with_shadows_shader)

        # Lid pivot at rear top edge so opening swings it cleanly back
        self._chest_lid = Entity(parent=chest_root, position=(0.0, 0.64, 0.40))
        Entity(parent=self._chest_lid, model="cube", position=(0.0, 0.12, -0.40), scale=(1.34, 0.22, 0.84), color=wood, shader=lit_with_shadows_shader)
        Entity(parent=self._chest_lid, model="cube", position=(0.0, 0.25, -0.40), scale=(1.28, 0.08, 0.62), color=wood_hi, shader=lit_with_shadows_shader)
        for sx_b in (-0.48, 0.48):
            Entity(parent=self._chest_lid, model="cube", position=(sx_b, 0.15, -0.40), scale=(0.10, 0.31, 0.88), color=gold, shader=lit_with_shadows_shader)

        # Glowing coin pile inside the chest
        self._chest_gold_glow = Entity(
            parent=chest_root,
            model="cube",
            position=(0.0, 0.57, 0.0),
            scale=(0.84, 0.12, 0.60),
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

    def destroy(self) -> None:
        """Detach interior lights and destroy the fortress 3D root."""
        destroy_scene_light(self._amb)
        destroy_scene_light(self._dir)
        self._amb = None
        self._dir = None
        self._chest_lid = None
        self._chest_gold_glow = None
        self._fence_root = None
        if self.root is not None:
            destroy(self.root)
            self.root = None
