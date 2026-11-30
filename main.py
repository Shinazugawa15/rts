#!/usr/bin/env python3
"""
Kingdom Wars - Entry Point

Medieval Real-Time Strategy & Kingdom Management game built with Python 3
and Pygame, designed primarily for Android mobile devices in fullscreen
immersive mode while scaling seamlessly across all phone, tablet, foldable,
and desktop resolutions.
"""

import os
import sys

# Ensure workspace root is importable on Android & desktop
ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

# Request Android SDL2 immersive fullscreen & orientation hints before pygame.init()
os.environ.setdefault("SDL_ANDROID_BLOCK_ON_PAUSE", "1")
os.environ.setdefault("SDL_HINT_ORIENTATIONS", "LandscapeLeft LandscapeRight Portrait")

import pygame

from src.audio.sound_manager import SoundManager
from src.core.constants import AUTOSAVE_INTERVAL_SECONDS, GameState, MAX_DT, WeatherType
from src.core.event_bus import EventBus
from src.core.viewport import ResponsiveLayout
from src.graphics.camera import IsometricCamera
from src.graphics.particles import ParticlePool
from src.graphics.renderer import IsometricRenderer
from src.graphics.sprite_sheet import SpriteRepository
from src.storage.save_manager import SaveManager
from src.systems.kingdom_sim import KingdomSimulation
from src.ui.hud import GameHUD
from src.ui.input_handler import InputController


def create_fullscreen_display() -> pygame.Surface:
    """Launch automatically in fullscreen immersive mode adapting to native display size."""
    info = pygame.display.Info()
    native_w = info.current_w if info.current_w > 0 else 1280
    native_h = info.current_h if info.current_h > 0 else 720

    # On Android always use FULLSCREEN; on desktop allow window flags fallback in headless envs
    flags = pygame.FULLSCREEN | pygame.DOUBLEBUF
    if os.environ.get("KINGDOM_WARS_WINDOWED") == "1":
        flags = pygame.RESIZABLE | pygame.DOUBLEBUF
        native_w = int(os.environ.get("KINGDOM_WARS_W", "1280"))
        native_h = int(os.environ.get("KINGDOM_WARS_H", "720"))

    try:
        return pygame.display.set_mode((native_w, native_h), flags)
    except Exception:
        return pygame.display.set_mode((native_w, native_h), pygame.RESIZABLE)


class KingdomWarsApp:
    def __init__(self, screen: pygame.Surface) -> None:
        self.screen = screen
        w, h = self.screen.get_size()

        self.bus = EventBus()
        self.sprites = SpriteRepository()
        self.sprites.load_all()

        self.particles = ParticlePool(512)
        self.sound = SoundManager()
        self.sound.init()

        self.save_mgr = SaveManager()
        self.sim = KingdomSimulation(bus=self.bus)
        self.layout = ResponsiveLayout(w, h)
        self.camera = IsometricCamera(w, h, self.sim.world.width, self.sim.world.height)
        self.camera.center_on_tile(*self.sim.world.player_spawn, instant=True)

        self.renderer = IsometricRenderer(self.sprites, self.particles)
        self.hud = GameHUD(self.sprites)
        self.input = InputController()

        self.autosave_timer: float = AUTOSAVE_INTERVAL_SECONDS
        self.save_slots_cache = self.save_mgr.list_slots()
        self._slots_refresh_timer: float = 0.0
        self.running: bool = True

        self._wire_events()

    def _wire_events(self) -> None:
        self.bus.subscribe("sfx", lambda p: self.sound.play_sfx(p["name"], self.sim.sim_time))
        self.bus.subscribe("hit_unit", lambda p: self.particles.emit_hit_burst(p["unit"].x, p["unit"].y, count=7))
        self.bus.subscribe("hit_building", lambda p: (
            self.particles.emit_hit_burst(p["building"].x, p["building"].y, count=9, color=(240, 165, 65)),
            self.camera.add_trauma(0.18),
        ))
        self.bus.subscribe("building_destroyed", lambda p: (
            self.particles.emit_destruction(p["building"].x, p["building"].y),
            self.camera.add_trauma(0.55),
        ))
        self.bus.subscribe("level_up", lambda p: self.particles.emit_level_up(p["unit"].x, p["unit"].y))
        self.bus.subscribe("raid_alert", lambda p: (
            self.camera.add_trauma(0.32),
            self.sound.play_music("battle"),
            self.sim.world_events.push_banner(f"Enemy Raid Wave {p['wave']} incoming!"),
        ))
        self.bus.subscribe("game_ended", lambda p: self.sound.play_sfx("horn" if p["victory"] else "ui_error"))

    def handle_resize(self, w: int, h: int) -> None:
        self.layout = ResponsiveLayout(w, h)
        self.camera.resize(w, h)

    def step(self, raw_dt: float) -> None:
        dt = min(MAX_DT, max(0.0, raw_dt))

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
                return
            if event.type in (pygame.VIDEORESIZE, pygame.WINDOWSIZECHANGED):
                nw = getattr(event, "w", getattr(event, "x", self.screen.get_width()))
                nh = getattr(event, "h", getattr(event, "y", self.screen.get_height()))
                self.handle_resize(nw, nh)
                continue
            self.input.handle_event(event, self.sim, self.layout, self.camera, self.hud, self.sound, self.save_mgr)

        self.input.update(dt, self.sim, self.layout, self.camera, self.hud)
        self.sim.update(dt)
        self.particles.update(dt)
        self.camera.update(dt)

        # Weather rain ambience
        self.sound.set_rain_ambience(
            self.sim.game_state == GameState.PLAYING and self.sim.env.weather in (WeatherType.RAIN, WeatherType.STORM)
        )

        # 5-minute auto-save
        if self.sim.game_state == GameState.PLAYING:
            self.autosave_timer -= dt
            if self.autosave_timer <= 0.0:
                self.autosave_timer = AUTOSAVE_INTERVAL_SECONDS
                self.save_mgr.save_game("autosave", self.sim)
                self.save_slots_cache = self.save_mgr.list_slots()

        self._slots_refresh_timer -= dt
        if self._slots_refresh_timer <= 0.0:
            self._slots_refresh_timer = 1.5
            self.save_slots_cache = self.save_mgr.list_slots()

        # Render world & HUD
        build_ghost = None
        if self.hud.active_build_type is not None and self.sim.game_state == GameState.PLAYING:
            mx, my = pygame.mouse.get_pos()
            wx, wy = self.camera.screen_to_world(mx, my)
            gx, gy = int(wx), int(wy)
            fw, fh = self.sim.data.buildings[self.hud.active_build_type.value]["footprint"]
            valid = self.sim.world.can_place_building(gx, gy, fw, fh)
            build_ghost = (self.hud.active_build_type, gx, gy, valid)

        if self.sim.game_state != GameState.TITLE:
            self.renderer.render(
                self.screen,
                self.sim,
                self.camera,
                build_ghost=build_ghost,
                box_select_rect=self.input.box_select_rect,
            )

        self.hud.render(self.screen, self.sim, self.layout, self.camera, self.sound, self.save_slots_cache, dt)
        pygame.display.flip()


def main() -> None:
    pygame.init()
    pygame.display.set_caption("Kingdom Wars")
    screen = create_fullscreen_display()
    app = KingdomWarsApp(screen)
    clock = pygame.time.Clock()

    while app.running:
        raw_dt = clock.tick(60) / 1000.0
        app.step(raw_dt)

    pygame.quit()


if __name__ == "__main__":
    main()
