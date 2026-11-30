"""Pooled parabolic projectile entity for Archers and Watch Towers."""

from dataclasses import dataclass
import math
from typing import Optional

from src.core.constants import Faction


@dataclass
class Projectile:
    active: bool = False
    faction: Faction = Faction.PLAYER
    start_x: float = 0.0
    start_y: float = 0.0
    x: float = 0.0
    y: float = 0.0
    z_height: float = 0.0
    target_x: float = 0.0
    target_y: float = 0.0
    target_unit_id: Optional[int] = None
    target_building_id: Optional[int] = None
    attacker_id: Optional[int] = None
    damage: float = 12.0
    bonus_vs_map: Optional[dict] = None
    progress: float = 0.0
    duration: float = 0.4


class ProjectilePool:
    """Zero-allocation projectile ring buffer for smooth mobile battle performance."""

    def __init__(self, capacity: int = 160) -> None:
        self.pool = [Projectile() for _ in range(capacity)]
        self._cursor = 0

    def spawn(
        self,
        faction: Faction,
        sx: float,
        sy: float,
        tx: float,
        ty: float,
        damage: float,
        target_unit_id: Optional[int] = None,
        target_building_id: Optional[int] = None,
        attacker_id: Optional[int] = None,
        bonus_vs_map: Optional[dict] = None,
    ) -> None:
        p = self.pool[self._cursor]
        self._cursor = (self._cursor + 1) % len(self.pool)
        dist = math.hypot(tx - sx, ty - sy)
        p.active = True
        p.faction = faction
        p.start_x = sx
        p.start_y = sy
        p.x = sx
        p.y = sy
        p.z_height = 0.4
        p.target_x = tx
        p.target_y = ty
        p.target_unit_id = target_unit_id
        p.target_building_id = target_building_id
        p.attacker_id = attacker_id
        p.damage = damage
        p.bonus_vs_map = bonus_vs_map
        p.progress = 0.0
        p.duration = max(0.18, min(0.85, dist / 14.0))

    def active_projectiles(self):
        for p in self.pool:
            if p.active:
                yield p
