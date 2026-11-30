"""
Enemy AI Controller.

Manages an active rival kingdom that builds settlements, expands territory,
maintains production, trains mixed armies, defends its own base when attacked,
and launches dynamically scaling raid waves toward the player's kingdom.
"""

import math
import random
from typing import Any, Optional

from src.core.constants import BuildingType, Faction, UnitType
from src.core.event_bus import EventBus
from src.entities.building import Building
from src.entities.unit import Unit


class EnemyAIController:
    def __init__(self, bus: EventBus, seed: int = 31415) -> None:
        self.bus = bus
        self._rng = random.Random(seed)
        self.wave_number: int = 0
        self.raid_timer: float = 95.0
        self.build_timer: float = 14.0
        self.train_timer: float = 9.0
        self.difficulty_scale: float = 1.0
        self.resources: dict[str, float] = {
            "wood": 250.0,
            "stone": 180.0,
            "food": 240.0,
            "gold": 200.0,
            "iron": 90.0,
        }
        self.expansion_ring: int = 1

    def update(self, dt: float, sim: Any) -> None:
        # Enemy passive economy scaled by surviving enemy buildings & difficulty
        enemy_buildings = [b for b in sim.buildings if b.faction == Faction.ENEMY and b.is_alive]
        enemy_units = [u for u in sim.units if u.faction == Faction.ENEMY and u.is_alive]

        if not enemy_buildings:
            return

        rate = (1.0 + 0.14 * len(enemy_buildings)) * self.difficulty_scale
        self.resources["wood"] += 2.2 * rate * dt
        self.resources["stone"] += 1.4 * rate * dt
        self.resources["food"] += 2.5 * rate * dt
        self.resources["gold"] += 1.8 * rate * dt
        self.resources["iron"] += 0.9 * rate * dt

        # Dynamic difficulty scaling based on player military & day count
        player_army = sum(1 for u in sim.units if u.faction == Faction.PLAYER and not u.is_villager and u.is_alive)
        self.difficulty_scale = min(2.4, 1.0 + (sim.env.day - 1) * 0.10 + player_army * 0.025)

        # 1. Base Defense Check: rally idle enemy soldiers to defend attacked structures
        threatened_building = self._find_threatened_building(enemy_buildings, sim.units)
        if threatened_building is not None:
            for u in enemy_units:
                if not u.is_villager and u.target_unit_id is None:
                    path = sim.compute_path((int(u.x), int(u.y)), (int(threatened_building.x), int(threatened_building.y)))
                    u.set_move_target(threatened_building.x, threatened_building.y, path)

        # 2. Settlement Building & Expansion
        self.build_timer -= dt
        if self.build_timer <= 0.0:
            self.build_timer = max(10.0, 20.0 / self.difficulty_scale)
            self._plan_and_construct(enemy_buildings, sim)

        # 3. Army Training
        self.train_timer -= dt
        if self.train_timer <= 0.0:
            self.train_timer = max(5.5, 11.0 / self.difficulty_scale)
            self._train_forces(enemy_buildings, enemy_units, sim)

        # 4. Escalating Raid Waves
        self.raid_timer -= dt
        if self.raid_timer <= 0.0:
            self.wave_number += 1
            self.raid_timer = max(55.0, 95.0 - self.wave_number * 4.5)
            self._launch_raid(enemy_units, enemy_buildings, sim)

    def _find_threatened_building(self, enemy_buildings: list[Building], units: list[Unit]) -> Optional[Building]:
        for b in enemy_buildings:
            if b.hp < b.max_hp * 0.96:
                for u in units:
                    if u.faction == Faction.PLAYER and u.is_alive:
                        if math.hypot(u.x - b.x, u.y - b.y) < 11.0:
                            return b
        return None

    def _plan_and_construct(self, enemy_buildings: list[Building], sim: Any) -> None:
        counts: dict[BuildingType, int] = {}
        hall: Optional[Building] = None
        for b in enemy_buildings:
            counts[b.building_type] = counts.get(b.building_type, 0) + 1
            if b.building_type == BuildingType.TOWN_HALL:
                hall = b
        if hall is None:
            hall = enemy_buildings[0]

        desired_order = [
            (BuildingType.HOUSE, 2),
            (BuildingType.FARM, 2),
            (BuildingType.BARRACKS, 1),
            (BuildingType.WATCH_TOWER, 2),
            (BuildingType.STABLE, 1),
            (BuildingType.WATCH_TOWER, 4),
            (BuildingType.BARRACKS, 2),
        ]
        to_build: Optional[BuildingType] = None
        for bt, cap in desired_order:
            if counts.get(bt, 0) < cap:
                to_build = bt
                break
        if to_build is None:
            return

        bdef = sim.data.buildings[to_build.value]
        cost = bdef["cost"]
        for r, amt in cost.items():
            if self.resources.get(r, 0.0) < amt:
                return

        fw, fh = bdef["footprint"]
        radius = 4 + self.expansion_ring * 2
        for _ in range(18):
            gx = hall.gx + self._rng.randint(-radius, radius)
            gy = hall.gy + self._rng.randint(-radius, radius)
            if sim.world.can_place_building(gx, gy, fw, fh):
                for r, amt in cost.items():
                    self.resources[r] = max(0.0, self.resources.get(r, 0.0) - amt)
                b = sim.spawn_building(to_build, Faction.ENEMY, gx, gy, instant=False)
                if b is not None:
                    self.expansion_ring = min(4, self.expansion_ring + (1 if len(enemy_buildings) % 3 == 0 else 0))
                return

    def _train_forces(self, enemy_buildings: list[Building], enemy_units: list[Unit], sim: Any) -> None:
        max_enemy_army = int(8 + self.wave_number * 3 * self.difficulty_scale)
        cur_army = sum(1 for u in enemy_units if not u.is_villager)
        if cur_army >= max_enemy_army:
            return

        barracks = [b for b in enemy_buildings if b.is_operational and b.building_type == BuildingType.BARRACKS]
        stables = [b for b in enemy_buildings if b.is_operational and b.building_type == BuildingType.STABLE]

        if stables and self._rng.random() < 0.30:
            spawner = self._rng.choice(stables)
            utype = UnitType.KNIGHT
        elif barracks:
            spawner = self._rng.choice(barracks)
            utype = self._rng.choice([UnitType.SWORDSMAN, UnitType.ARCHER, UnitType.SPEARMAN])
        else:
            return

        udef = sim.data.units[utype.value]
        cost = udef["cost"]
        for r, amt in cost.items():
            if self.resources.get(r, 0.0) < amt:
                return
        for r, amt in cost.items():
            self.resources[r] = max(0.0, self.resources.get(r, 0.0) - amt)
        rx, ry = spawner.default_rally()
        u = sim.spawn_unit(utype, Faction.ENEMY, rx, ry)
        if u is not None and self.wave_number >= 3:
            u.attack *= 1.0 + min(0.35, (self.wave_number - 2) * 0.05)

    def _launch_raid(self, enemy_units: list[Unit], enemy_buildings: list[Building], sim: Any) -> None:
        player_targets = [b for b in sim.buildings if b.faction == Faction.PLAYER and b.is_alive]
        if not player_targets:
            return

        # Reinforce wave slightly based on wave number so raids are reliable
        spawner = next((b for b in enemy_buildings if b.building_type == BuildingType.BARRACKS and b.is_operational), enemy_buildings[0])
        rx, ry = spawner.default_rally()
        bonus_count = min(5, 1 + self.wave_number // 2)
        for idx in range(bonus_count):
            ut = [UnitType.SWORDSMAN, UnitType.ARCHER, UnitType.SPEARMAN, UnitType.KNIGHT][idx % 4]
            if ut == UnitType.KNIGHT and self.wave_number < 2:
                ut = UnitType.SWORDSMAN
            sim.spawn_unit(ut, Faction.ENEMY, rx + (idx % 3) - 1, ry + (idx // 3))

        # Send ~70% of idle enemy soldiers on raid, keep 30% as garrison
        soldiers = [u for u in sim.units if u.faction == Faction.ENEMY and not u.is_villager and u.is_alive]
        raiders = soldiers[: max(1, int(len(soldiers) * 0.72))]
        target_b = self._rng.choice(player_targets)
        for u in raiders:
            u.target_building_id = target_b.id
            path = sim.compute_path((int(u.x), int(u.y)), (int(target_b.x), int(target_b.y)))
            u.set_move_target(target_b.x, target_b.y, path)

        self.bus.emit("raid_alert", wave=self.wave_number, target=(target_b.x, target_b.y))
        self.bus.emit("sfx", name="horn")

    def to_dict(self) -> dict[str, Any]:
        return {
            "wave_number": self.wave_number,
            "raid_timer": self.raid_timer,
            "build_timer": self.build_timer,
            "train_timer": self.train_timer,
            "difficulty_scale": self.difficulty_scale,
            "resources": dict(self.resources),
            "expansion_ring": self.expansion_ring,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any], bus: EventBus) -> "EnemyAIController":
        ai = cls(bus)
        ai.wave_number = data.get("wave_number", 0)
        ai.raid_timer = data.get("raid_timer", 90.0)
        ai.build_timer = data.get("build_timer", 14.0)
        ai.train_timer = data.get("train_timer", 9.0)
        ai.difficulty_scale = data.get("difficulty_scale", 1.0)
        ai.resources = dict(data.get("resources", ai.resources))
        ai.expansion_ring = data.get("expansion_ring", 1)
        return ai
