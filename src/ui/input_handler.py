"""
Unified Touch, Mouse, and Keyboard Input Controller.

Supports Android multi-touch gestures (tap, long-press box select, one-finger
camera drag, two-finger pinch zoom) as well as desktop mouse drag-select,
right-click orders, wheel zoom, edge scrolling, and keyboard panning.
"""

import math
from typing import Optional

import pygame

from src.core.constants import DRAG_THRESHOLD_PX, Faction, GameState, LONG_PRESS_SECONDS
from src.core.viewport import ResponsiveLayout
from src.systems.kingdom_sim import KingdomSimulation


class InputController:
    def __init__(self) -> None:
        self.fingers: dict[int, tuple[float, float]] = {}
        self.primary_finger_id: Optional[int] = None
        self.press_pos: Optional[tuple[float, float]] = None
        self.press_time: float = 0.0
        self.dragging_camera: bool = False
        self.long_pressed: bool = False
        self.pinch_prev_dist: Optional[float] = None

        # Desktop mouse box-select & drag pan
        self.mouse_left_down: bool = False
        self.mouse_right_down: bool = False
        self.mouse_press_pos: Optional[tuple[float, float]] = None
        self.box_select_rect: Optional[pygame.Rect] = None

    def handle_event(
        self,
        event: pygame.event.Event,
        sim: KingdomSimulation,
        layout: ResponsiveLayout,
        camera,
        hud,
        sound,
        save_mgr,
    ) -> None:
        w, h = layout.width, layout.height

        # Keyboard shortcuts & Modal/Pause
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                if hud.active_build_type is not None:
                    hud.active_build_type = None
                elif hud.active_modal is not None:
                    hud.close_modal()
                    if sim.game_state == GameState.PAUSED:
                        sim.game_state = GameState.PLAYING
                elif sim.game_state == GameState.PLAYING:
                    sim.game_state = GameState.PAUSED
                    hud.active_modal = "pause"
                elif sim.game_state == GameState.PAUSED:
                    sim.game_state = GameState.PLAYING
                    hud.close_modal()
            elif event.key in (pygame.K_RETURN, pygame.K_SPACE) and sim.game_state == GameState.TITLE:
                sim.setup_new_game()
                sim.game_state = GameState.PLAYING
            elif event.key == pygame.K_m:
                sound.toggle_mute()
            elif event.key == pygame.K_k and sim.game_state == GameState.PLAYING:
                hud.active_modal = None if hud.active_modal == "stats" else "stats"
            elif event.key == pygame.K_r and sim.game_state == GameState.PLAYING:
                hud.active_modal = None if hud.active_modal == "research" else "research"
            return

        # Touch Events (Normalized 0..1 coordinates in SDL2/Pygame)
        if event.type == pygame.FINGERDOWN:
            px, py = event.x * w, event.y * h
            self.fingers[event.finger_id] = (px, py)
            if len(self.fingers) == 1:
                self.primary_finger_id = event.finger_id
                self.press_pos = (px, py)
                self.press_time = 0.0
                self.dragging_camera = False
                self.long_pressed = False
                self.pinch_prev_dist = None
            elif len(self.fingers) == 2:
                self.pinch_prev_dist = self._finger_distance()
                self.dragging_camera = True
            return

        if event.type == pygame.FINGERMOTION:
            px, py = event.x * w, event.y * h
            prev = self.fingers.get(event.finger_id, (px, py))
            self.fingers[event.finger_id] = (px, py)

            if len(self.fingers) == 2:
                dist = self._finger_distance()
                if self.pinch_prev_dist and dist > 4.0:
                    camera.set_zoom_delta(dist / self.pinch_prev_dist)
                self.pinch_prev_dist = dist
                return

            if len(self.fingers) == 1 and event.finger_id == self.primary_finger_id and self.press_pos:
                if self.long_pressed:
                    # Drag box selection after long press
                    x0, y0 = self.press_pos
                    self.box_select_rect = pygame.Rect(min(x0, px), min(y0, py), abs(px - x0), abs(py - y0))
                else:
                    moved = math.hypot(px - self.press_pos[0], py - self.press_pos[1])
                    if moved > DRAG_THRESHOLD_PX:
                        self.dragging_camera = True
                    if self.dragging_camera and sim.game_state == GameState.PLAYING and hud.active_modal is None:
                        camera.pan_pixels(prev[0] - px, prev[1] - py)
            return

        if event.type == pygame.FINGERUP:
            px, py = event.x * w, event.y * h
            self.fingers.pop(event.finger_id, None)
            if len(self.fingers) < 2:
                self.pinch_prev_dist = None

            if event.finger_id == self.primary_finger_id:
                if self.long_pressed and self.box_select_rect is not None:
                    self._finish_box_select(sim, camera)
                elif not self.dragging_camera and self.press_pos is not None:
                    self._handle_tap(px, py, sim, layout, camera, hud, sound, save_mgr)
                self.primary_finger_id = None
                self.press_pos = None
                self.dragging_camera = False
                self.long_pressed = False
                self.box_select_rect = None
            return

        # Desktop Mouse Events
        if event.type == pygame.MOUSEWHEEL and sim.game_state == GameState.PLAYING:
            camera.set_zoom_delta(1.12 if event.y > 0 else 0.89)
            return

        if event.type == pygame.MOUSEBUTTONDOWN:
            mx, my = event.pos
            if event.button == 1:
                self.mouse_left_down = True
                self.mouse_press_pos = (mx, my)
                self.box_select_rect = None
            elif event.button == 3 and sim.game_state == GameState.PLAYING:
                self.mouse_right_down = True
                if hud.active_build_type is not None:
                    hud.active_build_type = None
                elif not hud.handle_tap(mx, my, sim, layout, camera, sound, save_mgr):
                    self._issue_context_world_order(mx, my, sim, camera)
            return

        if event.type == pygame.MOUSEMOTION:
            mx, my = event.pos
            if self.mouse_left_down and self.mouse_press_pos and sim.game_state == GameState.PLAYING and hud.active_modal is None:
                if not layout.is_hud_point(mx, my, bool(sim.selected_unit_ids) or sim.selected_building_id is not None):
                    if math.hypot(mx - self.mouse_press_pos[0], my - self.mouse_press_pos[1]) > DRAG_THRESHOLD_PX:
                        x0, y0 = self.mouse_press_pos
                        self.box_select_rect = pygame.Rect(min(x0, mx), min(y0, my), abs(mx - x0), abs(my - y0))
            elif self.mouse_right_down and sim.game_state == GameState.PLAYING:
                camera.pan_pixels(-event.rel[0], -event.rel[1])
            return

        if event.type == pygame.MOUSEBUTTONUP:
            mx, my = event.pos
            if event.button == 1 and self.mouse_left_down:
                self.mouse_left_down = False
                if self.box_select_rect is not None and self.box_select_rect.width > 12:
                    self._finish_box_select(sim, camera)
                else:
                    self._handle_tap(mx, my, sim, layout, camera, hud, sound, save_mgr)
                self.mouse_press_pos = None
                self.box_select_rect = None
            elif event.button == 3:
                self.mouse_right_down = False

    def update(self, dt: float, sim: KingdomSimulation, layout: ResponsiveLayout, camera, hud) -> None:
        # Long-press timer for touch box selection
        if self.primary_finger_id is not None and not self.dragging_camera and not self.long_pressed and self.press_pos:
            self.press_time += dt
            if self.press_time >= LONG_PRESS_SECONDS:
                self.long_pressed = True
                px, py = self.press_pos
                self.box_select_rect = pygame.Rect(int(px - 24), int(py - 24), 48, 48)

        if sim.game_state != GameState.PLAYING or hud.active_modal is not None:
            return

        # Keyboard camera pan (WASD / Arrow keys)
        keys = pygame.key.get_pressed()
        pan_spd = 520.0 * dt
        dx = 0.0
        dy = 0.0
        if keys[pygame.K_a] or keys[pygame.K_LEFT]:
            dx -= pan_spd
        if keys[pygame.K_d] or keys[pygame.K_RIGHT]:
            dx += pan_spd
        if keys[pygame.K_w] or keys[pygame.K_UP]:
            dy -= pan_spd
        if keys[pygame.K_s] or keys[pygame.K_DOWN]:
            dy += pan_spd
        if dx != 0.0 or dy != 0.0:
            camera.pan_pixels(dx, dy)

    def _finger_distance(self) -> float:
        pts = list(self.fingers.values())
        if len(pts) < 2:
            return 0.0
        return math.hypot(pts[0][0] - pts[1][0], pts[0][1] - pts[1][1])

    def _handle_tap(
        self, sx: float, sy: float, sim: KingdomSimulation, layout: ResponsiveLayout, camera, hud, sound, save_mgr
    ) -> None:
        if hud.handle_tap(sx, sy, sim, layout, camera, sound, save_mgr):
            return
        if sim.game_state != GameState.PLAYING:
            return

        wx, wy = camera.screen_to_world(sx, sy)
        gx, gy = int(math.floor(wx)), int(math.floor(wy))

        # Active Building Placement
        if hud.active_build_type is not None:
            ok, msg = sim.place_player_building(hud.active_build_type, gx, gy)
            if ok:
                hud.active_build_type = None
                sim.world_events.push_banner(msg, 3.0)
            else:
                sim.world_events.push_banner(msg, 3.0)
                sound.play_sfx("ui_error", sim.sim_time)
            return

        # Check if tapped a unit
        clicked_unit = self._find_unit_at(wx, wy, sim)
        if clicked_unit is not None:
            if clicked_unit.faction == Faction.PLAYER:
                sim.selected_building_id = None
                sim.selected_unit_ids = [clicked_unit.id]
                sound.play_sfx("ui_click", sim.sim_time)
                return
            elif clicked_unit.faction == Faction.ENEMY and sim.selected_unit_ids:
                sim.command_selected_attack(target_unit_id=clicked_unit.id)
                return

        # Check if tapped a building
        clicked_b = self._find_building_at(wx, wy, sim)
        if clicked_b is not None:
            if clicked_b.faction == Faction.PLAYER:
                sim.selected_unit_ids.clear()
                sim.selected_building_id = clicked_b.id
                sound.play_sfx("ui_click", sim.sim_time)
                return
            elif clicked_b.faction == Faction.ENEMY and sim.selected_unit_ids:
                sim.command_selected_attack(target_building_id=clicked_b.id)
                return

        # Tap on open terrain: command selected units to move there (mobile-first one-tap command!)
        if sim.selected_unit_ids:
            sim.command_selected_move(wx, wy)
        else:
            sim.selected_building_id = None

    def _issue_context_world_order(self, sx: float, sy: float, sim: KingdomSimulation, camera) -> None:
        wx, wy = camera.screen_to_world(sx, sy)
        clicked_u = self._find_unit_at(wx, wy, sim)
        if clicked_u is not None and clicked_u.faction == Faction.ENEMY:
            sim.command_selected_attack(target_unit_id=clicked_u.id)
            return
        clicked_b = self._find_building_at(wx, wy, sim)
        if clicked_b is not None and clicked_b.faction == Faction.ENEMY:
            sim.command_selected_attack(target_building_id=clicked_b.id)
            return
        if sim.selected_unit_ids:
            sim.command_selected_move(wx, wy)

    def _finish_box_select(self, sim: KingdomSimulation, camera) -> None:
        if self.box_select_rect is None:
            return
        r = self.box_select_rect
        selected = []
        for u in sim.units:
            if u.faction == Faction.PLAYER and u.is_alive:
                sx, sy = camera.world_to_screen(u.x, u.y)
                if r.collidepoint(int(sx), int(sy)):
                    selected.append(u.id)
        if selected:
            sim.selected_building_id = None
            sim.selected_unit_ids = selected

    @staticmethod
    def _find_unit_at(wx: float, wy: float, sim: KingdomSimulation):
        best = None
        best_d2 = 1.15 * 1.15
        for u in sim.units:
            if u.is_alive:
                d2 = (u.x - wx) ** 2 + (u.y - wy) ** 2
                if d2 < best_d2:
                    best_d2 = d2
                    best = u
        return best

    @staticmethod
    def _find_building_at(wx: float, wy: float, sim: KingdomSimulation):
        for b in sim.buildings:
            if b.is_alive and b.gx - 0.3 <= wx <= b.gx + b.fw + 0.3 and b.gy - 0.3 <= wy <= b.gy + b.fh + 0.3:
                return b
        return None
