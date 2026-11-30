"""
Isometric RTS World & Entity Renderer.

Features camera-frustum tile culling, elevation offsets, fog of war shrouding,
dynamic ground shadows, depth-sorted buildings & animated 8-dir character
sprites, carried resource badges, unit rank chevrons, projectiles, particles,
night lighting with warm torch halos, and weather effects.
"""

import math
from typing import Optional

import pygame

from src.core.constants import (
    BuildingType,
    ELEVATION_PIXEL_HEIGHT,
    Faction,
    FogState,
    TILE_HEIGHT,
    TILE_WIDTH,
    WeatherType,
)
from src.graphics.animation import resolve_frame_index, resolve_unit_sheet_key
from src.graphics.camera import IsometricCamera
from src.graphics.particles import ParticlePool
from src.graphics.sprite_sheet import SpriteRepository
from src.systems.kingdom_sim import KingdomSimulation

RESOURCE_BADGE_COLORS = {
    "wood": (152, 98, 48),
    "stone": (165, 170, 178),
    "food": (228, 190, 62),
    "gold": (248, 206, 60),
    "iron": (146, 174, 206),
}


class IsometricRenderer:
    def __init__(self, sprites: SpriteRepository, particles: ParticlePool) -> None:
        self.sprites = sprites
        self.particles = particles
        self._fog_tile_surf: Optional[pygame.Surface] = None
        self._fog_zoom_bucket: int = -1
        self._night_overlay: Optional[pygame.Surface] = None
        self._torch_surf: Optional[pygame.Surface] = None
        self._build_torch_surface()

    def _build_torch_surface(self) -> None:
        r = 68
        surf = pygame.Surface((r * 2, r * 2), pygame.SRCALPHA)
        for rad in range(r, 4, -4):
            alpha = int(42 * (1.0 - rad / r) ** 1.6)
            pygame.draw.circle(surf, (255, 195, 105, alpha), (r, r), rad)
        self._torch_surf = surf

    def render(
        self,
        screen: pygame.Surface,
        sim: KingdomSimulation,
        camera: IsometricCamera,
        build_ghost: Optional[tuple[BuildingType, int, int, bool]] = None,
        box_select_rect: Optional[pygame.Rect] = None,
    ) -> None:
        screen.fill((14, 18, 24))
        self._render_terrain(screen, sim, camera)

        if build_ghost is not None:
            self._render_build_ghost(screen, sim, camera, *build_ghost)

        self._render_sorted_entities(screen, sim, camera)
        self._render_projectiles(screen, sim, camera)
        self.particles.render(screen, camera)
        self._render_atmosphere(screen, sim, camera)

        if box_select_rect is not None and box_select_rect.width > 4 and box_select_rect.height > 4:
            pygame.draw.rect(screen, (96, 205, 255), box_select_rect, 2)

    def _visible_tile_bounds(self, sim: KingdomSimulation, camera: IsometricCamera) -> tuple[int, int, int, int]:
        corners = [
            camera.screen_to_world(0, 0),
            camera.screen_to_world(camera.screen_w, 0),
            camera.screen_to_world(0, camera.screen_h),
            camera.screen_to_world(camera.screen_w, camera.screen_h),
        ]
        xs = [c[0] for c in corners]
        ys = [c[1] for c in corners]
        x0 = max(0, int(math.floor(min(xs))) - 3)
        x1 = min(sim.world.width - 1, int(math.ceil(max(xs))) + 3)
        y0 = max(0, int(math.floor(min(ys))) - 3)
        y1 = min(sim.world.height - 1, int(math.ceil(max(ys))) + 4)
        return (x0, x1, y0, y1)

    def _render_terrain(self, screen: pygame.Surface, sim: KingdomSimulation, camera: IsometricCamera) -> None:
        x0, x1, y0, y1 = self._visible_tile_bounds(sim, camera)
        z = camera.zoom
        tw_half = (TILE_WIDTH * 0.5) * z
        th_half = (TILE_HEIGHT * 0.5) * z

        for y in range(y0, y1 + 1):
            row = sim.world.tiles[y]
            for x in range(x0, x1 + 1):
                fog_st = sim.fog.get_state(x, y)
                if fog_st == FogState.UNEXPLORED:
                    continue

                tile = row[x]
                sx, sy = camera.world_to_screen(x + 0.5, y + 0.5, tile.elevation)
                if sx < -tw_half * 2 or sx > camera.screen_w + tw_half * 2 or sy < -th_half * 4 or sy > camera.screen_h + th_half * 4:
                    continue

                tile_surf = self.sprites.tile_sprites.get(tile.terrain)
                if tile_surf is not None:
                    scaled = self.sprites.get_scaled(tile_surf, z)
                    rect = scaled.get_rect(midtop=(int(sx), int(sy - th_half)))
                    screen.blit(scaled, rect)
                else:
                    pts = [(sx, sy - th_half), (sx + tw_half, sy), (sx, sy + th_half), (sx - tw_half, sy)]
                    pygame.draw.polygon(screen, (76, 124, 62), pts)

                # Resource node visual props (trees, boulders, ore crystals, wheat)
                if tile.resource_type and tile.resource_amount > 0:
                    self._draw_resource_prop(screen, tile.terrain, sx, sy, z, fog_st == FogState.VISIBLE)

                # Discoverable shrine/ruin/caravan marker
                if tile.discoverable_id and not tile.discovered:
                    rad = max(3, int(5 * z))
                    pygame.draw.circle(screen, (242, 208, 92), (int(sx), int(sy - 6 * z)), rad, 2)

                # Explored (but not currently visible) dim veil
                if fog_st == FogState.EXPLORED:
                    pts = [(sx, sy - th_half), (sx + tw_half, sy), (sx, sy + th_half), (sx - tw_half, sy)]
                    pygame.draw.polygon(screen, (20, 24, 34), pts, 1)

    def _draw_resource_prop(
        self, screen: pygame.Surface, terrain: str, sx: float, sy: float, z: float, visible: bool
    ) -> None:
        ix, iy = int(sx), int(sy)
        dim = 1.0 if visible else 0.55
        if terrain == "forest":
            trunk = (int(96 * dim), int(64 * dim), int(38 * dim))
            canopy = (int(38 * dim), int(102 * dim), int(44 * dim))
            canopy_hi = (int(62 * dim), int(134 * dim), int(58 * dim))
            pygame.draw.rect(screen, trunk, (ix - max(1, int(2 * z)), iy - int(10 * z), max(2, int(4 * z)), int(10 * z)))
            pygame.draw.circle(screen, canopy, (ix, iy - int(14 * z)), max(3, int(9 * z)))
            pygame.draw.circle(screen, canopy_hi, (ix - int(2 * z), iy - int(16 * z)), max(2, int(6 * z)))
        elif terrain == "stone_deposit":
            col = (int(142 * dim), int(144 * dim), int(148 * dim))
            pygame.draw.polygon(screen, col, [(ix - int(8 * z), iy + int(2 * z)), (ix - int(3 * z), iy - int(8 * z)), (ix + int(7 * z), iy - int(4 * z)), (ix + int(9 * z), iy + int(3 * z))])
        elif terrain == "iron_deposit":
            col = (int(114 * dim), int(132 * dim), int(156 * dim))
            pygame.draw.polygon(screen, col, [(ix - int(7 * z), iy + int(2 * z)), (ix, iy - int(9 * z)), (ix + int(8 * z), iy + int(2 * z))])
        elif terrain == "gold_vein":
            col = (int(232 * dim), int(188 * dim), int(56 * dim))
            pygame.draw.circle(screen, col, (ix, iy - int(3 * z)), max(2, int(5 * z)))

    def _render_build_ghost(
        self, screen: pygame.Surface, sim: KingdomSimulation, camera: IsometricCamera,
        btype: BuildingType, gx: int, gy: int, valid: bool,
    ) -> None:
        bdef = sim.data.buildings[btype.value]
        fw, fh = bdef["footprint"]
        z = camera.zoom
        col = (72, 224, 118) if valid else (232, 72, 72)
        for dy in range(fh):
            for dx in range(fw):
                tile = sim.world.get_tile(gx + dx, gy + dy)
                elev = tile.elevation if tile else 0
                sx, sy = camera.world_to_screen(gx + dx + 0.5, gy + dy + 0.5, elev)
                hw = TILE_WIDTH * 0.5 * z
                hh = TILE_HEIGHT * 0.5 * z
                pts = [(sx, sy - hh), (sx + hw, sy), (sx, sy + hh), (sx - hw, sy)]
                pygame.draw.polygon(screen, col, pts, 2)

    def _render_sorted_entities(self, screen: pygame.Surface, sim: KingdomSimulation, camera: IsometricCamera) -> None:
        draw_items: list[tuple[float, int, object]] = []
        for b in sim.buildings:
            if not b.is_alive:
                continue
            # Render if any tile in footprint is explored
            if sim.fog.is_explored(int(b.x), int(b.y)):
                draw_items.append((b.x + b.y + 0.25, 0, b))

        for u in sim.units:
            if u.is_dead_and_finished:
                continue
            if u.faction == Faction.ENEMY and not sim.fog.is_visible(int(u.x), int(u.y)):
                continue
            if sim.fog.is_explored(int(u.x), int(u.y)):
                draw_items.append((u.x + u.y, 1, u))

        draw_items.sort(key=lambda item: (item[0], item[1]))
        kingdom_tier = sim.research.kingdom_tier()
        armor_tier = sim.research.get_modifiers().armor_tier
        z = camera.zoom

        for _, kind, obj in draw_items:
            if kind == 0:
                self._render_building(screen, sim, camera, obj, z)
            else:
                self._render_unit(screen, sim, camera, obj, z, kingdom_tier, armor_tier)

    def _render_building(self, screen: pygame.Surface, sim: KingdomSimulation, camera: IsometricCamera, b, z: float) -> None:
        tile = sim.world.get_tile(int(b.x), int(b.y))
        elev = tile.elevation if tile else 0
        sx, sy = camera.world_to_screen(b.x, b.y, elev)
        if sx < -160 or sx > camera.screen_w + 160 or sy < -160 or sy > camera.screen_h + 160:
            return

        # Ground shadow
        sh_w = int(b.fw * 26 * z)
        sh_h = int(b.fh * 13 * z)
        pygame.draw.ellipse(screen, (18, 22, 18), (int(sx - sh_w * 0.5), int(sy - sh_h * 0.3), sh_w, sh_h))

        # Selection halo
        if b.id == sim.selected_building_id:
            pygame.draw.ellipse(
                screen,
                (92, 220, 140),
                (int(sx - sh_w * 0.56), int(sy - sh_h * 0.36), int(sh_w * 1.12), int(sh_h * 1.12)),
                max(2, int(2.5 * z)),
            )

        spr = self.sprites.get_building_sprite(b.building_type.value, b.faction.value, b.tier, b.under_construction)
        if spr is not None:
            scaled = self.sprites.get_scaled(spr, z)
            rect = scaled.get_rect(midbottom=(int(sx), int(sy + 24 * z)))
            screen.blit(scaled, rect)
            top_y = rect.top
        else:
            top_y = int(sy - 40 * z)

        if b.burning:
            self.particles.emit_fire_and_smoke(b.x, b.y)

        # Health / Construction / Upgrade progress bar
        bar_w = max(28, int(44 * z))
        bar_h = max(4, int(5 * z))
        bx = int(sx - bar_w * 0.5)
        by = int(top_y - 6 * z)
        if b.under_construction:
            pygame.draw.rect(screen, (28, 24, 20), (bx, by, bar_w, bar_h))
            pygame.draw.rect(screen, (236, 188, 64), (bx, by, int(bar_w * b.build_progress), bar_h))
        elif b.upgrading:
            pygame.draw.rect(screen, (28, 24, 20), (bx, by, bar_w, bar_h))
            pygame.draw.rect(screen, (88, 188, 245), (bx, by, int(bar_w * b.upgrade_progress), bar_h))
        elif b.hp < b.max_hp or b.id == sim.selected_building_id:
            ratio = max(0.0, min(1.0, b.hp / max(1.0, b.max_hp)))
            hp_col = (76, 212, 92) if b.faction == Faction.PLAYER else (224, 68, 68)
            pygame.draw.rect(screen, (24, 20, 20), (bx, by, bar_w, bar_h))
            pygame.draw.rect(screen, hp_col, (bx, by, int(bar_w * ratio), bar_h))

    def _render_unit(
        self, screen: pygame.Surface, sim: KingdomSimulation, camera: IsometricCamera,
        u, z: float, kingdom_tier: int, armor_tier: int,
    ) -> None:
        tile = sim.world.get_tile(int(u.x), int(u.y))
        elev = tile.elevation if tile else 0
        sx, sy = camera.world_to_screen(u.x, u.y, elev)
        if sx < -80 or sx > camera.screen_w + 80 or sy < -80 or sy > camera.screen_h + 80:
            return

        # Dynamic ground shadow
        shadow_rx = max(5, int((11 if u.unit_type.value == "knight" else 8) * z))
        shadow_ry = max(3, int(shadow_rx * 0.5))
        pygame.draw.ellipse(screen, (20, 24, 20), (int(sx - shadow_rx), int(sy - shadow_ry * 0.5), shadow_rx * 2, shadow_ry * 2))

        # Selection circle
        if u.id in sim.selected_unit_ids:
            pygame.draw.ellipse(
                screen,
                (108, 232, 138),
                (int(sx - shadow_rx * 1.45), int(sy - shadow_ry * 0.9), int(shadow_rx * 2.9), int(shadow_ry * 2.3)),
                max(1, int(2 * z)),
            )

        sheet_key = resolve_unit_sheet_key(u, kingdom_tier, armor_tier)
        f_idx = resolve_frame_index(u)
        frame = self.sprites.get_unit_frame(sheet_key, u.anim_state, u.direction, f_idx)
        if frame is not None:
            scaled = self.sprites.get_scaled(frame, z)
            rect = scaled.get_rect(midbottom=(int(sx), int(sy + 4 * z)))
            screen.blit(scaled, rect)
            head_y = rect.top
        else:
            head_y = int(sy - 28 * z)

        # Carried resource visual prop on villager
        if u.is_villager and u.carrying_type and u.carrying_amount > 0.5:
            bcol = RESOURCE_BADGE_COLORS.get(u.carrying_type, (220, 200, 120))
            cr = max(3, int(4 * z))
            pygame.draw.circle(screen, bcol, (int(sx + 8 * z), int(sy - 10 * z)), cr)
            pygame.draw.circle(screen, (24, 20, 18), (int(sx + 8 * z), int(sy - 10 * z)), cr, 1)

        # Unit rank chevrons / stars for leveled soldiers
        if not u.is_villager and u.level > 1:
            star_y = int(head_y - 2 * z)
            for s in range(u.level - 1):
                px = int(sx - (u.level - 2) * 3 * z + s * 6 * z)
                pygame.draw.circle(screen, (248, 212, 74), (px, star_y), max(2, int(2.2 * z)))

        # Health bar when damaged or selected
        if not u.dying and (u.hp < u.max_hp or u.id in sim.selected_unit_ids):
            bw = max(20, int(28 * z))
            bh = max(3, int(4 * z))
            bx = int(sx - bw * 0.5)
            by = int(head_y - 8 * z)
            ratio = max(0.0, min(1.0, u.hp / max(1.0, u.max_hp)))
            col = (84, 224, 104) if u.faction == Faction.PLAYER else (228, 72, 72)
            pygame.draw.rect(screen, (20, 18, 18), (bx, by, bw, bh))
            pygame.draw.rect(screen, col, (bx, by, int(bw * ratio), bh))

    def _render_projectiles(self, screen: pygame.Surface, sim: KingdomSimulation, camera: IsometricCamera) -> None:
        z = camera.zoom
        for p in sim.combat.projectiles.active_projectiles():
            gx, gy = camera.world_to_screen(p.x, p.y, 0.0)
            ax, ay = camera.world_to_screen(p.x, p.y, p.z_height)
            pygame.draw.circle(screen, (24, 24, 24), (int(gx), int(gy)), max(1, int(2 * z)))
            pygame.draw.line(screen, (236, 224, 184), (int(ax - 3 * z), int(ay)), (int(ax + 3 * z), int(ay)), max(1, int(2 * z)))

    def _render_atmosphere(self, screen: pygame.Surface, sim: KingdomSimulation, camera: IsometricCamera) -> None:
        # Rain / Storm streaks
        if sim.env.weather in (WeatherType.RAIN, WeatherType.STORM):
            w, h = camera.screen_w, camera.screen_h
            col = (156, 188, 228) if sim.env.weather == WeatherType.RAIN else (188, 206, 242)
            length = 14 if sim.env.weather == WeatherType.RAIN else 20
            for rx, ry, spd in self.particles.rain_drops:
                px = int(rx * w)
                py = int(ry * h)
                pygame.draw.line(screen, col, (px, py), (px - 5, py + length), 1)

        # Day/Night ambient darkness & warm torchlight halos
        alpha = sim.env.ambient_darkness_alpha()
        if alpha > 6:
            if self._night_overlay is None or self._night_overlay.get_size() != (camera.screen_w, camera.screen_h):
                self._night_overlay = pygame.Surface((camera.screen_w, camera.screen_h), pygame.SRCALPHA)
            tr, tg, tb = sim.env.ambient_tint_rgb()
            self._night_overlay.fill((tr, tg, tb, alpha))
            screen.blit(self._night_overlay, (0, 0))

            # Torch glow halos over visible player/enemy buildings
            if self._torch_surf is not None and sim.env.torch_intensity() > 0.1:
                for b in sim.buildings:
                    if b.is_alive and sim.fog.is_visible(int(b.x), int(b.y)):
                        sx, sy = camera.world_to_screen(b.x, b.y, 1.0)
                        if -90 <= sx <= camera.screen_w + 90 and -90 <= sy <= camera.screen_h + 90:
                            r = self._torch_surf.get_width() // 2
                            screen.blit(self._torch_surf, (int(sx - r), int(sy - r)), special_flags=pygame.BLEND_RGB_ADD)
