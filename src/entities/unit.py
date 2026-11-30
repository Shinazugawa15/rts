"""
Villager and Military Unit Entities.

Implements animated 8-direction units with autonomous villager schedules
(gather, haul, build, repair, eat, sleep, job seeking, unemployment), traits,
military leveling/ranks, formations, and combat windup/recovery/death states.
"""

from dataclasses import dataclass, field
import math
from typing import Any, Optional

from src.core.constants import (
    AnimState,
    Direction8,
    Faction,
    JobType,
    UnitType,
    VILLAGER_FOOD_INTERVAL,
)


def vector_to_dir8(dx: float, dy: float) -> Direction8:
    if abs(dx) < 1e-4 and abs(dy) < 1e-4:
        return Direction8.S
    # Screen isometric projection: (+x, +y) moves down-screen (S), (-x, -y) moves N
    sx = dx - dy
    sy = (dx + dy) * 0.5
    ang = math.atan2(sy, sx)
    # Map angle so S (pi/2) -> 0, SW -> 1, W -> 2, NW -> 3, N -> 4, NE -> 5, E -> 6, SE -> 7
    octant = int(round((ang - math.pi * 0.5) / (math.pi / 4.0))) % 8
    return Direction8(octant)


TRAIT_MODIFIERS = {
    "Diligent": {"gather_mult": 1.18, "build_mult": 1.15, "speed_mult": 1.0},
    "Swift": {"gather_mult": 1.0, "build_mult": 1.0, "speed_mult": 1.18},
    "Sturdy": {"gather_mult": 1.08, "build_mult": 1.2, "speed_mult": 0.96},
    "Resourceful": {"gather_mult": 1.15, "build_mult": 1.05, "speed_mult": 1.05},
}


