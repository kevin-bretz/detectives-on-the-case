"""What the evidence and the testimony say, worked out by the engine, not the LLM.
What the detective is told is only what each clue means ("the thief wore a blue scarf"); who fits it is theirs to
work out from what they have seen of the suspects. The deductions below are for the guards and the hints."""
from __future__ import annotations

import re

NOT_TRAITS = {"name", "background", "temperament", "room"}
ALIBI = re.compile(r"I was in the (.+?) all evening")
SAW = re.compile(r"I saw (\w+) in the (.+?) more than once")


def label(attribute: str) -> str:
    return attribute.replace("_", " ")


def traits(suspect: dict) -> dict[str, str]:
    return {k: str(v) for k, v in suspect.items() if k not in NOT_TRAITS and isinstance(v, (str, int))}


def meaning(view: dict, clue: str) -> list[tuple[str, str]]:
    """(attribute, value) for every trait value the clue mentions, whether or not anyone seen so far has it."""
    text, out = clue.casefold(), []
    values = view.get("trait_values") or {k: [v] for s in view.get("suspects", []) for k, v in traits(s).items()}
    for attribute, options in values.items():
        out += [(attribute, v) for v in options if re.search(rf"\b{re.escape(v.casefold())}\b", text)]
    return out


def thief_has(view: dict, attribute: str, value: str) -> str:
    phrase = view.get("trait_phrases", {}).get(attribute, {}).get("thief", "the thief had {value} " + label(attribute))
    return phrase.format(value=value)


def clue_matches(clue: str, suspects: list[dict]) -> list[tuple[str, str, list[str]]]:
    """(attribute, value, suspects with that value) for every suspect trait the clue text mentions."""
    text, found = clue.casefold(), []
    for attribute in dict.fromkeys(k for s in suspects for k in traits(s)):
        for value in dict.fromkeys(traits(s).get(attribute, "") for s in suspects):
            if value and re.search(rf"\b{re.escape(value.casefold())}\b", text):
                names = [s["name"] for s in suspects if traits(s).get(attribute, "").casefold() == value.casefold()]
                if len(names) < len(suspects):
                    found.append((attribute, value, names))
    return found


def alibis(view: dict) -> dict[str, dict]:
    """Per suspect who has given an alibi: {'place', 'status': unconfirmed | backed | broken, 'by'}."""
    out = {}
    for t in view.get("testimony", []):
        if t["topic"] == "alibi" and (m := ALIBI.search(t["text"])):
            out[t["name"]] = {"place": m.group(1), "status": "unconfirmed", "by": ""}
    for t in view.get("testimony", []):
        if t["topic"] == "saw" and (m := SAW.search(t["text"])):
            who, place = m.group(1), m.group(2)
            if who in out and out[who]["place"] == place and out[who]["status"] == "unconfirmed":
                out[who].update(status="backed", by=t["name"])
    for place, clue in view.get("discovered_clues", {}).items():
        for name, a in out.items():
            if record_place(clue) == a["place"]:
                a.update(status="broken", by=f"the {place}")
    return out


def remaining(view: dict) -> list[str]:
    """Suspects who may still fit every trace found so far (an unseen suspect may), leaving out anyone whose alibi
    is backed up."""
    suspects = view.get("suspects", [])
    fits = [s["name"] for s in suspects]
    for clue in view.get("discovered_clues", {}).values():
        for attribute, value in meaning(view, clue):
            fits = [s["name"] for s in suspects if s["name"] in fits
                    and traits(s).get(attribute, value).casefold() == value.casefold()]
    known = alibis(view)
    fits = [n for n in fits if known.get(n, {}).get("status") != "backed"]
    broken = [n for n in fits if known.get(n, {}).get("status") == "broken"]
    return broken or fits


def prime(view: dict) -> str | None:
    """The one suspect the evidence singles out, if it does."""
    left = remaining(view)
    return left[0] if len(left) == 1 and (view.get("discovered_clues") or view.get("testimony")) else None


def notes(view: dict) -> list[str]:
    """What each clue means, one line each: the detective's notebook."""
    return [f"{place}: {about_clue(view, place)}" for place in view.get("discovered_clues", {})]


def status(view: dict) -> list[str]:
    """One line per suspect with everything established about them, for the partner."""
    suspects, found = view.get("suspects", []), view.get("discovered_clues", {})
    matches = [(place, attribute, value, names) for place, clue in found.items()
               for attribute, value, names in clue_matches(clue, suspects)]
    known = alibis(view)
    secrets = {t["name"]: t["text"] for t in view.get("testimony", []) if t["topic"] == "secret"}
    lines = []
    for s in suspects:
        name, parts = s["name"], []
        for place, attribute, value, names in matches:
            parts.append(f"{'fits' if name in names else 'does not fit'} the {place} clue ({value} {label(attribute)})")
        a = known.get(name)
        if not a:
            parts.append("has not said where they were")
        elif a["status"] == "backed":
            parts.append(f"says they were in the {a['place']}, confirmed by {a['by']}")
        elif a["status"] == "broken":
            parts.append(f"says they were in the {a['place']}, but the clue from {a['by']} contradicts it")
        else:
            parts.append(f"says they were in the {a['place']}, not confirmed by anyone yet")
        if name in secrets:
            parts.append(f"admitted: \"{secrets[name]}\"")
        lines.append(f"{name}: " + ", ".join(parts))
    return lines


