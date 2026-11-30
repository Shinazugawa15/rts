"""Discoverable Locations and Dynamic World Events Manager."""

import random
from typing import Any, Optional

from src.core.event_bus import EventBus
from src.systems.economy import EconomyState
from src.world.tilemap import WorldMap


class WorldEventsSystem:
    def __init__(self, events_data: dict[str, Any], bus: EventBus, seed: int = 99) -> None:
        self.discoverables_by_id = {d["id"]: d for d in events_data.get("discoverables", [])}
        self.dynamic_templates = events_data.get("dynamic_events", [])
        self.bus = bus
        self._rng = random.Random(seed)
        self.event_timer: float = 55.0
        self.active_banner: str = ""
        self.banner_timer: float = 0.0

    def check_discoveries(self, world: WorldMap, player_units: list[Any], economy: EconomyState) -> None:
        for dx, dy in world.discoverable_coords:
            tile = world.get_tile(dx, dy)
            if tile is None or tile.discovered or not tile.discoverable_id:
                continue
            for u in player_units:
                if u.is_alive and (u.x - dx) ** 2 + (u.y - dy) ** 2 <= 9.0:
                    tile.discovered = True
                    tmpl = self.discoverables_by_id.get(tile.discoverable_id)
                    if tmpl:
                        rewards = tmpl.get("rewards", {})
                        reward_parts = []
                        for rkey, amt in rewards.items():
                            if rkey == "happiness":
                                economy.happiness = min(100.0, economy.happiness + amt)
                                reward_parts.append(f"+{amt} Happiness")
                            else:
                                economy.add_resource(rkey, float(amt))
                                reward_parts.append(f"+{amt} {rkey.title()}")
                        msg = f"Discovered {tmpl['name']}! ({', '.join(reward_parts)})"
                        self.push_banner(msg)
                        self.bus.emit("sfx", name="upgrade")
                    break

    def push_banner(self, text: str, duration: float = 6.5) -> None:
        self.active_banner = text
        self.banner_timer = duration

    def update(self, dt: float, economy: EconomyState, spawn_skirmish_fn) -> None:
        if self.banner_timer > 0.0:
            self.banner_timer = max(0.0, self.banner_timer - dt)
            if self.banner_timer <= 0.0:
                self.active_banner = ""

        self.event_timer -= dt
        if self.event_timer <= 0.0 and self.dynamic_templates:
            self.event_timer = self._rng.uniform(55.0, 90.0)
            ev = self._rng.choice(self.dynamic_templates)
            eff = ev.get("effects", {})
            if "food_bonus" in eff:
                economy.add_resource("food", float(eff["food_bonus"]))
            if "gold_bonus" in eff:
                economy.add_resource("gold", float(eff["gold_bonus"]))
            if "iron_bonus" in eff:
                economy.add_resource("iron", float(eff["iron_bonus"]))
            if "wood_bonus" in eff:
                economy.add_resource("wood", float(eff["wood_bonus"]))
            if "happiness" in eff:
                economy.happiness = min(100.0, economy.happiness + eff["happiness"])
            if "spawn_skirmish" in eff:
                spawn_skirmish_fn(int(eff["spawn_skirmish"]))
            self.push_banner(f"World Event: {ev['name']} - {ev['description']}")
