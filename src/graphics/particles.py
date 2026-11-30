"""Zero-GC Pooled Particle System for fire, smoke, combat hits, debris, and weather."""

from dataclasses import dataclass
import math
import random

import pygame


@dataclass
class Particle:
    active: bool = False
    wx: float = 0.0
    wy: float = 0.0
    wz: float = 0.0
    vx: float = 0.0
    vy: float = 0.0
    vz: float = 0.0
    life: float = 0.0
    max_life: float = 0.5
    size: float = 3.0
    color: tuple[int, int, int] = (255, 200, 100)
    gravity: float = 0.0
    fade: bool = True


class ParticlePool:
    """Pre-allocated particle ring buffer keeping mobile GC overhead near zero."""

    def __init__(self, capacity: int = 512) -> None:
        self.pool = [Particle() for _ in range(capacity)]
        self._cursor = 0
        self._rng = random.Random(101)
        self.rain_drops: list[tuple[float, float, float]] = [
            (self._rng.random(), self._rng.random(), self._rng.uniform(0.7, 1.3))
            for _ in range(130)
        ]

    def spawn(
        self,
        wx: float,
        wy: float,
        wz: float,
        vx: float,
        vy: float,
        vz: float,
        life: float,
        size: float,
        color: tuple[int, int, int],
        gravity: float = 0.0,
    ) -> None:
        p = self.pool[self._cursor]
        self._cursor = (self._cursor + 1) % len(self.pool)
        p.active = True
        p.wx = wx
        p.wy = wy
        p.wz = wz
        p.vx = vx
        p.vy = vy
        p.vz = vz
        p.life = life
        p.max_life = max(0.05, life)
        p.size = size
        p.color = color
        p.gravity = gravity

    def emit_hit_burst(self, wx: float, wy: float, count: int = 8, color: tuple[int, int, int] = (235, 72, 62)) -> None:
        for _ in range(count):
            ang = self._rng.uniform(0.0, math.tau)
            spd = self._rng.uniform(0.8, 2.6)
            self.spawn(
                wx, wy, 0.5,
                math.cos(ang) * spd, math.sin(ang) * spd, self._rng.uniform(0.8, 2.2),
                self._rng.uniform(0.22, 0.45),
                self._rng.uniform(2.0, 4.0),
                color,
                gravity=5.5,
            )

    def emit_destruction(self, wx: float, wy: float) -> None:
        for _ in range(22):
            ang = self._rng.uniform(0.0, math.tau)
            spd = self._rng.uniform(0.6, 3.2)
            col = self._rng.choice([(130, 120, 110), (156, 108, 62), (240, 130, 42), (72, 68, 66)])
            self.spawn(
                wx, wy, 0.3,
                math.cos(ang) * spd, math.sin(ang) * spd, self._rng.uniform(1.2, 3.6),
                self._rng.uniform(0.45, 0.95),
                self._rng.uniform(3.0, 6.0),
                col,
                gravity=4.5,
            )

    def emit_fire_and_smoke(self, wx: float, wy: float) -> None:
        if self._rng.random() < 0.45:
            self.spawn(
                wx + self._rng.uniform(-0.4, 0.4),
                wy + self._rng.uniform(-0.4, 0.4),
                0.7,
                self._rng.uniform(-0.2, 0.2),
                self._rng.uniform(-0.2, 0.2),
                self._rng.uniform(1.0, 1.8),
                self._rng.uniform(0.45, 0.85),
                self._rng.uniform(2.5, 4.5),
                self._rng.choice([(255, 145, 42), (242, 92, 34), (96, 92, 94)]),
                gravity=-0.3,
            )

    def emit_level_up(self, wx: float, wy: float) -> None:
        for _ in range(14):
            ang = self._rng.uniform(0.0, math.tau)
            self.spawn(
                wx, wy, 0.2,
                math.cos(ang) * 0.9, math.sin(ang) * 0.9, self._rng.uniform(1.4, 2.5),
                0.65,
                3.5,
                (250, 214, 78),
                gravity=-0.2,
            )

    def update(self, dt: float) -> None:
        for p in self.pool:
            if not p.active:
                continue
            p.life -= dt
            if p.life <= 0.0:
                p.active = False
                continue
            p.wx += p.vx * dt
            p.wy += p.vy * dt
            p.vz -= p.gravity * dt
            p.wz = max(0.0, p.wz + p.vz * dt)

        # Scroll weather raindrops
        for i, (rx, ry, spd) in enumerate(self.rain_drops):
            rx = (rx - dt * 0.35 * spd) % 1.0
            ry = (ry + dt * 1.45 * spd) % 1.0
            self.rain_drops[i] = (rx, ry, spd)

    def render(self, screen: pygame.Surface, camera) -> None:
        z = camera.zoom
        for p in self.pool:
            if not p.active:
                continue
            sx, sy = camera.world_to_screen(p.wx, p.wy, elevation=p.wz * 0.6)
            if -20 <= sx <= camera.screen_w + 20 and -20 <= sy <= camera.screen_h + 20:
                alpha_ratio = max(0.0, p.life / p.max_life)
                rad = max(1, int(round(p.size * z * (0.5 + 0.5 * alpha_ratio))))
                pygame.draw.circle(screen, p.color, (int(sx), int(sy)), rad)
