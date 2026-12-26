"""Hourly zero-GPU Bestiary Card market simulation (`CardMarket`), owned by `EmergenceManager`.

Models shifting supply and demand across monster families, rotating spotlight card crazes/gluts,
and Holographic collector demand. Never toasts (honors the emergence silence rule): surfaces via
live trade/Binder appraisals, Crownwatch Chronicle entries, and virtual / in-game Explorer remarks.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import random
from typing import Any

from core.card_catalog import ALL_CARD_IDS, CARD_CATALOG

CARD_FAMILIES: tuple[str, ...] = ("Undead", "Beast", "Humanoid", "Fiend", "Ooze", "Aquatic", "Critter")

INDEX_MIN: float = 0.55
INDEX_MAX: float = 1.90
HOLO_INDEX_MIN: float = 0.85
HOLO_INDEX_MAX: float = 1.45


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(v)))


@dataclass
class CardMarket:
    """Emergent supply/demand simulator for Bestiary Cards (normal & Holographic)."""

    rng: random.Random = field(default_factory=random.Random)
    family_index: dict[str, float] = field(default_factory=lambda: {f: 1.0 for f in CARD_FAMILIES})
    species_heat: dict[str, float] = field(default_factory=dict)  # species_id -> extra multiplier (0.65..1.75)
    holo_index: float = 1.0
    spotlight_hot: str = ""   # species currently in high collector demand
    spotlight_glut: str = ""  # species currently abundant on tavern tables
    hours_until_shift: float = 18.0
    _hour_accum: float = 0.0

    def __post_init__(self) -> None:
        for fam in CARD_FAMILIES:
            self.family_index.setdefault(fam, 1.0)
        if not self.spotlight_hot or self.spotlight_hot not in CARD_CATALOG:
            self._roll_spotlights(silent=True)

    # --- Pricing queries ------------------------------------------------------

    def multiplier_for(self, species_id: str, holo: bool = False) -> float:
        """Live market multiplier for `(species_id, holo)`."""
        spec = CARD_CATALOG.get(species_id)
        if spec is None:
            return 1.0
        fam_m = float(self.family_index.get(spec.family, 1.0))
        sp_m = float(self.species_heat.get(species_id, 1.0))
        if species_id == self.spotlight_hot:
            sp_m *= 1.38
        elif species_id == self.spotlight_glut:
            sp_m *= 0.72
        mult = _clamp(fam_m * sp_m, INDEX_MIN, INDEX_MAX)
        if holo:
            mult *= _clamp(self.holo_index, HOLO_INDEX_MIN, HOLO_INDEX_MAX)
        return round(mult, 3)

    def trend_label(self, species_id: str, holo: bool = False) -> str:
        """Short human-readable market trend tag for the Card Binder UI."""
        mult = self.multiplier_for(species_id, holo=holo)
        pct = int(round((mult - 1.0) * 100))
        if pct >= 15:
            return f"Hot (+{pct}%)"
        if pct <= -15:
            return f"Abundant ({pct}%)"
        return "Steady"

    # --- Player trade feedback ------------------------------------------------

    def note_card_trade(self, species_id: str, *, sold_by_player: bool, quantity: int = 1) -> None:
        """Player selling floods supply slightly; buying/claiming tightens demand."""
        if species_id not in CARD_CATALOG:
            return
        step = 0.03 * min(5, max(1, int(quantity)))
        cur = float(self.species_heat.get(species_id, 1.0))
        nxt = _clamp(cur - step if sold_by_player else cur + step, 0.65, 1.75)
        self.species_heat[species_id] = round(nxt, 3)

    # --- Hourly zero-GPU tick -------------------------------------------------

    def _roll_spotlights(self, *, silent: bool = False) -> list[str]:
        chronicle: list[str] = []
        hot_pool = [sid for sid, sp in CARD_CATALOG.items() if sp.rarity in ("uncommon", "rare", "mythic")]
        glut_pool = [sid for sid, sp in CARD_CATALOG.items() if sp.rarity in ("common", "uncommon")]
        if hot_pool:
            self.spotlight_hot = self.rng.choice(hot_pool)
        if glut_pool:
            cand = self.rng.choice(glut_pool)
            if cand == self.spotlight_hot and len(glut_pool) > 1:
                cand = next(s for s in glut_pool if s != self.spotlight_hot)
            self.spotlight_glut = cand
        if not silent and self.spotlight_hot in CARD_CATALOG:
            h_sp = CARD_CATALOG[self.spotlight_hot]
            g_sp = CARD_CATALOG.get(self.spotlight_glut)
            chronicle.append(
                f"Card market shift: collectors are bidding up {h_sp.name} cards ({h_sp.family})"
                + (f", while {g_sp.name} cards have flooded tavern tables." if g_sp else ".")
            )
        return chronicle

    def tick_hours(self, dt_game_hours: float) -> list[str]:
        """Advance card supply/demand by `dt_game_hours`. Returns Chronicle economy lines (never toasted)."""
        if dt_game_hours <= 0.0:
            return []
        chronicle: list[str] = []
        self._hour_accum += float(dt_game_hours)
        while self._hour_accum >= 1.0:
            self._hour_accum -= 1.0
            # Gentle mean-reversion + random walk per family
            for fam in CARD_FAMILIES:
                cur = float(self.family_index.get(fam, 1.0))
                drift = (1.0 - cur) * 0.045 + self.rng.uniform(-0.055, 0.055)
                self.family_index[fam] = round(_clamp(cur + drift, INDEX_MIN, INDEX_MAX), 3)

            # Decay per-species heat back toward 1.0
            for sid in list(self.species_heat):
                cur = float(self.species_heat[sid])
                nxt = cur + (1.0 - cur) * 0.06
                if abs(nxt - 1.0) < 0.015:
                    del self.species_heat[sid]
                else:
                    self.species_heat[sid] = round(nxt, 3)

            # Holographic collector demand wave
            h_drift = (1.05 - self.holo_index) * 0.04 + self.rng.uniform(-0.035, 0.035)
            self.holo_index = round(_clamp(self.holo_index + h_drift, HOLO_INDEX_MIN, HOLO_INDEX_MAX), 3)

            # Periodic craze / glut spotlight rotation (every ~18-32 game hours)
            self.hours_until_shift -= 1.0
            if self.hours_until_shift <= 0.0:
                self.hours_until_shift = self.rng.uniform(18.0, 32.0)
                chronicle.extend(self._roll_spotlights(silent=False))
                # Occasional family shock
                if self.rng.random() < 0.35:
                    fam = self.rng.choice(CARD_FAMILIES)
                    surge = self.rng.random() < 0.55
                    delta = self.rng.uniform(0.22, 0.38) if surge else -self.rng.uniform(0.18, 0.30)
                    self.family_index[fam] = round(
                        _clamp(self.family_index[fam] + delta, INDEX_MIN, INDEX_MAX), 3
                    )
                    verb = "surged in demand" if surge else "slumped from a tavern surplus"
                    chronicle.append(f"Bestiary Cards: {fam} cards have {verb} across Crownwatch.")
        return chronicle

    # --- Explorer / NPC remarks -----------------------------------------------

    def remark(self, rng: random.Random | None = None) -> str | None:
        """Generate a live passing remark about Bestiary Card prices, crazes, gluts, or Holos."""
        r = rng or self.rng
        lines: list[str] = []

        # Spotlight hot card
        if self.spotlight_hot in CARD_CATALOG:
            sp = CARD_CATALOG[self.spotlight_hot]
            lines.extend([
                f"Everyone at Pinecrest Inn is hunting {sp.name} cards right now—trade prices are way up.",
                f"Saw an explorer pay top coin for a {sp.name} card earlier. {sp.family} decks are trending.",
                f"If you've got a spare {sp.name} card, now's the time to trade it.",
            ])

        # Spotlight glut card
        if self.spotlight_glut in CARD_CATALOG:
            gp = CARD_CATALOG[self.spotlight_glut]
            lines.extend([
                f"Tavern tables are flooded with {gp.name} cards lately—hard to get much for 'em.",
                f"Feels like every pack in Crownwatch has three {gp.name} cards this week.",
            ])

        # Notable family index extremes
        best_fam = max(CARD_FAMILIES, key=lambda f: self.family_index.get(f, 1.0))
        worst_fam = min(CARD_FAMILIES, key=lambda f: self.family_index.get(f, 1.0))
        if self.family_index.get(best_fam, 1.0) >= 1.20:
            lines.append(f"{best_fam} cards are fetching a serious premium from traders today.")
        if self.family_index.get(worst_fam, 1.0) <= 0.82:
            lines.append(f"There's a glut of {worst_fam} cards going around—good time to pick some up cheap.")

        # Holographic & general card-game flavor
        if self.holo_index >= 1.15:
            lines.append("Collectors are going wild for Holographic cards lately—saw one trade for a small fortune.")
        else:
            sample_sid = r.choice(ALL_CARD_IDS)
            sample_sp = CARD_CATALOG[sample_sid]
            lines.extend([
                f"Still haven't seen a Holographic {sample_sp.name} card in person—those things are practically myth.",
                "Lost a tight card match at the tavern—forgot Holy cards wreck my Undead opener.",
                "Trading with other explorers beats grinding monsters for rare cards, honestly.",
            ])

        return r.choice(lines) if lines else None

    # --- Persistence ----------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        return {
            "family_index": {f: round(float(self.family_index.get(f, 1.0)), 3) for f in CARD_FAMILIES},
            "species_heat": {k: round(float(v), 3) for k, v in self.species_heat.items() if k in CARD_CATALOG},
            "holo_index": round(float(self.holo_index), 3),
            "spotlight_hot": self.spotlight_hot,
            "spotlight_glut": self.spotlight_glut,
            "hours_until_shift": round(max(0.0, float(self.hours_until_shift)), 3),
        }

    def load_dict(self, data: Any) -> None:
        if not isinstance(data, dict):
            return
        raw_fam = data.get("family_index", {})
        if isinstance(raw_fam, dict):
            for fam in CARD_FAMILIES:
                if fam in raw_fam:
                    try:
                        self.family_index[fam] = round(_clamp(float(raw_fam[fam]), INDEX_MIN, INDEX_MAX), 3)
                    except (TypeError, ValueError):
                        pass
        raw_heat = data.get("species_heat", {})
        self.species_heat.clear()
        if isinstance(raw_heat, dict):
            for k, v in raw_heat.items():
                if str(k) in CARD_CATALOG:
                    try:
                        self.species_heat[str(k)] = round(_clamp(float(v), 0.65, 1.75), 3)
                    except (TypeError, ValueError):
                        pass
        try:
            self.holo_index = round(_clamp(float(data.get("holo_index", 1.0)), HOLO_INDEX_MIN, HOLO_INDEX_MAX), 3)
        except (TypeError, ValueError):
            self.holo_index = 1.0
        sh = str(data.get("spotlight_hot", "") or "")
        sg = str(data.get("spotlight_glut", "") or "")
        if sh in CARD_CATALOG:
            self.spotlight_hot = sh
        if sg in CARD_CATALOG:
            self.spotlight_glut = sg
        try:
            self.hours_until_shift = max(1.0, float(data.get("hours_until_shift", 18.0)))
        except (TypeError, ValueError):
            self.hours_until_shift = 18.0
