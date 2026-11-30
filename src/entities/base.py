"""Entity ID allocator and spatial hash grid for fast O(1) RTS queries."""

from collections import defaultdict
import math
from typing import Any


class EntityIdAllocator:
    def __init__(self, start: int = 1) -> None:
        self._next_id = start

    def alloc(self) -> int:
        eid = self._next_id
        self._next_id += 1
        return eid

    def sync_min(self, existing_max: int) -> None:
        if existing_max >= self._next_id:
            self._next_id = existing_max + 1


class SpatialHashGrid:
    """Bucketed 2D spatial index enabling hundreds of units at 60 FPS on mobile."""

    def __init__(self, cell_size: float = 4.0) -> None:
        self.cell_size = cell_size
        self.buckets: dict[tuple[int, int], list[Any]] = defaultdict(list)

    def clear(self) -> None:
        self.buckets.clear()

    def _cell(self, x: float, y: float) -> tuple[int, int]:
        return (int(math.floor(x / self.cell_size)), int(math.floor(y / self.cell_size)))

    def insert(self, entity: Any) -> None:
        self.buckets[self._cell(entity.x, entity.y)].append(entity)

    def query_radius(self, x: float, y: float, radius: float) -> list[Any]:
        r_cells = int(math.ceil(radius / self.cell_size))
        cx, cy = self._cell(x, y)
        r2 = radius * radius
        out: list[Any] = []
        for dy in range(-r_cells, r_cells + 1):
            for dx in range(-r_cells, r_cells + 1):
                for ent in self.buckets.get((cx + dx, cy + dy), ()):
                    if (ent.x - x) ** 2 + (ent.y - y) ** 2 <= r2:
                        out.append(ent)
        return out
