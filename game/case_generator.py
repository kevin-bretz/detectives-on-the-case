import json
import random
import re
from itertools import combinations, product
from pathlib import Path

from . import museum, natures
from .models import Case, Clue, Statement, Suspect

TEMPLATES = Path(__file__).resolve().parent.parent / "data" / "case_templates.json"
COUNTS = {5: "Five", 6: "Six", 7: "Seven", 8: "Eight"}


def load_templates() -> dict:
    return json.loads(TEMPLATES.read_text(encoding="utf-8"))


ODDITY = 0.035            # how often nobody did it


def _words(thing: str) -> set[str]:
    return {w.rstrip("s") for w in re.findall(r"[a-z]+", thing.casefold()) if w not in THING_STOP}


THING_STOP = set("""the a an of by in on under with to you are is its it that never big enough nearest left right hand
second third tiny little tall tallest empty bare everyone makes look sad allowed touch marked not do open sit middle
corner wall floor back front new old one""".split())


def things(rng, spots: list[str], furniture: list[str], extra: int) -> list[str]:
    """A room's own spots and a few ordinary things, none sharing a word with another, in a random order."""
    out = list(spots)
    for thing in rng.sample(furniture, len(furniture)):
        if len(out) >= len(spots) + extra:
            break
        if not any(_words(thing) & _words(o) for o in out):
            out.append(thing)
    rng.shuffle(out)
    return out


