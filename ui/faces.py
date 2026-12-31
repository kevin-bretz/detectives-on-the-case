"""Extra: procedural mugshots. Every suspect gets a face grown from their name, the same one every time,
as SVG for the case file and as ASCII for the terminal. Traits that name a colour or a metal show up in it."""
from __future__ import annotations

import random
from xml.sax.saxutils import escape

COLOURS = {"red": "#b3261e", "blue": "#2a5db0", "green": "#2e7d4f", "yellow": "#e0b400", "black": "#222222",
           "white": "#f2f0e6", "purple": "#6a3fa0", "orange": "#e07b1a", "pink": "#e58fb0", "grey": "#8a8a86",
           "gray": "#8a8a86", "brown": "#7a4e2d"}
METALS = {"brass": "#b5a642", "silver": "#c4c6c8", "gold": "#d4af37", "iron": "#5d6166", "copper": "#b87333",
          "bronze": "#cd7f32", "steel": "#8d99a6"}
SKIN = ("#f6d7bd", "#eac0a0", "#d8a47f", "#b97c56", "#8d5a3b", "#6b4226")
HAIR = ("#2b1b12", "#4a2f1b", "#8b5a2b", "#c9a063", "#a13d2d", "#9a9a9a", "#111111")


def features(name: str) -> dict:
    """The face that belongs to a name."""
    rng = random.Random(name.casefold())
    return {
        "skin": rng.choice(SKIN), "hair": rng.choice(HAIR),
        "style": rng.choice(("bald", "short", "curly", "long", "bun", "spikes")),
        "wide": rng.uniform(0.86, 1.1), "eyes": rng.choice(("round", "narrow", "tired")),
        "brows": rng.choice((-8, -4, 0, 5, 9)),          # degrees: tilted brows look shifty
        "mouth": rng.choice((-5, -2, 0, 3, 6)),          # smirk to frown
        "extra": rng.choice(("none", "none", "glasses", "moustache", "mole", "earring")),
        "number": rng.randrange(1000, 9999),
    }


def _accents(traits: dict) -> tuple[str | None, str | None]:
    values = [str(v).casefold() for v in traits.values()]
    colour = next((COLOURS[v] for v in values if v in COLOURS), None)
    metal = next((METALS[v] for v in values if v in METALS), None)
    return colour, metal


