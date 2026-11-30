"""Building entity with construction, upgrades, repairs, training queue, and tower defense."""

from dataclasses import dataclass, field
from typing import Any, Optional

from src.core.constants import BuildingType, Faction


@dataclass
class TrainingOrder:
    unit_type: str
    total_time: float
    remaining: float


@dataclass
class Building:
    id: int
    building_type: BuildingType
    faction: Faction
    gx: int
    gy: int
    fw: int
    fh: int
    max_hp: float
    hp: float
    build_time: float
    tier: int = 1
    under_construction: bool = True
    build_progress: float = 0.0  # 0.0 -> 1.0
    upgrading: bool = False
    upgrade_progress: float = 0.0
    upgrade_duration: float = 12.0
    assigned_worker_ids: list[int] = field(default_factory=list)
    training_queue: list[TrainingOrder] = field(default_factory=list)
    rally_x: Optional[float] = None
    rally_y: Optional[float] = None
    attack_cooldown: float = 0.0
    hit_flash: float = 0.0
    burning: bool = False
    selected: bool = False

    @property
    def x(self) -> float:
        return self.gx + self.fw * 0.5

    @property
    def y(self) -> float:
        return self.gy + self.fh * 0.5

    @property
    def is_alive(self) -> bool:
        return self.hp > 0.0

    @property
    def is_operational(self) -> bool:
        return self.is_alive and not self.under_construction

    @property
    def needs_repair(self) -> bool:
        return self.is_operational and self.hp < self.max_hp - 1.0

    def dropoff_point(self) -> tuple[float, float]:
        return (self.gx + self.fw * 0.5, self.gy + self.fh + 0.6)

    def default_rally(self) -> tuple[float, float]:
        if self.rally_x is not None and self.rally_y is not None:
            return (self.rally_x, self.rally_y)
        return (self.gx + self.fw * 0.5, self.gy + self.fh + 1.4)

    def advance_construction(self, dt: float, builder_count: int, speed_mult: float = 1.0) -> bool:
        """Advance construction. Returns True on the tick construction completes."""
        if not self.under_construction:
            return False
        effective_builders = max(0.35, 0.75 + builder_count * 0.65)
        delta = (dt * effective_builders * speed_mult) / max(1.0, self.build_time)
        self.build_progress = min(1.0, self.build_progress + delta)
        self.hp = min(self.max_hp, max(self.hp, self.max_hp * (0.2 + 0.8 * self.build_progress)))
        if self.build_progress >= 1.0:
            self.under_construction = False
            self.hp = self.max_hp
            return True
        return False

    def advance_upgrade(self, dt: float) -> bool:
        if not self.upgrading:
            return False
        self.upgrade_progress += dt / max(1.0, self.upgrade_duration)
        if self.upgrade_progress >= 1.0:
            self.upgrading = False
            self.upgrade_progress = 0.0
            self.tier = min(3, self.tier + 1)
            bonus_hp = self.max_hp * 0.30
            self.max_hp += bonus_hp
            self.hp = min(self.max_hp, self.hp + bonus_hp)
            return True
        return False

    def repair(self, amount: float) -> None:
        if self.is_operational:
            self.hp = min(self.max_hp, self.hp + amount)
            self.burning = self.hp < self.max_hp * 0.35

    def take_damage(self, amount: float) -> None:
        self.hp = max(0.0, self.hp - amount)
        self.hit_flash = 0.14
        self.burning = 0.0 < self.hp < self.max_hp * 0.40

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "building_type": self.building_type.value,
            "faction": self.faction.value,
            "gx": self.gx,
            "gy": self.gy,
            "fw": self.fw,
            "fh": self.fh,
            "max_hp": self.max_hp,
            "hp": self.hp,
            "build_time": self.build_time,
            "tier": self.tier,
            "under_construction": self.under_construction,
            "build_progress": self.build_progress,
            "upgrading": self.upgrading,
            "upgrade_progress": self.upgrade_progress,
            "upgrade_duration": self.upgrade_duration,
            "assigned_worker_ids": list(self.assigned_worker_ids),
            "training_queue": [
                {"unit_type": o.unit_type, "total_time": o.total_time, "remaining": o.remaining}
                for o in self.training_queue
            ],
            "rally_x": self.rally_x,
            "rally_y": self.rally_y,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Building":
        b = cls(
            id=data["id"],
            building_type=BuildingType(data["building_type"]),
            faction=Faction(data["faction"]),
            gx=data["gx"],
            gy=data["gy"],
            fw=data["fw"],
            fh=data["fh"],
            max_hp=data["max_hp"],
            hp=data["hp"],
            build_time=data["build_time"],
            tier=data.get("tier", 1),
            under_construction=data.get("under_construction", False),
            build_progress=data.get("build_progress", 1.0),
            upgrading=data.get("upgrading", False),
            upgrade_progress=data.get("upgrade_progress", 0.0),
            upgrade_duration=data.get("upgrade_duration", 12.0),
            assigned_worker_ids=list(data.get("assigned_worker_ids", [])),
            rally_x=data.get("rally_x"),
            rally_y=data.get("rally_y"),
        )
        for o in data.get("training_queue", []):
            b.training_queue.append(TrainingOrder(o["unit_type"], o["total_time"], o["remaining"]))
        b.burning = 0.0 < b.hp < b.max_hp * 0.40
        return b
