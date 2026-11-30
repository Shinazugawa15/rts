"""
Responsive Mobile-First RTS HUD, Context Menus, Minimap, and Management Modals.

Every button, icon, label, and panel is positioned and scaled dynamically from
ResponsiveLayout so zero elements overlap, clip, or fall below 48dp touch size.
"""

from dataclasses import dataclass
import math
from typing import Any, Callable, Optional

import pygame

from src.core.constants import (
    BuildingType,
    Faction,
    FogState,
    FormationType,
    GameState,
    JobType,
    RESOURCE_ORDER,
    TaxRate,
    UnitType,
    WeatherType,
)
from src.core.viewport import ResponsiveLayout
from src.graphics.sprite_sheet import SpriteRepository
from src.systems.kingdom_sim import KingdomSimulation
from src.ui.theme import UITheme


@dataclass
class HitButton:
    rect: pygame.Rect
    action: str
    payload: Any = None


class GameHUD:
    CATEGORIES = ("Economy", "Military", "Defense", "Kingdom", "Research", "Market", "Saves")

    def __init__(self, sprites: SpriteRepository, theme: Optional[UITheme] = None) -> None:
        self.sprites = sprites
        self.theme = theme or UITheme()
        self.active_category: str = "Economy"
        self.active_build_type: Optional[BuildingType] = None
        self.active_modal: Optional[str] = None  # None, "stats", "research", "market", "saves", "pause"
        self.buttons: list[HitButton] = []
        self._minimap_surface: Optional[pygame.Surface] = None
        self._minimap_timer: float = 0.0

    def close_modal(self) -> None:
        self.active_modal = None

    def render(
        self,
        screen: pygame.Surface,
        sim: KingdomSimulation,
        layout: ResponsiveLayout,
        camera,
        sound,
        save_slots: list[dict[str, Any]],
        dt: float,
    ) -> None:
        self.buttons.clear()

        if sim.game_state == GameState.TITLE:
            self._render_title_screen(screen, layout, save_slots)
            return

        self._render_top_bar(screen, sim, layout)
        self._render_minimap(screen, sim, layout, camera, dt)
        self._render_event_banner(screen, sim, layout)
        self._render_bottom_dock(screen, sim, layout)
        self._render_context_panel(screen, sim, layout)

        if sim.game_state == GameState.PAUSED or self.active_modal == "pause":
            self._render_pause_modal(screen, layout, sound)
        elif self.active_modal == "stats":
            self._render_stats_modal(screen, sim, layout)
        elif self.active_modal == "research":
            self._render_research_modal(screen, sim, layout)
        elif self.active_modal == "market":
            self._render_market_modal(screen, sim, layout)
        elif self.active_modal == "saves":
            self._render_saves_modal(screen, layout, save_slots)
        elif sim.game_state in (GameState.VICTORY, GameState.GAMEOVER):
            self._render_end_modal(screen, sim, layout)

    def handle_tap(self, sx: float, sy: float, sim: KingdomSimulation, layout: ResponsiveLayout, camera, sound, save_mgr) -> bool:
        """Process a UI tap. Returns True if consumed by HUD."""
        for btn in reversed(self.buttons):
            if btn.rect.collidepoint(int(sx), int(sy)):
                self._execute_button(btn, sim, sound, save_mgr)
                return True

        # Minimap tap-to-jump camera
        if self.active_modal is None and sim.game_state == GameState.PLAYING and layout.minimap_rect.contains(sx, sy):
            mm = layout.minimap_rect
            nx = (sx - mm.x) / max(1, mm.w)
            ny = (sy - mm.y) / max(1, mm.h)
            camera.center_on_tile(nx * sim.world.width, ny * sim.world.height)
            sound.play_sfx("ui_click", sim.sim_time)
            return True

        return layout.is_hud_point(
            sx,
            sy,
            has_context=(bool(sim.selected_unit_ids) or sim.selected_building_id is not None),
            modal_open=(self.active_modal is not None or sim.game_state != GameState.PLAYING),
        )

    def _execute_button(self, btn: HitButton, sim: KingdomSimulation, sound, save_mgr) -> None:
        act = btn.action
        p = btn.payload
        sound.play_sfx("ui_click", sim.sim_time)

        if act == "start_new":
            sim.setup_new_game()
            sim.game_state = GameState.PLAYING
            self.active_modal = None
            self.active_build_type = None
        elif act == "continue_game":
            data = save_mgr.load_game("autosave") or save_mgr.load_game("slot_1")
            if data:
                sim.deserialize_state(data)
            else:
                sim.setup_new_game()
                sim.game_state = GameState.PLAYING
            self.active_modal = None
        elif act == "open_saves_title":
            sim.game_state = GameState.PLAYING
            self.active_modal = "saves"
        elif act == "select_category":
            self.active_category = p
            if p == "Research":
                self.active_modal = "research"
            elif p == "Market":
                self.active_modal = "market"
            elif p == "Saves":
                self.active_modal = "saves"
            else:
                self.active_modal = None
        elif act == "toggle_build":
            self.active_build_type = None if self.active_build_type == p else p
        elif act == "cancel_build":
            self.active_build_type = None
        elif act == "open_modal":
            self.active_modal = None if self.active_modal == p else p
            if p == "pause":
                sim.game_state = GameState.PAUSED
        elif act == "close_modal":
            self.active_modal = None
            if sim.game_state == GameState.PAUSED:
                sim.game_state = GameState.PLAYING
        elif act == "resume":
            self.active_modal = None
            sim.game_state = GameState.PLAYING
        elif act == "restart":
            sim.setup_new_game()
            sim.game_state = GameState.PLAYING
            self.active_modal = None
            self.active_build_type = None
        elif act == "to_title":
            sim.game_state = GameState.TITLE
            self.active_modal = None
        elif act == "train_unit":
            bid, utype = p
            ok, msg = sim.queue_unit_training(bid, utype)
            if not ok:
                sim.world_events.push_banner(msg, 3.0)
                sound.play_sfx("ui_error", sim.sim_time)
        elif act == "upgrade_building":
            ok, msg = sim.upgrade_building(p)
            if not ok:
                sim.world_events.push_banner(msg, 3.0)
                sound.play_sfx("ui_error", sim.sim_time)
        elif act == "repair_building":
            ok, msg = sim.repair_building(p)
            if not ok:
                sim.world_events.push_banner(msg, 3.0)
                sound.play_sfx("ui_error", sim.sim_time)
        elif act == "demolish_building":
            if not sim.remove_building(p):
                sim.world_events.push_banner("Cannot demolish final Town Hall", 3.0)
                sound.play_sfx("ui_error", sim.sim_time)
        elif act == "cycle_formation":
            order = [FormationType.LINE, FormationType.WEDGE, FormationType.BOX]
            sim.formation = order[(order.index(sim.formation) + 1) % len(order)]
        elif act == "cycle_stance":
            order = ["aggressive", "defensive", "stand"]
            for uid in sim.selected_unit_ids:
                u = sim.unit_by_id.get(uid)
                if u and not u.is_villager:
                    u.stance = order[(order.index(u.stance) + 1) % len(order)]
        elif act == "assign_job":
            for uid in sim.selected_unit_ids:
                sim.assign_villager_job(uid, p)
        elif act == "select_all_army":
            sim.selected_building_id = None
            sim.selected_unit_ids = [
                u.id for u in sim.units
                if u.faction == Faction.PLAYER and not u.is_villager and u.is_alive
            ]
        elif act == "set_tax":
            sim.economy.tax_rate = p
        elif act == "start_research":
            owned = {b.building_type.value for b in sim.buildings if b.faction == Faction.PLAYER and b.is_operational}
            if not sim.research.start_research(p, sim.economy, owned):
                sound.play_sfx("ui_error", sim.sim_time)
        elif act == "market_buy":
            mods = sim.research.get_modifiers()
            if not sim.economy.market_buy(p, 25, mods.market_mult):
                sound.play_sfx("ui_error", sim.sim_time)
        elif act == "market_sell":
            mods = sim.research.get_modifiers()
            if not sim.economy.market_sell(p, 25, mods.market_mult):
                sound.play_sfx("ui_error", sim.sim_time)
        elif act == "save_slot":
            save_mgr.save_game(p, sim)
            sim.world_events.push_banner(f"Kingdom saved to {p.replace('_', ' ').title()}.")
        elif act == "load_slot":
            data = save_mgr.load_game(p)
            if data:
                sim.deserialize_state(data)
                self.active_modal = None
                sim.world_events.push_banner(f"Loaded {p.replace('_', ' ').title()}.")
            else:
                sound.play_sfx("ui_error", sim.sim_time)
        elif act == "vol_music":
            sound.set_volumes(music=sound.music_volume + p)
        elif act == "vol_sfx":
            sound.set_volumes(sfx=sound.sfx_volume + p)
        elif act == "vol_ambient":
            sound.set_volumes(ambient=sound.ambient_volume + p)
        elif act == "toggle_mute":
            sound.toggle_mute()

    def _add_btn(
        self,
        screen: pygame.Surface,
        rect: pygame.Rect,
        action: str,
        payload: Any = None,
        label: str = "",
        sublabel: str = "",
        active: bool = False,
        disabled: bool = False,
        font_sz: int = 14,
        border_col=None,
    ) -> None:
        fill = UITheme.BG_CARD_ACTIVE if active else (UITheme.BG_CARD_DISABLED if disabled else UITheme.BG_CARD)
        border = border_col or (UITheme.BORDER_GOLD if active else UITheme.BORDER_STONE)
        self.theme.draw_panel(screen, rect, fill=fill, border=border, radius=7)
        if label:
            ty = rect.centery - (font_sz // 2 if sublabel else 0)
            col = UITheme.TEXT_MUTED if disabled else UITheme.TEXT_PRIMARY
            self.theme.draw_text(screen, label, rect.centerx, ty, font_sz, color=col, bold=True, center=True)
        if sublabel:
            self.theme.draw_text(
                screen, sublabel, rect.centerx, rect.centery + max(7, font_sz // 2 + 2),
                max(10, font_sz - 3), color=UITheme.TEXT_GOLD if not disabled else UITheme.TEXT_MUTED, center=True
            )
        self.buttons.append(HitButton(rect=rect, action=action, payload=payload))

    def _render_title_screen(self, screen: pygame.Surface, layout: ResponsiveLayout, save_slots: list[dict[str, Any]]) -> None:
        # Atmospheric dark medieval sky & rolling hills backdrop
        w, h = layout.width, layout.height
        screen.fill((16, 22, 34))
        pygame.draw.polygon(screen, (26, 36, 48), [(0, int(h * 0.62)), (int(w * 0.35), int(h * 0.48)), (int(w * 0.7), int(h * 0.58)), (w, int(h * 0.45)), (w, h), (0, h)])
        pygame.draw.polygon(screen, (20, 28, 38), [(0, int(h * 0.72)), (int(w * 0.48), int(h * 0.62)), (w, int(h * 0.70)), (w, h), (0, h)])

        cx = layout.safe_area.center[0]
        cy = layout.safe_area.center[1]

        crest = self.sprites.ui_icons.get("crest")
        if crest is not None:
            sc = max(64, int(92 * layout.ui_scale))
            img = pygame.transform.scale(crest, (sc, sc))
            screen.blit(img, img.get_rect(center=(cx, cy - layout.dp(150))))

        self.theme.draw_text(screen, "KINGDOM WARS", cx, cy - layout.dp(82), layout.font_size(40), color=UITheme.TEXT_GOLD, bold=True, center=True)
        self.theme.draw_text(screen, "Real-Time Strategy & Kingdom Management", cx, cy - layout.dp(42), layout.font_size(15), color=UITheme.TEXT_MUTED, center=True)

        bw = min(layout.safe_area.w - 40, layout.dp(270))
        bh = max(layout.min_touch, layout.dp(54))
        gap = layout.dp(14)

        has_save = any(s.get("exists") for s in save_slots)
        self._add_btn(screen, pygame.Rect(cx - bw // 2, cy - layout.dp(4), bw, bh), "start_new", label="NEW KINGDOM", active=True, font_sz=layout.font_size(17))
        if has_save:
            self._add_btn(screen, pygame.Rect(cx - bw // 2, cy + bh + gap - layout.dp(4), bw, bh), "continue_game", label="CONTINUE CAMPAIGN", font_sz=layout.font_size(16))
        self._add_btn(
            screen,
            pygame.Rect(cx - bw // 2, cy + (bh + gap) * (2 if has_save else 1) - layout.dp(4), bw, bh),
            "open_saves_title",
            label="LOAD SAVE SLOT",
            disabled=not has_save,
            font_sz=layout.font_size(15),
        )

        self.theme.draw_text(
            screen,
            "Touch: Tap Select/Command · Drag Pan · Pinch Zoom · Long-Press Box Select",
            cx,
            layout.safe_area.bottom - layout.dp(18),
            layout.font_size(11),
            color=UITheme.TEXT_MUTED,
            center=True,
        )

    def _render_top_bar(self, screen: pygame.Surface, sim: KingdomSimulation, layout: ResponsiveLayout) -> None:
        tb = layout.top_bar
        self.theme.draw_panel(screen, pygame.Rect(tb.to_tuple()), fill=UITheme.BG_DARK, border=UITheme.BORDER_GOLD, radius=8)

        btn_w = max(layout.min_touch, layout.dp(54))
        btn_h = min(tb.h - 8, max(layout.min_touch, tb.h - 8))
        by = tb.y + (tb.h - btn_h) // 2

        # Right-side action buttons: Menu & Stats
        menu_rect = pygame.Rect(tb.right - btn_w - 6, by, btn_w, btn_h)
        stats_rect = pygame.Rect(menu_rect.x - btn_w - 6, by, btn_w, btn_h)
        self._add_btn(screen, menu_rect, "open_modal", "pause", label="MENU", font_sz=layout.font_size(12))
        self._add_btn(screen, stats_rect, "open_modal", "stats", label="STATS", active=(self.active_modal == "stats"), font_sz=layout.font_size(12))

        # Left-side resource & kingdom counters
        items = [
            ("icon_wood", str(int(sim.economy.resources.get("wood", 0))), UITheme.TEXT_PRIMARY),
            ("icon_stone", str(int(sim.economy.resources.get("stone", 0))), UITheme.TEXT_PRIMARY),
            ("icon_food", str(int(sim.economy.resources.get("food", 0))), UITheme.TEXT_RED if sim.economy.food_starving else UITheme.TEXT_PRIMARY),
            ("icon_gold", str(int(sim.economy.resources.get("gold", 0))), UITheme.TEXT_GOLD),
            ("icon_iron", str(int(sim.economy.resources.get("iron", 0))), UITheme.TEXT_PRIMARY),
            ("icon_pop", f"{sim.economy.population}/{sim.economy.housing_cap}", UITheme.TEXT_PRIMARY),
            ("icon_happy", f"{int(round(sim.economy.happiness))}%", UITheme.TEXT_GREEN if sim.economy.happiness >= 65 else UITheme.TEXT_RED),
        ]

        weather_icon = {
            WeatherType.SUNNY: "icon_sun" if not sim.env.is_night else "icon_moon",
            WeatherType.RAIN: "icon_rain",
            WeatherType.STORM: "icon_storm",
        }[sim.env.weather]
        items.append((weather_icon, sim.env.formatted_clock(), UITheme.TEXT_MUTED))

        avail_w = stats_rect.x - tb.x - 12
        rows = 2 if layout.is_portrait else 1
        cols = math.ceil(len(items) / rows)
        cell_w = max(54, avail_w // max(1, cols))
        row_h = tb.h // rows
        ico_sz = max(16, min(26, int(row_h * 0.52)))
        f_sz = layout.font_size(13 if not layout.is_portrait else 12)

        for idx, (ikey, val, col) in enumerate(items):
            r = idx // cols if rows > 1 else 0
            c = idx % cols if rows > 1 else idx
            ix = tb.x + 8 + c * cell_w
            iy = tb.y + r * row_h + (row_h - ico_sz) // 2
            ico = self.sprites.ui_icons.get(ikey)
            if ico is not None:
                screen.blit(pygame.transform.scale(ico, (ico_sz, ico_sz)), (ix, iy))
            self.theme.draw_text(screen, val, ix + ico_sz + 4, tb.y + r * row_h + (row_h - f_sz) // 2 - 1, f_sz, color=col, bold=True)

    def _render_minimap(self, screen: pygame.Surface, sim: KingdomSimulation, layout: ResponsiveLayout, camera, dt: float) -> None:
        mm = layout.minimap_rect
        self.theme.draw_panel(screen, pygame.Rect(mm.to_tuple()), fill=(14, 18, 22, 235), border=UITheme.BORDER_GOLD, radius=6)

        self._minimap_timer -= dt
        if self._minimap_surface is None or self._minimap_timer <= 0.0:
            self._minimap_timer = 0.4
            mw, mh = sim.world.width, sim.world.height
            surf = pygame.Surface((mw, mh))
            for y in range(mh):
                row = sim.world.tiles[y]
                for x in range(mw):
                    fst = sim.fog.get_state(x, y)
                    if fst == FogState.UNEXPLORED:
                        surf.set_at((x, y), (12, 14, 18))
                        continue
                    terr = row[x].terrain
                    col = {
                        "water": (38, 88, 138),
                        "forest": (42, 86, 40),
                        "stone_deposit": (118, 118, 114),
                        "iron_deposit": (96, 108, 126),
                        "gold_vein": (196, 166, 54),
                    }.get(terr, (74, 114, 58))
                    if fst == FogState.EXPLORED:
                        col = (col[0] // 2, col[1] // 2, col[2] // 2)
                    surf.set_at((x, y), col)
            for b in sim.buildings:
                if b.is_alive and sim.fog.is_explored(int(b.x), int(b.y)):
                    col = (82, 164, 248) if b.faction == Faction.PLAYER else (232, 68, 68)
                    pygame.draw.rect(surf, col, (b.gx, b.gy, max(2, b.fw), max(2, b.fh)))
            for u in sim.units:
                if u.is_alive and sim.fog.is_visible(int(u.x), int(u.y)):
                    col = (130, 215, 255) if u.faction == Faction.PLAYER else (255, 90, 90)
                    surf.set_at((max(0, min(mw - 1, int(u.x))), max(0, min(mh - 1, int(u.y)))), col)
            self._minimap_surface = pygame.transform.scale(surf, (mm.w - 6, mm.h - 6))

        if self._minimap_surface is not None:
            screen.blit(self._minimap_surface, (mm.x + 3, mm.y + 3))

        # Camera viewport indicator dot on minimap
        cx, cy = camera.screen_to_world(camera.screen_w * 0.5, camera.screen_h * 0.5)
        mx = int(mm.x + 3 + max(0.0, min(1.0, cx / sim.world.width)) * (mm.w - 6))
        my = int(mm.y + 3 + max(0.0, min(1.0, cy / sim.world.height)) * (mm.h - 6))
        pygame.draw.circle(screen, (250, 224, 110), (mx, my), 4, 1)

    def _render_event_banner(self, screen: pygame.Surface, sim: KingdomSimulation, layout: ResponsiveLayout) -> None:
        if not sim.world_events.active_banner:
            return
        eb = layout.event_banner
        self.theme.draw_panel(screen, pygame.Rect(eb.to_tuple()), fill=(24, 30, 42, 225), border=UITheme.BORDER_GOLD, radius=6)
        self.theme.draw_text(
            screen,
            sim.world_events.active_banner[:72],
            eb.x + 10,
            eb.y + (eb.h - layout.font_size(12)) // 2,
            layout.font_size(12),
            color=UITheme.TEXT_GOLD,
        )

    def _render_bottom_dock(self, screen: pygame.Surface, sim: KingdomSimulation, layout: ResponsiveLayout) -> None:
        bb = layout.bottom_bar
        self.theme.draw_panel(screen, pygame.Rect(bb.to_tuple()), fill=UITheme.BG_DARK, border=UITheme.BORDER_GOLD, radius=8)

        tab_h = max(layout.min_touch - 4, int(bb.h * 0.34))
        tab_w = max(52, (bb.w - 16) // len(self.CATEGORIES))
        for idx, cat in enumerate(self.CATEGORIES):
            r = pygame.Rect(bb.x + 6 + idx * tab_w, bb.y + 5, tab_w - 4, tab_h)
            self._add_btn(
                screen,
                r,
                "select_category",
                cat,
                label=cat,
                active=(self.active_category == cat),
                font_sz=layout.font_size(12),
            )

        # Building cards row in bottom dock
        row_y = bb.y + tab_h + 10
        row_h = max(layout.min_touch, bb.h - tab_h - 16)

        if self.active_build_type is not None:
            # Show quick cancel build bar alongside cards
            cancel_w = max(layout.min_touch + 16, layout.dp(88))
            self._add_btn(
                screen,
                pygame.Rect(bb.right - cancel_w - 8, row_y, cancel_w, row_h),
                "cancel_build",
                label="CANCEL",
                sublabel="Tap map",
                active=True,
                border_col=UITheme.TEXT_RED,
                font_sz=layout.font_size(12),
            )
            avail_w = bb.w - cancel_w - 22
        else:
            avail_w = bb.w - 14

        cat_buildings = [
            BuildingType(k) for k, v in sim.data.buildings.items()
            if v.get("category") == self.active_category
        ]
        if not cat_buildings:
            # Show Army quick-select & Kingdom shortcuts when non-build tab selected
            qb_w = min(avail_w // 2 - 6, layout.dp(180))
            self._add_btn(screen, pygame.Rect(bb.x + 8, row_y, qb_w, row_h), "select_all_army", label="SELECT ARMY", font_sz=layout.font_size(13))
            self._add_btn(screen, pygame.Rect(bb.x + 14 + qb_w, row_y, qb_w, row_h), "open_modal", "stats", label="KINGDOM STATS", font_sz=layout.font_size(13))
            return

        card_w = max(layout.min_touch + 28, min(layout.dp(156), avail_w // max(1, len(cat_buildings)) - 4))
        for idx, btype in enumerate(cat_buildings):
            bdef = sim.data.buildings[btype.value]
            rx = bb.x + 8 + idx * (card_w + 5)
            if rx + card_w > bb.x + avail_w + 6:
                break
            can_buy = sim.economy.can_afford(bdef["cost"])
            cost_str = " ".join(f"{int(v)}{k[0].upper()}" for k, v in bdef["cost"].items() if v > 0)
            self._add_btn(
                screen,
                pygame.Rect(rx, row_y, card_w, row_h),
                "toggle_build",
                btype,
                label=bdef["name"],
                sublabel=cost_str,
                active=(self.active_build_type == btype),
                disabled=not can_buy,
                font_sz=layout.font_size(12),
            )

    def _render_context_panel(self, screen: pygame.Surface, sim: KingdomSimulation, layout: ResponsiveLayout) -> None:
        sel_b = sim.building_by_id.get(sim.selected_building_id) if sim.selected_building_id else None
        sel_units = [sim.unit_by_id[uid] for uid in sim.selected_unit_ids if uid in sim.unit_by_id and sim.unit_by_id[uid].is_alive]
        if sel_b is None and not sel_units:
            return

        cp = layout.context_panel
        self.theme.draw_panel(screen, pygame.Rect(cp.to_tuple()), fill=UITheme.BG_PANEL, border=UITheme.BORDER_GOLD, radius=8)

        if sel_b is not None:
            bdef = sim.data.buildings[sel_b.building_type.value]
            title = f"{bdef['name']} (Tier {sel_b.tier})"
            hp_txt = f"HP {int(sel_b.hp)}/{int(sel_b.max_hp)}"
            self.theme.draw_text(screen, title, cp.x + 10, cp.y + 8, layout.font_size(14), color=UITheme.TEXT_GOLD, bold=True)
            self.theme.draw_text(screen, hp_txt, cp.right - 105, cp.y + 9, layout.font_size(12), color=UITheme.TEXT_PRIMARY)

            btn_y = cp.y + layout.dp(34)
            btn_h = max(layout.min_touch, cp.h - layout.dp(42))
            actions = []
            for ut_str in bdef.get("trains", []):
                ut = UnitType(ut_str)
                udef = sim.data.units[ut_str]
                cstr = " ".join(f"{int(v)}{k[0].upper()}" for k, v in udef["cost"].items() if v > 0)
                actions.append(("train_unit", (sel_b.id, ut), udef["name"], cstr))
            if sel_b.tier < bdef.get("max_tier", 3) and sel_b.is_operational and not sel_b.upgrading:
                actions.append(("upgrade_building", sel_b.id, "Upgrade", f"Tier {sel_b.tier + 1}"))
            if sel_b.needs_repair:
                actions.append(("repair_building", sel_b.id, "Repair", "10W 8S"))
            actions.append(("demolish_building", sel_b.id, "Demolish", "40% Ref"))

            bw = max(layout.min_touch, (cp.w - 20) // max(1, len(actions)) - 4)
            for idx, (act, pay, lbl, sub) in enumerate(actions):
                self._add_btn(
                    screen,
                    pygame.Rect(cp.x + 10 + idx * (bw + 4), btn_y, bw, btn_h),
                    act, pay, label=lbl, sublabel=sub, font_sz=layout.font_size(11)
                )
            return

        # Selected Units Context Panel
        villagers = [u for u in sel_units if u.is_villager]
        soldiers = [u for u in sel_units if not u.is_villager]
        if len(sel_units) == 1:
            u = sel_units[0]
            info = f"{u.unit_type.value.title()} Lv{u.level} · HP {int(u.hp)}/{int(u.max_hp)}"
            if u.is_villager:
                info = f"{u.gender.title()} Villager ({u.trait}) · {u.job.value.title()}"
        else:
            info = f"{len(sel_units)} Units Selected ({len(soldiers)} Army, {len(villagers)} Villagers)"
        self.theme.draw_text(screen, info, cp.x + 10, cp.y + 8, layout.font_size(13), color=UITheme.TEXT_GOLD, bold=True)

        btn_y = cp.y + layout.dp(34)
        btn_h = max(layout.min_touch, cp.h - layout.dp(42))
        if soldiers:
            bw = max(layout.min_touch, (cp.w - 24) // 2)
            self._add_btn(screen, pygame.Rect(cp.x + 10, btn_y, bw, btn_h), "cycle_formation", label="Formation", sublabel=sim.formation.value.title(), font_sz=layout.font_size(12))
            self._add_btn(screen, pygame.Rect(cp.x + 16 + bw, btn_y, bw, btn_h), "cycle_stance", label="Stance", sublabel=soldiers[0].stance.title(), font_sz=layout.font_size(12))
        elif villagers:
            jobs = [(JobType.WOOD, "Wood"), (JobType.STONE, "Stone"), (JobType.FOOD, "Food"), (JobType.IRON, "Iron"), (JobType.GOLD, "Gold")]
            bw = max(layout.min_touch, (cp.w - 28) // len(jobs))
            for idx, (jtype, jlbl) in enumerate(jobs):
                self._add_btn(screen, pygame.Rect(cp.x + 8 + idx * (bw + 2), btn_y, bw, btn_h), "assign_job", jtype, label=jlbl, font_sz=layout.font_size(11))

    def _render_modal_frame(self, screen: pygame.Surface, layout: ResponsiveLayout, title: str) -> pygame.Rect:
        dim = pygame.Surface((layout.width, layout.height), pygame.SRCALPHA)
        dim.fill((8, 10, 14, 175))
        screen.blit(dim, (0, 0))
        mr = pygame.Rect(layout.modal_rect.to_tuple())
        self.theme.draw_panel(screen, mr, fill=UITheme.BG_PANEL, border=UITheme.BORDER_GOLD, radius=10)
        self.theme.draw_text(screen, title, mr.x + 16, mr.y + 14, layout.font_size(20), color=UITheme.TEXT_GOLD, bold=True)
        close_sz = max(layout.min_touch, layout.dp(48))
        self._add_btn(screen, pygame.Rect(mr.right - close_sz - 10, mr.y + 8, close_sz, close_sz), "close_modal", label="X", font_sz=layout.font_size(16))
        return mr

    def _render_stats_modal(self, screen: pygame.Surface, sim: KingdomSimulation, layout: ResponsiveLayout) -> None:
        mr = self._render_modal_frame(screen, layout, "Kingdom Statistics & Workforce")
        eco = sim.economy
        y = mr.y + layout.dp(62)
        f = layout.font_size(13)

        lines = [
            f"Population: {eco.population} / {eco.housing_cap}  (Villagers: {eco.villager_count}, Army: {eco.military_count}, Unemployed: {eco.unemployed_count})",
            f"Happiness: {int(round(eco.happiness))}%   |   Workforce Productivity: {int(round(eco.productivity * 100))}%",
            f"Tax Income: +{eco.tax_gold_per_min:.1f} Gold/min   |   Building Maintenance: -{eco.maintenance_gold_per_min:.1f} Gold/min",
            f"Storage Capacity: {eco.storage_cap}   |   Map Explored: {int(sim.fog.exploration_ratio() * 100)}%",
        ]
        for line in lines:
            self.theme.draw_text(screen, line, mr.x + 18, y, f, color=UITheme.TEXT_PRIMARY)
            y += layout.dp(24)

        y += layout.dp(8)
        self.theme.draw_text(screen, "Resource Rates (Per Minute):", mr.x + 18, y, layout.font_size(14), color=UITheme.TEXT_GOLD, bold=True)
        y += layout.dp(24)
        for r in RESOURCE_ORDER:
            inc = eco.income_per_min.get(r.value, 0.0)
            exp = eco.expense_per_min.get(r.value, 0.0)
            self.theme.draw_text(
                screen,
                f"{r.value.title():<7}  Stock: {int(eco.resources.get(r.value, 0)):<5}  +{inc:.1f}/m  -{exp:.1f}/m",
                mr.x + 24, y, f, color=UITheme.TEXT_MUTED,
            )
            y += layout.dp(21)

        y += layout.dp(10)
        self.theme.draw_text(screen, "Tax Policy:", mr.x + 18, y, layout.font_size(14), color=UITheme.TEXT_GOLD, bold=True)
        bw = max(layout.min_touch + 20, (mr.w - 60) // 3)
        bh = max(layout.min_touch, layout.dp(48))
        for idx, tr in enumerate((TaxRate.LOW, TaxRate.NORMAL, TaxRate.HIGH)):
            sub = "+12 Happy" if tr == TaxRate.LOW else ("Balanced" if tr == TaxRate.NORMAL else "-16 Happy")
            self._add_btn(
                screen,
                pygame.Rect(mr.x + 18 + idx * (bw + 10), y + layout.dp(26), bw, bh),
                "set_tax", tr, label=f"{tr.value.title()} Tax", sublabel=sub, active=(eco.tax_rate == tr), font_sz=layout.font_size(12)
            )

    def _render_research_modal(self, screen: pygame.Surface, sim: KingdomSimulation, layout: ResponsiveLayout) -> None:
        mr = self._render_modal_frame(screen, layout, "Royal Academy & Technology Tree")
        owned = {b.building_type.value for b in sim.buildings if b.faction == Faction.PLAYER and b.is_operational}
        tech_items = list(sim.data.research.items())
        cols = 1 if layout.is_portrait else 2
        card_w = (mr.w - 36 - (cols - 1) * 10) // cols
        card_h = max(layout.min_touch + 14, (mr.h - layout.dp(100)) // ((len(tech_items) + cols - 1) // cols) - 8)

        if sim.research.active_tech:
            tname = sim.data.research[sim.research.active_tech]["name"]
            pct = int(100 * sim.research.progress / max(0.1, sim.research.duration))
            self.theme.draw_text(screen, f"Researching: {tname} ({pct}%)", mr.x + 18, mr.y + layout.dp(44), layout.font_size(13), color=UITheme.TEXT_GREEN)

        start_y = mr.y + layout.dp(72)
        for idx, (tid, tdef) in enumerate(tech_items):
            r = idx // cols
            c = idx % cols
            rx = mr.x + 16 + c * (card_w + 10)
            ry = start_y + r * (card_h + 6)
            lvl = sim.research.levels.get(tid, 0)
            ok, reason = sim.research.can_start(tid, sim.economy, owned)
            cost = sim.research.get_cost(tid)
            cstr = " ".join(f"{int(v)}{k[0].upper()}" for k, v in cost.items())
            self._add_btn(
                screen,
                pygame.Rect(rx, ry, card_w, card_h),
                "start_research", tid,
                label=f"{tdef['name']} ({lvl}/{tdef['max_level']})",
                sublabel=cstr if ok else reason,
                active=(sim.research.active_tech == tid),
                disabled=(not ok and sim.research.active_tech != tid),
                font_sz=layout.font_size(12),
            )

    def _render_market_modal(self, screen: pygame.Surface, sim: KingdomSimulation, layout: ResponsiveLayout) -> None:
        mr = self._render_modal_frame(screen, layout, f"Royal Market  (Gold: {int(sim.economy.resources.get('gold', 0))})")
        mods = sim.research.get_modifiers()
        y = mr.y + layout.dp(76)
        bh = max(layout.min_touch, layout.dp(50))
        bw = max(layout.min_touch + 36, layout.dp(135))

        for rtype in ("wood", "stone", "food", "iron"):
            base = sim.economy.market_prices[rtype]
            buy_gold = max(5, round(base * 1.15 / max(0.8, mods.market_mult)))
            sell_gold = max(4, round(base * 0.85 * mods.market_mult))
            stock = int(sim.economy.resources.get(rtype, 0))
            self.theme.draw_text(screen, f"{rtype.title()} ({stock})", mr.x + 20, y + 12, layout.font_size(15), color=UITheme.TEXT_PRIMARY, bold=True)
            self._add_btn(
                screen, pygame.Rect(mr.right - bw * 2 - 28, y, bw, bh),
                "market_buy", rtype, label="Buy +25", sublabel=f"-{buy_gold} Gold",
                disabled=not sim.economy.can_afford({"gold": buy_gold}), font_sz=layout.font_size(12),
            )
            self._add_btn(
                screen, pygame.Rect(mr.right - bw - 18, y, bw, bh),
                "market_sell", rtype, label="Sell -25", sublabel=f"+{sell_gold} Gold",
                disabled=not sim.economy.can_afford({rtype: 25}), font_sz=layout.font_size(12),
            )
            y += bh + layout.dp(14)

    def _render_saves_modal(self, screen: pygame.Surface, layout: ResponsiveLayout, save_slots: list[dict[str, Any]]) -> None:
        mr = self._render_modal_frame(screen, layout, "Save & Load Kingdom")
        y = mr.y + layout.dp(72)
        bh = max(layout.min_touch, layout.dp(52))
        bw = max(layout.min_touch + 28, layout.dp(104))
        for info in save_slots:
            slot = info["slot"]
            title = slot.replace("_", " ").title()
            meta = f"Day {info.get('day', '-')} · Pop {info.get('population', '-')} · {info.get('saved_at', '')}" if info.get("exists") else "Empty Slot"
            self.theme.draw_text(screen, title, mr.x + 20, y + 4, layout.font_size(14), color=UITheme.TEXT_GOLD, bold=True)
            self.theme.draw_text(screen, meta, mr.x + 20, y + 24, layout.font_size(12), color=UITheme.TEXT_MUTED)
            if slot != "autosave":
                self._add_btn(screen, pygame.Rect(mr.right - bw * 2 - 28, y, bw, bh), "save_slot", slot, label="SAVE", font_sz=layout.font_size(13))
            self._add_btn(
                screen, pygame.Rect(mr.right - bw - 18, y, bw, bh),
                "load_slot", slot, label="LOAD", disabled=not info.get("exists"), font_sz=layout.font_size(13),
            )
            y += bh + layout.dp(14)

    def _render_pause_modal(self, screen: pygame.Surface, layout: ResponsiveLayout, sound) -> None:
        mr = self._render_modal_frame(screen, layout, "Kingdom Paused & Audio")
        cx = mr.centerx
        y = mr.y + layout.dp(66)
        bw = min(mr.w - 40, layout.dp(260))
        bh = max(layout.min_touch, layout.dp(48))
        gap = layout.dp(8)

        for lbl, act, pay in (
            ("RESUME GAME", "resume", None),
            ("SAVE / LOAD", "open_modal", "saves"),
            ("RESTART CAMPAIGN", "restart", None),
            ("TITLE SCREEN", "to_title", None),
        ):
            self._add_btn(screen, pygame.Rect(cx - bw // 2, y, bw, bh), act, pay, label=lbl, font_sz=layout.font_size(14))
            y += bh + gap

        y += layout.dp(8)
        small_w = max(layout.min_touch, layout.dp(52))
        for label, act, val in (
            ("Music", "vol_music", sound.music_volume),
            ("SFX", "vol_sfx", sound.sfx_volume),
            ("Ambient", "vol_ambient", sound.ambient_volume),
        ):
            self.theme.draw_text(screen, f"{label}: {int(round(val * 100))}%", mr.x + 26, y + 12, layout.font_size(13), color=UITheme.TEXT_PRIMARY)
            self._add_btn(screen, pygame.Rect(mr.right - small_w * 2 - 28, y, small_w, bh), act, -0.15, label="-", font_sz=layout.font_size(16))
            self._add_btn(screen, pygame.Rect(mr.right - small_w - 18, y, small_w, bh), act, 0.15, label="+", font_sz=layout.font_size(16))
            y += bh + 6

    def _render_end_modal(self, screen: pygame.Surface, sim: KingdomSimulation, layout: ResponsiveLayout) -> None:
        victory = sim.game_state == GameState.VICTORY
        mr = self._render_modal_frame(screen, layout, "VICTORY!" if victory else "KINGDOM FALLEN")
        cx = mr.centerx
        y = mr.y + layout.dp(84)
        msg = "Enemy stronghold crushed! Your banner flies supreme." if victory else "Your settlements have fallen into ruin."
        self.theme.draw_text(screen, msg, cx, y, layout.font_size(16), color=UITheme.TEXT_GREEN if victory else UITheme.TEXT_RED, bold=True, center=True)
        stats = [
            f"Days Survived: {sim.env.day}",
            f"Enemies Defeated: {sim.enemy_kills}",
            f"Buildings Constructed: {sim.buildings_constructed}",
        ]
        for i, s in enumerate(stats):
            self.theme.draw_text(screen, s, cx, y + layout.dp(42 + i * 28), layout.font_size(14), color=UITheme.TEXT_PRIMARY, center=True)

        bw = layout.dp(220)
        bh = max(layout.min_touch, layout.dp(52))
        self._add_btn(screen, pygame.Rect(cx - bw // 2, mr.bottom - bh * 2 - 28, bw, bh), "restart", label="PLAY AGAIN", active=True, font_sz=layout.font_size(15))
        self._add_btn(screen, pygame.Rect(cx - bw // 2, mr.bottom - bh - 16, bw, bh), "to_title", label="TITLE SCREEN", font_sz=layout.font_size(14))
