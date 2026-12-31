"""Extra: what a session says about the writing and the collaboration.

- creativity of the human's writing, after Torrance: fluency, flexibility, originality, elaboration
- uptake: how often each side picked up the other's words (a sign of co-creation rather than turn-taking)
- the story's emotional arc (VADER sentiment), matched to the six shapes of Reagan et al. (2016)
"""
from __future__ import annotations

import math
import re

from . import style

STOP = set("""a about above after again against all am an and any are as at be because been before being below
between both but by can could did do does doing down during each few for from further had has have having he her
here hers herself him himself his how i if in into is it its itself just me more most my myself no nor not now of
off on once only or other our ours out over own same she should so some such than that the their theirs them then
there these they this those through to too under until up very was we were what when where which while who whom why
will with would you your yours yourself one two like still back even much also never ever said says""".split())

SHAPES = {   # sentiment over the story (start ... end), after Reagan et al. 2016
    "Rags to riches": [-1, -0.5, 0, 0.5, 1],
    "Riches to rags": [1, 0.5, 0, -0.5, -1],
    "Man in a hole": [0.6, -0.3, -1, -0.3, 0.6],
    "Icarus": [-0.6, 0.3, 1, 0.3, -0.6],
    "Cinderella": [-1, 0.6, 0, -0.4, 1],
    "Oedipus": [1, -0.6, 0, 0.4, -1],
}
BLURB = {
    "Rags to riches": "things only get better",
    "Riches to rags": "things only get worse",
    "Man in a hole": "a fall, then a climb back out",
    "Icarus": "a rise, then a fall",
    "Cinderella": "a rise, a setback, a happy end",
    "Oedipus": "a fall, false hope, a fall",
}


def words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z']+", text.casefold()) if len(w) > 2 and w not in STOP]


def _authored(story: list[str]) -> tuple[list[str], list[str]]:
    human = [s.partition(": ")[2] for s in story if s.startswith("Human:")]
    other = [s.partition(": ")[2] for s in story if not s.startswith("Human:")]
    return human, other


def creativity(view: dict, events: list[dict]) -> dict:
    """Torrance-style measures of the human's passages.
    fluency: passages written; flexibility: kinds of sensory detail used (of 5);
    originality: share of the human's content words that came from neither the case file nor the partner;
    elaboration: words per passage."""
    human, _ = _authored(view.get("story_history", []))
    if not human:
        return {"fluency": 0, "flexibility": 0, "originality": None, "elaboration": None}
    given = " ".join([view.get("title", ""), view.get("premise", "")] + list(view.get("discovered_clues", {}).values())
                     + [f"{s['name']} {s.get('background', '')}" for s in view.get("suspects", [])]
                     + [e["text"] + " " + e.get("story", "") for e in events if e["actor"] == "partner"])
    known = set(words(given))
    own = words(" ".join(human))
    seen = style.profile(view["story_history"])
    return {
        "fluency": len(human),
        "flexibility": len(style.SENSES) - len(seen["missing"]),
        "originality": round(sum(w not in known for w in own) / len(own), 2) if own else None,
        "elaboration": round(len(" ".join(human).split()) / len(human)),
    }


def uptake(events: list[dict]) -> dict:
    """How often a turn reuses content words that the other side brought in during its last few turns."""
    took = {"human": [0, 0], "partner": [0, 0]}
    heard = {"human": [], "partner": []}          # words each side recently brought in
    for e in events:
        actor = e["actor"]
        if actor not in took:
            continue
        text = e["text"] + " " + e.get("story", "")
        if actor == "human" and e["type"] not in ("write", "say"):
            continue
        mine = set(words(text))
        other = "partner" if actor == "human" else "human"
        recent = set(w for chunk in heard[other][-3:] for w in chunk)
        if mine and recent:
            took[actor][0] += bool(mine & recent)
            took[actor][1] += 1
        heard[actor].append(mine - recent)
    rate = lambda pair: round(pair[0] / pair[1], 2) if pair[1] else None
    return {"human_takes_up_partner": rate(took["human"]), "partner_takes_up_human": rate(took["partner"])}


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.split()) >= 3]


def _resample(values: list[float], n: int = 5) -> list[float]:
    if len(values) == 1:
        return values * n
    out = []
    for k in range(n):
        x = k * (len(values) - 1) / (n - 1)
        lo = int(x)
        hi = min(lo + 1, len(values) - 1)
        out.append(values[lo] + (values[hi] - values[lo]) * (x - lo))
    return out


def _correlation(a: list[float], b: list[float]) -> float:
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    den = math.sqrt(sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b))
    return num / den if den else 0.0


def arc(story: list[str]) -> dict | None:
    """Sentiment per sentence of the whole story, smoothed, and the shape it is closest to."""
    try:
        from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
    except ImportError:
        return None
    sentences = [s for passage in story for s in _sentences(passage.partition(": ")[2])]
    if len(sentences) < 4:
        return None
    analyser = SentimentIntensityAnalyzer()
    raw = [analyser.polarity_scores(s)["compound"] for s in sentences]
    width = max(1, len(raw) // 5)
    smooth = [sum(raw[max(0, k - width):k + width + 1]) / len(raw[max(0, k - width):k + width + 1])
              for k in range(len(raw))]
    points = _resample(smooth)
    fits = {name: _correlation(points, shape) for name, shape in SHAPES.items()}
    shape = max(fits, key=fits.get)
    return {"values": [round(v, 3) for v in smooth], "shape": shape, "fit": round(fits[shape], 2),
            "blurb": BLURB[shape], "sentences": len(sentences)}


def arc_svg(result: dict, width: int = 640, height: int = 170) -> str:
    """The arc as a line, with the matched shape drawn faintly behind it."""
    values, pad = result["values"], 22
    scale = max(0.15, max(abs(v) for v in values))
    values = [v / scale for v in values]              # the shape matters, not how strong the words are
    x = lambda k, n: pad + k * (width - 2 * pad) / max(1, n - 1)
    y = lambda v: height / 2 - v * (height / 2 - pad)
    shape = SHAPES[result["shape"]]
    ghost = " ".join(f"{x(k, len(shape)):.1f},{y(v * 0.8):.1f}" for k, v in enumerate(shape))
    line = " ".join(f"{x(k, len(values)):.1f},{y(v):.1f}" for k, v in enumerate(values))
    return (f'<svg viewBox="0 0 {width} {height}" xmlns="http://www.w3.org/2000/svg" style="width:100%;height:auto">'
            f'<line x1="{pad}" y1="{height / 2}" x2="{width - pad}" y2="{height / 2}" stroke="#0003" stroke-dasharray="4 4"/>'
            f'<text x="{pad}" y="14" font-size="11" fill="#6f6654">brighter</text>'
            f'<text x="{pad}" y="{height - 4}" font-size="11" fill="#6f6654">darker</text>'
            f'<polyline points="{ghost}" fill="none" stroke="#b3261e" stroke-width="10" stroke-linecap="round" '
            f'stroke-linejoin="round" opacity=".15"/>'
            f'<polyline points="{line}" fill="none" stroke="#26221c" stroke-width="2.4" stroke-linejoin="round"/>'
            + "".join(f'<circle cx="{x(k, len(values)):.1f}" cy="{y(v):.1f}" r="2.6" fill="#26221c"/>'
                      for k, v in enumerate(values)) + "</svg>")
