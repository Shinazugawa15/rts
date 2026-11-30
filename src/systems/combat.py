"""Real-Time Combat System, Formation Positioning, Projectiles, and Watch Tower Defense."""

import math
from typing import Any, Optional

from src.core.constants import AnimState, BuildingType, Faction, FormationType, UnitType
from src.core.event_bus import EventBus
from src.entities.base import SpatialHashGrid
from src.entities.building import Building
from src.entities.projectile import ProjectilePool
from src.entities.unit import Unit, vector_to_dir8


def compute_formation_positions(
    center_x: float,
    center_y: float,
    count: int,
    formation: FormationType,
    facing_dx: float = 0.0,
    facing_dy: float = -1.0,
    spacing: float = 1.15,
) -> list[tuple[float, float]]:
    if count <= 1:
        return [(center_x, center_y)]
    fl = math.hypot(facing_dx, facing_dy)
    if fl < 1e-4:
        fx, fy = 0.0, -1.0
    else:
        fx, fy = facing_dx / fl, facing_dy / fl
    rx, ry = -fy, fx  # Right vector

    positions: list[tuple[float, float]] = []
    if formation == FormationType.LINE:
        cols = min(8, count)
        for i in range(count):
            row = i // cols
            col = i % cols
            row_count = min(cols, count - row * cols)
            off_x = (col - (row_count - 1) * 0.5) * spacing
            off_y = -row * spacing
            positions.append((center_x + rx * off_x + fx * off_y, center_y + ry * off_x + fy * off_y))
    elif formation == FormationType.WEDGE:
        row = 0
        idx = 0
        while idx < count:
            row_len = row + 1
            for c in range(row_len):
                if idx >= count:
                    break
                lat = (c - (row_len - 1) * 0.5) * spacing
                back = -row * spacing * 0.95
                positions.append((center_x + rx * lat + fx * back, center_y + ry * lat + fy * back))
                idx += 1
            row += 1
    else:  # BOX
        cols = max(2, int(math.ceil(math.sqrt(count))))
        for i in range(count):
            r = i // cols
            c = i % cols
            lat = (c - (cols - 1) * 0.5) * spacing
            back = (r - (math.ceil(count / cols) - 1) * 0.5) * spacing
            positions.append((center_x + rx * lat - fx * back, center_y + ry * lat - fy * back))
    return positions


