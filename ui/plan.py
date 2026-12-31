"""The museum seen from above, drawn in box characters: walls, doors, room names and what is in each room."""
from __future__ import annotations

import textwrap

from rich.text import Text

CW, CH = 13, 3                         # inside of one cell: characters wide, lines high
JOIN = {(1, 1, 1, 1): "┼", (1, 1, 0, 1): "├", (1, 1, 1, 0): "┤", (0, 1, 1, 1): "┬", (1, 0, 1, 1): "┴",
        (0, 1, 0, 1): "┌", (0, 1, 1, 0): "┐", (1, 0, 0, 1): "└", (1, 0, 1, 0): "┘", (1, 1, 0, 0): "│",
        (0, 0, 1, 1): "─", (1, 0, 0, 0): "│", (0, 1, 0, 0): "│", (0, 0, 1, 0): "─", (0, 0, 0, 1): "─"}


def letters(names: list[str]) -> dict[str, str]:
    return {name: chr(ord("A") + k) for k, name in enumerate(names)}


def draw(museum: dict, rooms: dict[str, tuple[str, list[tuple[str, str]]]], wall: str = "grey58") -> Text:
    """rooms: room -> (style of its name, [(mark, style), ...] shown under the name). Rooms left out are drawn dim."""
    rows, cols = museum["rows"], museum["cols"]
    grid = {tuple(c): room for room, cells in museum["cells"].items() for c in cells}
    at = grid.get
    width, height = cols * (CW + 1) + 1, rows * (CH + 1) + 1
    chars = [[" "] * width for _ in range(height)]
    styles = [[wall] * width for _ in range(height)]
    across = {(k, c) for k in range(rows + 1) for c in range(cols) if at((k - 1, c)) != at((k, c))}
    down = {(r, k) for r in range(rows) for k in range(cols + 1) if at((r, k - 1)) != at((r, k))}
    across_doors = {(max(a[0], b[0]), a[1]) for *_, a, b in museum["doors"] if a[1] == b[1]}
    down_doors = {(a[0], max(a[1], b[1])) for *_, a, b in museum["doors"] if a[0] == b[0]}
    across_doors.add((rows, museum["entrance"][1]))
    for k, c in across:
        y, x0 = k * (CH + 1), c * (CW + 1)
        for x in range(x0 + 1, x0 + CW + 1):
            chars[y][x] = " " if (k, c) in across_doors and abs(x - x0 - (CW + 1) / 2) < 2 else "─"
    for r, k in down:
        y0, x = r * (CH + 1), k * (CW + 1)
        for y in range(y0 + 1, y0 + CH + 1):
            chars[y][x] = " " if (r, k) in down_doors and y == y0 + CH else "│"
    for k in range(rows + 1):
        for j in range(cols + 1):
            key = ((k - 1, j) in down, (k, j) in down, (k, j - 1) in across, (k, j) in across)
            if any(key):
                chars[k * (CH + 1)][j * (CW + 1)] = JOIN[key]
    for room, cells in museum["cells"].items():
        r, c = min(map(tuple, cells))
        span = sum(1 for x in cells if x[0] == r) * (CW + 1) - 1
        y0, x0 = r * (CH + 1) + 1, c * (CW + 1) + 1
        name_style, marks = rooms.get(room, ("grey42", []))
        for dy, line in enumerate(textwrap.wrap(room, span - 1)[:2]):
            for dx, ch in enumerate(line):
                chars[y0 + dy][x0 + 1 + dx], styles[y0 + dy][x0 + 1 + dx] = ch, name_style
        x = x0 + 1
        for mark, style in marks:
            for ch in mark:
                if x < x0 + span:
                    chars[y0 + 2][x], styles[y0 + 2][x] = ch, style
                    x += 1
            x += 1
    used = [y for y in range(height) if "".join(chars[y]).strip()]           # crop to the building
    left = min(len(row) - len("".join(row).lstrip()) for row in chars if "".join(row).strip())
    out = Text()
    for y in range(used[0], used[-1] + 1):
        for x in range(left, width):
            out.append(chars[y][x], styles[y][x])
        out.append("\n")
    x = museum["entrance"][1] * (CW + 1) + (CW + 1) // 2 - left
    out.append(" " * x + "▲ way in", "grey50")
    return out
