"""Rare, elaborate quirks: one person who is more than one agent. Several people sharing one life, of whom only one
is out at a time and who each remember their own part of the evening; or a companion (a parrot, a puppet) who
speaks alongside them and knows things of its own. Each agent tells only what it knows; which one is speaking
changes by the quirk's own rule (each time the detective comes back, when shown a find, at random, or never), and
some things are only told under conditions (the second time, alone, after a find has been put to them). Everything
stays obtainable, so the case stays solvable; the other suspects know only the person they see."""
from __future__ import annotations

import random


def _and(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def draw(rng, t: dict, n: int, names: list[str], visits: list[dict], tempers: list[dict], culprit: int, herring: int,
         odd_night: bool, force: str | None = None) -> tuple[dict[int, dict], tuple[int, str] | None]:
    """At most one elaborate quirk a night, each by its own rarity, given to someone it suits. Returns
    {suspect: nature} and the find that gives it away, (suspect, text)."""
    specs = [x for x in t.get("natures", []) if x["id"] == force] if force else t.get("natures", [])
    for spec in rng.sample(specs, len(specs)):
        if rng.random() >= spec["rarity"] and not force:
            continue
        who = [i for i in range(n) if (spec.get("may_be_thief") or odd_night or i != culprit)
               and (spec.get("may_be_herring") or i != herring)]
        if not who:
            continue
        i = rng.choice(who)
        nature = _build(rng, spec, names[i], names, tempers[i], t)
        find = (i, spec["find"].format(name=names[i], names=_and(nature["everyone"]),
                                       companion=nature["agents"][0]["name"] if nature["agents"] else ""))\
            if spec.get("find") else None
        return {i: nature}, find
    return {}, None


def _build(rng, spec: dict, host: str, names: list[str], temper: dict, t: dict) -> dict:
    agents, card, tells = [], spec.get("card", ""), None
    if spec.get("alters"):              # people who share one life: each a name and a temperament of their own
        alter_names = rng.sample([x for x in spec["names"] if x not in names], len(spec["alters"]))
        manners = rng.sample([x for x in t["temperaments"] if x["manner"] != temper["manner"]], len(spec["alters"]))
        for alter, name, manner in zip(spec["alters"], alter_names, manners):
            others = [x for x in [host] + alter_names if x != name]
            agents.append({"name": name, "kind": "alter", "manner": manner["manner"], "entrance": manner["entrance"],
                           "deflect": [d.format(name=host) for d in manner["deflect"]], "tells": alter["tells"],
                           "card": alter["card"].format(alter=name, host=host, others=_and(others))})
        card, tells = spec["host"]["card"].format(others=_and(alter_names), name=host), spec["host"]["tells"]
    for agent in spec.get("agents", []):    # a companion who speaks alongside them
        name = rng.choice(agent["names"])
        agents.append({"name": name, "kind": agent.get("role", "companion"), "manner": agent.get("manner", ""),
                       "tells": agent.get("tells", []), "free_lines": agent.get("free_lines", False),
                       "card": agent["card"].format(name=host, host=host, companion=name)})
        card = card.replace("{companion}", name)
    return {"id": spec["id"], "switch": spec.get("switch", "never"), "gates": spec.get("gates", {}),
            "start": spec.get("start", 0), "address": spec.get("address", []), "forget": spec.get("forget", False),
            "keep_names": spec.get("keep_names", True), "gestures": spec.get("gestures", False),
            "entrance": spec.get("entrance", ""),
            "card": card.replace("{name}", host), "tells": tells, "agents": agents,
            "remarks": spec.get("remarks", []), "examples": spec.get("examples", []),
            "everyone": [host] + [a["name"] for a in agents if a["kind"] == "alter"]}


def split(suspect, state, facts: list[str], topics: list[str], earlier: int, path: int, shown_now: bool,
          asked: str = ""):
    """Which of the facts the engine allows can be told now, and by whom: (facts, topics, speaker or None for the
    person themselves, companions with what each of them tells)."""
    nature, name = suspect.nature, suspect.name
    agents = nature["agents"]

    def owner(topic: str) -> int:
        k = next((k + 1 for k, a in enumerate(agents) if topic in a["tells"]), 0)
        return k if k or not nature.get("tells") or topic in nature["tells"] or topic in ("confession", "remark") else -1
    if nature["switch"] == "never":     # companions speak alongside: each tells what they know
        companions = [{**a, "facts": [f for f, t in zip(facts, topics) if owner(t) == k + 1],
                       "topics": [t for t in topics if owner(t) == k + 1]} for k, a in enumerate(agents)]
        mine = [(f, t) for f, t in zip(facts, topics) if owner(t) == 0]
        state.withheld = sorted({t for t in topics if owner(t) != 0})
        return [f for f, _ in mine], [t for _, t in mine], None, companions
    front = state.front.get(name, nature.get("start", 0))
    switch = nature["switch"]
    if switch == "on_evidence":         # the person themselves speaks only when shown a find
        front = 0 if shown_now else nature.get("start", 0)
    elif switch == "on_address":        # a companion speaks when spoken to by name
        called = [k + 1 for k, a in enumerate(agents)
                  if a["name"].casefold() in asked or any(w in asked for w in nature.get("address", []))]
        front = called[0] if called else 0
    elif {"every_return": bool(earlier) and path > state.talked_at.get(name, 0),
          "random_turn": bool(earlier)}.get(switch, False):      # someone else is out now
        rng = random.Random(f"{name} {path} {earlier}")
        front = rng.choice([k for k in range(len(agents) + 1) if k != front])
    state.front[name] = front
    mine = [(f, t) for f, t in zip(facts, topics) if owner(t) == front]
    state.withheld = sorted({t for t in topics if owner(t) != front})   # asked, but not this one's to tell
    return [f for f, _ in mine], [t for _, t in mine], agents[front - 1] if front else None, []
