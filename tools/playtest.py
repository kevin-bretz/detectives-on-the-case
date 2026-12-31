"""Development tool: a scripted detective plays the game so the partner and the suspects can be judged.

    python tools/playtest.py show [seed] [scenario]     one session as a readable transcript
    python tools/playtest.py measure [n]                n sessions per scenario, measured (playtest/summary.txt)
    python tools/playtest.py difficulty [n]             how much investigating a case takes, by simulation
"""
from __future__ import annotations

import json
import re
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ai import notebook                         # noqa: E402
from ai.llm import connect                      # noqa: E402
from ai.partner import Partner                  # noqa: E402
from ai.director import Director                # noqa: E402
from ai.reader import Reader                    # noqa: E402
from ai.voices import Voices                    # noqa: E402
from game import record                         # noqa: E402
from game.case_generator import generate_case   # noqa: E402
from game.coop import CoopGame                  # noqa: E402
from game.game_loop import GameSession          # noqa: E402
from game.museum import neighbours              # noqa: E402

OUT = ROOT / "playtest"
# things the game does not offer: a partner that proposes them is making the world up
OFF_GAME = re.compile(r"interrogat|fingerprint|footage|camera|cctv|\blab\b|forensic|warrant|phone records|"
                      r"\bcall (?:in|for)\b|backup|\barrest\b", re.I)


def toward(session: GameSession, target: str) -> str:
    """The next room on the shortest way through the doors to a room."""
    near, start = neighbours(session.museum()), session.state.here
    back, todo = {start: None}, [start]
    while todo and target not in back:
        room = todo.pop(0)
        for n in near[room]:
            if n not in back:
                back[n] = room
                todo.append(n)
    while back.get(target) != start:
        target = back[target]
    return target


def play(game: CoopGame, out=None) -> None:
    """A writer who investigates by writing: follows the trail, walks every room, questions everyone they find,
    confronts, asks for ideas."""
    say = (lambda lines: [out(line) for line in lines]) if out else (lambda lines: None)
    view, case = game.view, game.session._case
    record = next(c.location for c in case.clues if c.kind == "record")
    write = lambda text: (out("YOU: " + text) if out else None, say(game.write(text)))
    asked = []

    def question_whoever_is_new():
        for name in [n for n in view()["met"] if n not in asked]:
            asked.append(name)
            write(f"{name} was in no hurry to leave. I asked where they had been all evening, and whether they had seen "
                  "anyone.")
            if len(asked) == 1:
                write(f"I sat down next to {name} and asked them to tell me about themselves, and what brings them "
                      "here tonight.")
            if len(asked) <= 3:
                write(f"I lowered my voice and asked {name} who they thought had taken it.")

    def look_around():
        """A close look at one thing in a room not looked at yet: where its find lies, if it has one (this writer
        knows), or anything."""
        here = view()["here"]
        if not view()["examined"].get(here):
            clue = game.session._clue(here)
            write(f"I crouched and looked closely at {clue.spot if clue else game.session.features()[0]}.")

    def walk(place, words):
        while view()["here"] != place:
            room = toward(game.session, place)
            write(words.format(place=room) if room == place else f"I went through to the {room}.")
            look_around()
            question_whoever_is_new()
    question_whoever_is_new()
    walk("gallery", "I went straight into the {place}, rain still dripping off my coat.")
    write("I stood still for a long moment and let my eyes get used to the dark before I touched anything.")
    while (step := notebook.next_step(view())).startswith("follow the trail to the "):
        walk(step.removeprefix("follow the trail to the "), "I followed it to the {place}, keeping to the wall.")
    say(game.say("What do you make of it so far?"))
    for place in case.places:
        if place not in view()["searched"]:
            walk(place, "Then I went into the {place}. Nobody had bothered to turn the lights on.")
    say(game.idea())
    for name in view()["met"]:
        write(f"I put what we found in the {record} in front of {name} and asked them to explain it.")
    for place, clue in view()["discovered_clues"].items():
        for name in [n for n in view()["met"] if re.search(rf"\b{n}\b", clue)]:
            write(f"I showed {name} what turned up in the {place} and waited.")
    say(game.say("So who do you think did it?"))
    left = notebook.remaining(view())
    if left:
        suspect = left[0]
        cited = " and ".join(game.session.evidence_against(suspect))
        say(game.accuse(suspect, f"I told {suspect} what I knew: the {cited}." if cited else f"I pointed at {suspect}."))
    else:                                    # the evidence clears everyone: the rare night nobody did it
        say(game.accuse("nobody", "I told them all that nobody in this building had taken it."))
    game.close("We turned off the lights and left the building to its ghosts.")