@dataclass
class Unit:
    id: int
    unit_type: UnitType
    faction: Faction
    x: float
    y: float
    max_hp: float
    hp: float
    attack: float
    defense: float
    attack_range: float
    speed: float
    attack_cooldown: float
    vision: float

    # Visual / Animation state
    direction: Direction8 = Direction8.S
    anim_state: AnimState = AnimState.IDLE
    anim_time: float = 0.0
    distance_walked: float = 0.0
    hit_flash: float = 0.0
    death_timer: float = 0.0
    dying: bool = False
    selected: bool = False

    # Villager-specific attributes
    gender: str = "male"
    variant: int = 0
    trait: str = "Diligent"
    job: JobType = JobType.IDLE
    assigned_building_id: Optional[int] = None
    carrying_type: Optional[str] = None
    carrying_amount: float = 0.0
    carry_capacity: float = 12.0
    hunger_timer: float = VILLAGER_FOOD_INTERVAL
    sleeping: bool = False
    task_phase: str = "idle"  # idle, to_resource, gathering, returning, to_build, building, to_sleep
    target_node: Optional[tuple[int, int]] = None
    gather_progress: float = 0.0

    # Military-specific attributes
    level: int = 1
    xp: int = 0
    kills: int = 0
    stance: str = "aggressive"  # aggressive, defensive, stand
    attack_timer: float = 0.0
    target_unit_id: Optional[int] = None
    target_building_id: Optional[int] = None

    # Movement / Pathfinding
    path: list[tuple[int, int]] = field(default_factory=list)
    move_target: Optional[tuple[float, float]] = None
    repath_cooldown: float = 0.0

    @property
    def is_villager(self) -> bool:
        return self.unit_type == UnitType.VILLAGER

    @property
    def is_alive(self) -> bool:
        return not self.dying and self.hp > 0.0

    @property
    def is_dead_and_finished(self) -> bool:
        return self.dying and self.death_timer <= 0.0

    def effective_speed(self, weather_speed_mult: float = 1.0) -> float:
        trait_mult = TRAIT_MODIFIERS.get(self.trait, {}).get("speed_mult", 1.0) if self.is_villager else 1.0
        return self.speed * trait_mult * weather_speed_mult

    def set_move_target(self, tx: float, ty: float, path: Optional[list[tuple[int, int]]] = None) -> None:
        self.move_target = (tx, ty)
        if path is not None:
            self.path = list(path)
        self.sleeping = False

    def clear_movement(self) -> None:
        self.path.clear()
        self.move_target = None

    def step_movement(self, dt: float, weather_speed_mult: float = 1.0) -> bool:
        """Move along active path or direct move_target. Returns True if arrived."""
        spd = self.effective_speed(weather_speed_mult)
        dest: Optional[tuple[float, float]] = None
        if self.path:
            nx, ny = self.path[0]
            dest = (nx + 0.5, ny + 0.5)
        elif self.move_target is not None:
            dest = self.move_target

        if dest is None:
            return True

        dx = dest[0] - self.x
        dy = dest[1] - self.y
        dist = math.hypot(dx, dy)
        if dist < 0.08:
            self.x, self.y = dest
            if self.path:
                self.path.pop(0)
                if not self.path and self.move_target is not None:
                    # Check final exact target
                    if math.hypot(self.move_target[0] - self.x, self.move_target[1] - self.y) < 0.15:
                        self.move_target = None
                        return True
                return not self.path and self.move_target is None
            self.move_target = None
            return True

        step = min(dist, spd * dt)
        ux = dx / dist
        uy = dy / dist
        self.x += ux * step
        self.y += uy * step
        self.distance_walked += step
        self.direction = vector_to_dir8(ux, uy)
        self.anim_state = AnimState.WALK
        return False

    def take_damage(self, raw_damage: float, attacker_bonus: float = 1.0) -> float:
        if self.dying:
            return 0.0
        mitigated = max(1.0, raw_damage * attacker_bonus - self.defense * 0.55)
        self.hp = max(0.0, self.hp - mitigated)
        self.hit_flash = 0.14
        if self.hp <= 0.0:
            self.dying = True
            self.death_timer = 0.65
            self.anim_state = AnimState.DEATH
            self.anim_time = 0.0
            self.clear_movement()
        elif self.anim_state != AnimState.ATTACK:
            self.anim_state = AnimState.DAMAGE
            self.anim_time = 0.0
        return mitigated

    def grant_xp(self, amount: int) -> bool:
        """Add XP and level up up to Level 5. Returns True if leveled up."""
        if self.is_villager or self.level >= 5:
            return False
        self.xp += amount
        threshold = self.level * 100
        if self.xp >= threshold:
            self.xp -= threshold
            self.level += 1
            self.max_hp *= 1.12
            self.hp = min(self.max_hp, self.hp + self.max_hp * 0.25)
            self.attack += 3.0
            self.defense += 1.5
            return True
        return False

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "unit_type": self.unit_type.value,
            "faction": self.faction.value,
            "x": self.x,
            "y": self.y,
            "max_hp": self.max_hp,
            "hp": self.hp,
            "attack": self.attack,
            "defense": self.defense,
            "attack_range": self.attack_range,
            "speed": self.speed,
            "attack_cooldown": self.attack_cooldown,
            "vision": self.vision,
            "direction": int(self.direction),
            "gender": self.gender,
            "variant": self.variant,
            "trait": self.trait,
            "job": self.job.value,
            "assigned_building_id": self.assigned_building_id,
            "carrying_type": self.carrying_type,
            "carrying_amount": self.carrying_amount,
            "carry_capacity": self.carry_capacity,
            "hunger_timer": self.hunger_timer,
            "sleeping": self.sleeping,
            "task_phase": self.task_phase,
            "target_node": list(self.target_node) if self.target_node else None,
            "level": self.level,
            "xp": self.xp,
            "kills": self.kills,
            "stance": self.stance,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Unit":
        u = cls(
            id=data["id"],
            unit_type=UnitType(data["unit_type"]),
            faction=Faction(data["faction"]),
            x=data["x"],
            y=data["y"],
            max_hp=data["max_hp"],
            hp=data["hp"],
            attack=data["attack"],
            defense=data["defense"],
            attack_range=data["attack_range"],
            speed=data["speed"],
            attack_cooldown=data["attack_cooldown"],
            vision=data["vision"],
            direction=Direction8(data.get("direction", 0)),
            gender=data.get("gender", "male"),
            variant=data.get("variant", 0),
            trait=data.get("trait", "Diligent"),
            job=JobType(data.get("job", "idle")),
            assigned_building_id=data.get("assigned_building_id"),
            carrying_type=data.get("carrying_type"),
            carrying_amount=data.get("carrying_amount", 0.0),
            carry_capacity=data.get("carry_capacity", 12.0),
            hunger_timer=data.get("hunger_timer", VILLAGER_FOOD_INTERVAL),
            sleeping=data.get("sleeping", False),
            task_phase=data.get("task_phase", "idle"),
            target_node=tuple(data["target_node"]) if data.get("target_node") else None,
            level=data.get("level", 1),
            xp=data.get("xp", 0),
            kills=data.get("kills", 0),
            stance=data.get("stance", "aggressive"),
        )
        return u
