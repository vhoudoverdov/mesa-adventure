"""Ursina 3D postboxes for Pinecrest, Crownwatch, Grand Faire, and Hearthwind (`core/mailbox.py`)."""
from __future__ import annotations

from core.mailbox import MAILBOX_SITES

POST_WOOD = (104, 68, 42)
BOX_BODY = (76, 94, 128)
BOX_ROOF = (58, 72, 102)
SLOT_DARK = (32, 34, 42)
FLAG_RED = (212, 54, 48)
FLAG_DOWN = (146, 56, 52)


class MailboxVisuals:
    """Distance-culled 3D postboxes with an animated/toggled red flag when unread mail is waiting."""

    def __init__(self, parent, height_fn) -> None:
        from ursina import Entity, color
        from ursina.shaders import lit_with_shadows_shader, unlit_shader

        self._roots: dict[str, Entity] = {}
        self._flags: list[Entity] = []
        self._coords: dict[str, tuple[float, float]] = {}
        self._has_unread: bool = False

        for site in MAILBOX_SITES:
            gy = float(height_fn(site.x, site.z))
            root = Entity(parent=parent, position=(site.x, gy, site.z), rotation_y=site.rot_deg)
            # Sunk timber post (y = -0.20..1.02)
            Entity(parent=root, model="cube", position=(0.0, 0.41, 0.0), scale=(0.14, 1.22, 0.14),
                   color=color.rgb32(*POST_WOOD), shader=lit_with_shadows_shader)
            # Cross-bracket shelf (y = 1.02..1.08)
            Entity(parent=root, model="cube", position=(0.0, 1.05, 0.0), scale=(0.36, 0.06, 0.56),
                   color=color.rgb32(*POST_WOOD), shader=lit_with_shadows_shader)
            # Mailbox body (y = 1.08..1.38)
            Entity(parent=root, model="cube", position=(0.0, 1.23, 0.0), scale=(0.32, 0.30, 0.50),
                   color=color.rgb32(*BOX_BODY), shader=lit_with_shadows_shader)
            # Rounded-look top cap (slightly wider/longer, no coplanar faces)
            Entity(parent=root, model="cube", position=(0.0, 1.42, 0.0), scale=(0.36, 0.08, 0.54),
                   color=color.rgb32(*BOX_ROOF), shader=lit_with_shadows_shader)
            # Front mail slot (clear of z=-0.25)
            Entity(parent=root, model="cube", position=(0.0, 1.28, -0.265), scale=(0.20, 0.05, 0.03),
                   color=color.rgb32(*SLOT_DARK), shader=lit_with_shadows_shader)
            # Side flag arm (rotates up when unread mail is waiting)
            flag = Entity(
                parent=root,
                model="cube",
                position=(0.19, 1.28, -0.06),
                scale=(0.04, 0.24, 0.10),
                color=color.rgb32(*FLAG_DOWN),
                shader=unlit_shader,
                unlit=True,
                rotation=(90.0, 0.0, 0.0),
            )
            self._flags.append(flag)
            self._roots[site.box_id] = root
            self._coords[site.box_id] = (site.x, site.z)

    def sync(self, has_unread: bool) -> None:
        from ursina import color

        want = bool(has_unread)
        if want == self._has_unread:
            return
        self._has_unread = want
        for flag in self._flags:
            if want:
                flag.rotation_x = 0.0
                flag.y = 1.44
                flag.color = color.rgb32(*FLAG_RED)
            else:
                flag.rotation_x = 90.0
                flag.y = 1.24
                flag.color = color.rgb32(*FLAG_DOWN)

    def set_cull(self, px: float, pz: float, prop_r2: float) -> None:
        for bid, root in self._roots.items():
            sx, sz = self._coords[bid]
            near = ((sx - px) ** 2 + (sz - pz) ** 2) <= prop_r2
            if root.enabled != near:
                root.enabled = near
