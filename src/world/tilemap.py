"""
Procedural Isometric World Generator & Tile Map.

Generates rich medieval terrain with elevation, rivers & bridges/shallows,
clustered resource zones (forests, stone, iron, gold, fertile fields), and
discoverable ancient landmarks.
"""

from dataclasses import dataclass, field
import math
import random
from typing import Optional

from src.core.constants import DEFAULT_MAP_HEIGHT, DEFAULT_MAP_WIDTH


@dataclass
class Tile:
    x: int
    y: int
    terrain: str = "grass"
    elevation: int = 0  # 0..3
    resource_type: Optional[str] = None
    resource_amount: int = 0
    discoverable_id: Optional[str] = None
    discovered: bool = False
    walkable: bool = True
    buildable: bool = True
    occupied_building_id: Optional[int] = None


def _hash2(ix: int, iy: int, seed: int) -> float:
    n = ix * 374761393 + iy * 668265263 + seed * 1442695041
    n = (n ^ (n >> 13)) * 1274126177
    return ((n ^ (n >> 16)) & 0x7FFFFFFF) / 2147483647.0


def _value_noise(x: float, y: float, seed: int) -> float:
    ix = int(math.floor(x))
    iy = int(math.floor(y))
    fx = x - ix
    fy = y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    a = _hash2(ix, iy, seed)
    b = _hash2(ix + 1, iy, seed)
    c = _hash2(ix, iy + 1, seed)
    d = _hash2(ix + 1, iy + 1, seed)
    return (a * (1 - ux) + b * ux) * (1 - uy) + (c * (1 - ux) + d * ux) * uy


def _fbm(x: float, y: float, seed: int, octaves: int = 3) -> float:
    total = 0.0
    amp = 0.5
    freq = 1.0
    norm = 0.0
    for i in range(octaves):
        total += _value_noise(x * freq, y * freq, seed + i * 97) * amp
        norm += amp
        amp *= 0.5
        freq *= 2.03
    return total / max(1e-5, norm)