def generate_case(seed: int | None = None, oddity: bool | None = None, nature: str | None = None) -> Case:
    """The Starling Sapphire, drawn fresh each time: five to eight suspects, each put together from a shuffled name,
    reason to be in the museum tonight (which gives them a room of their own and their alibi), temperament, past and
    motive, in a museum whose rooms and plan are drawn fresh too. Three traits betray the thief, left along the way
    they fled from the gallery; no two suspects look alike. The innocents vouch for each other while a record breaks
    the thief's alibi; a red herring who looks like the thief in two ways is framed by a clue their secret explains,
    and the thief lies about having seen them and casts doubt on them. Everyone has an opinion of whom to suspect, and
    a witness or two noticed something about the thief without knowing it matters. Odds and ends lie about the rooms,
    meaning nothing. Very rarely (oddity) nobody took the stone at all, and the clues say what did."""
    rng = random.Random(seed)
    data = load_templates()
    t = data["case"]
    n = rng.randint(5, 8)
    odd_night = rng.random() < ODDITY if oddity is None else oddity

    traits = {k: t["traits"][k] for k in rng.choice(list(combinations(t["traits"], 3)))}
    every = list(product(*(spec["values"] for spec in traits.values())))
    thief_look = rng.choice(every)
    near = [c for c in every if sum(a == b for a, b in zip(c, thief_look)) == 2]   # differ in one trait only
    herring_look = rng.choice(near)
    rest = [c for c in every if c not in (thief_look, herring_look)]
    combos = [thief_look, herring_look] + rng.sample(rest, n - 2)
    order = list(range(n))
    rng.shuffle(order)
    combos = [combos[k] for k in order]
    culprit, herring = order.index(0), order.index(1)

    names = rng.sample(data["names"], n)
    visits = rng.sample(t["visits"], n)
    tempers = rng.sample(t["temperaments"], n)
    pasts = rng.sample(t["pasts"], n)
    motives = rng.sample(t["motives"], n)
    innocents = [i for i in range(n) if i != culprit]
    rng.shuffle(innocents)
    someone = rng.choice([i for i in innocents if i != herring])

    # the building: the rooms every museum has, one for each visitor, and a few more
    rooms = dict(t["rooms"]["required"])
    rooms.update({v["place"]: v["room"] for v in visits})
    service, exhibits = t["rooms"]["service"], t["rooms"]["exhibits"]
    rooms.update({k: service[k] for k in rng.sample(sorted(service), 1)})
    rooms.update({k: exhibits[k] for k in rng.sample(sorted(exhibits), max(3, rng.randint(16, 17) - len(rooms)))})
    exits = ["loading yard", "roof garden"] + list(service)
    if odd_night:                                # the trail leads up to the roof, where the bees live, and a magpie
        rooms.setdefault("roof garden", next(v["room"] for v in t["visits"] if v["place"] == "roof garden"))
        exits = ["roof garden"]
    plan, route = museum.build(rng, list(rooms), exits, end="roof garden" if odd_night else None)
    features = {p: things(rng, spec["spots"], t["furniture"], 3) for p, spec in rooms.items()}
    spots = {}

    def spot(room):
        spots[room] = rng.choice(rooms[room]["spots"])
        return spots[room]

    # the thief's way out: a trace in the gallery and two further on, the trail in between, and where it goes cold
    record_place = "security office"
    on_route = [r for r in route if r != record_place]
    stops = ["gallery"] + sorted(rng.sample(on_route[1:], 2), key=route.index)
    clues = {}
    for room, (k, spec) in zip([] if odd_night else stops, rng.sample(list(enumerate(traits.values())), 3)):
        text = rng.choice(spec["clues"]).format(value=thief_look[k], spot=spot(room))
        if room != route[-1]:
            text += rng.choice(t["trail"]["onwards"]).format(next=route[route.index(room) + 1])
        clues[room] = Clue(room, text, "trace")
    weird = t["oddity"]
    if odd_night:
        clues["gallery"] = Clue("gallery", weird["traces"]["gallery"] + rng.choice(t["trail"]["onwards"]).format(
            next=route[1]), "trace")
        for room in on_route[1:-1]:
            nxt = route[route.index(room) + 1]
            clues[room] = Clue(room, rng.choice(weird["traces"]["route"]).format(spot=spot(room))
                               + rng.choice(t["trail"]["onwards"]).format(next=nxt), "trace")
        clues[route[-1]] = Clue(route[-1], weird["traces"]["end"], "trace")
    for room in on_route:
        if room not in clues:
            nxt = route[route.index(room) + 1] if room != route[-1] else ""
            text = rng.choice(t["trail"]["through" if nxt else "end"]).format(next=nxt, spot=spot(room))
            clues[room] = Clue(room, text, "trail")
    spot(record_place)                           # the record lies with the office's own papers
    clues[record_place] = Clue(record_place, weird["record"] if odd_night else rng.choice(t["record"]["clues"]).format(
        alibi_place=visits[culprit]["place"]), "record")
    free = lambda: [r for r in rooms if r not in clues]
    herring_spec = rng.choice(t["herrings"])
    herring_room = next((r for r in (visits[herring]["place"], "staff room") if r not in clues), None) or \
        rng.choice(free())
    clues[herring_room] = Clue(herring_room, herring_spec["clue"].format(name=names[herring]), "herring")
    odd = rng.choice(t["named_junk"]) if rng.random() < 0.5 else None
    if odd:
        odd_room = rng.choice(free())
        clues[odd_room] = Clue(odd_room, odd["clue"].format(name=names[someone]), "junk")
    quirks = rng.sample(t["quirks"], n)
    nature_of, nature_find = natures.draw(rng, t, n, names, visits, tempers, culprit, herring, odd_night, nature)
    nature_room = ""
    if nature_find:                              # what gives the rare quirk away, in their own room if it is free
        who, text = nature_find
        nature_room = visits[who]["place"] if visits[who]["place"] not in clues else rng.choice(free())
        clues[nature_room] = Clue(nature_room, text, "quirk")
    junk = iter(rng.sample(t["junk"], len(t["junk"])))
    for room in free():
        if rng.random() < 0.45:
            clues[room] = Clue(room, next(junk), "junk")

    if odd_night:                                # nobody is lying: everyone's story is backed by someone
        innocents = list(range(n))
        rng.shuffle(innocents)
    statements = {i: [] for i in range(n)}
    for i in range(n):
        statements[i] += [Statement("alibi", f"I was in the {visits[i]['place']} all evening, {visits[i]['doing']}."),
                          Statement("visit", f"I am here {visits[i]['reason']}."),
                          Statement("motive", motives[i]["motive"]), Statement("past", pasts[i])]
    for k, i in enumerate(innocents):                      # each innocent saw the next one where they say they were
        j = innocents[(k + 1) % len(innocents)]
        statements[i].append(Statement("saw", f"I saw {names[j]} in the {visits[j]['place']} more than once that evening."))
    if not odd_night:
        statements[culprit].append(Statement("saw", t["lie"].format(name=names[herring])))   # a lie that points away
        statements[culprit].append(Statement("secret", rng.choice(t["slips"]).format(
            alibi_place=visits[culprit]["place"]), record_place))
        statements[culprit].append(Statement("opinion", rng.choice(t["opinions"]["thief"]).format(name=names[herring])))
    views = iter(rng.sample(t["opinions"]["innocent"], len(t["opinions"]["innocent"])) * 2)
    for i in innocents:                          # everyone suspects someone, often the wrong one
        others = [j for j in range(n) if j != i]
        target = herring if herring != i and rng.random() < 0.35 else rng.choice(others)
        statements[i].append(Statement("opinion", next(views).format(name=names[target])))
    for i, nature in nature_of.items():         # someone else has noticed the rare quirk, without understanding it
        others = [j for j in innocents if j != i]
        if others and nature.get("remarks"):
            statements[rng.choice(others)].append(Statement("remark", rng.choice(nature["remarks"]).format(name=names[i])))
    witnesses = rng.sample([i for i in innocents if i != herring], rng.choice((1, 1, 2)))
    for i in witnesses:                          # what someone noticed without knowing it matters
        if odd_night:
            text = rng.choice(weird["noticed"])
        else:
            k = rng.randrange(3)
            spec = list(traits.values())[k]
            looks = spec["looks"].format(value=thief_look[k])
            text = rng.choice(t["noticed"]).format(looks=looks, Looks=looks[:1].upper() + looks[1:])
        statements[i].append(Statement("noticed", text))
    for i, nature in nature_of.items():         # what the rare quirk brings with it: a secret of its own, a coded glimpse
        spec = next(x for x in t["natures"] if x["id"] == nature["id"])
        if spec.get("secret") and nature_room:
            statements[i].append(Statement("secret", spec["secret"].format(
                name=names[i], names=natures._and(nature["everyone"])), nature_room))
        if spec.get("encoding") and not odd_night:
            k = rng.randrange(3)
            phrase = spec["encoding"][thief_look[k]]
            statements[i] = [st for st in statements[i] if st.topic != "noticed"] + \
                [Statement("noticed", spec["noticed"].format(phrase=phrase))]
    statements[herring].append(Statement("secret", herring_spec["secret"], herring_room))
    if odd:
        statements[someone].append(Statement("secret", odd["excuse"], odd_room))

    # where everyone is when the detective arrives: often still at their own work, two to a room at most
    def spread():
        crowd, out = {}, []
        for i in range(n):
            open_ = [r for r in rooms if r not in ("gallery", record_place) and crowd.get(r, 0) < 2]
            here = visits[i]["place"] if rng.random() < 0.4 and crowd.get(visits[i]["place"], 0) < 2 else rng.choice(open_)
            crowd[here] = crowd.get(here, 0) + 1
            out.append(here)
        return out
    found_in = spread()

    # twists, some of which move people about
    who = {"herring": [herring], "someone": [someone], "everyone": list(range(n))}
    twists = [{"text": weird["twist"], "moves": {}}] if odd_night else []
    for spec in rng.sample(t["twists"], 2 - len(twists)):
        moves = {}
        if spec.get("move"):
            places = spread() if spec["to"] == "shuffle" else [spec["to"]] * n
            moves = {names[i]: places[i] for i in who[spec["move"]]}
        twists.append({"text": spec["text"].format(herring=names[herring], someone=names[someone]), "moves": moves})

    # a hidden room behind one of the rooms, that only a careful reader will find; it holds nothing that is needed
    places = {p: rng.choice(spec["descriptions"]) for p, spec in rooms.items()}
    taken = {tuple(c) for cells in plan["cells"].values() for c in cells}
    hosts = [(room, list(cell), list(out)) for room, cells in sorted(plan["cells"].items())
             if room not in ("gallery", "entrance hall", record_place) for cell in cells
             for out in museum._around(tuple(cell)) if museum._inside(out) and out not in taken]
    host, cell, out = rng.choice(hosts)
    door = rng.choice([d for d in t["secret"]["doors"] if not re.search(rf"\b(?:{d['trigger']})\b", places[host], re.I)])
    hidden = rng.choice(t["secret"]["rooms"])
    features[hidden["name"]] = things(rng, [hidden["spot"]], t["furniture"], 2)
    places[host] += door["hint"]
    k, spec = rng.choice(list(enumerate(traits.values())))
    secret = {"room": hidden["name"], "host": host, "cell": out, "door": [host, hidden["name"], cell, out],
              "trigger": door["trigger"], "opens": door["opens"], "scene": hidden["description"],
              "clue": rng.choice(weird["traces"]["route"]).format(spot=hidden["spot"]) if odd_night else
              rng.choice(spec["clues"]).format(value=thief_look[k], spot=hidden["spot"]) + t["secret"]["known"],
              "spot": hidden["spot"], "hint": door["hint"]}
    clues = {room: Clue(c.location, c.description, c.kind, spots.get(room) or rng.choice(features[room]))
             for room, c in clues.items()}       # every find lies at one thing in its room

    suspects = tuple(Suspect(names[i], dict(zip(traits, combos[i])),
                             f"{visits[i]['role']}, here tonight {visits[i]['reason']}.", tempers[i]["manner"],
                             tuple(statements[i]), visits[i]["place"], entrance=tempers[i]["entrance"],
                             deflect=tuple(x.format(name=names[i]) for x in tempers[i]["deflect"]),
                             room=found_in[i], nature=nature_of.get(i, {}),
                             quirk="" if nature_of.get(i, {}).get("entrance") else quirks[i]["card"].format(name=names[i]),
                             shows=nature_of.get(i, {}).get("entrance") or quirks[i]["shows"], doing=visits[i]["doing"])
                     for i in range(n))
    hideouts = [h for h in t["hideouts"] if h["place"] == route[-1]] or [h for h in t["hideouts"] if h["place"] in rooms]
    hideout = visits[culprit]["hideout"] if rng.random() < 0.6 else rng.choice(hideouts)
    conventions = [spec["convention"] for spec in traits.values()]
    endings = t["endings"]
    return Case(
        title=t["title"], suspects=suspects, clues=tuple(clues.values()), culprit="" if odd_night else names[culprit],
        crime=t["crime"], oddity={k: weird[k] for k in ("explanation", "answers", "ending", "wrong")} if odd_night else {},
        culprit_word=t["culprit_word"],
        premise=t["premise"].format(count=COUNTS[n], conventions=", ".join(conventions[:-1]) + " and " + conventions[-1]),
        places=places, secret=secret, features=features,
        clock={"day": "Saturday 25 October", "alarm": 22 * 60 + rng.randint(4, 24), "arrive": 23 * 60 + rng.randint(5, 25)},
        known="The thief acted alone and " + ", ".join(conventions[:-1]) + " and " + conventions[-1] + ".",
        aliases={p: spec["aliases"] for p, spec in rooms.items()}, museum=plan, route=tuple(route),
        trait_labels={k: k for k in traits},
        trait_values={k: list(spec["values"]) for k, spec in traits.items()},
        trait_phrases={k: {p: spec[p] for p in ("looks", "thief", "has")} for k, spec in traits.items()},
        confession=endings["confession"].format(reason=motives[culprit]["confession"], where=hideout["where"]),
        hideout={"place": hideout["place"], "found": hideout["found"]},
        twists=tuple(twists),
        endings={"thin": rng.choice(endings["thin"]).format(name=names[culprit]),
                 "wrong": rng.choice(endings["wrong"]).format(culprit=names[culprit])})
