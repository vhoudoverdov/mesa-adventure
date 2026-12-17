"""Threat / aggro: cheap, staggered, RNG-flavoured target selection for hostile monsters and party allies.

Design invariants (keep when editing):
- State lives on the entities as lazy attributes (``_threat`` dict, ``_tt`` timer, ``_tid`` target id, ``_tw`` last
  eval period); nothing is allocated per frame and nothing is persisted. The table holds ~1-6 entries.
- Entity ids are strings; the player is the sentinel ``PLAYER_ID``.
- Threat is *added* at events the controller already handles (damage, heals, taunts/CC, being hit) via ``note_*``.
- Target re-evaluation is **periodic and staggered** (``EVAL_MIN``-``EVAL_MAX`` s, jittered per entity) except on forced
  events (target gone, taunt). Between evaluations the cached target id is resolved with a tiny linear scan.
- With an empty table the proximity seed makes the pick the nearest candidate, i.e. the pre-threat behaviour.
- Switching needs the challenger to beat the current target by ``STICK_MELEE`` / ``STICK_RANGED`` (MMO 110%/130% rule),
  per-evaluation noise flips close calls, ``threat_stubbornness`` skips a switch, ``threat_fickleness`` picks a random
  runner-up, and a real switch locks the choice for ``LOCK_MIN``-``LOCK_MAX`` s.
- Roles come from ``entity.threat_role`` or are inferred (``support`` / ``caster`` / ``ranged`` / ``melee``); a monster may
  set ``threat_bias`` (role -> multiplier on how attractive that role is to it) plus the stubbornness/fickleness floats.
"""
from __future__ import annotations

import math
import random

PLAYER_ID = "player"

EVAL_MIN = 0.75
EVAL_MAX = 1.5
LOCK_MIN = 1.5
LOCK_MAX = 3.0
STICK_MELEE = 1.10
STICK_RANGED = 1.30
MELEE_DIST = 3.0
LEASH = 10.5            # ally candidates beyond this are not considered by a monster
FORGET_DIST = 20.0
NOISE = 0.15
DECAY_PER_SEC = 0.88    # ~0.94 per 0.5 s
MIN_THREAT = 1.0
MAX_ENTRIES = 12
HEAL_FACTOR = 0.5
SUMMON_SHARE = 0.5
DEFAULT_STUBBORN = 0.12
DEFAULT_FICKLE = 0.10
HIT_BACK_BONUS = 4.0    # the monster hit this entity: mild stickiness, never dominant
CC_THREAT = 30.0
TAUNT_THREAT = 400.0

ROLE_THREAT_MULT = {"tank": 1.5, "melee": 1.0, "ranged": 0.9, "caster": 0.8, "support": 0.5}
# Default attractiveness of a target role to a monster (monsters may override with ``threat_bias``).
DEFAULT_BIAS = {"support": 1.15, "caster": 1.05, "ranged": 1.0, "melee": 1.0, "tank": 1.0}


def role_of(ent) -> str:
    r = getattr(ent, "threat_role", None)
    if r:
        return r
    if ent is None or getattr(ent, "id", PLAYER_ID) == PLAYER_ID:
        return "melee"
    if hasattr(ent, "heal_spell") or hasattr(ent, "try_cast_restorative"):
        return "support"
    if hasattr(ent, "tick_arcane") or hasattr(ent, "try_cast_spell"):
        return "caster"
    if getattr(ent, "has_ranged_weapon_equipped", False):
        return "ranged"
    return "melee"


def _table(m) -> dict:
    t = getattr(m, "_threat", None)
    if t is None:
        t = {}
        m._threat = t
    return t


def add(m, src_id: str, amount: float) -> None:
    """Add raw threat for ``src_id`` on monster ``m``."""
    if amount <= 0.0 or src_id is None or getattr(m, "id", None) == src_id:
        return
    t = _table(m)
    t[src_id] = t.get(src_id, 0.0) + amount
    if len(t) > MAX_ENTRIES:
        t.pop(min(t, key=t.get), None)


def note_damage(victim, src_id: str, damage: float, src=None) -> None:
    """``src`` (player: None / "player") dealt ``damage`` to hostile ``victim``. Summons share threat with their owner."""
    if damage <= 0 or victim is None:
        return
    amt = float(damage) * ROLE_THREAT_MULT.get(role_of(src), 1.0)
    add(victim, src_id, amt)
    owner = getattr(src, "summoner_id", None)
    if owner:
        add(victim, owner, amt * SUMMON_SHARE)
    # A struck monster should look at its attacker soon rather than finish a long lock.
    if getattr(victim, "_tid", None) is None:
        victim._tt = 0.0


