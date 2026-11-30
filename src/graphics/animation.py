"""Animation Controller driving smooth gait-synced character animation frames."""

from src.core.constants import AnimState, Faction
from src.entities.unit import Unit

ANIM_FPS = {
    AnimState.IDLE: 4.5,
    AnimState.WALK: 9.0,
    AnimState.GATHER: 7.5,
    AnimState.BUILD: 7.5,
    AnimState.ATTACK: 10.5,
    AnimState.DAMAGE: 9.0,
    AnimState.DEATH: 7.5,
    AnimState.SLEEP: 3.0,
}

ANIM_FRAME_COUNT = {
    AnimState.IDLE: 4,
    AnimState.WALK: 6,
    AnimState.GATHER: 4,
    AnimState.BUILD: 4,
    AnimState.ATTACK: 5,
    AnimState.DAMAGE: 3,
    AnimState.DEATH: 5,
    AnimState.SLEEP: 4,
}


def resolve_unit_sheet_key(unit: Unit, kingdom_tier: int, armor_tier: int) -> str:
    if unit.is_villager:
        tier = max(1, min(3, kingdom_tier))
        return f"villager_{unit.gender}_t{tier}"
    faction = "player" if unit.faction == Faction.PLAYER else "enemy"
    tier = max(1, min(3, armor_tier if unit.faction == Faction.PLAYER else 1 + (unit.level // 3)))
    return f"{unit.unit_type.value}_{faction}_t{tier}"


def resolve_frame_index(unit: Unit) -> int:
    anim = unit.anim_state
    total = ANIM_FRAME_COUNT.get(anim, 4)
    if anim == AnimState.WALK:
        # Distance-synced gait so feet never skate on slow weather/terrain
        return int(unit.distance_walked * 4.2) % total
    if anim == AnimState.DEATH:
        progress = 1.0 - max(0.0, unit.death_timer) / 0.65
        return min(total - 1, int(progress * total))
    fps = ANIM_FPS.get(anim, 6.0)
    return int(unit.anim_time * fps) % total
