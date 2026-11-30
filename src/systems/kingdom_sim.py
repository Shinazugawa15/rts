"""
Master Kingdom Simulation Engine.

Coordinates WorldMap, FogOfWar, EconomyState, ResearchManager, Villager AI,
Military/CombatSystem, EnemyAIController, EnvironmentController, and Save/Load.
Completely decoupled from Pygame rendering so all simulation rules are fast,
deterministic, and unit-testable.
"""

import math
import random
from typing import Any, Optional

from src.ai.enemy_ai import EnemyAIController
from src.core.constants import (
    AnimState,
    BASE_HOUSING_CAP,
    BASE_STORAGE_CAP,
    BuildingType,
    Faction,
    FormationType,
    GameState,
    JobType,
    UnitType,
    VILLAGER_FOOD_CONSUME,
    VILLAGER_FOOD_INTERVAL,
)
from src.core.data_loader import GameData
from src.core.event_bus import EventBus
from src.entities.base import EntityIdAllocator, SpatialHashGrid
from src.entities.building import Building, TrainingOrder
from src.entities.unit import TRAIT_MODIFIERS, Unit, vector_to_dir8
from src.systems.combat import CombatSystem, compute_formation_positions
from src.systems.economy import EconomyState
from src.systems.events_system import WorldEventsSystem
from src.systems.research import ResearchManager
from src.world.environment import EnvironmentController
from src.world.fog_of_war import FogOfWar
from src.world.pathfinding import find_nearest_walkable, find_path
from src.world.tilemap import WorldMap

BUILDING_TO_JOB = {
    BuildingType.FARM: JobType.FOOD,
    BuildingType.LUMBER_CAMP: JobType.WOOD,
    BuildingType.STONE_QUARRY: JobType.STONE,
    BuildingType.IRON_MINE: JobType.IRON,
    BuildingType.MARKET: JobType.GOLD,
    BuildingType.BLACKSMITH: JobType.IRON,
    BuildingType.STORAGE_WAREHOUSE: JobType.WOOD,
}

JOB_TO_RESOURCE = {
    JobType.WOOD: "wood",
    JobType.STONE: "stone",
    JobType.FOOD: "food",
    JobType.IRON: "iron",
    JobType.GOLD: "gold",
}