def note_heal(healer_id: str, amount: float, healed_id: str, hostiles, healer=None) -> None:
    """Healing on ``healed_id`` generates threat on every monster that already has the healed entity in its table."""
    if amount <= 0:
        return
    amt = float(amount) * HEAL_FACTOR
    for m in hostiles:
        t = getattr(m, "_threat", None)
        if t and healed_id in t and m.alive and not getattr(m, "is_player_ally", False):
            add(m, healer_id, amt)
            owner = getattr(healer, "summoner_id", None)
            if owner:
                add(m, owner, amt * SUMMON_SHARE)


def note_cc(victim, src_id: str, amount: float = CC_THREAT) -> None:
    add(victim, src_id, amount)


def taunt(victims, src_id: str, amount: float = TAUNT_THREAT) -> None:
    """Big threat bump and an immediate re-evaluation (the taunt override)."""
    for m in victims:
        add(m, src_id, amount)
        m._tt = 0.0
        m._tl = 0.0  # a taunt breaks the switch lock


def note_hit_on(attacker, victim_id: str) -> None:
    """``attacker`` (hostile) hit ``victim_id``: small stickiness bonus so it doesn't flip off a target it is beating."""
    add(attacker, victim_id, HIT_BACK_BONUS)


def clear(m) -> None:
    """Drop everything (flee, mercy, reset)."""
    t = getattr(m, "_threat", None)
    if t:
        t.clear()
    m._tid = None
    m._tl = 0.0
    m._tt = 0.0


def forget(entity_id: str, hostiles) -> None:
    """Remove ``entity_id`` from every table (it stealthed, died, or the player respawned)."""
    for m in hostiles:
        t = getattr(m, "_threat", None)
        if t:
            t.pop(entity_id, None)
        if getattr(m, "_tid", None) == entity_id:
            m._tid = None
            m._tt = 0.0


def decay(m, elapsed: float) -> None:
    t = getattr(m, "_threat", None)
    if not t:
        return
    f = DECAY_PER_SEC ** max(0.0, elapsed)
    dead = []
    for k, v in t.items():
        v *= f
        if v < MIN_THREAT:
            dead.append(k)
        else:
            t[k] = v
    for k in dead:
        del t[k]


def _range_factor(d: float, reach: float) -> float:
    if d <= reach:
        return 1.0
    if d >= LEASH:
        return 0.0
    return 1.0 - 0.5 * (d - reach) / max(0.01, LEASH - reach)


def _seed(d: float) -> float:
    return 5.0 + 20.0 / (1.0 + d)


def _reach(m) -> float:
    return max(MELEE_DIST, float(getattr(m, "attack_range", 2.0)) + 0.5)


def _tick(m, dt: float) -> bool:
    """Advance the stagger timer; True when an evaluation is due."""
    tl = getattr(m, "_tl", 0.0)
    if tl > 0.0:
        m._tl = max(0.0, tl - dt)
    tt = getattr(m, "_tt", 0.0) - dt
    m._tt = tt
    return tt <= 0.0


def choose_party_target(m, allies, px: float, pz: float, player_alive: bool, dt: float, rng: random.Random):
    """Pick which party member a hostile ``m`` attacks. Returns an ally entity, or ``None`` meaning the player.

    ``allies`` are living player-allied monsters (mercs, companions, summons). Stealthed allies are untargetable and
    purged from the table. The result is cached on ``m._tid`` and only recomputed on the staggered timer or when the
    cached target becomes invalid.
    """
    cached = getattr(m, "_tid", None)
    cur = None
    valid = False
    if cached == PLAYER_ID:
        valid = player_alive
    elif cached is not None:
        for a in allies:
            if a.id == cached and a.alive and not a.removed and not getattr(a, "stealth_active", False):
                cur, valid = a, True
                break
    due = _tick(m, dt)
    if valid and not due:
        return cur
    if not valid and cached is not None:
        m._tid = None
    # Don't swap mid-channel from an ongoing beam the caller marks via ``m._channeling``.
    if valid and getattr(m, "_channeling", False):
        m._tt = 0.3
        return cur

    mx, mz = m.x, m.z
    period = rng.uniform(EVAL_MIN, EVAL_MAX)
    decay(m, period)
    t = getattr(m, "_threat", None) or {}
    bias = getattr(m, "threat_bias", None) or DEFAULT_BIAS
    reach = _reach(m)

    cands = []  # (score, id, entity)
    if player_alive:
        d = math.hypot(mx - px, mz - pz)
        cands.append((d, PLAYER_ID, None, "melee"))
    for a in allies:
        if not a.alive or a.removed:
            continue
        if getattr(a, "stealth_active", False):
            if t:
                t.pop(a.id, None)
            continue
        d = math.hypot(mx - a.x, mz - a.z)
        if d > LEASH:
            continue
        cands.append((d, a.id, a, role_of(a)))
    if not cands:
        m._tid = None
        m._tt = period
        return None
    # Pre-threat behaviour: allies are only considered if they are within LEASH; the player is always a candidate.
    scored = []
    for d, cid, ent, role in cands:
        s = (t.get(cid, 0.0) + _seed(d)) * _range_factor(d, reach) * bias.get(role, 1.0)
        s *= 1.0 + rng.uniform(-NOISE, NOISE)
        scored.append((s, cid, ent, d))
    scored = [e for e in scored if e[0] > 0.0] or scored  # out-of-range candidates are never random picks
    scored.sort(key=lambda x: x[0], reverse=True)
    best = scored[0]
    choice = best

    if valid:
        cur_entry = next((e for e in scored if e[1] == cached), None)
        if cur_entry is not None:
            thresh = STICK_MELEE if cur_entry[3] <= reach else STICK_RANGED
            locked = getattr(m, "_tl", 0.0) > 0.0
            stubborn = rng.random() < float(getattr(m, "threat_stubbornness", DEFAULT_STUBBORN))
            if locked or stubborn or best[1] == cached or best[0] <= cur_entry[0] * thresh:
                choice = cur_entry
            elif len(scored) > 2 and rng.random() < float(getattr(m, "threat_fickleness", DEFAULT_FICKLE)):
                others = [e for e in scored if e[1] != cached]
                choice = others[rng.randrange(len(others))]

    switched = choice[1] != cached
    m._tid = choice[1]
    if switched and cached is not None:
        m._tl = rng.uniform(LOCK_MIN, LOCK_MAX)
        m._tt = max(period, m._tl * 0.9)
    else:
        m._tt = period
    return choice[2]


