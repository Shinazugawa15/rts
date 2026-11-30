"""Fog of War & Exploration system with day/night and weather visibility modifiers."""

from src.core.constants import FogState


class FogOfWar:
    """Maintains per-tile exploration & active visibility grids."""

    def __init__(self, width: int, height: int) -> None:
        self.width = width
        self.height = height
        self.grid: list[list[int]] = [[int(FogState.UNEXPLORED)] * width for _ in range(height)]
        self.explored_count = 0

    def reset_visible_to_explored(self) -> None:
        for y in range(self.height):
            row = self.grid[y]
            for x in range(self.width):
                if row[x] == FogState.VISIBLE:
                    row[x] = int(FogState.EXPLORED)

    def reveal_circle(self, cx: float, cy: float, radius: float) -> list[tuple[int, int]]:
        newly_explored: list[tuple[int, int]] = []
        r = max(1, int(round(radius)))
        r2 = radius * radius
        ix, iy = int(round(cx)), int(round(cy))
        y0 = max(0, iy - r)
        y1 = min(self.height - 1, iy + r)
        x0 = max(0, ix - r)
        x1 = min(self.width - 1, ix + r)
        for y in range(y0, y1 + 1):
            dy2 = (y - cy) * (y - cy)
            row = self.grid[y]
            for x in range(x0, x1 + 1):
                if (x - cx) * (x - cx) + dy2 <= r2:
                    if row[x] == FogState.UNEXPLORED:
                        self.explored_count += 1
                        newly_explored.append((x, y))
                    row[x] = int(FogState.VISIBLE)
        return newly_explored

    def get_state(self, x: int, y: int) -> FogState:
        if 0 <= x < self.width and 0 <= y < self.height:
            return FogState(self.grid[y][x])
        return FogState.UNEXPLORED

    def is_visible(self, x: int, y: int) -> bool:
        return self.get_state(x, y) == FogState.VISIBLE

    def is_explored(self, x: int, y: int) -> bool:
        return self.get_state(x, y) != FogState.UNEXPLORED

    def exploration_ratio(self) -> float:
        return self.explored_count / max(1, self.width * self.height)

    def to_dict(self) -> dict:
        return {"width": self.width, "height": self.height, "grid": self.grid}

    @classmethod
    def from_dict(cls, data: dict) -> "FogOfWar":
        fow = cls(data["width"], data["height"])
        fow.grid = data["grid"]
        fow.explored_count = sum(1 for row in fow.grid for v in row if v != FogState.UNEXPLORED)
        return fow
