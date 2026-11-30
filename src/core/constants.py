"""Core enumerations and global tuning constants for Kingdom Wars."""

from enum import Enum, IntEnum


class GameState(str, Enum):
    TITLE = "title"
    PLAYING = "playing"
    PAUSED = "paused"
    VICTORY = "victory"
    GAMEOVER = "gameover"


class Faction(str, Enum):
    PLAYER = "player"
    ENEMY = "enemy"
    NEUTRAL = "neutral"


class ResourceType(str, Enum):
    WOOD = "wood"
    STONE = "stone"
    FOOD = "food"
    GOLD = "gold"
    IRON = "iron"


RESOURCE_ORDER = (
    ResourceType.WOOD,
    ResourceType.STONE,
    ResourceType.FOOD,
    ResourceType.GOLD,
    ResourceType.IRON,
)


class BuildingType(str, Enum):
    TOWN_HALL = "town_hall"
    HOUSE = "house"
    FARM = "farm"
    LUMBER_CAMP = "lumber_camp"
    STONE_QUARRY = "stone_quarry"
    IRON_MINE = "iron_mine"
    BARRACKS = "barracks"
    WATCH_TOWER = "watch_tower"
    STORAGE_WAREHOUSE = "storage_warehouse"
    BLACKSMITH = "blacksmith"
    MARKET = "market"
    STABLE = "stable"


class UnitType(str, Enum):
    VILLAGER = "villager"
    SWORDSMAN = "swordsman"
    ARCHER = "archer"
    SPEARMAN = "spearman"
    KNIGHT = "knight"


class AnimState(str, Enum):
    IDLE = "idle"
    WALK = "walk"
    GATHER = "gather"
    BUILD = "build"
    ATTACK = "attack"
    DAMAGE = "damage"
    DEATH = "death"
    SLEEP = "sleep"


class Direction8(IntEnum):
    S = 0
    SW = 1
    W = 2
    NW = 3
    N = 4
    NE = 5
    E = 6
    SE = 7


class WeatherType(str, Enum):
    SUNNY = "sunny"
    RAIN = "rain"
    STORM = "storm"


class FogState(IntEnum):
    UNEXPLORED = 0
    EXPLORED = 1
    VISIBLE = 2


class JobType(str, Enum):
    IDLE = "idle"
    WOOD = "wood"
    STONE = "stone"
    FOOD = "food"
    IRON = "iron"
    GOLD = "gold"
    BUILD = "build"
    REPAIR = "repair"


class FormationType(str, Enum):
    LINE = "line"
    WEDGE = "wedge"
    BOX = "box"


class TaxRate(str, Enum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"


# World & Isometric Grid Tuning
DEFAULT_MAP_WIDTH = 84
DEFAULT_MAP_HEIGHT = 84
TILE_WIDTH = 64
TILE_HEIGHT = 32
ELEVATION_PIXEL_HEIGHT = 12

# Time & Day/Night Cycle
DAY_LENGTH_SECONDS = 180.0  # 3 real minutes per in-game day
AUTOSAVE_INTERVAL_SECONDS = 300.0  # 5 minutes
MAX_DT = 0.05

# Villager & Economy Constants
VILLAGER_FOOD_INTERVAL = 24.0
VILLAGER_FOOD_CONSUME = 2.0
NIGHT_START_HOUR = 20.0
NIGHT_END_HOUR = 5.5
BASE_STORAGE_CAP = 350
BASE_HOUSING_CAP = 4

# Input Constants
LONG_PRESS_SECONDS = 0.45
DRAG_THRESHOLD_PX = 14
