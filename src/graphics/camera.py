"""
Isometric RTS Camera System.

Supports smooth damped movement, touch drag, edge scrolling, keyboard pan,
smooth zoom transitions (mouse wheel & two-finger pinch), elevation-aware
world<->screen projection, and battle screen shake.
"""

import math
import random

from src.core.constants import ELEVATION_PIXEL_HEIGHT, TILE_HEIGHT, TILE_WIDTH


class IsometricCamera:
    def __init__(self, screen_w: int, screen_h: int, world_w: int, world_h: int) -> None:
        self.screen_w = screen_w
        self.screen_h = screen_h
        self.world_w = world_w
        self.world_h = world_h

        self.x: float = 0.0  # Isometric pixel space center X
        self.y: float = 0.0  # Isometric pixel space center Y
        self.target_x: float = 0.0
        self.target_y: float = 0.0
        self.zoom: float = 1.0
        self.target_zoom: float = 1.0
        self.min_zoom: float = 0.45
        self.max_zoom: float = 2.10

        self.trauma: float = 0.0
        self.shake_x: float = 0.0
        self.shake_y: float = 0.0
        self._rng = random.Random(19)

    def resize(self, screen_w: int, screen_h: int) -> None:
        self.screen_w = max(320, screen_w)
        self.screen_h = max(320, screen_h)

    def center_on_tile(self, wx: float, wy: float, instant: bool = False) -> None:
        ix = (wx - wy) * (TILE_WIDTH * 0.5)
        iy = (wx + wy) * (TILE_HEIGHT * 0.5)
        self.target_x = ix
        self.target_y = iy
        if instant:
            self.x = ix
            self.y = iy

    def pan_pixels(self, dx: float, dy: float) -> None:
        self.target_x += dx / max(0.25, self.zoom)
        self.target_y += dy / max(0.25, self.zoom)
        self._clamp_target()

    def set_zoom_delta(self, factor: float) -> None:
        self.target_zoom = max(self.min_zoom, min(self.max_zoom, self.target_zoom * factor))

    def add_trauma(self, amount: float) -> None:
        self.trauma = min(1.0, self.trauma + amount)

    def _clamp_target(self) -> None:
        max_ix = (self.world_w + self.world_h) * (TILE_WIDTH * 0.25)
        max_iy = (self.world_w + self.world_h) * (TILE_HEIGHT * 0.5)
        self.target_x = max(-max_ix, min(max_ix, self.target_x))
        self.target_y = max(-60.0, min(max_iy + 60.0, self.target_y))

    def update(self, dt: float) -> None:
        self._clamp_target()
        lerp = min(1.0, dt * 12.0)
        self.x += (self.target_x - self.x) * lerp
        self.y += (self.target_y - self.y) * lerp
        self.zoom += (self.target_zoom - self.zoom) * min(1.0, dt * 10.0)

        if self.trauma > 0.0:
            shake = self.trauma * self.trauma * 16.0
            self.shake_x = (self._rng.random() * 2.0 - 1.0) * shake
            self.shake_y = (self._rng.random() * 2.0 - 1.0) * shake
            self.trauma = max(0.0, self.trauma - dt * 1.9)
        else:
            self.shake_x = 0.0
            self.shake_y = 0.0

    def world_to_screen(self, wx: float, wy: float, elevation: float = 0.0) -> tuple[float, float]:
        ix = (wx - wy) * (TILE_WIDTH * 0.5)
        iy = (wx + wy) * (TILE_HEIGHT * 0.5) - elevation * ELEVATION_PIXEL_HEIGHT
        sx = (ix - self.x) * self.zoom + self.screen_w * 0.5 + self.shake_x
        sy = (iy - self.y) * self.zoom + self.screen_h * 0.5 + self.shake_y
        return (sx, sy)

    def screen_to_world(self, sx: float, sy: float) -> tuple[float, float]:
        ix = (sx - self.screen_w * 0.5 - self.shake_x) / max(0.1, self.zoom) + self.x
        iy = (sy - self.screen_h * 0.5 - self.shake_y) / max(0.1, self.zoom) + self.y
        half_w = TILE_WIDTH * 0.5
        half_h = TILE_HEIGHT * 0.5
        wx = (ix / half_w + iy / half_h) * 0.5
        wy = (iy / half_h - ix / half_w) * 0.5
        return (wx, wy)