RECORD = re.compile(r"the ([^\W\d_][\w' ]*?) (?:was locked|lamps were)|in the ([^\W\d_][\w' ]*?) signed out")


def record_place(clue: str) -> str | None:
    """The room a record clue says was empty, if the clue is such a record."""
    m = RECORD.search(clue)
    return (m.group(1) or m.group(2)) if m else None


def heading(view: dict, clue: str) -> str | None:
    """The room a trail in this clue leads to, if it leads anywhere."""
    return next((p for p in view.get("locations", []) if re.search(rf"\b(?:towards|to|for) the {re.escape(p)}\b", clue)),
                None)


def about_clue(view: dict, place: str) -> str:
    """What one clue means, in a sentence, worked out by the engine. It never says who fits."""
    clue, suspects = view["discovered_clues"].get(place, ""), view.get("suspects", [])
    found, onward = meaning(view, clue), heading(view, clue)
    then = f" And they went on towards the {onward}." if onward else ""
    if found:
        return "So " + " and ".join(thief_has(view, a, v).removeprefix("the thief ") if k else thief_has(view, a, v)
                                   for k, (a, v) in enumerate(found)) + "." + then
    if onward:
        return f"Someone came through here in a hurry, towards the {onward}."
    if "trail goes cold" in clue:
        return "This is where the trail ends."
    room = record_place(clue)
    if room:
        return f"So the {room} was empty that night."
    named = [s["name"] for s in suspects if re.search(rf"\b{s['name']}\b", clue)]
    if named:
        return f"It concerns {named[0]}. It may mean everything, or nothing."
    return "It does not say much yet."


def next_step(view: dict, rng=None) -> str:
    """The most useful next scene, as a story suggestion the detective can write."""
    known, said = alibis(view), view.get("testimony", [])
    admitted = {t["name"] for t in said if t["topic"] == "secret"}
    found, suspects = view.get("discovered_clues", {}), view.get("suspects", [])
    for place, clue in found.items():
        named = [s["name"] for s in suspects if re.search(rf"\b{s['name']}\b", clue)]
        if named and named[0] not in admitted:
            return f"ask {named[0]} about what turned up in the {place}"
    todo = [p for p in view.get("locations", []) if p not in view.get("searched", [])]
    todo.sort(key=lambda p: p not in view.get("doors", []))      # rooms next door first
    trail = [r for clue in found.values() if (r := heading(view, clue)) in todo]
    if trail:
        return f"follow the trail to the {trail[0]}"
    silent = [s["name"] for s in suspects if s["name"] not in known]
    pick = (rng.choice if rng else (lambda xs: xs[0]))
    if todo and (not silent or len(todo) >= len(silent)):
        return f"go to the {pick(todo)}"
    if silent:
        return f"ask {pick(silent)} where they were that evening"
    gave = {t["name"] for t in said if t["topic"] == "saw"}
    witnesses = [s["name"] for s in suspects if s["name"] not in gave]
    if any(a["status"] == "unconfirmed" for a in known.values()) and witnesses:
        return f"ask {pick(witnesses)} who they saw that evening"
    return ("set the traces beside what you saw of each suspect, and their stories beside each other. "
            "Then write the accusation scene (type /accuse and a name)")

def leads(view: dict) -> list[str]:
    """What has not been done yet: the next steps a partner can suggest."""
    out, known = [], alibis(view)
    todo = [p for p in view.get("locations", []) if p not in view.get("searched", [])]
    if todo:
        out.append("places not searched yet: " + ", ".join(todo))
    silent = [s["name"] for s in view.get("suspects", []) if s["name"] not in known]
    if silent:
        out.append("not yet asked where they were: " + ", ".join(silent))
    open_ = [n for n, a in known.items() if a["status"] == "unconfirmed"]
    if open_:
        out.append("alibis nobody has confirmed: " + ", ".join(open_) + " (ask the others whom they saw)")
    if not todo and not silent and not open_:
        out.append("everything has been searched and everyone questioned: time to decide")
    return out


def board(view: dict) -> list[dict]:
    """Per suspect: how many traces they fit, their alibi, whether they admitted something."""
    suspects, found = view.get("suspects", []), view.get("discovered_clues", {})
    matches = [names for clue in found.values() for _, _, names in clue_matches(clue, suspects)]
    known, secrets = alibis(view), {t["name"] for t in view.get("testimony", []) if t["topic"] == "secret"}
    return [{"name": s["name"], "fits": sum(s["name"] in m for m in matches), "of": len(matches),
             "alibi": known.get(s["name"], {}).get("status", "not asked"),
             "alibi_place": known.get(s["name"], {}).get("place", ""), "admitted": s["name"] in secrets}
            for s in suspects]