def show(seed: int, scenario: str | None) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    llm = connect()
    case = generate_case(seed)
    game = CoopGame(GameSession(case), Partner(llm, seed=seed), Voices(llm), seed=seed,
                    reader=Reader(llm) if llm else None,
                    director=Director(llm, seed=seed))
    print(f"== {case.title} | culprit {case.culprit} | {llm.name if llm else 'scripted'}")
    last = [None]

    def out(line):
        if isinstance(line, str):
            print("\n" + line)
        elif line.kind in ("partner", "suspect", "idea"):
            print(f"  {line.who:>6}> {line.text}")
        elif line.kind in ("clue", "story", "verdict", "twist", "ending", "looks", "secret"):
            print(f"  [{line.kind}: {line.text}]")

    original = {name: getattr(game, name) for name in ("say", "idea", "accuse")}
    for name, fn in original.items():
        def wrapped(*args, _fn=fn, _name=name, **kw):
            if kw.get("by", "human") == "human":
                print(f"\nYOU {_name} {' / '.join(map(str, args))}")
            return _fn(*args, **kw)
        setattr(game, name, wrapped)
    play(game, out)
    stats = game.stats()
    if hasattr(llm, "cost"):
        print(f"cost: ${llm.cost():.4f} for {llm.usage['calls']} calls")
    print(f"\nstats: retries {stats['retry_reasons']}, scripted {stats['partner_scripted_turns']}/{stats['partner_notes']}, "
          f"{stats['partner_seconds_per_turn']}s per note, answers {stats['answers']}, twists {stats['twists']}, "
          f"Mara wrote {stats['partner_passages']}, solved {stats['solved']}")


def measure(n: int) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    llm = connect()
    rows = []
    for scenario in ("museum",):
        for seed in range(n):
            game = CoopGame(GameSession(generate_case(seed + 100 * n)), Partner(llm, seed=seed), Voices(llm), seed=seed,
                            reader=Reader(llm) if llm else None,
                            director=Director(llm, seed=seed))
            play(game)
            base = record.save(game, {"llm": llm.name if llm else "scripted", "scenario": scenario, "seed": seed},
                               folder=OUT / "sessions")
            log = json.loads(base.with_suffix(".json").read_text(encoding="utf-8"))
            partner = [e for e in log["events"] if e["actor"] == "partner" and e.get("focus") != "verdict"]
            log["stats"]["partner_retries"] = log["stats"].get("partner_retries", 0)
            said = [e["text"] for e in partner]
            culprit, others = log["solution"], [s for s in log["suspects"] if s != log["solution"]]
            rows.append({
                "seconds_per_turn": log["stats"]["partner_seconds_per_turn"],
                "retries": log["stats"]["partner_retries"] / max(1, len(partner)),
                "scripted": log["stats"]["partner_scripted_turns"] / max(1, len(partner)),
                "off_game": sum(bool(OFF_GAME.search(t)) for t in said) / max(1, len(said)),
                "names_culprit_alone": sum(bool(re.search(rf"\b{culprit}\b", t)) and not any(
                    re.search(rf"\b{o}\b", t) for o in others) for t in said) / max(1, len(said)),
                "suggests_a_move": sum(bool(re.search(r"\b(search|ask|question|write|accuse)\b", t, re.I))
                                       for t in said) / max(1, len(said)),
                "words_per_line": statistics.mean(len(t.split()) for t in said) if said else 0,
                "solved": float(bool(log["stats"]["solved"])),
            })
            print(".", end="", flush=True)
    mean = {k: round(statistics.mean(r[k] for r in rows), 2) for k in rows[0]}
    text = f"{len(rows)} sessions, {llm.name if llm else 'scripted'}\n" + "\n".join(f"  {k:22s}{v}" for k, v in mean.items())
    if hasattr(llm, "cost"):
        text += f"\n  cost                  ${llm.cost():.3f} for {llm.usage['calls']} calls"
    OUT.mkdir(exist_ok=True)
    (OUT / "summary.txt").write_text(text + "\n", encoding="utf-8")
    print("\n" + text)


