"""The museum's floor plan, drawn fresh for every case: a building grown cell by cell from the entrance, rooms placed
by a few house rules, doors joining every room, and the way the thief fled from the gallery."""
from __future__ import annotations

from collections import deque

ROWS, COLS = 5, 4
FIRST = ("security office", "cloakroom", "loading yard", "roof garden")   # placed before the rest, by their rules


def _around(cell):
    r, c = cell
    return [(r + dr, c + dc) for dr, dc in ((0, 1), (1, 0), (0, -1), (-1, 0))]


def _inside(cell):
    return 0 <= cell[0] < ROWS and 0 <= cell[1] < COLS


def build(rng, rooms: list[str], exits: list[str], end: str | None = None) -> tuple[dict, list[str]]:
    """rooms: every room's name, the entrance hall and the gallery among them. exits: rooms a thief would flee to.
    Returns the plan {'rows', 'cols', 'cells': {room: [[r, c], ...]}, 'doors': [[a, b, cell, cell]], 'entrance'}
    and the thief's route, from the gallery to where the trail ends, at least three rooms long."""
    for _ in range(500):
        museum = _plan(rng, rooms)
        if museum:
            route = _route(rng, museum, exits)
            if route and len([r for r in route if r != "security office"]) >= 3 and (end is None or route[-1] == end):
                return museum, route
    raise RuntimeError("no floor plan fits these rooms")


def _plan(rng, rooms: list[str]) -> dict | None:
    start = (ROWS - 1, rng.randrange(COLS))
    cells = [start]
    while len(cells) < len(rooms) + 1:                      # the gallery takes two cells
        frontier = [n for c in cells for n in _around(c) if _inside(n) and n not in cells]
        cells.append(rng.choice(frontier))
    free = set(cells) - {start}
    pairs = sorted((a, (a[0], a[1] + 1)) for a in free if (a[0], a[1] + 1) in free and a[0] < ROWS - 1)
    if not pairs:
        return None
    gallery = rng.choice(pairs)
    grid = {start: "entrance hall", gallery[0]: "gallery", gallery[1]: "gallery"}
    free -= set(gallery)
    by_entrance = lambda c: c in _around(start)
    outside = lambda c: any(not _inside(n) or n not in cells for n in _around(c))
    rules = {"security office": by_entrance, "cloakroom": by_entrance,
             "loading yard": lambda c: outside(c) and not by_entrance(c), "roof garden": outside}
    rest = [r for r in rooms if r not in ("entrance hall", "gallery")]
    rest = [r for r in FIRST if r in rest] + rng.sample([r for r in rest if r not in FIRST], len(rest) - len(
        [r for r in FIRST if r in rest]))
    for name in rest:
        rule = rules.get(name, lambda c: True)
        cell = rng.choice(sorted([c for c in free if rule(c)] or free))
        grid[cell] = name
        free.discard(cell)
    walls = {}                                               # pairs of rooms that share a wall, and where
    for cell, name in grid.items():
        for n in _around(cell):
            if n in grid and grid[n] != name and cell < n:
                walls.setdefault(tuple(sorted((name, grid[n]))), []).append([list(cell), list(n)])
    keys, joined = sorted(walls), {r: r for r in set(grid.values())}
    rng.shuffle(keys)

    def top(r):
        while joined[r] != r:
            r = joined[r]
        return r
    doors = []
    for a, b in keys:                                        # every room reachable, plus a few shortcuts
        if top(a) != top(b) or rng.random() < 0.3:
            joined[top(a)] = top(b)
            doors.append([a, b] + rng.choice(walls[(a, b)]))
    cells_of = {}
    for cell, name in sorted(grid.items()):
        cells_of.setdefault(name, []).append(list(cell))
    return {"rows": ROWS, "cols": COLS, "cells": cells_of, "doors": doors, "entrance": list(start)}


def neighbours(museum: dict) -> dict[str, list[str]]:
    out = {r: [] for r in museum["cells"]}
    for a, b, *_ in museum["doors"]:
        out[a].append(b)
        out[b].append(a)
    return out


def _route(rng, museum: dict, exits: list[str]) -> list[str] | None:
    """The shortest way through the doors from the gallery to a room where the thief's trail ends."""
    near, parent = neighbours(museum), {"gallery": None}
    queue, dist = deque(["gallery"]), {"gallery": 0}
    while queue:
        room = queue.popleft()
        for n in rng.sample(near[room], len(near[room])):
            if n not in dist:
                dist[n], parent[n] = dist[room] + 1, room
                queue.append(n)
    far = [r for r, d in dist.items() if d >= 2 and r not in ("security office", "entrance hall")]
    ends = [r for r in far if r in exits] or far
    if not ends:
        return None
    end, route = rng.choice(sorted(ends)), []
    while end:
        route.append(end)
        end = parent[end]
    return route[::-1]