class CombatSystem:
    def __init__(self, unit_defs: dict[str, Any], building_defs: dict[str, Any], events: EventBus) -> None:
        self.unit_defs = unit_defs
        self.building_defs = building_defs
        self.events = events
        self.projectiles = ProjectilePool(180)

    def update(
        self,
        dt: float,
        units: list[Unit],
        buildings: list[Building],
        unit_grid: SpatialHashGrid,
        unit_by_id: dict[int, Unit],
        building_by_id: dict[int, Building],
        weather_speed_mult: float,
        path_fn,
    ) -> None:
        # 1. Watch Tower defenses
        for b in buildings:
            if not b.is_operational or b.building_type != BuildingType.WATCH_TOWER:
                continue
            bdef = self.building_defs.get("watch_tower", {})
            rng = bdef.get("attack_range", 7.5) + (b.tier - 1) * 0.8
            dmg = bdef.get("attack_damage", 22.0) * (1.0 + (b.tier - 1) * 0.25)
            cd = bdef.get("attack_cooldown", 1.35)
            b.attack_cooldown = max(0.0, b.attack_cooldown - dt)
            if b.attack_cooldown <= 0.0:
                candidates = unit_grid.query_radius(b.x, b.y, rng)
                target = self._nearest_enemy_unit(b.x, b.y, b.faction, candidates)
                if target is not None:
                    b.attack_cooldown = cd
                    self.projectiles.spawn(
                        faction=b.faction,
                        sx=b.x,
                        sy=b.y - 0.5,
                        tx=target.x,
                        ty=target.y,
                        damage=dmg,
                        target_unit_id=target.id,
                    )
                    self.events.emit("sfx", name="bow", x=b.x, y=b.y)

        # 2. Soldier AI & combat ticks
        for u in units:
            if u.dying:
                u.death_timer = max(0.0, u.death_timer - dt)
                continue
            if u.hit_flash > 0.0:
                u.hit_flash = max(0.0, u.hit_flash - dt)
            if u.attack_timer > 0.0:
                u.attack_timer = max(0.0, u.attack_timer - dt)

            if u.is_villager:
                continue

            # Resolve explicit target unit/building or acquire nearby enemy
            target_u: Optional[Unit] = unit_by_id.get(u.target_unit_id) if u.target_unit_id else None
            if target_u is not None and not target_u.is_alive:
                target_u = None
                u.target_unit_id = None

            target_b: Optional[Building] = building_by_id.get(u.target_building_id) if u.target_building_id else None
            if target_b is not None and not target_b.is_alive:
                target_b = None
                u.target_building_id = None

            # Auto-acquire enemies if idle or aggressive
            if target_u is None and target_b is None and u.stance != "stand":
                aggro_r = u.vision if u.stance == "aggressive" else max(u.attack_range + 1.5, 3.5)
                near = unit_grid.query_radius(u.x, u.y, aggro_r)
                target_u = self._nearest_enemy_unit(u.x, u.y, u.faction, near)
                if target_u is not None:
                    u.target_unit_id = target_u.id
                elif u.stance == "aggressive":
                    target_b = self._nearest_enemy_building(u.x, u.y, u.faction, buildings, aggro_r + 2.0)
                    if target_b is not None:
                        u.target_building_id = target_b.id

            # Execute combat or movement
            if target_u is not None:
                dist = math.hypot(target_u.x - u.x, target_u.y - u.y)
                if dist <= u.attack_range:
                    u.clear_movement()
                    u.direction = vector_to_dir8(target_u.x - u.x, target_u.y - u.y)
                    if u.attack_timer <= 0.0:
                        u.attack_timer = u.attack_cooldown
                        u.anim_state = AnimState.ATTACK
                        u.anim_time = 0.0
                        self._perform_unit_attack(u, target_unit=target_u, target_building=None)
                    elif u.anim_state != AnimState.ATTACK or u.anim_time > 0.45:
                        u.anim_state = AnimState.IDLE
                else:
                    if u.stance != "stand":
                        u.repath_cooldown -= dt
                        if not u.path or u.repath_cooldown <= 0.0:
                            u.repath_cooldown = 0.75
                            u.set_move_target(target_u.x, target_u.y, path_fn((int(u.x), int(u.y)), (int(target_u.x), int(target_u.y))))
                        u.step_movement(dt, weather_speed_mult)
                    else:
                        u.target_unit_id = None
            elif target_b is not None:
                dist = math.hypot(target_b.x - u.x, target_b.y - u.y)
                effective_range = u.attack_range + max(target_b.fw, target_b.fh) * 0.45
                if dist <= effective_range:
                    u.clear_movement()
                    u.direction = vector_to_dir8(target_b.x - u.x, target_b.y - u.y)
                    if u.attack_timer <= 0.0:
                        u.attack_timer = u.attack_cooldown
                        u.anim_state = AnimState.ATTACK
                        u.anim_time = 0.0
                        self._perform_unit_attack(u, target_unit=None, target_building=target_b)
                    elif u.anim_state != AnimState.ATTACK or u.anim_time > 0.45:
                        u.anim_state = AnimState.IDLE
                else:
                    if u.stance != "stand":
                        u.repath_cooldown -= dt
                        if not u.path or u.repath_cooldown <= 0.0:
                            u.repath_cooldown = 1.0
                            u.set_move_target(target_b.x, target_b.y, path_fn((int(u.x), int(u.y)), (int(target_b.x), int(target_b.y))))
                        u.step_movement(dt, weather_speed_mult)
            else:
                if u.path or u.move_target is not None:
                    arrived = u.step_movement(dt, weather_speed_mult)
                    if arrived:
                        u.anim_state = AnimState.IDLE
                else:
                    if u.anim_state not in (AnimState.DAMAGE, AnimState.ATTACK) or u.anim_time > 0.45:
                        u.anim_state = AnimState.IDLE

        # 3. Update active projectiles
        for p in self.projectiles.active_projectiles():
            p.progress += dt / p.duration
            t = min(1.0, p.progress)
            p.x = p.start_x + (p.target_x - p.start_x) * t
            p.y = p.start_y + (p.target_y - p.start_y) * t
            p.z_height = 4.0 * t * (1.0 - t) * 1.4
            if p.progress >= 1.0:
                p.active = False
                if p.target_unit_id is not None:
                    tu = unit_by_id.get(p.target_unit_id)
                    if tu is not None and tu.is_alive:
                        bonus = 1.0
                        if p.bonus_vs_map:
                            bonus = p.bonus_vs_map.get(tu.unit_type.value, 1.0)
                        dealt = tu.take_damage(p.damage, bonus)
                        self.events.emit("hit_unit", unit=tu, damage=dealt)
                        if tu.dying and p.attacker_id is not None:
                            att = unit_by_id.get(p.attacker_id)
                            if att is not None:
                                att.kills += 1
                                if att.grant_xp(35):
                                    self.events.emit("level_up", unit=att)
                elif p.target_building_id is not None:
                    tb = building_by_id.get(p.target_building_id)
                    if tb is not None and tb.is_alive:
                        tb.take_damage(p.damage * 0.7)
                        self.events.emit("hit_building", building=tb, damage=p.damage * 0.7)

    def _perform_unit_attack(self, attacker: Unit, target_unit: Optional[Unit], target_building: Optional[Building]) -> None:
        udef = self.unit_defs.get(attacker.unit_type.value, {})
        bonus_map = udef.get("bonus_vs", {})
        if udef.get("is_ranged", False):
            tx = target_unit.x if target_unit else target_building.x
            ty = target_unit.y if target_unit else target_building.y
            self.projectiles.spawn(
                faction=attacker.faction,
                sx=attacker.x,
                sy=attacker.y,
                tx=tx,
                ty=ty,
                damage=attacker.attack,
                target_unit_id=target_unit.id if target_unit else None,
                target_building_id=target_building.id if target_building else None,
                attacker_id=attacker.id,
                bonus_vs_map=bonus_map,
            )
            self.events.emit("sfx", name="bow", x=attacker.x, y=attacker.y)
        else:
            if target_unit is not None:
                bonus = bonus_map.get(target_unit.unit_type.value, 1.0)
                dealt = target_unit.take_damage(attacker.attack, bonus)
                self.events.emit("sfx", name="sword", x=attacker.x, y=attacker.y)
                self.events.emit("hit_unit", unit=target_unit, damage=dealt)
                if target_unit.dying:
                    attacker.kills += 1
                    if attacker.grant_xp(40):
                        self.events.emit("level_up", unit=attacker)
            elif target_building is not None:
                dmg = attacker.attack * (1.2 if attacker.unit_type == UnitType.KNIGHT else 1.0)
                target_building.take_damage(dmg)
                self.events.emit("sfx", name="sword", x=attacker.x, y=attacker.y)
                self.events.emit("hit_building", building=target_building, damage=dmg)
                if not target_building.is_alive:
                    attacker.grant_xp(65)

    @staticmethod
    def _nearest_enemy_unit(x: float, y: float, my_faction: Faction, candidates: list[Unit]) -> Optional[Unit]:
        best: Optional[Unit] = None
        best_d2 = 1e9
        for u in candidates:
            if u.faction != my_faction and u.faction != Faction.NEUTRAL and u.is_alive:
                d2 = (u.x - x) ** 2 + (u.y - y) ** 2
                if d2 < best_d2:
                    best_d2 = d2
                    best = u
        return best

    @staticmethod
    def _nearest_enemy_building(x: float, y: float, my_faction: Faction, buildings: list[Building], max_r: float) -> Optional[Building]:
        best: Optional[Building] = None
        best_d2 = max_r * max_r
        for b in buildings:
            if b.faction != my_faction and b.faction != Faction.NEUTRAL and b.is_alive:
                d2 = (b.x - x) ** 2 + (b.y - y) ** 2
                if d2 < best_d2:
                    best_d2 = d2
                    best = b
        return best
