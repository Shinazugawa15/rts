"""Optimized 8-direction A* pathfinding for large maps and hundreds of units."""

import heapq
import math
from typing import Optional

from src.world.tilemap import WorldMap

SQRT2 = 1.41421356237
NEIGHBORS_8 = (
    (1, 0, 1.0),
    (-1, 0, 1.0),
    (0, 1, 1.0),
    (0, -1, 1.0),
    (1, 1, SQRT2),
    (1, -1, SQRT2),
    (-1, 1, SQRT2),
    (-1, -1, SQRT2),
)


def octile_heuristic(ax: int, ay: int, bx: int, by: int) -> float:
    dx = abs(ax - bx)
    dy = abs(ay - by)
    return (dx + dy) + (SQRT2 - 2.0) * min(dx, dy)


def find_nearest_walkable(world: WorldMap, tx: int, ty: int, max_radius: int = 6) -> Optional[tuple[int, int]]:
    if world.is_walkable(tx, ty):
        return (tx, ty)
    for r in range(1, max_radius + 1):
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1):
                if abs(dx) != r and abs(dy) != r:
                    continue
                nx, ny = tx + dx, ty + dy
                if world.is_walkable(nx, ny):
                    return (nx, ny)
    return None


def find_path(
    world: WorldMap,
    start: tuple[int, int],
    goal: tuple[int, int],
    max_expansions: int = 1200,
    allow_goal_occupied: bool = True,
) -> list[tuple[int, int]]:
    """Compute an 8-direction A* path, returning tile coordinates excluding start."""
    sx, sy = start
    gx, gy = goal
    if (sx, sy) == (gx, gy):
        return []

    if not world.is_walkable(gx, gy):
        if allow_goal_occupied:
            alt = find_nearest_walkable(world, gx, gy, 5)
            if alt is None:
                return []
            gx, gy = alt
        else:
            return []

    if (sx, sy) == (gx, gy):
        return []

    open_heap: list[tuple[float, int, int]] = []
    heapq.heappush(open_heap, (octile_heuristic(sx, sy, gx, gy), sx, sy))
    came_from: dict[tuple[int, int], tuple[int, int]] = {}
    g_score: dict[tuple[int, int], float] = {(sx, sy): 0.0}
    closed: set[tuple[int, int]] = set()

    best_node = (sx, sy)
    best_h = octile_heuristic(sx, sy, gx, gy)
    expansions = 0

    while open_heap and expansions < max_expansions:
        _, cx, cy = heapq.heappop(open_heap)
        if (cx, cy) in closed:
            continue
        closed.add((cx, cy))
        expansions += 1

        if (cx, cy) == (gx, gy):
            best_node = (gx, gy)
            break

        h_cur = octile_heuristic(cx, cy, gx, gy)
        if h_cur < best_h:
            best_h = h_cur
            best_node = (cx, cy)

        cur_g = g_score[(cx, cy)]
        for dx, dy, step_cost in NEIGHBORS_8:
            nx, ny = cx + dx, cy + dy
            if (nx, ny) in closed:
                continue
            if not world.is_walkable(nx, ny):
                continue
            # Prevent diagonal corner-cutting across blocked orthogonal tiles
            if dx != 0 and dy != 0:
                if not world.is_walkable(cx + dx, cy) or not world.is_walkable(cx, cy + dy):
                    continue
            t = world.get_tile(nx, ny)
            terrain_penalty = 0.0
            if t is not None and t.terrain == "sand":
                terrain_penalty = 0.12
            tentative_g = cur_g + step_cost + terrain_penalty
            if tentative_g < g_score.get((nx, ny), 1e12):
                came_from[(nx, ny)] = (cx, cy)
                g_score[(nx, ny)] = tentative_g
                f_score = tentative_g + octile_heuristic(nx, ny, gx, gy) * 1.05
                heapq.heappush(open_heap, (f_score, nx, ny))

    # Reconstruct path to goal or closest reached node
    path: list[tuple[int, int]] = []
    cur = best_node
    while cur in came_from:
        path.append(cur)
        cur = came_from[cur]
    path.reverse()
    return path
