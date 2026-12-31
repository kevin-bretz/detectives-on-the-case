"""One scripted game that keeps every suspect reply next to the facts it was given, to read by hand:
    python tools/audit.py [seed]    writes playtest/audit.json"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ai.director import Director                # noqa: E402
from ai.llm import connect                      # noqa: E402
from ai.partner import Partner                  # noqa: E402
from ai.reader import Reader                    # noqa: E402
from ai.scenery import Scenery                  # noqa: E402
from ai.voices import Voices                    # noqa: E402
from game.case_generator import generate_case   # noqa: E402
from game.coop import CoopGame                  # noqa: E402
from game.game_loop import GameSession          # noqa: E402
from playtest import play                       # noqa: E402

seed = int(sys.argv[1]) if len(sys.argv) > 1 else 1010
llm = connect()
voices = Voices(llm)
game = CoopGame(GameSession(generate_case(seed)), Partner(llm, seed=seed), voices, seed=seed, mode="game",
                reader=Reader(llm), director=Director(llm, seed=seed), scenery=Scenery(llm))
rows, speak = [], voices.speak


def kept(answer, question, *args, **kwargs):
    before = len(getattr(voices, "rejected", []))
    reply = speak(answer, question, *args, **kwargs)
    rows.append({"who": answer["name"], "question": question, "facts": answer["facts"], "reply": reply,
                 "tries turned down": len(getattr(voices, "rejected", [])) - before})
    return reply


voices.speak = kept
play(game)
out = ROOT / "playtest" / "audit.json"
out.parent.mkdir(exist_ok=True)
out.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
print(len(rows), "replies ->", out)
