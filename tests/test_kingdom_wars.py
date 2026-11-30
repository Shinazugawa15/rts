"""Comprehensive unit & integration tests for Kingdom Wars."""

import os
import sys
import tempfile
import types
import unittest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from src.core.constants import (
    AnimState,
    BuildingType,
    Faction,
    FogState,
    FormationType,
    GameState,
    JobType,
    TaxRate,
    UnitType,
    WeatherType,
)
from src.core.data_loader import GameData, get_asset_path
from src.core.viewport import ResponsiveLayout
from src.storage.save_manager import SaveManager
from src.systems.combat import compute_formation_positions
from src.systems.kingdom_sim import KingdomSimulation
from src.world.pathfinding import find_path


def _install_pygame_stub():
    """Install a lightweight headless pygame stub to exercise main/renderer/HUD without a display server."""
    pg = types.ModuleType("pygame")
    pg.SRCALPHA = 1
    pg.FULLSCREEN = 2
    pg.DOUBLEBUF = 4
    pg.RESIZABLE = 8
    pg.BLEND_RGB_ADD = 16
    pg.QUIT = 256
    pg.KEYDOWN = 768
    pg.VIDEORESIZE = 32779
    pg.WINDOWSIZECHANGED = 32780
    pg.FINGERDOWN = 1792
    pg.FINGERUP = 1793
    pg.FINGERMOTION = 1794
    pg.MOUSEWHEEL = 1027
    pg.MOUSEBUTTONDOWN = 1025
    pg.MOUSEBUTTONUP = 1026
    pg.MOUSEMOTION = 1024
    pg.K_ESCAPE = 27
    pg.K_RETURN = 13
    pg.K_SPACE = 32
    pg.K_a = 97
    pg.K_d = 100
    pg.K_w = 119
    pg.K_s = 115
    pg.K_m = 109
    pg.K_k = 107
    pg.K_r = 114
    pg.K_LEFT = 1073741904
    pg.K_RIGHT = 1073741903
    pg.K_UP = 1073741906
    pg.K_DOWN = 1073741905

    class Rect:
        def __init__(self, x, y=0, w=0, h=0):
            if isinstance(x, (tuple, list)):
                self.x, self.y, self.w, self.h = int(x[0]), int(x[1]), int(x[2]), int(x[3])
            else:
                self.x, self.y, self.w, self.h = int(x), int(y), int(w), int(h)

        @property
        def width(self): return self.w
        @property
        def height(self): return self.h
        @property
        def right(self): return self.x + self.w
        @property
        def bottom(self): return self.y + self.h
        @property
        def top(self): return self.y
        @property
        def centerx(self): return self.x + self.w // 2
        @property
        def centery(self): return self.y + self.h // 2
        @property
        def center(self): return (self.centerx, self.centery)
        @property
        def topleft(self): return (self.x, self.y)
        def collidepoint(self, px, py): return self.x <= px <= self.right and self.y <= py <= self.bottom

    class Surface:
        def __init__(self, size, flags=0):
            self._w, self._h = int(size[0]), int(size[1])
        def get_size(self): return (self._w, self._h)
        def get_width(self): return self._w
        def get_height(self): return self._h
        def convert_alpha(self): return self
        def copy(self): return Surface((self._w, self._h))
        def subsurface(self, rect): return Surface((rect.w, rect.h))
        def fill(self, color): pass
        def blit(self, surf, dest, special_flags=0): pass
        def set_at(self, pos, col): pass
        def get_rect(self, **kwargs):
            r = Rect(0, 0, self._w, self._h)
            if "center" in kwargs:
                cx, cy = kwargs["center"]
                r.x, r.y = int(cx - r.w // 2), int(cy - r.h // 2)
            elif "topleft" in kwargs:
                r.x, r.y = int(kwargs["topleft"][0]), int(kwargs["topleft"][1])
            elif "midbottom" in kwargs:
                mx, my = kwargs["midbottom"]
                r.x, r.y = int(mx - r.w // 2), int(my - r.h)
            elif "midtop" in kwargs:
                mx, my = kwargs["midtop"]
                r.x, r.y = int(mx - r.w // 2), int(my)
            return r

    class DummyFont:
        def render(self, text, aa, color):
            return Surface((max(10, len(text) * 8), 16))

    pg.Rect = Rect
    pg.Surface = Surface
    pg.init = lambda: (6, 0)
    pg.quit = lambda: None
    pg.display = types.SimpleNamespace(
        Info=lambda: types.SimpleNamespace(current_w=1080, current_h=2400),
        set_mode=lambda size, flags=0: Surface(size),
        set_caption=lambda title: None,
        flip=lambda: None,
    )
    pg.image = types.SimpleNamespace(load=lambda path: Surface((144, 144)))
    pg.transform = types.SimpleNamespace(scale=lambda surf, size: Surface(size))
    pg.draw = types.SimpleNamespace(
        rect=lambda *a, **k: None,
        circle=lambda *a, **k: None,
        ellipse=lambda *a, **k: None,
        polygon=lambda *a, **k: None,
        line=lambda *a, **k: None,
    )
    pg.font = types.SimpleNamespace(SysFont=lambda name, size, bold=False: DummyFont(), Font=DummyFont)
    pg.event = types.SimpleNamespace(get=lambda: [], Event=lambda t, **kw: types.SimpleNamespace(type=t, **kw))
    pg.key = types.SimpleNamespace(get_pressed=lambda: _ZeroKeys())
    pg.mouse = types.SimpleNamespace(get_pos=lambda: (540, 1200))
    pg.mixer = types.SimpleNamespace(
        get_init=lambda: True,
        init=lambda **kw: None,
        set_num_channels=lambda n: None,
        Channel=object,
        Sound=lambda p: types.SimpleNamespace(set_volume=lambda v: None, play=lambda loops=0: types.SimpleNamespace(get_busy=lambda: False, set_volume=lambda v: None, stop=lambda: None)),
        music=types.SimpleNamespace(load=lambda p: None, set_volume=lambda v: None, play=lambda l=0: None),
    )
    sys.modules["pygame"] = pg
    return pg


class _ZeroKeys:
    def __getitem__(self, idx):
        return 0


class TestKingdomWars(unittest.TestCase):
    def test_data_and_assets_integrity(self):
        data = GameData()
        self.assertEqual(len(data.buildings), 12)
        self.assertEqual(len(data.units), 5)
        self.assertEqual(len(data.research), 8)

        # Verify generated PNGs and WAVs exist on disk and are valid
        manifest_path = get_asset_path("sprites", "manifest.json")
        self.assertTrue(os.path.exists(manifest_path))
        crest_path = get_asset_path("ui", "crest.png")
        with open(crest_path, "rb") as f:
            self.assertEqual(f.read(8), b"\x89PNG\r\n\x1a\n")
        music_path = get_asset_path("audio", "music_peace.wav")
        with open(music_path, "rb") as f:
            self.assertEqual(f.read(4), b"RIFF")

    def test_responsive_layouts_all_android_resolutions(self):
        resolutions = [
            (720, 1280),
            (1080, 1920),
            (1080, 2400),
            (1440, 3200),
            (2048, 1536),
            (1768, 2208),
            (2560, 1080),
        ]
        for w, h in resolutions:
            layout = ResponsiveLayout(w, h)
            self.assertGreaterEqual(layout.min_touch, 48)
            sa = layout.safe_area
            for box in (layout.top_bar, layout.bottom_bar, layout.minimap_rect, layout.context_panel, layout.modal_rect):
                self.assertGreaterEqual(box.x, sa.x, f"Clipped left at {w}x{h}")
                self.assertLessEqual(box.right, sa.right, f"Clipped right at {w}x{h}")
                self.assertGreaterEqual(box.y, sa.y, f"Clipped top at {w}x{h}")
                self.assertLessEqual(box.bottom, sa.bottom, f"Clipped bottom at {w}x{h}")
            # Top bar and bottom bar never overlap
            self.assertLess(layout.top_bar.bottom, layout.bottom_bar.y)
            self.assertLess(layout.top_bar.bottom, layout.minimap_rect.y)
            self.assertLess(layout.context_panel.bottom, layout.bottom_bar.y)

    def test_pathfinding_avoids_obstacles(self):
        sim = KingdomSimulation()
        px, py = sim.world.player_spawn
        path = find_path(sim.world, (px, py + 4), (px + 8, py + 4))
        self.assertGreater(len(path), 0)
        for tx, ty in path:
            self.assertTrue(sim.world.is_walkable(tx, ty))

    def test_building_lifecycle_and_villager_unemployment(self):
        sim = KingdomSimulation()
        sim.game_state = GameState.PLAYING
        px, py = sim.world.player_spawn
        ok, _ = sim.place_player_building(BuildingType.LUMBER_CAMP, px - 5, py - 4)
        self.assertTrue(ok)
        camp = sim.buildings[-1]
        self.assertTrue(camp.under_construction)

        # Simulate construction completion
        for _ in range(120):
            sim.update(0.25)
        self.assertFalse(camp.under_construction)
        self.assertTrue(camp.is_operational)

        # Upgrade building Tier 1 -> 2
        sim.economy.resources.update({"wood": 500, "stone": 500, "gold": 500})
        up_ok, _ = sim.upgrade_building(camp.id)
        self.assertTrue(up_ok)
        for _ in range(100):
            sim.update(0.25)
        self.assertEqual(camp.tier, 2)

        # Damage and repair
        camp.take_damage(100.0)
        self.assertTrue(camp.needs_repair)
        rep_ok, _ = sim.repair_building(camp.id)
        self.assertTrue(rep_ok)

        # Remove building -> workers unassigned to IDLE
        worker_ids = list(camp.assigned_worker_ids)
        self.assertTrue(sim.remove_building(camp.id))
        for wid in worker_ids:
            u = sim.unit_by_id.get(wid)
            if u:
                self.assertEqual(u.job, JobType.IDLE)

    def test_day_night_villager_sleep_and_weather(self):
        sim = KingdomSimulation()
        sim.game_state = GameState.PLAYING
        sim.env.time_of_day = 21.0  # Nighttime
        for _ in range(40):
            sim.update(0.25)
        sleeping_villagers = [u for u in sim.units if u.is_villager and u.sleeping]
        self.assertGreater(len(sleeping_villagers), 0)
        self.assertEqual(sleeping_villagers[0].anim_state, AnimState.SLEEP)

        sim.env.weather = WeatherType.STORM
        self.assertLess(sim.env.gather_speed_multiplier(), 1.0)
        self.assertLess(sim.env.move_speed_multiplier(), 1.0)
        self.assertLess(sim.env.visibility_multiplier(), 1.0)

    def test_economy_market_tax_and_research(self):
        sim = KingdomSimulation()
        sim.game_state = GameState.PLAYING
        sim.economy.resources["gold"] = 500.0
        before_wood = sim.economy.resources["wood"]
        self.assertTrue(sim.economy.market_buy("wood", 25))
        self.assertEqual(sim.economy.resources["wood"], before_wood + 25)
        self.assertTrue(sim.economy.market_sell("wood", 25))

        sim.economy.tax_rate = TaxRate.HIGH
        for _ in range(20):
            sim.update(0.25)
        self.assertGreater(sim.economy.tax_gold_per_min, 0.0)

        # Start and complete Faster Construction research
        owned = {b.building_type.value for b in sim.buildings if b.faction == Faction.PLAYER and b.is_operational}
        self.assertTrue(sim.research.start_research("faster_construction", sim.economy, owned))
        for _ in range(80):
            sim.update(0.25)
        self.assertEqual(sim.research.levels["faster_construction"], 1)
        self.assertGreater(sim.research.get_modifiers().build_speed_mult, 1.0)

    def test_military_formations_combat_and_ai(self):
        sim = KingdomSimulation()
        sim.game_state = GameState.PLAYING
        slots = compute_formation_positions(20.0, 20.0, 6, FormationType.WEDGE)
        self.assertEqual(len(slots), 6)

        # Spawn enemy near player soldiers and verify real-time combat resolves damage/XP
        px, py = sim.world.player_spawn
        enemy = sim.spawn_unit(UnitType.SWORDSMAN, Faction.ENEMY, px + 3.0, py + 3.0)
        init_hp = enemy.hp
        for _ in range(30):
            sim.update(0.2)
        self.assertLess(enemy.hp, init_hp)

    def test_save_and_load_roundtrip(self):
        sim = KingdomSimulation()
        sim.game_state = GameState.PLAYING
        sim.economy.resources["gold"] = 777.0
        sim.env.day = 4
        with tempfile.TemporaryDirectory() as tmpdir:
            mgr = SaveManager(tmpdir)
            mgr.save_game("slot_1", sim)
            slots = mgr.list_slots()
            self.assertTrue(any(s["slot"] == "slot_1" and s["exists"] for s in slots))

            loaded = mgr.load_game("slot_1")
            sim2 = KingdomSimulation()
            sim2.deserialize_state(loaded)
            self.assertEqual(int(sim2.economy.resources["gold"]), 777)
            self.assertEqual(sim2.env.day, 4)

    def test_headless_app_loop_and_touch_gestures(self):
        pg = _install_pygame_stub()
        import importlib
        import main as kw_main
        importlib.reload(kw_main)

        screen = pg.display.set_mode((1080, 2400))
        app = kw_main.KingdomWarsApp(screen)
        app.step(1 / 60.0)
        # Transition from Title -> Playing via Space key
        app.input.handle_event(
            types.SimpleNamespace(type=pg.KEYDOWN, key=pg.K_SPACE),
            app.sim, app.layout, app.camera, app.hud, app.sound, app.save_mgr,
        )
        self.assertEqual(app.sim.game_state, GameState.PLAYING)

        # Simulate touch tap, camera drag, pinch zoom, and 30 game frames
        app.input.handle_event(types.SimpleNamespace(type=pg.FINGERDOWN, finger_id=1, x=0.5, y=0.5), app.sim, app.layout, app.camera, app.hud, app.sound, app.save_mgr)
        app.input.handle_event(types.SimpleNamespace(type=pg.FINGERDOWN, finger_id=2, x=0.6, y=0.6), app.sim, app.layout, app.camera, app.hud, app.sound, app.save_mgr)
        app.input.handle_event(types.SimpleNamespace(type=pg.FINGERMOTION, finger_id=2, x=0.7, y=0.7), app.sim, app.layout, app.camera, app.hud, app.sound, app.save_mgr)
        app.input.handle_event(types.SimpleNamespace(type=pg.FINGERUP, finger_id=2, x=0.7, y=0.7), app.sim, app.layout, app.camera, app.hud, app.sound, app.save_mgr)
        app.input.handle_event(types.SimpleNamespace(type=pg.FINGERUP, finger_id=1, x=0.5, y=0.5), app.sim, app.layout, app.camera, app.hud, app.sound, app.save_mgr)

        for _ in range(30):
            app.step(1 / 60.0)

        # Render all HUD modals and context panels cleanly
        app.sim.selected_building_id = app.sim.buildings[0].id
        app.step(1 / 60.0)
        app.sim.selected_building_id = None
        app.sim.selected_unit_ids = [app.sim.units[0].id]
        app.step(1 / 60.0)

        for modal in ("stats", "research", "market", "saves", "pause"):
            app.hud.active_modal = modal
            app.step(1 / 60.0)
        app.hud.active_modal = None
        app.sim.game_state = GameState.VICTORY
        app.step(1 / 60.0)

        # Test dynamic resize to tablet & ultrawide
        app.handle_resize(2048, 1536)
        app.step(1 / 60.0)
        app.handle_resize(2560, 1080)
        app.step(1 / 60.0)


if __name__ == "__main__":
    unittest.main()