def svg(name: str, traits: dict | None = None, mark: str = "") -> str:
    """A 160x210 mugshot. mark: '' | 'culprit' | 'accused' | 'both'."""
    f = features(name)
    scarf, metal = _accents(traits or {})
    cx, cy, rx, ry = 80, 88, 36 * f["wide"], 44
    out = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 160 210" role="img" '
           f'aria-label="Mugshot of {escape(name)}">',
           '<rect width="160" height="210" fill="#e9e4d4"/>']
    out += [f'<line x1="0" y1="{y}" x2="160" y2="{y}" stroke="#b9b29c" stroke-width="{1.4 if y % 40 == 20 else 0.6}"/>'
            for y in range(20, 180, 20)]
    out.append(f'<path d="M22 180 Q80 118 138 180 Z" fill="#4b5560"/>')                       # shoulders
    if scarf:
        out.append(f'<path d="M48 150 Q80 172 112 150 L112 164 Q80 186 48 164 Z" fill="{scarf}"/>'
                   f'<path d="M92 160 l10 26 l-14 2 l-6 -24 Z" fill="{scarf}"/>')
    out.append(f'<rect x="70" y="120" width="20" height="26" fill="{f["skin"]}"/>')            # neck
    hair = f["hair"]
    if f["style"] == "long":
        out.append(f'<path d="M{cx - rx - 6} {cy - 10} Q{cx} {cy - 80} {cx + rx + 6} {cy - 10} '
                   f'L{cx + rx + 10} {cy + 62} L{cx - rx - 10} {cy + 62} Z" fill="{hair}"/>')
    out.append(f'<ellipse cx="{cx}" cy="{cy}" rx="{rx:.1f}" ry="{ry}" fill="{f["skin"]}"/>')
    out.append(f'<ellipse cx="{cx - rx:.1f}" cy="{cy + 4}" rx="5" ry="9" fill="{f["skin"]}"/>'
               f'<ellipse cx="{cx + rx:.1f}" cy="{cy + 4}" rx="5" ry="9" fill="{f["skin"]}"/>')
    top = cy - ry
    if f["style"] in ("short", "long", "bun"):
        out.append(f'<path d="M{cx - rx:.1f} {cy - 12} Q{cx - rx:.1f} {top - 14} {cx} {top - 8} '
                   f'Q{cx + rx:.1f} {top - 14} {cx + rx:.1f} {cy - 12} Q{cx} {top + 14} {cx - rx:.1f} {cy - 12} Z" '
                   f'fill="{hair}"/>')
    if f["style"] == "bun":
        out.append(f'<circle cx="{cx}" cy="{top - 12}" r="11" fill="{hair}"/>')
    if f["style"] == "curly":
        out += [f'<circle cx="{cx + dx}" cy="{top + dy}" r="11" fill="{hair}"/>'
                for dx, dy in ((-30, 14), (-18, 2), (-4, -4), (10, -3), (24, 4), (32, 16))]
    if f["style"] == "spikes":
        out.append('<path d="' + " ".join(f"M{cx + dx - 8} {top + 12} L{cx + dx} {top - 16} L{cx + dx + 8} {top + 12} Z"
                                         for dx in (-24, -8, 8, 24)) + f'" fill="{hair}"/>')
    for side in (-1, 1):
        ex = cx + side * 15
        if f["eyes"] == "round":
            out.append(f'<circle cx="{ex}" cy="{cy - 4}" r="5.5" fill="#fff"/><circle cx="{ex + 1}" cy="{cy - 4}" r="2.6" fill="#1b1b1b"/>')
        elif f["eyes"] == "narrow":
            out.append(f'<ellipse cx="{ex}" cy="{cy - 4}" rx="6.5" ry="2.4" fill="#fff"/><circle cx="{ex + 1.5}" cy="{cy - 4}" r="2" fill="#1b1b1b"/>')
        else:
            out.append(f'<circle cx="{ex}" cy="{cy - 4}" r="5" fill="#fff"/><circle cx="{ex}" cy="{cy - 3}" r="2.4" fill="#1b1b1b"/>'
                       f'<path d="M{ex - 6} {cy - 6} h12 v-5 h-12 Z" fill="{f["skin"]}"/>'
                       f'<path d="M{ex - 6} {cy + 5} q6 4 12 0" stroke="#00000040" fill="none"/>')
        out.append(f'<line x1="{ex - 8}" y1="{cy - 15}" x2="{ex + 8}" y2="{cy - 15}" stroke="{hair}" stroke-width="3" '
                   f'stroke-linecap="round" transform="rotate({side * f["brows"]} {ex} {cy - 15})"/>')
    out.append(f'<path d="M{cx} {cy} q-5 12 2 14" stroke="#00000055" stroke-width="1.6" fill="none"/>')
    out.append(f'<path d="M{cx - 13} {cy + 26} Q{cx} {cy + 26 + f["mouth"]} {cx + 13} {cy + 26}" stroke="#5a2a22" '
               'stroke-width="2.4" fill="none" stroke-linecap="round"/>')
    if f["extra"] == "glasses":
        out.append(f'<g fill="none" stroke="#222" stroke-width="2"><circle cx="{cx - 15}" cy="{cy - 4}" r="9.5"/>'
                   f'<circle cx="{cx + 15}" cy="{cy - 4}" r="9.5"/><line x1="{cx - 5.5}" y1="{cy - 4}" x2="{cx + 5.5}" y2="{cy - 4}"/></g>')
    elif f["extra"] == "moustache":
        out.append(f'<path d="M{cx - 15} {cy + 21} q8 -9 15 -2 q7 -7 15 2 q-9 3 -15 0 q-6 3 -15 0 Z" fill="{hair}"/>')
    elif f["extra"] == "mole":
        out.append(f'<circle cx="{cx + 19}" cy="{cy + 16}" r="1.8" fill="#3b2218"/>')
    elif f["extra"] == "earring":
        out.append(f'<circle cx="{cx - rx:.1f}" cy="{cy + 16}" r="3" fill="none" stroke="#d4af37" stroke-width="1.6"/>')
    if metal:                                                                                  # their key, on a cord
        out.append(f'<g transform="translate(118 150) rotate(18)"><circle r="6" fill="none" stroke="{metal}" stroke-width="3"/>'
                   f'<rect x="-1.6" y="6" width="3.2" height="18" fill="{metal}"/><rect x="1.6" y="16" width="5" height="3" fill="{metal}"/>'
                   f'<rect x="1.6" y="21" width="4" height="3" fill="{metal}"/></g>')
    out.append('<rect x="0" y="180" width="160" height="30" fill="#1d1d1b"/>'
               f'<text x="80" y="193" text-anchor="middle" font-family="Courier New, monospace" font-size="11" '
               f'font-weight="bold" fill="#f2f0e6">{escape(name.upper())}</text>'
               f'<text x="80" y="205" text-anchor="middle" font-family="Courier New, monospace" font-size="8" '
               f'fill="#b9b29c">No. {f["number"]}</text>')
    if mark in ("culprit", "both"):
        out.append('<ellipse cx="80" cy="90" rx="62" ry="74" fill="none" stroke="#b3261e" stroke-width="4" '
                   'stroke-dasharray="210 14" transform="rotate(-8 80 90)"/>')
    if mark in ("accused", "both"):
        out.append('<g transform="rotate(-7 80 166)"><rect x="34" y="155" width="92" height="20" fill="#f2f0e6" '
                   'stroke="#b3261e" stroke-width="2"/><text x="80" y="170" text-anchor="middle" '
                   'font-family="Courier New, monospace" font-size="13" font-weight="bold" fill="#b3261e">ACCUSED'
                   '</text></g>')
    return "".join(out) + "</svg>"


def ascii_art(name: str) -> list[str]:
    """The same face in seven lines of text, each thirteen characters wide."""
    f = features(name)
    hair = {"bald": "   .-----.   ", "short": "   ,mmmmm,   ", "curly": "  @@@@@@@@@  ", "long": "  ///mmm\\\\\\  ",
            "bun": "    (___)    ", "spikes": "   /\\/\\/\\/\\  "}[f["style"]]
    brow = "`" if f["brows"] < 0 else "'" if f["brows"] > 0 else "-"
    eye = {"round": "o", "narrow": "-", "tired": "u"}[f["eyes"]]
    eyes = f"({eye})-({eye})" if f["extra"] == "glasses" else f" {eye}   {eye} "
    mouth = "\\_/" if f["mouth"] > 2 else "/~\\" if f["mouth"] < -2 else "---"
    lip = "~~~" if f["extra"] == "moustache" else "   "
    side = "|" if f["style"] == "long" else " "
    return [hair,
            f"{side} / {brow}   {brow} \\ {side}",
            f"{side} |{eyes}| {side}",
            f"{side} |   >   | {side}",
            f"   \\ {lip} /   ",
            f"    \\{mouth}/    ",
            "     '-'     "]