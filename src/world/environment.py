"""Day/Night Cycle and Dynamic Weather System."""

import math
import random

from src.core.constants import DAY_LENGTH_SECONDS, NIGHT_END_HOUR, NIGHT_START_HOUR, WeatherType


class EnvironmentController:
    """Manages smooth day/night lighting transitions, villager schedules, and weather."""

    def __init__(self, seed: int = 777) -> None:
        self.day: int = 1
        self.time_of_day: float = 8.0  # Start at 08:00 AM
        self.weather: WeatherType = WeatherType.SUNNY
        self.weather_timer: float = 75.0
        self.lightning_flash: float = 0.0
        self._rng = random.Random(seed)

    @property
    def is_night(self) -> bool:
        return self.time_of_day >= NIGHT_START_HOUR or self.time_of_day < NIGHT_END_HOUR

    @property
    def phase_label(self) -> str:
        h = self.time_of_day
        if 5.5 <= h < 8.5:
            return "Dawn"
        if 8.5 <= h < 17.5:
            return "Day"
        if 17.5 <= h < 20.0:
            return "Dusk"
        return "Night"

    def update(self, dt: float) -> list[str]:
        """Advance day/night clock and weather transitions. Returns events triggered."""
        triggered: list[str] = []
        hours_per_sec = 24.0 / DAY_LENGTH_SECONDS
        prev_night = self.is_night
        self.time_of_day += dt * hours_per_sec
        if self.time_of_day >= 24.0:
            self.time_of_day -= 24.0
            self.day += 1
            triggered.append("new_day")

        if not prev_night and self.is_night:
            triggered.append("nightfall")
        elif prev_night and not self.is_night:
            triggered.append("daybreak")

        # Weather progression
        self.weather_timer -= dt
        if self.weather_timer <= 0.0:
            roll = self._rng.random()
            if roll < 0.56:
                self.weather = WeatherType.SUNNY
                self.weather_timer = self._rng.uniform(70.0, 115.0)
            elif roll < 0.84:
                self.weather = WeatherType.RAIN
                self.weather_timer = self._rng.uniform(45.0, 75.0)
            else:
                self.weather = WeatherType.STORM
                self.weather_timer = self._rng.uniform(30.0, 55.0)
            triggered.append(f"weather:{self.weather.value}")

        if self.weather == WeatherType.STORM:
            if self.lightning_flash > 0.0:
                self.lightning_flash = max(0.0, self.lightning_flash - dt * 2.8)
            elif self._rng.random() < dt * 0.22:
                self.lightning_flash = 1.0
                triggered.append("lightning")
        else:
            self.lightning_flash = 0.0

        return triggered

    def visibility_multiplier(self) -> float:
        """Visibility reduction from night and weather."""
        h = self.time_of_day
        if 8.0 <= h <= 17.5:
            day_vis = 1.0
        elif 5.5 <= h < 8.0:
            day_vis = 0.65 + 0.35 * ((h - 5.5) / 2.5)
        elif 17.5 < h <= 20.0:
            day_vis = 1.0 - 0.35 * ((h - 17.5) / 2.5)
        else:
            day_vis = 0.62

        weather_vis = 1.0
        if self.weather == WeatherType.RAIN:
            weather_vis = 0.85
        elif self.weather == WeatherType.STORM:
            weather_vis = 0.72
        return day_vis * weather_vis

    def gather_speed_multiplier(self) -> float:
        if self.weather == WeatherType.RAIN:
            return 0.88
        if self.weather == WeatherType.STORM:
            return 0.72
        return 1.0

    def move_speed_multiplier(self) -> float:
        if self.weather == WeatherType.RAIN:
            return 0.92
        if self.weather == WeatherType.STORM:
            return 0.82
        return 1.0

    def ambient_darkness_alpha(self) -> int:
        """Returns 0 (bright noon) to ~145 (deep midnight) overlay darkness."""
        h = self.time_of_day
        if 8.5 <= h <= 17.0:
            base = 0
        elif 5.0 <= h < 8.5:
            t = (8.5 - h) / 3.5
            base = int(130 * t)
        elif 17.0 < h <= 20.5:
            t = (h - 17.0) / 3.5
            base = int(130 * t)
        else:
            base = 135

        if self.weather == WeatherType.RAIN:
            base = min(160, base + 22)
        elif self.weather == WeatherType.STORM:
            base = min(175, base + 40)

        if self.lightning_flash > 0.0:
            base = max(0, int(base * (1.0 - self.lightning_flash * 0.85)))
        return base

    def ambient_tint_rgb(self) -> tuple[int, int, int]:
        h = self.time_of_day
        if 5.5 <= h < 8.0:
            return (255, 196, 150)  # Warm dawn
        if 17.5 <= h < 20.0:
            return (240, 148, 112)  # Golden dusk
        if self.is_night:
            return (18, 26, 56)  # Deep moonlight indigo
        if self.weather == WeatherType.STORM:
            return (34, 42, 62)
        if self.weather == WeatherType.RAIN:
            return (54, 68, 86)
        return (0, 0, 0)

    def torch_intensity(self) -> float:
        if self.is_night:
            return 1.0
        if 17.5 <= self.time_of_day < 20.0 or 5.0 <= self.time_of_day < 7.5:
            return 0.65
        if self.weather == WeatherType.STORM:
            return 0.55
        return 0.0

    def formatted_clock(self) -> str:
        hour = int(self.time_of_day) % 24
        minute = int((self.time_of_day - int(self.time_of_day)) * 60)
        return f"Day {self.day}  {hour:02d}:{minute:02d}"

    def to_dict(self) -> dict:
        return {
            "day": self.day,
            "time_of_day": self.time_of_day,
            "weather": self.weather.value,
            "weather_timer": self.weather_timer,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "EnvironmentController":
        env = cls()
        env.day = data["day"]
        env.time_of_day = data["time_of_day"]
        env.weather = WeatherType(data["weather"])
        env.weather_timer = data["weather_timer"]
        return env
