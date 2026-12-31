"""The measurements reported in the paper, written to playtest/evaluation.json.
    python tools/evaluate.py cases [n]       the case generator over n seeds (offline)
    python tools/evaluate.py live [n]        n scripted games with the model: how often each agent's reply passes its checks"""
from __future__ import annotations

import json
import re
import statistics
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ai import notebook, polish                 # noqa: E402
from ai.director import Director                # noqa: E402
from ai.llm import LLMError, connect            # noqa: E402
from ai.partner import Partner                  # noqa: E402
from ai.reader import Reader                    # noqa: E402
from ai.scenery import Scenery                  # noqa: E402
from ai.voices import Voices                    # noqa: E402
from game.case_generator import generate_case   # noqa: E402
from game.coop import CoopGame                  # noqa: E402
from game.game_loop import GameSession          # noqa: E402
from game.museum import neighbours              # noqa: E402
from playtest import play                       # noqa: E402

OUT = ROOT / "playtest" / "evaluation.json"


def _save(key: str, value: dict) -> None:
    OUT.parent.mkdir(exist_ok=True)
    data = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    data[key] = value
    OUT.write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(json.dumps(value, indent=2))


def cases(n: int) -> None:
    suspects, rooms, doors, far, natures, casts, plans, triples = Counter(), Counter(), [], [], Counter(), set(), set(), set()
    nobody = by_traces = by_alibis = reachable = thieves = 0
    for seed in range(n):
        case = generate_case(seed)
        near = neighbours(case.museum)
        suspects[len(case.suspects)] += 1
        rooms[len(case.places)] += 1
        doors.append(sum(len(v) for v in near.values()) / 2)
        seen, todo = {"entrance hall": 0}, ["entrance hall"]
        while todo:
            room = todo.pop(0)
            for other in near[room]:
                if other not in seen:
                    seen[other] = seen[room] + 1
                    todo.append(other)
        reachable += set(seen) >= set(case.places)
        far.append(seen["gallery"])
        casts.add(frozenset((s.name, s.background) for s in case.suspects))
        plans.add(frozenset((room, tuple(map(tuple, cells))) for room, cells in case.museum["cells"].items()))
        natures[next((s.nature["id"] for s in case.suspects if s.nature), "none")] += 1
        if not case.culprit:
            nobody += 1
            continue
        thieves += 1
        triples.add(tuple(sorted(case.trait_labels)))
        session = GameSession(case)                    # every room walked, every thing looked at, nobody questioned
        for place in case.places:
            session.inspect(place)
            for thing in session.features(place):
                session.examine(thing)
        by_traces += notebook.remaining({**session.public_snapshot(), "testimony": []}) == [case.culprit]
        session = GameSession(case)                    # every room walked, nothing looked at, everybody questioned
        for place in case.places:
            session.inspect(place)
        for s in case.suspects:                        # coming back now and then, as some only talk on a later visit
            called = " ".join(a["name"] for a in s.nature.get("agents", []) if a["kind"] != "alter") if s.nature else ""
            for k in range(12):
                session.state.path.append(f"elsewhere {k}")
                session.question(s.name, "Where were you, and did you see anyone? " + (called if k % 2 else ""))
        alibis = notebook.alibis(session.public_snapshot())
        by_alibis += [name for name, a in alibis.items() if a["status"] != "backed"] == [case.culprit]
    _save("cases", {
        "cases": n, "suspects": dict(sorted(suspects.items())), "rooms": dict(sorted(rooms.items())),
        "doors_mean": round(statistics.mean(doors), 1), "every_room_reachable": reachable,
        "doors_entrance_to_gallery": {"median": statistics.median(far), "min": min(far), "max": max(far)},
        "with_a_thief": thieves, "nobody_did_it": nobody, "solvable_by_traces": by_traces, "solvable_by_alibis": by_alibis,
        "rare_natures": dict(natures), "distinct_casts": len(casts), "distinct_floor_plans": len(plans),
        "distinct_trait_triples": len(triples)})


MOVE = re.compile(r"(?:through to|straight into|followed it to|went into) the (.+?)[,.]")
LOOK = re.compile(r"looked closely at (.+)\.$")
ASK = re.compile(r"(?:^(\w+) was in no hurry|sat down next to (\w+)|asked (\w+) who|in front of (\w+) and asked|"
                 r"showed (\w+) what)")


