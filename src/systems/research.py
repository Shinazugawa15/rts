"""Research & Technology Tree System covering all 8 kingdom technologies."""

from dataclasses import dataclass, field
from typing import Any, Optional

from src.systems.economy import EconomyState


@dataclass
class ResearchModifiers:
    gather_mult: float = 1.0
    attack_mult: float = 1.0
    unit_hp_mult: float = 1.0
    building_hp_mult: float = 1.0
    storage_bonus: int = 0
    carry_bonus: int = 0
    build_speed_mult: float = 1.0
    tax_mult: float = 1.0
    market_mult: float = 1.0
    weapon_bonus: float = 0.0
    armor_bonus: float = 0.0
    armor_tier: int = 1
    pop_growth_mult: float = 1.0
    happiness_bonus: float = 0.0


class ResearchManager:
    def __init__(self, tech_defs: dict[str, dict[str, Any]]) -> None:
        self.tech_defs = tech_defs
        self.levels: dict[str, int] = {tid: 0 for tid in tech_defs}
        self.active_tech: Optional[str] = None
        self.progress: float = 0.0
        self.duration: float = 1.0

    def get_cost(self, tech_id: str) -> dict[str, float]:
        td = self.tech_defs[tech_id]
        lvl = self.levels.get(tech_id, 0)
        scale = 1.0 + lvl * 0.65
        return {k: round(v * scale) for k, v in td["base_cost"].items() if v > 0}

    def can_start(self, tech_id: str, economy: EconomyState, owned_building_types: set[str]) -> tuple[bool, str]:
        if tech_id not in self.tech_defs:
            return (False, "Unknown tech")
        if self.active_tech is not None:
            return (False, "Research in progress")
        td = self.tech_defs[tech_id]
        lvl = self.levels.get(tech_id, 0)
        if lvl >= td["max_level"]:
            return (False, "Max level reached")
        req_b = td.get("requires_building")
        if req_b and req_b not in owned_building_types:
            return (False, f"Requires {req_b.replace('_', ' ').title()}")
        cost = self.get_cost(tech_id)
        if not economy.can_afford(cost):
            return (False, "Insufficient resources")
        return (True, "Ready")

    def start_research(self, tech_id: str, economy: EconomyState, owned_building_types: set[str]) -> bool:
        ok, _ = self.can_start(tech_id, economy, owned_building_types)
        if not ok:
            return False
        cost = self.get_cost(tech_id)
        if not economy.spend(cost):
            return False
        lvl = self.levels.get(tech_id, 0)
        self.active_tech = tech_id
        self.progress = 0.0
        self.duration = self.tech_defs[tech_id]["research_time"] * (1.0 + lvl * 0.35)
        return True

    def update(self, dt: float) -> Optional[str]:
        if self.active_tech is None:
            return None
        self.progress += dt
        if self.progress >= self.duration:
            completed = self.active_tech
            self.levels[completed] = self.levels.get(completed, 0) + 1
            self.active_tech = None
            self.progress = 0.0
            return completed
        return None

    def get_modifiers(self) -> ResearchModifiers:
        mods = ResearchModifiers()
        for tid, lvl in self.levels.items():
            if lvl <= 0 or tid not in self.tech_defs:
                continue
            eff = self.tech_defs[tid].get("effect_per_level", {})
            mods.gather_mult += eff.get("gather_mult", 0.0) * lvl
            mods.attack_mult += eff.get("attack_mult", 0.0) * lvl
            mods.unit_hp_mult += eff.get("unit_hp_mult", 0.0) * lvl
            mods.building_hp_mult += eff.get("building_hp_mult", 0.0) * lvl
            mods.storage_bonus += int(eff.get("storage_bonus", 0) * lvl)
            mods.carry_bonus += int(eff.get("carry_bonus", 0) * lvl)
            mods.build_speed_mult += eff.get("build_speed_mult", 0.0) * lvl
            mods.tax_mult += eff.get("tax_mult", 0.0) * lvl
            mods.market_mult += eff.get("market_mult", 0.0) * lvl
            mods.weapon_bonus += eff.get("weapon_bonus", 0.0) * lvl
            mods.armor_bonus += eff.get("armor_bonus", 0.0) * lvl
            mods.armor_tier = min(3, mods.armor_tier + int(eff.get("armor_tier", 0) * lvl))
            mods.pop_growth_mult += eff.get("pop_growth_mult", 0.0) * lvl
            mods.happiness_bonus += eff.get("happiness_bonus", 0.0) * lvl
        return mods

    def kingdom_tier(self) -> int:
        total = sum(self.levels.values())
        if total >= 10:
            return 3
        if total >= 4:
            return 2
        return 1

    def to_dict(self) -> dict[str, Any]:
        return {
            "levels": dict(self.levels),
            "active_tech": self.active_tech,
            "progress": self.progress,
            "duration": self.duration,
        }

    @classmethod
    def from_dict(cls, tech_defs: dict[str, dict[str, Any]], data: dict[str, Any]) -> "ResearchManager":
        rm = cls(tech_defs)
        for k, v in data.get("levels", {}).items():
            rm.levels[k] = int(v)
        rm.active_tech = data.get("active_tech")
        rm.progress = data.get("progress", 0.0)
        rm.duration = data.get("duration", 1.0)
        return rm
