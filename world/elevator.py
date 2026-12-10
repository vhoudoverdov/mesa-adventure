"""Generalized engine-agnostic elevator platform passenger boarding & bounds helper."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class ElevatorPlatformSpec:
    """Describes a movable elevator platform slab and centralizes passenger boarding."""

    center_x: float = 0.0
    center_z: float = 0.0
    half_width: float = 1.95
    half_depth: float = 1.95
    platform_y: float = 0.06
    board_margin: float = 0.45

    def clamp_point(
        self,
        x: float,
        z: float,
        radius: float = 0.36,
        inset: float = 0.0,
    ) -> tuple[float, float]:
        """Clamp `(x, z)` so a circle of `radius` (plus optional `inset`) stays strictly on the slab."""
        pad = max(0.0, float(radius) + float(inset))
        lim_x = max(0.05, self.half_width - pad)
        lim_z = max(0.05, self.half_depth - pad)
        cx = max(self.center_x - lim_x, min(self.center_x + lim_x, float(x)))
        cz = max(self.center_z - lim_z, min(self.center_z + lim_z, float(z)))
        return cx, cz

    def snap_passengers(
        self,
        player=None,
        companions: Sequence | None = None,
    ) -> list:
        """Snap the player and all living player-allied mercs/summons onto the platform before motion starts."""
        boarded: list = []
        px_e, pz_e = self.center_x, self.center_z
        if player is not None:
            p_rad = float(getattr(player, "radius", getattr(player, "collision_radius", 0.36)))
            px_e, pz_e = self.clamp_point(
                getattr(player, "x", self.center_x),
                getattr(player, "z", self.center_z),
                radius=p_rad,
                inset=self.board_margin,
            )
            facing = float(getattr(player, "facing_deg", 0.0))
            if hasattr(player, "teleport"):
                player.teleport(px_e, pz_e, facing)
            else:
                player.x = px_e
                player.z = pz_e
                player.y = self.platform_y
                if hasattr(player, "vx"):
                    player.vx = 0.0
                if hasattr(player, "vz"):
                    player.vz = 0.0
            boarded.append(player)

        if not companions:
            return boarded

        # Staggered platform slots around the center so player, merc, and summons never hang off an edge
        slot_offsets: tuple[tuple[float, float], ...] = (
            (-0.85, -0.75),
            (0.85, -0.75),
            (-0.85, 0.75),
            (0.85, 0.75),
            (0.0, -0.95),
            (0.0, 0.95),
        )
        ally_idx = 0
        for comp in companions:
            if (
                comp is None
                or not getattr(comp, "alive", False)
                or getattr(comp, "removed", False)
                or not getattr(comp, "is_player_ally", False)
            ):
                continue
            c_rad = float(getattr(comp, "collision_radius", 0.38))
            ox, oz = slot_offsets[ally_idx % len(slot_offsets)]
            ally_idx += 1
            # Prefer a slot not right on top of the player
            target_x = self.center_x + ox
            target_z = self.center_z + oz
            if player is not None and abs(target_x - px_e) < 0.35 and abs(target_z - pz_e) < 0.35:
                ox2, oz2 = slot_offsets[ally_idx % len(slot_offsets)]
                target_x = self.center_x + ox2
                target_z = self.center_z + oz2
            cx_e, cz_e = self.clamp_point(target_x, target_z, radius=c_rad, inset=0.20)
            comp.x = cx_e
            comp.z = cz_e
            comp.y = self.platform_y
            comp.vx = 0.0
            comp.vz = 0.0
            comp.engaged = False
            boarded.append(comp)

        return boarded

    def keep_passengers_aboard(self, player=None, companions: Sequence | None = None) -> None:
        """Maintain all passengers safely within the platform slab while the elevator is moving."""
        if player is not None:
            p_rad = float(getattr(player, "radius", getattr(player, "collision_radius", 0.36)))
            px_c, pz_c = self.clamp_point(player.x, player.z, radius=p_rad)
            player.x = px_c
            player.z = pz_c
        if not companions:
            return
        for comp in companions:
            if (
                comp is None
                or not getattr(comp, "alive", False)
                or getattr(comp, "removed", False)
                or not getattr(comp, "is_player_ally", False)
            ):
                continue
            c_rad = float(getattr(comp, "collision_radius", 0.38))
            cx_c, cz_c = self.clamp_point(comp.x, comp.z, radius=c_rad)
            comp.x = cx_c
            comp.z = cz_c
            comp.y = self.platform_y
