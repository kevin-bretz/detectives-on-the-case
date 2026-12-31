"""A finished session as a full JSON log, and the optional questionnaire at the end."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from .coop import CoopGame

# (key, statement), answered 1 (strongly disagree) to 5 (strongly agree). The first five are the questions of our
# pitch; the last six are one item per factor of the Creativity Support Index (Cherry and Latulipe 2014), adapted.
# "pawn" is reversed: a high answer is a bad sign.
SURVEY = (
    ("control", "I felt in control of the story."),
    ("ownership", "The story feels like my own writing."),
    ("pawn", "I felt like a pawn in a story that was already decided."),
    ("co_writer", "Mara felt like a co-writer rather than a tool."),
    ("ideas", "Mara gave me ideas for what to write."),
    ("csi_collaboration", "Mara and I worked well together."),
    ("csi_enjoyment", "I enjoyed this and would play it again."),
    ("csi_exploration", "It was easy to try out different directions for the story."),
    ("csi_expressiveness", "I was able to be very creative while doing this."),
    ("csi_immersion", "I became so absorbed that I forgot about the system."),
    ("csi_worth_effort", "What I wrote was worth the effort I put in."),
)


def save(game: CoopGame, setup: dict, survey: dict | None = None, analysis: dict | None = None,
         folder: str | Path = "sessions", written: dict | None = None) -> Path:
    """Write <folder>/<time>_<title>.json; returns the path without extension."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    view, case = game.view(), game.session._case
    slug = re.sub(r"[^a-z0-9]+", "-", view["title"].casefold()).strip("-")
    stamp, n = time.strftime("%Y%m%d-%H%M%S"), 1
    while (base := folder / f"{stamp}-{n:02d}_{slug}").with_suffix(".json").exists():
        n += 1
    log = {"setup": setup, "stats": game.stats(), "survey": survey, "analysis": analysis, "found_by": game.found_by,
           "suspects": [s.name for s in case.suspects], "solution": case.culprit, "story": view["story_history"],
           "evidence": view["discovered_clues"], "testimony": view["testimony"], "timeline": game.timeline, "mode": game.mode, "write_up": written, "events": game.events}
    base.with_suffix(".json").write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")
    return base