def clear_stale_player(hostiles) -> None:
    """Call when the player respawns/KO is acknowledged."""
    forget(PLAYER_ID, hostiles)


# ----------------------------------------------------------------------------------------------------------------- allies
def monster_danger(h, ally_id: str) -> float:
    """Per-hostile danger scalar for ally target picking (cheap, derived from existing attributes)."""
    lvl = float(getattr(h, "level", 1) or 1)
    dmg = float(getattr(h, "attack_damage", 2) or 2)
    d = 1.0 + lvl * 0.05 + dmg * 0.04
    if hasattr(h, "try_cast_restorative") or hasattr(h, "try_cast_channel") or getattr(h, "summoner_id", None) is None and hasattr(h, "try_cast_spell"):
        d *= 1.35  # healers / casters / channelers are priority
    if getattr(h, "_tid", None) in (ally_id, PLAYER_ID):
        d *= 1.25  # it is attacking us or our leader
    return d


def choose_enemy(ally, hostiles, dt: float, rng: random.Random, px: float = 0.0, pz: float = 0.0):
    """Pick the hostile a party ally fights. ``hostiles`` is the pre-filtered list in spot range. Returns entity or None.

    Same machinery as ``choose_party_target``: staggered evaluation, stickiness, noise, stubbornness. With equal danger
    the score reduces to nearest-first, so unspotted behaviour is unchanged.
    """
    if not hostiles:
        ally._tid = None
        return None
    cached = getattr(ally, "_tid", None)
    cur = None
    if cached is not None:
        for h in hostiles:
            if h.id == cached and h.alive and not h.removed:
                cur = h
                break
    due = _tick(ally, dt)
    if cur is not None and not due:
        return cur
    period = rng.uniform(EVAL_MIN + 0.25, EVAL_MAX + 0.5)
    ax, az = ally.x, ally.z
    reach = _reach(ally)
    scored = []
    for h in hostiles:
        d = math.hypot(h.x - ax, h.z - az)
        s = monster_danger(h, ally.id) / (1.0 + max(0.0, d - reach) * 0.25)
        s *= 1.0 + rng.uniform(-NOISE, NOISE)
        scored.append((s, h, d))
    scored.sort(key=lambda x: x[0], reverse=True)
    best = scored[0]
    choice = best
    if cur is not None:
        cur_entry = next(e for e in scored if e[1] is cur)
        thresh = STICK_MELEE if cur_entry[2] <= reach else STICK_RANGED
        if (
            getattr(ally, "_tl", 0.0) > 0.0
            or rng.random() < float(getattr(ally, "threat_stubbornness", DEFAULT_STUBBORN))
            or best[1] is cur
            or best[0] <= cur_entry[0] * thresh
        ):
            choice = cur_entry
        elif len(scored) > 2 and rng.random() < float(getattr(ally, "threat_fickleness", DEFAULT_FICKLE)):
            others = [e for e in scored if e[1] is not cur]
            choice = others[rng.randrange(len(others))]
    if choice[1].id != cached and cached is not None:
        ally._tl = rng.uniform(LOCK_MIN, LOCK_MAX)
        ally._tt = max(period, ally._tl * 0.9)
    else:
        ally._tt = period
    ally._tid = choice[1].id
    return choice[1]