def _game(seed: int, mode: str, llm) -> dict:
    """One scripted game. Every agent's reply is counted as passing its checks at once, on the second try, or
    being replaced by the engine's plain line."""
    case = generate_case(seed)
    voices, scenery, director = Voices(llm), Scenery(llm), Director(llm, seed=seed)
    game = CoopGame(GameSession(case), Partner(llm, seed=seed), voices, seed=seed, mode=mode, reader=Reader(llm),
                    director=director, scenery=scenery)
    tally = {agent: Counter() for agent in ("suspects", "scenery", "director", "mara", "editor")}

    def counted(obj, method, agent):
        inner = getattr(obj, method)

        def outer(*args, **kwargs):
            before = len(getattr(obj, "rejected", []))
            result = inner(*args, **kwargs)
            failed = len(getattr(obj, "rejected", [])) - before
            last = 1 if agent == "director" else 2                      # the director gets one try
            tally[agent]["plain" if failed >= last else ("first", "second")[failed]] += 1
            return result
        setattr(obj, method, outer)

    counted(voices, "speak", "suspects")
    counted(scenery, "describe", "scenery")
    counted(director, "tell", "director")
    reading, seconds, write = Counter(), [], game.write

    def checked(text):
        events, started = len(game.events), time.time()
        lines = write(text)
        seconds.append(time.time() - started)
        new = game.events[events:]
        reading["by the reader" if any(e["type"] == "read" and e["text"] != "keywords" for e in new) else "by keywords"] += 1
        move, look, ask = MOVE.search(text), LOOK.search(text), ASK.search(text)
        if move:
            reading["moves"] += 1
            reading["moves done"] += game.view()["here"] == move.group(1)
        if look:
            reading["looks"] += 1
            reading["looks done"] += any(e["type"] == "examine" and e["text"] == look.group(1) for e in new)
        if ask:
            name = next(g for g in ask.groups() if g)
            reading["questions"] += 1
            reading["questions done"] += any(e["type"] == "answer" and e.get("target") == name for e in new)
        return lines
    game.write = checked
    play(game)
    notes = [e for e in game.events if e["actor"] == "partner" and e.get("source") in ("llm", "scripted")]
    for e in notes:
        tally["mara"]["plain" if e["source"] == "scripted" else "second" if e.get("retry") else "first"] += 1
    reasons = Counter(e["retry"] for e in notes if e.get("retry"))
    others = [s.name for s in case.suspects if s.name != case.culprit]
    alone = [e["text"] for e in notes if case.culprit and re.search(rf"\b{case.culprit}\b", e["text"])
             and not any(re.search(rf"\b{o}\b", e["text"]) for o in others)]
    refused = {"suspects": [{"reply": r, "left out": m, "made up": i, "gives something away": t}
                            for r, m, i, t in getattr(voices, "rejected", [])],
               "scenery": scenery.rejected, "director": director.rejected, "mara names only the thief": alone}
    kept = None
    if mode == "game":
        written = polish.write_up(llm, game)
        tally["editor"].update({"llm": "first", "plain": "plain"}.get(s, "kept") for s in written["sources"])
        kept = written["kept"]
    stats = game.stats()
    return {"seed": seed, "mode": mode, "tally": {a: dict(c) for a, c in tally.items()}, "reading": dict(reading),
            "retry_reasons": dict(reasons), "mara_names_thief_alone": len(alone), "mara_notes": len(notes),
            "passages": stats["human_passages"], "seconds_per_passage": round(statistics.median(seconds), 1),
            "solved": bool(stats["solved"]), "kept": kept, "refused": refused}


def live(n: int) -> None:
    llm = connect()
    if not llm:
        sys.exit("no API key")
    errors, chat = Counter(), llm.chat

    def watched(*args, **kwargs):
        try:
            return chat(*args, **kwargs)
        except LLMError:
            errors["failed calls"] += 1
            raise
    llm.chat = watched
    jobs = [(1000 + k, "story" if k % 2 == 0 else "game") for k in range(n)]
    done = OUT.parent / "games"
    done.mkdir(parents=True, exist_ok=True)

    def one(job):                                       # a finished game is kept, so a run can be picked up again
        path = done / f"{job[0]}_{job[1]}.json"
        if not path.exists():
            path.write_text(json.dumps(_game(*job, llm), ensure_ascii=False), encoding="utf-8")
        return json.loads(path.read_text(encoding="utf-8"))
    with ThreadPoolExecutor(4) as pool:
        games = list(pool.map(one, jobs))
    total = {agent: Counter() for agent in games[0]["tally"]}
    reading, reasons = Counter(), Counter()
    for g in games:
        for agent, c in g["tally"].items():
            total[agent].update(c)
        reading.update(g["reading"])
        reasons.update(g["retry_reasons"])
    kept = [g["kept"] for g in games if g["kept"] is not None]
    OUT.parent.mkdir(exist_ok=True)
    (OUT.parent / "refused.json").write_text(json.dumps(     # every reply a check turned down, to read by hand
        {f"{g['seed']} {g['mode']}": g.pop("refused") for g in games}, indent=2, ensure_ascii=False), encoding="utf-8")
    _save("live", {
        "games": n, "model": llm.name, "agents": {a: dict(c) for a, c in total.items()}, "reading": dict(reading),
        "mara_retry_reasons": dict(reasons), "mara_notes": sum(g["mara_notes"] for g in games),
        "mara_names_thief_alone": sum(g["mara_names_thief_alone"] for g in games),
        "solved": sum(g["solved"] for g in games), "passages_per_game": statistics.mean(g["passages"] for g in games),
        "seconds_per_passage": statistics.median(g["seconds_per_passage"] for g in games),
        "own_words_kept_in_write_up": round(statistics.mean(kept), 2) if kept else None,
        "calls": llm.usage["calls"], "failed_calls": errors["failed calls"], "dollars": round(llm.cost(), 3),
        "per_game": games})


if __name__ == "__main__":
    what, n = (sys.argv[1:] + ["cases"])[0], int(sys.argv[2]) if len(sys.argv) > 2 else None
    cases(n or 1000) if what == "cases" else live(n or 10)