def difficulty(n: int) -> None:
    """Detectives who investigate in a random order (a room, or a question to someone they have found), stop after
    k actions and accuse whoever the evidence leaves standing, a random pick among them and the people not found yet.
    A gullible one picks the person the red herring or the thief's lie points at. A trail-follower walks the trail
    from the gallery first."""
    import random
    steps = 80
    runs = {"random": [[0] * (steps + 1) for _ in range(2)] + [[]], "trail": [[0] * (steps + 1) for _ in range(2)] + [[]]}
    rooms = []
    for style, (honest, gullible, certain) in runs.items():
        for seed in range(n):
            case, rng = generate_case(seed), random.Random(f"detective {seed}")
            if not case.culprit:
                continue                          # the rare night nobody did it is not a matter of evidence
            herring = next(s.name for s in case.suspects for c in case.clues if c.kind == "herring" and s.name in c.description)
            session, known, done = GameSession(case), None, set()
            session.inspect("entrance hall")
            rooms.append(len(case.places))
            for k in range(steps + 1):
                view = session.public_snapshot()
                broken = [x for x, a in notebook.alibis(view).items() if a["status"] == "broken"]
                left = notebook.remaining(view)
                pool = left + ["?"] * (0 if broken else view["unmet"])
                heard = herring in " ".join(view["discovered_clues"].values()) or any(
                    herring in t["text"] for t in view["testimony"] if t["topic"] == "saw" and t["name"] == case.culprit)
                honest[k] += case.culprit == rng.choice(pool or ["?"])
                gullible[k] += case.culprit == (herring if heard and herring in left else rng.choice(pool or ["?"]))
                if known is None and left == [case.culprit] and (not view["unmet"] or broken):
                    known = k
                trail = notebook.next_step(view)
                looked = view["examined"].get(view["here"], [])
                things = [("examine", t) for t in session.features() if t not in looked]
                options = [("search", p) for p in session.doors()] + things + \
                    [(q, x) for x in view["met"] for q in ("where", "saw") if (q, x) not in done]
                if style == "trail" and things and view["here"] in case.route:
                    options = things
                elif style == "trail" and trail.startswith("follow the trail to the "):
                    options = [("search", toward(session, trail.removeprefix("follow the trail to the ")))]
                elif style == "trail" and "gallery" not in view["searched"]:
                    options = [("search", toward(session, "gallery"))]
                if options:
                    kind, what = rng.choice(options)
                    done.add((kind, what))
                    if kind == "search":
                        session.inspect(what)
                    elif kind == "examine":
                        session.examine(what)
                    else:
                        session.question(what, "Where were you all evening?" if kind == "where" else "Who did you see?")
            certain.append(known if known is not None else steps + 1)
    n = len(certain)
    print(f"{n} cases of 5 to 8 suspects in museums of {min(rooms)} to {max(rooms)} rooms (median "
          f"{statistics.median(rooms)}): a step is one door, one close look at a thing, or one question to someone already found")
    for style, (honest, gullible, certain) in runs.items():
        print(f"\n{style}: actions  right (weighs the evidence)  right (trusts the herring)")
        for k in range(0, steps + 1, 10):
            print(f"  {k:>3}    {100 * honest[k] / n:>5.0f}%                      {100 * gullible[k] / n:>5.0f}%")
        certain.sort()
        print(f"actions until only the thief is left: median {certain[n // 2]}, "
              f"quartiles {certain[n // 4]}-{certain[3 * n // 4]}, fewest {certain[0]}")


if __name__ == "__main__":
    args = sys.argv[1:] or ["show"]
    if args[0] == "difficulty":
        difficulty(int(args[1]) if len(args) > 1 else 500)
    elif args[0] == "measure":
        measure(int(args[1]) if len(args) > 1 else 3)
    else:
        show(int(args[1]) if len(args) > 1 else 1, args[2] if len(args) > 2 else None)