class KingdomSimulation:
    def __init__(self, data: Optional[GameData] = None, bus: Optional[EventBus] = None, seed: int = 104729) -> None:
        self.data = data or GameData()
        self.bus = bus or EventBus()
        self.seed = seed
        self._rng = random.Random(seed)
        self.ids = EntityIdAllocator(1)

        self.game_state: GameState = GameState.TITLE
        self.world = WorldMap(seed=seed)
        self.fog = FogOfWar(self.world.width, self.world.height)
        self.env = EnvironmentController(seed=seed + 13)
        self.economy = EconomyState()
        self.research = ResearchManager(self.data.research)
        self.combat = CombatSystem(self.data.units, self.data.buildings, self.bus)
        self.enemy_ai = EnemyAIController(self.bus, seed=seed + 29)
        self.world_events = WorldEventsSystem(self.data.events, self.bus, seed=seed + 41)

        self.buildings: list[Building] = []
        self.units: list[Unit] = []
        self.building_by_id: dict[int, Building] = {}
        self.unit_by_id: dict[int, Unit] = {}
        self.unit_grid = SpatialHashGrid(4.0)

        self.selected_unit_ids: list[int] = []
        self.selected_building_id: Optional[int] = None
        self.formation: FormationType = FormationType.LINE

        self.sim_time: float = 0.0
        self.enemy_kills: int = 0
        self.buildings_constructed: int = 0
        self._fog_timer: float = 0.0
        self._eco_sync_timer: float = 0.0
        self._under_attack_timer: float = 0.0

        self.setup_new_game(seed)

    def setup_new_game(self, seed: Optional[int] = None) -> None:
        if seed is not None:
            self.seed = seed
        self._rng = random.Random(self.seed)
        self.ids = EntityIdAllocator(1)
        self.world = WorldMap(seed=self.seed)
        self.fog = FogOfWar(self.world.width, self.world.height)
        self.env = EnvironmentController(seed=self.seed + 13)
        self.economy = EconomyState()
        self.research = ResearchManager(self.data.research)
        self.combat = CombatSystem(self.data.units, self.data.buildings, self.bus)
        self.enemy_ai = EnemyAIController(self.bus, seed=self.seed + 29)
        self.world_events = WorldEventsSystem(self.data.events, self.bus, seed=self.seed + 41)

        self.buildings.clear()
        self.units.clear()
        self.building_by_id.clear()
        self.unit_by_id.clear()
        self.selected_unit_ids.clear()
        self.selected_building_id = None
        self.sim_time = 0.0
        self.enemy_kills = 0
        self.buildings_constructed = 0
        self._under_attack_timer = 0.0

        px, py = self.world.player_spawn
        ex, ey = self.world.enemy_spawn

        # Player starter settlement
        self.spawn_building(BuildingType.TOWN_HALL, Faction.PLAYER, px - 1, py - 1, instant=True)
        self.spawn_building(BuildingType.HOUSE, Faction.PLAYER, px + 3, py - 1, instant=True)
        self.spawn_building(BuildingType.FARM, Faction.PLAYER, px - 4, py + 2, instant=True)

        # 5 starter villagers (male/female variety) + 3 defenders
        for i in range(5):
            self.spawn_unit(UnitType.VILLAGER, Faction.PLAYER, px - 1.5 + i * 0.9, py + 3.0)
        self.spawn_unit(UnitType.SWORDSMAN, Faction.PLAYER, px + 2.5, py + 2.8)
        self.spawn_unit(UnitType.SWORDSMAN, Faction.PLAYER, px + 3.5, py + 2.8)
        self.spawn_unit(UnitType.ARCHER, Faction.PLAYER, px + 3.0, py + 3.8)

        # Enemy starter stronghold
        self.spawn_building(BuildingType.TOWN_HALL, Faction.ENEMY, ex - 1, ey - 1, instant=True)
        self.spawn_building(BuildingType.BARRACKS, Faction.ENEMY, ex - 4, ey + 2, instant=True)
        self.spawn_building(BuildingType.WATCH_TOWER, Faction.ENEMY, ex + 3, ey + 2, instant=True)
        self.spawn_unit(UnitType.SWORDSMAN, Faction.ENEMY, ex - 2.0, ey + 3.5)
        self.spawn_unit(UnitType.ARCHER, Faction.ENEMY, ex + 1.0, ey + 3.5)
        self.spawn_unit(UnitType.SPEARMAN, Faction.ENEMY, ex + 2.0, ey + 3.5)

        self._sync_economy_capacities()
        self.update_fog_of_war()
        self.world_events.push_banner("Establish your kingdom! Gather resources, build Houses, and train defenders.")

    def compute_path(self, start: tuple[int, int], goal: tuple[int, int]) -> list[tuple[int, int]]:
        return find_path(self.world, start, goal, max_expansions=900, allow_goal_occupied=True)

    def spawn_building(
        self, btype: BuildingType, faction: Faction, gx: int, gy: int, instant: bool = False
    ) -> Optional[Building]:
        bdef = self.data.buildings[btype.value]
        fw, fh = bdef["footprint"]
        if not self.world.can_place_building(gx, gy, fw, fh):
            return None
        mods = self.research.get_modifiers() if faction == Faction.PLAYER else None
        hp_mult = mods.building_hp_mult if mods else 1.0
        max_hp = bdef["max_hp"] * hp_mult
        b = Building(
            id=self.ids.alloc(),
            building_type=btype,
            faction=faction,
            gx=gx,
            gy=gy,
            fw=fw,
            fh=fh,
            max_hp=max_hp,
            hp=max_hp if instant else max_hp * 0.2,
            build_time=bdef["build_time"],
            tier=1,
            under_construction=not instant,
            build_progress=1.0 if instant else 0.0,
        )
        self.world.set_building_footprint(gx, gy, fw, fh, b.id)
        self.buildings.append(b)
        self.building_by_id[b.id] = b
        return b

    def place_player_building(self, btype: BuildingType, gx: int, gy: int) -> tuple[bool, str]:
        bdef = self.data.buildings[btype.value]
        fw, fh = bdef["footprint"]
        if not self.world.can_place_building(gx, gy, fw, fh):
            return (False, "Blocked terrain")
        cost = bdef["cost"]
        if not self.economy.can_afford(cost):
            return (False, "Not enough resources")
        self.economy.spend(cost)
        b = self.spawn_building(btype, Faction.PLAYER, gx, gy, instant=False)
        if b is None:
            return (False, "Cannot place here")
        self.buildings_constructed += 1
        self.bus.emit("sfx", name="build", x=b.x, y=b.y)
        self.bus.emit("building_placed", building=b)
        # Auto-assign a free villager to help build immediately
        self._assign_nearest_builder(b)
        self._sync_economy_capacities()
        return (True, f"Constructing {bdef['name']}")

    def remove_building(self, building_id: int, refund_ratio: float = 0.4) -> bool:
        b = self.building_by_id.get(building_id)
        if b is None or b.faction != Faction.PLAYER:
            return False
        # Prevent removing the very last Town Hall unless destroyed by enemy
        town_halls = [x for x in self.buildings if x.faction == Faction.PLAYER and x.building_type == BuildingType.TOWN_HALL]
        if b.building_type == BuildingType.TOWN_HALL and len(town_halls) <= 1:
            return False

        # Refund partial cost
        bdef = self.data.buildings[b.building_type.value]
        for r, amt in bdef["cost"].items():
            if amt > 0:
                self.economy.add_resource(r, amt * refund_ratio)

        self._unassign_workers_from_building(b)
        self.world.set_building_footprint(b.gx, b.gy, b.fw, b.fh, None)
        self.buildings = [x for x in self.buildings if x.id != b.id]
        self.building_by_id.pop(b.id, None)
        if self.selected_building_id == b.id:
            self.selected_building_id = None
        self._sync_economy_capacities()
        self.bus.emit("sfx", name="build")
        return True

    def upgrade_building(self, building_id: int) -> tuple[bool, str]:
        b = self.building_by_id.get(building_id)
        if b is None or b.faction != Faction.PLAYER or not b.is_operational:
            return (False, "Not ready")
        bdef = self.data.buildings[b.building_type.value]
        if b.tier >= bdef.get("max_tier", 3):
            return (False, "Max tier reached")
        if b.upgrading:
            return (False, "Already upgrading")
        mult = bdef.get("upgrade_cost_mult", 1.65) * b.tier
        cost = {r: round(amt * mult) for r, amt in bdef["cost"].items() if amt > 0}
        if not self.economy.can_afford(cost):
            return (False, "Insufficient resources")
        self.economy.spend(cost)
        b.upgrading = True
        b.upgrade_progress = 0.0
        b.upgrade_duration = bdef["build_time"] * 1.15
        self.bus.emit("sfx", name="build")
        return (True, "Upgrading building")

    def repair_building(self, building_id: int) -> tuple[bool, str]:
        b = self.building_by_id.get(building_id)
        if b is None or b.faction != Faction.PLAYER or not b.needs_repair:
            return (False, "No repairs needed")
        repair_cost = {"wood": 10.0, "stone": 8.0}
        if not self.economy.can_afford(repair_cost):
            return (False, "Need 10 Wood & 8 Stone")
        self.economy.spend(repair_cost)
        b.repair(b.max_hp * 0.25)
        self.bus.emit("sfx", name="build")
        return (True, "Repairing structure")

    def queue_unit_training(self, building_id: int, unit_type: UnitType) -> tuple[bool, str]:
        b = self.building_by_id.get(building_id)
        if b is None or b.faction != Faction.PLAYER or not b.is_operational:
            return (False, "Building not ready")
        bdef = self.data.buildings[b.building_type.value]
        if unit_type.value not in bdef.get("trains", []):
            return (False, "Cannot train here")
        if len(b.training_queue) >= 6:
            return (False, "Training queue full")
        queued_pop = sum(len(x.training_queue) for x in self.buildings if x.faction == Faction.PLAYER)
        if self.economy.population + queued_pop >= self.economy.housing_cap:
            return (False, "Need more Houses")
        udef = self.data.units[unit_type.value]
        if not self.economy.can_afford(udef["cost"]):
            return (False, "Insufficient resources")
        self.economy.spend(udef["cost"])
        b.training_queue.append(TrainingOrder(unit_type.value, udef["train_time"], udef["train_time"]))
        self.bus.emit("sfx", name="ui_click")
        return (True, f"Training {udef['name']}")

    def spawn_unit(self, utype: UnitType, faction: Faction, wx: float, wy: float) -> Optional[Unit]:
        udef = self.data.units[utype.value]
        spot = find_nearest_walkable(self.world, int(round(wx)), int(round(wy)), 5)
        sx, sy = (spot[0] + 0.5, spot[1] + 0.5) if spot else (wx, wy)
        mods = self.research.get_modifiers() if faction == Faction.PLAYER else None

        max_hp = udef["max_hp"] * (mods.unit_hp_mult if (mods and utype != UnitType.VILLAGER) else 1.0)
        atk = udef["attack"] * (mods.attack_mult if (mods and utype != UnitType.VILLAGER) else 1.0) + (
            mods.weapon_bonus if (mods and utype != UnitType.VILLAGER) else 0.0
        )
        dfn = udef["defense"] + (mods.armor_bonus if (mods and utype != UnitType.VILLAGER) else 0.0)
        carry_cap = udef.get("carry_capacity", 12) + (mods.carry_bonus if (mods and utype == UnitType.VILLAGER) else 0)

        u = Unit(
            id=self.ids.alloc(),
            unit_type=utype,
            faction=faction,
            x=sx,
            y=sy,
            max_hp=max_hp,
            hp=max_hp,
            attack=atk,
            defense=dfn,
            attack_range=udef["range"],
            speed=udef["speed"],
            attack_cooldown=udef["attack_cooldown"],
            vision=udef["vision"],
            gender=self._rng.choice(["male", "female"]) if utype == UnitType.VILLAGER else "male",
            variant=self._rng.randint(0, 2),
            trait=self._rng.choice(list(TRAIT_MODIFIERS.keys())),
            carry_capacity=float(carry_cap),
            hunger_timer=self._rng.uniform(8.0, VILLAGER_FOOD_INTERVAL),
        )
        self.units.append(u)
        self.unit_by_id[u.id] = u
        return u

    def command_selected_move(self, wx: float, wy: float) -> None:
        units = [self.unit_by_id[uid] for uid in self.selected_unit_ids if uid in self.unit_by_id and self.unit_by_id[uid].is_alive]
        if not units:
            return
        avg_x = sum(u.x for u in units) / len(units)
        avg_y = sum(u.y for u in units) / len(units)
        slots = compute_formation_positions(wx, wy, len(units), self.formation, wx - avg_x, wy - avg_y)
        for u, (tx, ty) in zip(units, slots):
            u.target_unit_id = None
            u.target_building_id = None
            u.task_phase = "idle"
            path = self.compute_path((int(u.x), int(u.y)), (int(tx), int(ty)))
            u.set_move_target(tx, ty, path)
        self.bus.emit("move_marker", x=wx, y=wy)
        self.bus.emit("sfx", name="ui_click")

    def command_selected_attack(self, target_unit_id: Optional[int] = None, target_building_id: Optional[int] = None) -> None:
        for uid in self.selected_unit_ids:
            u = self.unit_by_id.get(uid)
            if u is None or not u.is_alive:
                continue
            u.target_unit_id = target_unit_id
            u.target_building_id = target_building_id
        self.bus.emit("sfx", name="ui_click")

    def assign_villager_job(self, unit_id: int, job: JobType) -> None:
        u = self.unit_by_id.get(unit_id)
        if u is None or not u.is_villager:
            return
        self._detach_villager_from_building(u)
        u.job = job
        u.task_phase = "idle"
        u.target_node = None

    def _assign_nearest_builder(self, b: Building) -> None:
        free = [
            u for u in self.units
            if u.faction == Faction.PLAYER and u.is_villager and u.is_alive and u.job == JobType.IDLE and not u.sleeping
        ]
        if not free:
            return
        free.sort(key=lambda u: (u.x - b.x) ** 2 + (u.y - b.y) ** 2)
        v = free[0]
        v.job = JobType.BUILD
        v.assigned_building_id = b.id
        v.task_phase = "to_build"
        if v.id not in b.assigned_worker_ids:
            b.assigned_worker_ids.append(v.id)

    def _detach_villager_from_building(self, u: Unit) -> None:
        if u.assigned_building_id is not None:
            b = self.building_by_id.get(u.assigned_building_id)
            if b is not None and u.id in b.assigned_worker_ids:
                b.assigned_worker_ids.remove(u.id)
            u.assigned_building_id = None

    def _unassign_workers_from_building(self, b: Building) -> None:
        for wid in list(b.assigned_worker_ids):
            u = self.unit_by_id.get(wid)
            if u is not None:
                u.assigned_building_id = None
                u.job = JobType.IDLE
                u.task_phase = "idle"
                u.target_node = None
        b.assigned_worker_ids.clear()

    def update(self, dt: float) -> None:
        if self.game_state != GameState.PLAYING:
            return

        self.sim_time += dt
        if self._under_attack_timer > 0.0:
            self._under_attack_timer = max(0.0, self._under_attack_timer - dt)

        # Rebuild spatial hash grid
        self.unit_grid.clear()
        for u in self.units:
            if u.is_alive:
                self.unit_grid.insert(u)

        # Day/Night & Weather
        env_events = self.env.update(dt)
        for ev in env_events:
            if ev == "nightfall":
                self.world_events.push_banner("Night falls across the realm. Villagers return home to rest.")
            elif ev == "daybreak":
                self.world_events.push_banner(f"Dawn of Day {self.env.day}. Villagers resume their labors.")
            elif ev.startswith("weather:"):
                w_name = ev.split(":", 1)[1].title()
                self.bus.emit("weather_changed", weather=w_name)

        # Research progress
        completed_tech = self.research.update(dt)
        if completed_tech:
            self._apply_tech_completion(completed_tech)

        mods = self.research.get_modifiers()
        weather_gather = self.env.gather_speed_multiplier()
        weather_speed = self.env.move_speed_multiplier()

        # Update Buildings (construction, upgrades, passive production, unit training)
        self._update_buildings(dt, mods)

        # Update Villager Autonomous AI
        self._update_villagers(dt, mods, weather_gather, weather_speed)

        # Update Combat & Military Units
        self.combat.update(
            dt=dt,
            units=self.units,
            buildings=self.buildings,
            unit_grid=self.unit_grid,
            unit_by_id=self.unit_by_id,
            building_by_id=self.building_by_id,
            weather_speed_mult=weather_speed,
            path_fn=self.compute_path,
        )

        # Advance unit animation clocks & cleanup dead entities
        self._cleanup_and_animate(dt)

        # Economy & Population Growth
        self._eco_sync_timer += dt
        if self._eco_sync_timer >= 0.4:
            self._sync_economy_capacities()
            self._eco_sync_timer = 0.0

        maint_sec = sum(
            self.data.buildings[b.building_type.value].get("maintenance_gold", 0) / 60.0
            for b in self.buildings
            if b.faction == Faction.PLAYER and b.is_operational
        )
        self.economy.update_rates(
            dt=dt,
            maintenance_gold_per_sec=maint_sec,
            tax_mult=mods.tax_mult,
            happiness_bonus=mods.happiness_bonus,
            under_attack=self._under_attack_timer > 0.0,
        )
        self._update_population_growth(dt, mods)

        # Enemy AI
        self.enemy_ai.update(dt, self)

        # Discoverables & World Events
        player_units = [u for u in self.units if u.faction == Faction.PLAYER and u.is_alive]
        self.world_events.check_discoveries(self.world, player_units, self.economy)
        self.world_events.update(dt, self.economy, self._spawn_skirmish_wave)

        # Fog of War refresh (~5 Hz)
        self._fog_timer += dt
        if self._fog_timer >= 0.2:
            self._fog_timer = 0.0
            self.update_fog_of_war()

        # Victory / Defeat Check
        self._check_end_conditions()

    def _apply_tech_completion(self, tech_id: str) -> None:
        tname = self.data.research[tech_id]["name"]
        self.world_events.push_banner(f"Research Complete: {tname}!")
        self.bus.emit("sfx", name="upgrade")
        mods = self.research.get_modifiers()
        eff = self.data.research[tech_id].get("effect_per_level", {})
        if "building_hp_mult" in eff:
            for b in self.buildings:
                if b.faction == Faction.PLAYER:
                    b.max_hp *= 1.0 + eff["building_hp_mult"]
                    b.hp = min(b.max_hp, b.hp * (1.0 + eff["building_hp_mult"]))
        if "weapon_bonus" in eff or "armor_bonus" in eff or "attack_mult" in eff or "unit_hp_mult" in eff:
            for u in self.units:
                if u.faction == Faction.PLAYER and not u.is_villager:
                    u.attack += eff.get("weapon_bonus", 0.0)
                    u.defense += eff.get("armor_bonus", 0.0)
                    if "attack_mult" in eff:
                        u.attack *= 1.0 + eff["attack_mult"] * 0.85
                    if "unit_hp_mult" in eff:
                        u.max_hp *= 1.0 + eff["unit_hp_mult"] * 0.85
                        u.hp = min(u.max_hp, u.hp + 15)
        if "carry_bonus" in eff:
            for u in self.units:
                if u.faction == Faction.PLAYER and u.is_villager:
                    u.carry_capacity = 12.0 + mods.carry_bonus
        self._sync_economy_capacities()

    def _update_buildings(self, dt: float, mods) -> None:
        for b in list(self.buildings):
            if b.hit_flash > 0.0:
                b.hit_flash = max(0.0, b.hit_flash - dt)

            if not b.is_alive:
                self._unassign_workers_from_building(b)
                self.world.set_building_footprint(b.gx, b.gy, b.fw, b.fh, None)
                self.buildings.remove(b)
                self.building_by_id.pop(b.id, None)
                self.bus.emit("building_destroyed", building=b)
                if b.faction == Faction.PLAYER:
                    self._under_attack_timer = 15.0
                continue

            if b.faction == Faction.PLAYER and b.hp < b.max_hp * 0.99 and b.hit_flash > 0.0:
                self._under_attack_timer = 15.0

            if b.under_construction:
                active_builders = sum(
                    1 for wid in b.assigned_worker_ids
                    if (u := self.unit_by_id.get(wid)) and u.is_alive and u.task_phase == "building"
                )
                spd = mods.build_speed_mult if b.faction == Faction.PLAYER else 1.0
                if b.advance_construction(dt, active_builders, spd):
                    self._unassign_workers_from_building(b)
                    if b.faction == Faction.PLAYER:
                        self.bus.emit("sfx", name="upgrade", x=b.x, y=b.y)
                        self._sync_economy_capacities()
                continue

            if b.upgrading:
                if b.advance_upgrade(dt):
                    if b.faction == Faction.PLAYER:
                        self.bus.emit("sfx", name="upgrade", x=b.x, y=b.y)
                        self._sync_economy_capacities()

            # Passive building resource output (scaled by productivity & tier)
            if b.faction == Faction.PLAYER:
                bdef = self.data.buildings[b.building_type.value]
                for rtype, rate in bdef.get("produces", {}).items():
                    tier_bonus = 1.0 + (b.tier - 1) * 0.35
                    self.economy.add_resource(rtype, rate * tier_bonus * self.economy.productivity * dt)

            # Unit training queue
            if b.training_queue:
                order = b.training_queue[0]
                order.remaining -= dt
                if order.remaining <= 0.0:
                    b.training_queue.pop(0)
                    rx, ry = b.default_rally()
                    self.spawn_unit(UnitType(order.unit_type), b.faction, rx, ry)
                    if b.faction == Faction.PLAYER:
                        self.bus.emit("sfx", name="ui_click", x=rx, y=ry)

    def _update_villagers(self, dt: float, mods, weather_gather: float, weather_speed: float) -> None:
        player_buildings = [b for b in self.buildings if b.faction == Faction.PLAYER and b.is_alive]
        dropoffs = [
            b for b in player_buildings
            if b.is_operational and b.building_type in (BuildingType.TOWN_HALL, BuildingType.STORAGE_WAREHOUSE)
        ]
        sleep_shelters = [
            b for b in player_buildings
            if b.is_operational and b.building_type in (BuildingType.HOUSE, BuildingType.TOWN_HALL)
        ]

        # Clean dead/destroyed assigned buildings -> unemployed
        for u in self.units:
            if not u.is_villager or not u.is_alive:
                continue
            if u.assigned_building_id is not None and u.assigned_building_id not in self.building_by_id:
                u.assigned_building_id = None
                u.job = JobType.IDLE
                u.task_phase = "idle"
                u.target_node = None

        # Autonomous job assignment for idle daytime villagers
        if not self.env.is_night:
            self._auto_assign_villager_jobs(player_buildings)

        for u in self.units:
            if not u.is_villager or not u.is_alive or u.faction != Faction.PLAYER:
                continue

            # Periodic food consumption
            u.hunger_timer -= dt
            if u.hunger_timer <= 0.0:
                u.hunger_timer = VILLAGER_FOOD_INTERVAL
                used = self.economy.consume_resource("food", VILLAGER_FOOD_CONSUME)
                self.economy.food_starving = used < VILLAGER_FOOD_CONSUME * 0.5

            # Nighttime sleep schedule
            if self.env.is_night:
                if u.sleeping:
                    u.anim_state = AnimState.SLEEP
                    continue
                if sleep_shelters:
                    shelter = min(sleep_shelters, key=lambda b: (b.x - u.x) ** 2 + (b.y - u.y) ** 2)
                    dist = math.hypot(shelter.x - u.x, shelter.y - u.y)
                    if dist <= max(shelter.fw, shelter.fh) * 0.7 + 1.1:
                        u.sleeping = True
                        u.clear_movement()
                        u.anim_state = AnimState.SLEEP
                    else:
                        if not u.path:
                            sx, sy = shelter.dropoff_point()
                            u.set_move_target(sx, sy, self.compute_path((int(u.x), int(u.y)), (int(sx), int(sy))))
                        u.step_movement(dt, weather_speed)
                    continue
                else:
                    u.sleeping = True
                    u.anim_state = AnimState.SLEEP
                    continue
            elif u.sleeping:
                u.sleeping = False
                u.anim_state = AnimState.IDLE

            # Construction / Repair task
            if u.job in (JobType.BUILD, JobType.REPAIR):
                b = self.building_by_id.get(u.assigned_building_id) if u.assigned_building_id else None
                if b is None or (not b.under_construction and not b.needs_repair):
                    self._detach_villager_from_building(u)
                    u.job = JobType.IDLE
                    u.task_phase = "idle"
                    continue
                dist = math.hypot(b.x - u.x, b.y - u.y)
                reach = max(b.fw, b.fh) * 0.65 + 1.2
                if dist > reach:
                    u.task_phase = "to_build"
                    if not u.path:
                        dx, dy = b.dropoff_point()
                        u.set_move_target(dx, dy, self.compute_path((int(u.x), int(u.y)), (int(dx), int(dy))))
                    u.step_movement(dt, weather_speed)
                else:
                    u.clear_movement()
                    u.task_phase = "building"
                    u.direction = vector_to_dir8(b.x - u.x, b.y - u.y)
                    u.anim_state = AnimState.BUILD
                    if b.needs_repair and not b.under_construction:
                        b.repair(12.0 * mods.build_speed_mult * dt)
                continue

            # Resource gathering & transport
            if u.job in JOB_TO_RESOURCE:
                rtype = JOB_TO_RESOURCE[u.job]
                if u.carrying_amount >= u.carry_capacity:
                    u.task_phase = "returning"
                    if dropoffs:
                        depot = min(dropoffs, key=lambda d: (d.x - u.x) ** 2 + (d.y - u.y) ** 2)
                        dx, dy = depot.dropoff_point()
                        if math.hypot(dx - u.x, dy - u.y) <= 1.6:
                            self.economy.add_resource(u.carrying_type or rtype, u.carrying_amount)
                            u.carrying_amount = 0.0
                            u.carrying_type = None
                            u.task_phase = "to_resource"
                            u.clear_movement()
                        else:
                            if not u.path:
                                u.set_move_target(dx, dy, self.compute_path((int(u.x), int(u.y)), (int(dx), int(dy))))
                            u.step_movement(dt, weather_speed)
                    else:
                        self.economy.add_resource(u.carrying_type or rtype, u.carrying_amount)
                        u.carrying_amount = 0.0
                        u.carrying_type = None
                    continue

                # Determine gather location (assigned workplace or nearest natural deposit)
                workplace = self.building_by_id.get(u.assigned_building_id) if u.assigned_building_id else None
                if workplace is not None and workplace.is_operational:
                    tx, ty = workplace.x, workplace.y
                    reach = max(workplace.fw, workplace.fh) * 0.6 + 1.2
                    node_tile = None
                else:
                    if u.target_node is None:
                        u.target_node = self.world.find_nearest_resource(u.x, u.y, rtype)
                    if u.target_node is None:
                        u.job = JobType.IDLE
                        u.task_phase = "idle"
                        continue
                    tx, ty = u.target_node[0] + 0.5, u.target_node[1] + 0.5
                    reach = 1.4
                    node_tile = self.world.get_tile(u.target_node[0], u.target_node[1])
                    if node_tile is None or node_tile.resource_amount <= 0:
                        u.target_node = None
                        continue

                if math.hypot(tx - u.x, ty - u.y) > reach:
                    u.task_phase = "to_resource"
                    if not u.path:
                        u.set_move_target(tx, ty, self.compute_path((int(u.x), int(u.y)), (int(tx), int(ty))))
                    u.step_movement(dt, weather_speed)
                else:
                    u.clear_movement()
                    u.task_phase = "gathering"
                    u.direction = vector_to_dir8(tx - u.x, ty - u.y)
                    u.anim_state = AnimState.GATHER
                    trait_m = TRAIT_MODIFIERS.get(u.trait, {}).get("gather_mult", 1.0)
                    tier_m = (1.0 + (workplace.tier - 1) * 0.25) if workplace else 1.0
                    gained = 3.2 * mods.gather_mult * weather_gather * self.economy.productivity * trait_m * tier_m * dt
                    if node_tile is not None:
                        gained = min(gained, float(node_tile.resource_amount))
                        node_tile.resource_amount = max(0, int(round(node_tile.resource_amount - gained)))
                        if node_tile.resource_amount <= 0:
                            node_tile.resource_type = None
                            if node_tile.terrain == "forest":
                                node_tile.terrain = "grass"
                                node_tile.buildable = True
                    u.carrying_type = rtype
                    u.carrying_amount = min(u.carry_capacity, u.carrying_amount + gained)
                continue

            # Idle villager movement (if player gave a manual move) or stand idle
            if u.path or u.move_target is not None:
                if u.step_movement(dt, weather_speed):
                    u.anim_state = AnimState.IDLE
            else:
                u.anim_state = AnimState.IDLE

    def _auto_assign_villager_jobs(self, player_buildings: list[Building]) -> None:
        idle_villagers = [
            u for u in self.units
            if u.faction == Faction.PLAYER and u.is_villager and u.is_alive and u.job == JobType.IDLE and not u.path
        ]
        if not idle_villagers:
            return

        # Priority 1: Construction & damaged structures
        for b in player_buildings:
            if b.under_construction or b.needs_repair:
                if len(b.assigned_worker_ids) < 2 and idle_villagers:
                    v = idle_villagers.pop(0)
                    v.job = JobType.BUILD if b.under_construction else JobType.REPAIR
                    v.assigned_building_id = b.id
                    b.assigned_worker_ids.append(v.id)

        # Priority 2: Open workplace slots
        for b in player_buildings:
            if not b.is_operational or not idle_villagers:
                continue
            bdef = self.data.buildings[b.building_type.value]
            slots = bdef.get("worker_slots", 0)
            job = BUILDING_TO_JOB.get(b.building_type)
            if job and slots > 0:
                # Prune dead worker IDs
                b.assigned_worker_ids = [wid for wid in b.assigned_worker_ids if wid in self.unit_by_id and self.unit_by_id[wid].is_alive]
                while len(b.assigned_worker_ids) < slots and idle_villagers:
                    v = idle_villagers.pop(0)
                    v.job = job
                    v.assigned_building_id = b.id
                    b.assigned_worker_ids.append(v.id)

        # Priority 3: Natural resource deposits if still idle
        fallback_cycle = [JobType.WOOD, JobType.FOOD, JobType.STONE, JobType.IRON, JobType.GOLD]
        for idx, v in enumerate(idle_villagers):
            rtype = JOB_TO_RESOURCE[fallback_cycle[idx % len(fallback_cycle)]]
            if self.world.find_nearest_resource(v.x, v.y, rtype, max_radius=30):
                v.job = fallback_cycle[idx % len(fallback_cycle)]

    def _cleanup_and_animate(self, dt: float) -> None:
        surviving: list[Unit] = []
        for u in self.units:
            u.anim_time += dt
            if u.is_dead_and_finished:
                self._detach_villager_from_building(u)
                self.unit_by_id.pop(u.id, None)
                if u.id in self.selected_unit_ids:
                    self.selected_unit_ids.remove(u.id)
                if u.faction == Faction.ENEMY:
                    self.enemy_kills += 1
                self.bus.emit("unit_died", unit=u)
            else:
                surviving.append(u)
        self.units = surviving

    def _sync_economy_capacities(self) -> None:
        mods = self.research.get_modifiers()
        storage = BASE_STORAGE_CAP + mods.storage_bonus
        housing = BASE_HOUSING_CAP
        for b in self.buildings:
            if b.faction == Faction.PLAYER and b.is_operational:
                bdef = self.data.buildings[b.building_type.value]
                tier_mult = 1.0 + (b.tier - 1) * 0.35
                storage += int(bdef.get("storage", 0) * tier_mult)
                housing += int(bdef.get("housing", 0) * tier_mult)

        self.economy.storage_cap = storage
        self.economy.housing_cap = housing
        player_units = [u for u in self.units if u.faction == Faction.PLAYER and u.is_alive]
        self.economy.population = len(player_units)
        self.economy.villager_count = sum(1 for u in player_units if u.is_villager)
        self.economy.military_count = self.economy.population - self.economy.villager_count
        self.economy.unemployed_count = sum(1 for u in player_units if u.is_villager and u.job == JobType.IDLE)

    def _update_population_growth(self, dt: float, mods) -> None:
        if self.economy.population >= self.economy.housing_cap:
            return
        if self.economy.resources.get("food", 0.0) < 30.0 or self.economy.happiness < 45.0:
            return
        halls = [b for b in self.buildings if b.faction == Faction.PLAYER and b.is_operational and b.building_type == BuildingType.TOWN_HALL]
        if not halls:
            return
        growth_rate = (0.04 + 0.03 * (self.economy.happiness / 100.0)) * mods.pop_growth_mult
        self.economy.pop_growth_progress += growth_rate * dt
        if self.economy.pop_growth_progress >= 1.0:
            self.economy.pop_growth_progress = 0.0
            rx, ry = halls[0].default_rally()
            self.spawn_unit(UnitType.VILLAGER, Faction.PLAYER, rx, ry)
            self._sync_economy_capacities()
            self.world_events.push_banner("A new Villager has joined your kingdom!")

    def _spawn_skirmish_wave(self, count: int) -> None:
        px, py = self.world.player_spawn
        angle = self._rng.uniform(0, math.tau)
        sx = max(4, min(self.world.width - 5, int(px + math.cos(angle) * 20)))
        sy = max(4, min(self.world.height - 5, int(py + math.sin(angle) * 20)))
        for i in range(count):
            ut = [UnitType.SWORDSMAN, UnitType.ARCHER, UnitType.SPEARMAN][i % 3]
            u = self.spawn_unit(ut, Faction.ENEMY, sx + i * 0.8, sy)
            if u is not None:
                path = self.compute_path((int(u.x), int(u.y)), (px, py))
                u.set_move_target(float(px), float(py), path)

    def update_fog_of_war(self) -> None:
        self.fog.reset_visible_to_explored()
        vis_mult = self.env.visibility_multiplier()
        for b in self.buildings:
            if b.faction == Faction.PLAYER and b.is_alive:
                base_vis = self.data.buildings[b.building_type.value].get("vision", 5) + (b.tier - 1)
                self.fog.reveal_circle(b.x, b.y, max(2.5, base_vis * vis_mult))
        for u in self.units:
            if u.faction == Faction.PLAYER and u.is_alive:
                self.fog.reveal_circle(u.x, u.y, max(2.5, u.vision * vis_mult))

    def _check_end_conditions(self) -> None:
        player_alive = any(b.faction == Faction.PLAYER and b.is_alive for b in self.buildings)
        enemy_alive = any(b.faction == Faction.ENEMY and b.is_alive for b in self.buildings)
        if not player_alive:
            self.game_state = GameState.GAMEOVER
            self.bus.emit("game_ended", victory=False)
        elif not enemy_alive:
            self.game_state = GameState.VICTORY
            self.bus.emit("game_ended", victory=True)

    def serialize_state(self) -> dict[str, Any]:
        return {
            "version": 1,
            "seed": self.seed,
            "sim_time": self.sim_time,
            "enemy_kills": self.enemy_kills,
            "buildings_constructed": self.buildings_constructed,
            "formation": self.formation.value,
            "world": self.world.to_dict(),
            "fog": self.fog.to_dict(),
            "env": self.env.to_dict(),
            "economy": self.economy.to_dict(),
            "research": self.research.to_dict(),
            "enemy_ai": self.enemy_ai.to_dict(),
            "buildings": [b.to_dict() for b in self.buildings],
            "units": [u.to_dict() for u in self.units if not u.dying],
        }

    def deserialize_state(self, data: dict[str, Any]) -> None:
        self.seed = data.get("seed", self.seed)
        self.sim_time = data.get("sim_time", 0.0)
        self.enemy_kills = data.get("enemy_kills", 0)
        self.buildings_constructed = data.get("buildings_constructed", 0)
        self.formation = FormationType(data.get("formation", "line"))
        self.world = WorldMap.from_dict(data["world"])
        self.fog = FogOfWar.from_dict(data["fog"])
        self.env = EnvironmentController.from_dict(data["env"])
        self.economy = EconomyState.from_dict(data["economy"])
        self.research = ResearchManager.from_dict(self.data.research, data["research"])
        self.enemy_ai = EnemyAIController.from_dict(data["enemy_ai"], self.bus)

        self.buildings.clear()
        self.building_by_id.clear()
        max_id = 1
        for bd in data.get("buildings", []):
            b = Building.from_dict(bd)
            self.buildings.append(b)
            self.building_by_id[b.id] = b
            self.world.set_building_footprint(b.gx, b.gy, b.fw, b.fh, b.id)
            max_id = max(max_id, b.id)

        self.units.clear()
        self.unit_by_id.clear()
        for ud in data.get("units", []):
            u = Unit.from_dict(ud)
            self.units.append(u)
            self.unit_by_id[u.id] = u
            max_id = max(max_id, u.id)

        self.ids.sync_min(max_id)
        self.selected_unit_ids.clear()
        self.selected_building_id = None
        self._sync_economy_capacities()
        self.update_fog_of_war()
        self.game_state = GameState.PLAYING