class WorldMap:
    """Stores isometric map tiles, resource nodes, elevation, and spatial queries."""

    def __init__(self, width: int = DEFAULT_MAP_WIDTH, height: int = DEFAULT_MAP_HEIGHT, seed: int = 104729) -> None:
        self.width = width
        self.height = height
        self.seed = seed
        self.tiles: list[list[Tile]] = []
        self.player_spawn = (14, height - 16)
        self.enemy_spawn = (width - 16, 14)
        self.discoverable_coords: list[tuple[int, int]] = []
        self._generate()

    def _generate(self) -> None:
        rng = random.Random(self.seed)
        self.tiles = [[Tile(x=x, y=y) for x in range(self.width)] for y in range(self.height)]

        px, py = self.player_spawn
        ex, ey = self.enemy_spawn

        for y in range(self.height):
            for x in range(self.width):
                t = self.tiles[y][x]
                n_elev = _fbm(x * 0.075, y * 0.075, self.seed)
                n_moist = _fbm(x * 0.09, y * 0.09, self.seed + 501)
                n_mineral = _fbm(x * 0.14, y * 0.14, self.seed + 1009)

                # Flatten starting clearings for player and enemy kingdoms
                dist_p = math.hypot(x - px, y - py)
                dist_e = math.hypot(x - ex, y - ey)
                if dist_p < 9.5 or dist_e < 9.5:
                    t.elevation = 1
                    t.terrain = "fertile" if (x + y) % 5 == 0 else "grass"
                    continue

                # Winding central river with shallow fords
                river_center = self.width * 0.5 + math.sin(y * 0.11 + self.seed * 0.01) * 7.5
                river_dist = abs(x - river_center)
                is_ford = (abs(y - self.height // 2) <= 2) or (abs(y - self.height // 4) <= 1) or (abs(y - (3 * self.height) // 4) <= 1)
                if river_dist < 1.8 and not is_ford:
                    t.terrain = "water"
                    t.elevation = 0
                    t.walkable = False
                    t.buildable = False
                    continue
                elif river_dist < 2.8:
                    t.terrain = "sand" if not is_ford else "dirt_road"
                    t.elevation = 0
                    continue

                # Elevation bands
                if n_elev > 0.68:
                    t.elevation = 2
                elif n_elev > 0.44:
                    t.elevation = 1
                else:
                    t.elevation = 0

                # Resource zones
                if n_elev > 0.72 and n_mineral > 0.58:
                    t.terrain = "iron_deposit"
                    t.resource_type = "iron"
                    t.resource_amount = 520
                    t.buildable = False
                elif n_elev > 0.66 and n_mineral > 0.48:
                    t.terrain = "stone_deposit"
                    t.resource_type = "stone"
                    t.resource_amount = 640
                    t.buildable = False
                elif n_mineral > 0.74 and 0.42 < n_elev < 0.68:
                    t.terrain = "gold_vein"
                    t.resource_type = "gold"
                    t.resource_amount = 450
                    t.buildable = False
                elif n_moist > 0.57 and n_elev <= 1:
                    t.terrain = "forest"
                    t.resource_type = "wood"
                    t.resource_amount = 420
                    t.buildable = False
                elif n_moist > 0.48 and n_elev <= 1:
                    t.terrain = "fertile"
                    t.resource_type = "food"
                    t.resource_amount = 300
                else:
                    t.terrain = "grass"

        # Guarantee balanced starter resources right outside both bases
        self._place_starter_cluster(px, py, rng)
        self._place_starter_cluster(ex, ey, rng)

        # Place discoverable locations across the map
        discover_types = [
            ("shrine", "ancient_shrine"),
            ("ruin", "abandoned_mine"),
            ("caravan_post", "merchant_cache"),
            ("shrine", "elder_grove"),
        ]
        self.discoverable_coords.clear()
        attempts = 0
        while len(self.discoverable_coords) < 8 and attempts < 200:
            attempts += 1
            dx = rng.randint(8, self.width - 9)
            dy = rng.randint(8, self.height - 9)
            if math.hypot(dx - px, dy - py) < 15 or math.hypot(dx - ex, dy - ey) < 15:
                continue
            tile = self.tiles[dy][dx]
            if not tile.walkable or tile.discoverable_id:
                continue
            terrain_tag, disc_id = discover_types[len(self.discoverable_coords) % len(discover_types)]
            tile.terrain = terrain_tag
            tile.discoverable_id = disc_id
            tile.resource_type = None
            tile.resource_amount = 0
            tile.buildable = False
            self.discoverable_coords.append((dx, dy))

    def _place_starter_cluster(self, cx: int, cy: int, rng: random.Random) -> None:
        offsets = [
            ((-6, -2), "forest", "wood", 450),
            ((-6, -1), "forest", "wood", 450),
            ((-5, -2), "forest", "wood", 450),
            ((6, -3), "stone_deposit", "stone", 650),
            ((6, -2), "stone_deposit", "stone", 650),
            ((5, 5), "iron_deposit", "iron", 500),
            ((-4, 6), "gold_vein", "gold", 420),
            ((3, -6), "fertile", "food", 320),
        ]
        for (ox, oy), terr, rtype, amt in offsets:
            tx, ty = cx + ox, cy + oy
            if self.in_bounds(tx, ty):
                t = self.tiles[ty][tx]
                t.terrain = terr
                t.elevation = 1
                t.resource_type = rtype
                t.resource_amount = amt
                t.walkable = True
                t.buildable = (terr == "fertile")

    def in_bounds(self, x: int, y: int) -> bool:
        return 0 <= x < self.width and 0 <= y < self.height

    def get_tile(self, x: int, y: int) -> Optional[Tile]:
        if 0 <= x < self.width and 0 <= y < self.height:
            return self.tiles[y][x]
        return None

    def is_walkable(self, x: int, y: int) -> bool:
        t = self.get_tile(x, y)
        return t is not None and t.walkable and t.occupied_building_id is None

    def can_place_building(self, gx: int, gy: int, fw: int, fh: int) -> bool:
        for dy in range(fh):
            for dx in range(fw):
                t = self.get_tile(gx + dx, gy + dy)
                if t is None or not t.walkable or not t.buildable or t.occupied_building_id is not None:
                    return False
        return True

    def set_building_footprint(self, gx: int, gy: int, fw: int, fh: int, building_id: Optional[int]) -> None:
        for dy in range(fh):
            for dx in range(fw):
                t = self.get_tile(gx + dx, gy + dy)
                if t is not None:
                    t.occupied_building_id = building_id

    def find_nearest_resource(self, sx: float, sy: float, resource_type: str, max_radius: int = 35) -> Optional[tuple[int, int]]:
        best: Optional[tuple[int, int]] = None
        best_dist = 1e9
        ix, iy = int(round(sx)), int(round(sy))
        x0 = max(0, ix - max_radius)
        x1 = min(self.width - 1, ix + max_radius)
        y0 = max(0, iy - max_radius)
        y1 = min(self.height - 1, iy + max_radius)
        for y in range(y0, y1 + 1):
            row = self.tiles[y]
            for x in range(x0, x1 + 1):
                tile = row[x]
                if tile.resource_type == resource_type and tile.resource_amount > 0:
                    d = (x - sx) * (x - sx) + (y - sy) * (y - sy)
                    if d < best_dist:
                        best_dist = d
                        best = (x, y)
        return best

    def to_dict(self) -> dict:
        # Compact serialization of mutated tiles (resource depletion, discoveries)
        changes = []
        for y in range(self.height):
            for x in range(self.width):
                t = self.tiles[y][x]
                if t.discovered or t.resource_amount > 0 or t.resource_type is not None:
                    changes.append([x, y, t.terrain, t.resource_type, t.resource_amount, t.discovered])
        return {
            "width": self.width,
            "height": self.height,
            "seed": self.seed,
            "player_spawn": list(self.player_spawn),
            "enemy_spawn": list(self.enemy_spawn),
            "changes": changes,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "WorldMap":
        wm = cls(width=data["width"], height=data["height"], seed=data["seed"])
        wm.player_spawn = tuple(data["player_spawn"])
        wm.enemy_spawn = tuple(data["enemy_spawn"])
        for x, y, terr, rtype, ramt, disc in data.get("changes", []):
            t = wm.get_tile(x, y)
            if t is not None:
                t.terrain = terr
                t.resource_type = rtype
                t.resource_amount = ramt
                t.discovered = disc
        return wm
