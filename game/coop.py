"""The writing room. The detective writes the story; every passage is read by the engine, which lets the world answer
(mention a room and you are there, with whoever is in it; write yourself questioning someone and they reply), and by
Mara, who adds a note in the margin. GameSession stays the only owner of the facts: Mara and the suspects' voices see the public snapshot."""
from __future__ import annotations

import json
import random
import re
import time
from dataclasses import dataclass

from ai import notebook, style
from ai.agents import Board
from ai.partner import Move, Partner
from ai.prompts import Brief
from ai.scenery import Scenery
from ai.voices import Voices

from .case_generator import _words
from .game_loop import GameSession

CARDS = (   # twist cards for /idea, in the spirit of Eno and Schmidt's Oblique Strategies
    "Describe the place as if you were seeing it for the last time.", "Someone lies, but not about the case.",
    "Tell the next moment through a smell.", "A memory from long ago interrupts.", "The weather changes.",
    "Describe your partner the way a stranger would.", "Slow down: one second, described in full.",
    "Skip ahead an hour. What changed in you?", "Let the place remind you of somewhere else.",
    "Say what you are afraid of.", "A small kindness, in the middle of it all.", "Something mundane goes wrong.",
    "Write the next lines as if they were a confession.", "The building itself has an opinion.",
    "A sound you cannot place.", "Your hands are doing something. What?", "Make it funnier than it should be.",
    "Start in the middle of a conversation.", "Let a suspect be kind to you.", "End the scene one line early.",
)
ASKING = re.compile(r"\?|\"|“|'[^']+'|\b(?:ask|asked|asking|question|questioned|told|tell|said|say|show|showed|"
                    r"confront|confronted|press|pressed|demand|demanded|wanted to know|put it to|where|why)\b", re.I)
NEXT = ("Maybe the next scene: {step}.", "If it were my story, I would {step} next.", "Next page, perhaps: {step}.",
        "When you are ready: {step}.", "Something to try next: {step}.", "One idea for what comes next: {step}.")
# the engine's statements in several phrasings, so Mara's notes do not repeat themselves
# what the reader has not been shown yet, as a suggestion for the next scene
READER = {"find": ("show the reader what turned up in the {0}", "let the reader see what you found in the {0}",
                   "put what was in the {0} into words, so the reader has it too"),
          "person": ("give {0} a line or two on the page", "describe {0} for the reader, the way you first saw them",
                     "let the reader meet {0}")}
SEARCHING = re.compile(r"\b(?:push|pull|press|lean|leant|move|shift|open|behind|tap|knock|lift|straighten|turn|"
                       r"reach|slide|slid|examin|search|tr(?:y|ied)|inspect|feel|felt|touch|prod|poke|test)\w*", re.I)
LOOKING = re.compile(SEARCHING.pattern + r"|\b(?:look|peer|check|stud|kneel|knelt|crouch|rummag|sniff|scan|"
                     r"go(?:es)? over|went over|run my hand|ran my hand|under|inside|underneath|beneath)\w*", re.I)
GENERAL = re.compile(r"\b(?:search\w*|comb\w*|go(?:es)? over|went over|look\w* (?:a)?round|turn\w* over)\b[^.!?]{0,30}"
                     r"\b(?:room|place|everything|everywhere|it all|the lot)\b|\blook\w* (?:a)?round\b", re.I)
NOTHING = ("Nothing at {thing} but what belongs there.", "A close look at {thing} turns up nothing.",
           "{Thing}: dust, and the ordinary. Nothing that belongs to tonight.",
           "Nothing hidden at {thing}, nothing out of place.", "{Thing} gives up nothing, however long it is studied.")
REPORTED = re.compile(r"\b(?:said|says|say|claim\w*|told|tells|insist\w*|swore|swears|mention\w*|according|admit\w*)\b",
                      re.I)
PLAIN = set("""that this with from have they them then there their what when where which while into been were your
some only very just more also like over under near past here long little tiny single floor door someone somebody
whoever went came come fast still stands stood lies left right open wide towards heading through leads taken recently
fresh nothing stopped goes cold trail back again found looked thing things room""".split())
BEAT = ("scene", "looks", "clue", "suspect", "twist", "secret", "story", "ending")   # what a write-up must tell
NOTED = ("Noted.", "Right.", "Go on.", "Hm.", "Keep going.", "Got it.", "Mm-hm.")
HELP = re.compile(r"\b(?:who|help|stuck|hint|clue|think|suspect|did it|thief|culprit|next|now what|lost|idea)\b|\?", re.I)
VOICE = 0.25           # largest share of the story Mara may write
MARA_WRITES = 0.25     # how often she is offered a line of her own
START = "entrance hall"


@dataclass
class Line:
    kind: str          # scene | clue | suspect | partner | story | twist | verdict | ending | engine
    text: str
    who: str = ""


class CoopGame:
    def __init__(self, session: GameSession, partner: Partner, voices: Voices | None = None, seed: int | None = None,
                 mood=None, mode: str = "story", reader=None, director=None, scenery=None):
        self.session, self.partner = session, partner
        self.director = director            # ai.director.Director: the night's own events, now and then
        self.reader = reader                # ai.reader.Reader: the model reads each passage; else keywords do
        self.scenery = scenery or Scenery(None)   # ai.scenery.Scenery: describes a room the first time
        self.mode = mode                    # story: the detective writes it | game: short directions, written up after
        self.beats: list[dict] = []         # each part of the night: the detective's words and what happened
        self.voices = voices or Voices(None)
        self.board = Board()                # what the whole building has heard tonight: every agent may know it
        self.voices.board = self.board
        self.mood = mood                    # optional: view -> a note on the tone of the story, for Mara
        self.rng = random.Random(seed)
        self.started = time.time()
        self.events: list[dict] = []
        self.found_by: dict[str, str] = {}
        self.passages = 0
        self.twist_at = sorted(self.rng.sample(range(2, 4), 1) + self.rng.sample(range(5, 8), 1))
        self.twists = list(session._case.twists)
        self.firsts: set[str] = set()       # what has happened at least once, for the interface's hints
        self.hints = 0                      # how far up the ladder of help the detective has asked
        self.found_at: dict[str, int] = {}  # place or person -> the passage it turned up in
        self.nudged: list[tuple[str, str]] = []
        self.timeline: list[str] = []       # one line per passage: what happened in it
        self.last_nudge = 0
        self.arrival = self._enter(START, [], [])     # the story begins at the front doors

    def view(self) -> dict:
        return self.session.public_snapshot()

    @property
    def finished(self) -> bool:
        return self.session.state.finished

    # ---- reading a passage ----

    def _places_in(self, text: str) -> list[str]:
        """Every room the passage takes the detective to, in order. A room inside quotes, or in what someone said,
        does not count."""
        case, hits = self.session._case, []
        for k, sentence in enumerate(re.split(r"(?<=[.!?…])(?<![A-Z]\.)\s+", text)):
            sentence = re.sub(r'"[^"]*"|“[^”]*”', lambda m: " " * len(m.group()), sentence).casefold()
            for place in self.session.rooms:
                for word in [place] + case.aliases.get(place, []):
                    for m in re.finditer(rf"\b{re.escape(word.casefold())}\b", sentence):
                        if not REPORTED.search(sentence[:m.start()]):
                            hits.append((k, m.start(), place))
        return list(dict.fromkeys(p for _, _, p in sorted(hits)))

    def _questioned_in(self, text: str) -> list[tuple[str, str]]:
        """(suspect, the sentences about them) for every suspect the passage questions or confronts."""
        out = []
        sentences = re.split(r"(?<=[.!?…])\s+", text)
        for s in self.session._case.suspects:
            if s.name not in self.session.state.met:
                continue
            names = "|".join(re.escape(n) for n in [s.name] + [a["name"] for a in s.nature.get("agents", [])])
            about = [x for k, x in enumerate(sentences)            # the sentence naming them and the next one
                     if re.search(rf"\b(?:{names})\b", x) or (k and re.search(rf"\b(?:{names})\b", sentences[k - 1]))]
            if about and ASKING.search(" ".join(about)):
                out.append((s.name, " ".join(about)))
        return out[:2]

    # ---- the detective's moves ----

    def open(self) -> list[Line]:
        return self._mara("open", "The case has just landed on your desks.")

    def write(self, passage: str) -> list[Line]:
        passage = passage.strip()
        if not passage:
            return []
        self.session.write(passage)
        self.passages += 1
        self._log("human", "write", passage)
        lines, found, said, done = [], [], [], []
        case = self.session._case
        people = [{"name": s.name, "role": re.sub(r"^(?:A|An|The) ", "", s.background.split(", here tonight")[0])}
                  for s in case.suspects]
        agents = {a["name"]: (s.name, a["kind"]) for s in case.suspects if s.name in self.session.state.met
                  for a in s.nature.get("agents", [])}      # a companion or another self answers for their person
        within = {a: host for a, (host, _) in agents.items()}
        people += [{"name": a, "role": f"{kind}, with {host}"} for a, (host, kind) in agents.items()]
        read = self.reader.read(passage, self.view(), people, self.session.state.here,
                                {p: self.session.rooms[p] for p in self.view()["searched"]},
                                doors=self.session.doors()) if self.reader else None
        self._log("world", "read", json.dumps(read) if read else "keywords")
        new_rooms = 0
        for place in (read["rooms"] if read else self._places_in(passage)):   # one door at a time, two new rooms at most
            if place == self.session.state.here:
                continue
            if place not in self.session.doors():
                lines.append(Line("engine", self._no_door(place)))
                break
            new_rooms += place not in self.view()["searched"]
            if new_rooms > 2:
                break
            lines += self._enter(place, found, done)
        secret = self.session._case.secret
        if secret and not self.session.state.secret_found and self.session.state.here == secret["host"] and any(
                re.search(rf"\b(?:{secret['trigger']})\b", s, re.I) and SEARCHING.search(s)
                for s in re.split(r"(?<=[.!?…])\s+", passage)):
            room = self.session.reveal_secret()
            self.firsts.add("secret")
            lines.append(Line("secret", secret["opens"], room))
            self._log("world", "secret", secret["opens"], target=room)
            done.append(f"found a hidden door in the {secret['host']}")
            lines += self._enter(room, found, done)
        looked = read.get("looks_at", []) if read else self._looked_at(passage)
        lines += self._look(looked, read.get("searches_room", False) if read else bool(GENERAL.search(passage)),
                            found, done)
        for name in self.view()["heard"]:
            if re.search(rf"\b{name}\b", passage):
                lines.append(Line("engine", f"{name} is somewhere in the building, but you have not found them yet."))
        asked = [(within.get(q["name"], q["name"]), self._about(q["name"], passage) + (
                  f" ({q['name']})" if q["name"] in within else ""), q["topics"], q["evidence"]) for q in read["questions"]
                 if within.get(q["name"], q["name"]) in self.session.state.met][:3] if read else \
            [(name, question, None, None) for name, question in self._questioned_in(passage)]
        for name, question, topics, evidence in asked:
            for who, reply in self._answer(name, question, topics, evidence):
                self.firsts.add("suspect")
                lines.append(Line("suspect", reply, who))
                said.append(f'{who} answered: "{reply}"')
            done.append(f"{name} talked")
        twist = ""
        if self.passages in self.twist_at and self.twists:
            event = self.twists.pop(0)
            twist = event["text"]
            for name, room in event["moves"].items():     # the night moves people about
                self.session.move(name, room)
            self.session.state.overheard.append(twist)
            self.board.post(twist)
            lines.append(Line("twist", twist))
            self._log("world", "twist", twist, moves=event["moves"])
            done.append(re.split(r"(?<=[.:!?])\s", twist)[0].rstrip(".:"))
        if self.director and self.director.due(self.passages, bool(twist)):
            happened, spoken = self._happen()
            twist = happened
            lines += spoken
            done.append(re.split(r"(?<=[.:!?])\s", happened)[0].rstrip(".:"))
        self.session.state.minutes += 2 + sum(3 for d in done if d.startswith(("went to", "back in"))) + \
            4 * len(asked) + 2 * sum(1 for l in lines if l.kind in ("clue", "search"))   # the night goes on
        self.timeline.append(f"{self.passages}. " + (", ".join(done) if done else "you wrote"))
        arrival = [] if self.beats else self.arrival               # the entrance hall belongs to the first part
        self.beats.append({"kind": "passage", "text": passage, "known": list(self.view()["met"]),
                           "events": [(l.kind, l.who, l.text) for l in arrival + lines if l.kind in BEAT]})
        event = f'The detective wrote: "{passage}"' + "".join(f" {s}" for s in said) + \
            (f" Then this happened: {twist}" if twist else "")
        return lines + self._mara("passage", event)              # what anything means is the detective's to work out

    def _happen(self) -> tuple[str, list[Line]]:
        """The director's turn: something happens that the engine allows, the night tells it, and the engine makes it
        so. Someone who comes looking for the detective says what is on their mind."""
        case, view, state = self.session._case, self.view(), self.session.state
        here, met = state.here, set(state.met)
        rooms = [r for r in self.session.rooms if r not in ("gallery", "security office", here)]
        where = {s.name: self.session.where(s.name) for s in case.suspects}
        options = []
        for s in self.rng.sample(case.suspects, 2):              # a move or two among the options, not a menu of them
            to = self.rng.choice([r for r in rooms if r != where[s.name]])
            options.append({"kind": "move", "who": s.name if s.name in met else "", "room": "", "to": to,
                            "name": s.name, "seen": s.name in met,
                            "offer": f"{s.name if s.name in met else 'someone the detective has not met'} leaves "
                                     f"{'the ' + where[s.name] if s.name in met else 'where they were'} for somewhere "
                                     "else (the detective does not see where)"})
        for name in [n for n in met if where[n] != here][:2]:
            options.append({"kind": "approach", "who": name, "room": "", "to": here, "name": name,
                            "offer": f"{name} comes looking for the detective, to tell them something"})
        for room in [r for r in self.session.rooms if r not in view["searched"] and r in where.values()][:1]:
            options.append({"kind": "noise", "who": "", "room": room,
                            "offer": f"something happens in the {room}, where nobody has looked yet"})
        leaver = self.rng.choice(case.suspects)
        options.append({"kind": "leave", "who": leaver.name if leaver.name in met else "", "room": "",
                        "to": "entrance hall", "name": leaver.name,
                        "offer": f"{leaver.name if leaver.name in met else 'someone'} heads for the front doors"})
        options += [{"kind": "weather", "who": "", "room": "", "offer": "the storm"},
                    {"kind": "building", "who": "", "room": "", "offer": "the old building itself"}]
        story = [s.partition(": ")[2] for s in view["story_history"]]
        forbidden = [s.name for s in case.suspects] + list(self.session.rooms) + \
            [v for vs in case.trait_values.values() for v in vs] + list(case.trait_values)
        event = self.director.tell(options, story, self.mood(view) if self.mood else "", forbidden)
        if event.get("to"):
            self.session.move(event["name"], event["to"])
        text = event["text"]
        state.overheard.append(text)
        self.board.post(text)
        lines = [Line("twist", text)]
        self._log("world", "event", text, happening=event["kind"], target=event.get("name", ""), to=event.get("to", ""))
        if event["kind"] == "approach":
            for who, reply in self._answer(event["name"], "(You come looking for the detective, of your own accord, "
                                                         "to tell them what is on your mind.)", ["opinion"], []):
                lines.append(Line("suspect", reply, who))
        return text, lines

    def _no_door(self, place: str) -> str:
        here, doors = self.session.state.here, self.session.doors()
        ways = ", ".join(f"the {d}" for d in doors[:-1]) + (" and " if len(doors) > 1 else "") + f"the {doors[-1]}"
        return f"No door leads from the {here} to the {place}. From here you can go to {ways}."

    def _looked_at(self, passage: str) -> list[str]:
        """Without the reader: the sentences in which the detective looks closely at something."""
        sentences = re.split(r"(?<=[.!?…])\s+", re.sub(r'"[^"]*"|“[^”]*”', " ", passage))
        return [s for s in sentences if LOOKING.search(s)]

    def _look(self, looked: list[str], general: bool, found: list, done: list) -> list[Line]:
        """Looking closely at things in the room: at most two a passage. A find turns up only at its own spot; a
        search of the room in general looks at one thing, at random."""
        place, things, picked = self.session.state.here, self.session.features(), []
        for phrase in looked:
            words = _words(phrase)
            best = max(things, key=lambda t: (len(words & _words(t)), len(words & _words(t)) / len(_words(t) or {1})),
                       default=None)
            if best and words & _words(best) and best not in picked:
                picked.append(best)
        if general and not picked and things:
            seen = self.session.state.examined.get(place, [])
            picked = [self.rng.choice([t for t in things if t not in seen] or things)]
        lines = []
        for thing in picked[:2]:
            fresh = place not in self.view()["discovered_clues"]
            clue = self.session.examine(thing)
            self._log("human", "examine", thing, target=place, found=bool(clue))
            if clue and not fresh:
                lines.append(Line("search", f"{thing[:1].upper() + thing[1:]}: where find "
                                  f"{list(self.view()['discovered_clues']).index(place) + 1} turned up.", place))
            elif clue:
                self.firsts.add("clue")
                self.found_by[place] = "human"
                self.found_at[place] = self.passages
                found.append(place)
                lines.append(Line("clue", clue, place))
                done.append(f"find {list(self.view()['discovered_clues']).index(place) + 1} turned up at {thing}")
            elif not clue:
                said = self.rng.choice(NOTHING)
                lines.append(Line("search", said.format(thing=thing, Thing=thing[:1].upper() + thing[1:]), place))
                done.append(f"looked at {thing}")
        return lines

    def _describe(self, place: str, scene: str) -> str:
        case, session = self.session._case, self.session
        hint = case.secret.get("hint", "") if place == case.secret.get("host") else ""
        here = [s for s in case.suspects if session.where(s.name) == place]
        people = [{"name": s.name, "doing": s.doing if s.alibi_place == place else "waiting, with nothing to do"}
                  for s in here]
        forbidden = [s.name for s in case.suspects] + list(case.places) + \
            [v for vs in case.trait_values.values() for v in vs]
        return self.scenery.describe(place, scene.replace(hint, "").strip(), session.doors(place),
                                     session.features(place), people, forbidden, keep=hint)

    def _enter(self, place: str, found: list, done: list) -> list[Line]:
        """The story walks into a room: the first time, a description of it with everything in it, and whoever is
        there now. What lies there turns up only to a closer look."""
        result, lines = self.session.inspect(place), []
        if result["new"]:
            self.firsts.add("place")
            lines.append(Line("scene", self._describe(place, result["scene"]), place))
        done.append(("went to the " if result["new"] else "back in the ") + place)
        for looks in result["people"]:             # whoever is in the room: what they look like
            name, _, text = looks.partition(": ")
            self.firsts.add("looks")
            self.found_at[name] = self.passages
            lines.append(Line("looks", text, name))
            self._log("world", "meet", looks, target=name)
            done.append(f"found {name}")
        if result["new"]:
            self._log("world", "visit", lines[0].text, target=place)
        return lines

    @staticmethod
    def _about(name: str, text: str) -> str:
        """The sentences of a passage about one person (and the one after each), or all of it."""
        sentences = re.split(r"(?<=[.!?…])\s+", text)
        about = [x for k, x in enumerate(sentences)
                 if re.search(rf"\b{name}\b", x) or (k and re.search(rf"\b{name}\b", sentences[k - 1]))]
        return " ".join(about) or text

    def _answer(self, name: str, question: str, topics=None, evidence=None) -> list[tuple[str, str]]:
        """Whoever answers, and what they say: (who, words) pairs."""
        answer = self.session.question(name, question, topics, evidence)
        if "error" in answer:
            return []
        case = self.session._case
        others = [s.name for s in case.suspects] + list(case.places) + [s.alibi_place for s in case.suspects]
        replies = self.voices.speak_all(answer, question, self.view(), others)
        for who, reply in replies:
            self._log("world", "answer", question, target=who, reply=reply, topics=answer["topics"])
        return replies

    def say(self, message: str) -> list[Line]:
        asks = bool(HELP.search(message))
        self.hints += asks
        self._log("human", "say", message.strip(), hint=self.hints if asks else 0)
        return self._mara("answer", f'The detective says to you: "{message.strip()}"',
                          point=self._hint(self.hints) if asks else "")

    def idea(self) -> list[Line]:
        card = self.rng.choice(CARDS)
        self._log("human", "idea", card)
        return self._mara("idea", "The detective asks you for ideas for their next passage.", card=card)

    def accuse(self, name: str, scene: str = "") -> list[Line]:
        """The accusation scene, written by the detective, goes into the story; the evidence it names decides
        whether the thief confesses."""
        suspect = self.session.suspect(name)
        if self.session.nobody(name) and not self.finished:
            return self._nobody(name, scene)
        if suspect is None or self.finished or suspect.name not in self.session.state.met:
            return [Line("engine", self.session.accuse(name))]
        if scene.strip():
            self.session.write(scene)
            self._log("human", "write", scene.strip(), accusation=True)
        verdict = self.session.accuse(name, scene)
        state, case = self.session.state, self.session._case
        self._log("human", "accuse", verdict, target=state.accused, won=state.won, cited=state.cited)
        lines = [Line("verdict", verdict)]
        if state.won and len(state.cited) >= 2:
            culprit = self.session.suspect(case.culprit)
            answer = {"name": culprit.name, "facts": [case.confession], "topics": ["confession"],
                      "background": culprit.background, "temperament": culprit.temperament}
            others = [s.name for s in case.suspects] + list(case.places)
            lines.append(Line("suspect", self.voices.speak(answer, scene or "Did you do it?", self.view(), others),
                              culprit.name))
            lines.append(Line("clue", case.hideout["found"], case.hideout["place"]))
        else:
            lines.append(Line("ending", case.oddity["wrong"].format(name=state.accused) if case.oddity else
                              case.endings["thin" if state.won else "wrong"]))
        outcome = (f"{state.accused} broke down and confessed: the case held." if state.won and len(state.cited) >= 2
                   else f"{state.accused} was the thief, but the case was too thin for a confession." if state.won
                   else f"{state.accused} was innocent. The real thief, {case.culprit}, got away.")
        self.beats.append({"kind": "accusation", "text": scene.strip(), "known": list(self.view()["met"]),
                           "events": [("outcome", state.accused, outcome)]
                           + [(l.kind, l.who, l.text) for l in lines if l.kind in BEAT]})
        return lines + self._mara("verdict", verdict + " " + lines[-1].text, point=verdict)

    def _nobody(self, name: str, scene: str) -> list[Line]:
        """Accusing nobody: right only on the rare night when nobody did it."""
        if scene.strip():
            self.session.write(scene)
            self._log("human", "write", scene.strip(), accusation=True)
        verdict = self.session.accuse(name, scene)
        state, case = self.session.state, self.session._case
        self._log("human", "accuse", verdict, target=state.accused, won=state.won, cited=[])
        ending = case.oddity["ending"] if state.won else case.endings["wrong"]
        lines = [Line("verdict", verdict), Line("ending", ending)]
        outcome = ("Nobody took the sapphire, and the detective worked it out." if state.won else
                   f"The detective decided nobody had done it. The real thief, {case.culprit}, got away.")
        self.beats.append({"kind": "accusation", "text": scene.strip(), "known": list(self.view()["met"]),
                           "events": [("outcome", "", outcome), ("ending", "", ending)]})
        return lines + self._mara("verdict", verdict + " " + ending, point=verdict)

    def close(self, passage: str) -> None:
        """The detective's last lines, after the verdict."""
        if passage.strip():
            self.session.write(passage)
            self._log("human", "write", passage.strip(), closing=True)
            ended = [e[2] for beat in self.beats if beat["kind"] == "accusation" for e in beat["events"] if e[0] == "outcome"]
            self.beats.append({"kind": "closing", "text": passage.strip(), "known": list(self.view()["met"]),
                               "events": [], "context": " ".join(ended)})

    def _hint(self, level: int) -> str:
        """A ladder of help for a detective who asks: the method, then what they have, then two names.
        It never names the thief alone."""
        view, case = self.view(), self.session._case
        todo = [p for p in view["locations"] if p not in view["searched"]]
        unseen = view["unmet"]
        silent = [s["name"] for s in view["suspects"] if s["name"] not in notebook.alibis(view)]
        missing = ([f"{len(todo)} rooms nobody has searched"] if todo else []) + \
            ([f"{unseen} people in the building you have not found yet"] if unseen else []) + \
            ([f"{len(silent)} suspects nobody has asked where they were"] if silent else [])
        still = ("Still missing: " + ", ".join(missing) + ".") if missing else ""
        if level <= 1:
            return ("Every trace tells you one thing about the thief. The thief fits all of them, and the innocent "
                    "vouch for each other. Look at each suspect and ask where they were. " + still).strip()
        if level == 2:
            return ("Put everything you found beside what each of them told you, and what they think of each other. "
                    "Whose story has nobody else backed up? " + still).strip()
        if not case.culprit:
            return ("Between us: every story here holds up, and that bothers me. Maybe the question is not who, "
                    "but what. " + still).strip()
        left = notebook.remaining(view)
        if missing or len(left) > 2:
            return ("I cannot narrow it down further yet. " + still).strip()
        other = next((n for n in left if n != case.culprit), None) or self._herring()
        pair = sorted([case.culprit, other], key=lambda n: self.rng.random())
        return f"Between us: I would look hardest at {pair[0]} and {pair[1]}. One of them is lying to you."

    def _herring(self) -> str:
        clue = self.session._case.clues
        return next((s.name for s in self.session._case.suspects for c in clue
                     if c.kind == "herring" and re.search(rf"\b{s.name}\b", c.description)), "")

    # ---- Mara ----

    def _mara(self, focus: str, event: str, card: str = "", point: str = "") -> list[Line]:
        view = self.view()
        human, own = self.story_words()
        can_write = (focus == "passage" and self.mode == "story" and self.rng.random() < MARA_WRITES and human >= 40
                     and (own + 12) <= VOICE * (human + own + 12))
        step = notebook.next_step(view, self.rng) if focus in ("passage", "answer", "open") else ""
        loose = [x for x in self.loose_ends() if self.nudged.count(x) < 2] if focus == "passage" and self.mode == "story" else []
        if loose and self.passages - self.last_nudge >= 3 and self.rng.random() < 0.5:
            kind, what = self.rng.choice(loose)            # nudge the story to keep up with the investigation
            step = self.rng.choice(READER[kind]).format(what)
            self.nudged.append((kind, what))
            self.last_nudge = self.passages
        missing = style.profile(view["story_history"])["missing"]
        compose = focus == "passage" or (focus == "answer" and bool(point))   # the engine adds the facts itself
        brief = Brief("craft" if focus == "passage" else focus, event, "" if compose else point,
                      "" if focus == "passage" else step, self._recent(),
                      can_write=can_write, card=card,
                      sense=self.rng.choice(missing) if missing else "",
                      mood=self.mood(view) if self.mood else "")
        game = focus == "passage" and self.mode == "game"     # directions, not prose: the facts are her note
        move = Move(source="engine") if game else self.partner.turn(view, brief)
        if compose:                       # her own words, then the facts and the next scene from the engine
            nexts = [n for n in NEXT if n != getattr(self, "_last_next", "")]
            self._last_next = self.rng.choice(nexts)
            shown, since = getattr(self, "_shown_step", ("", 0))
            suggest = focus == "passage" and step and (step != shown or since >= 2)   # new, or every third note
            self._shown_step = (step, 0) if suggest else (shown, since + 1)
            move.say = " ".join(x for x in (move.say, point, self._last_next.format(step=step) if suggest
                                            else "") if x)
        if game and not move.say:
            move.say = self.rng.choice(NOTED)
        lines = [Line("partner", move.say, self.partner.name)]
        if move.options:
            lines += [Line("idea", option, str(k)) for k, option in enumerate(move.options, 1)]
        if move.action == "write":
            self.session.write(move.story, author=self.partner.name)
            lines.append(Line("story", move.story, self.partner.name))
        self._log("partner", move.action, move.say, focus=focus, story=move.story, source=move.source,
                  seconds=move.seconds, retry=move.retry)
        return lines

    def _recent(self, last: int = 6) -> list[str]:
        told = {("human", "write"): 'The detective wrote: "{text}"', ("human", "say"): 'The detective said: "{text}"',
                ("world", "answer"): '{target} told the detective: "{reply}"', ("partner", "talk"): 'You said: "{text}"',
                ("partner", "write"): 'You said: "{text}" and added to the story: "{story}"'}
        earlier = self.events[:-1] if self.events and self.events[-1]["actor"] == "human" else self.events
        return [told[key].format(**e) for e in earlier[-last:] if (key := (e["actor"], e["type"])) in told]

    def _log(self, actor: str, kind: str, text: str, **more) -> None:
        self.events.append({"t": round(time.time() - self.started, 1), "actor": actor, "type": kind,
                            "text": text, "target": "", "story": "", **more})

    # ---- what made it into the story ----

    def written(self) -> dict:
        """The people and finds the detective has put into the story so far, in their own words."""
        view = self.view()
        story = " ".join(s.partition(": ")[2] for s in view["story_history"] if s.startswith("Human:"))
        words = set(re.findall(r"[a-z']{4,}", story.casefold())) - PLAIN
        rooms = {w for p in view["locations"] for w in p.casefold().split()}
        finds = {p for p, clue in view["discovered_clues"].items()
                 if len((set(re.findall(r"[a-z']{4,}", clue.casefold())) - PLAIN - rooms) & words) >= 2}
        return {"people": {s["name"] for s in view["suspects"] if re.search(rf"\b{s['name']}\b", story)},
                "finds": finds}

    def loose_ends(self) -> list[tuple[str, str]]:
        """Finds and people from earlier passages that the story has not mentioned yet."""
        done, view = self.written(), self.view()
        older = lambda key: self.found_at.get(key, self.passages) < self.passages
        return [("find", p) for p in view["discovered_clues"] if p not in done["finds"] and older(p)] + \
            [("person", n) for n in view["met"] if n not in done["people"] and older(n)]

    # ---- who did what ----

    def story_words(self) -> tuple[int, int]:
        story = self.view()["story_history"]
        human = sum(len(s.partition(": ")[2].split()) for s in story if s.startswith("Human:"))
        return human, sum(len(s.partition(": ")[2].split()) for s in story if not s.startswith("Human:"))

    def stats(self) -> dict:
        human, own = self.story_words()
        done = self.written()
        partner = [e for e in self.events if e["actor"] == "partner"]
        count = lambda actor, kind: sum(1 for e in self.events if e["actor"] == actor and e["type"] == kind)
        return {
            "minutes": round((time.time() - self.started) / 60, 1),
            "human_passages": count("human", "write"), "human_story_words": human, "partner_story_words": own,
            "human_share_of_story": round(human / (human + own), 2) if human + own else None,
            "places_visited": count("world", "visit"), "answers": count("world", "answer"),
            "twists": count("world", "twist"), "ideas_asked": count("human", "idea"),
            "human_messages": count("human", "say"), "partner_notes": len(partner),
            "partner_passages": count("partner", "write"),
            "partner_retries": sum(1 for e in partner if e.get("retry")),
            "retry_reasons": {r: sum(1 for e in partner if e.get("retry") == r) for r in {e.get("retry") for e in partner} if r},
            "partner_scripted_turns": sum(1 for e in partner if e.get("source") == "scripted"),
            "partner_seconds_per_turn": round(sum(e.get("seconds", 0) for e in partner) / len(partner), 2) if partner else None,
            "evidence_cited": list(self.session.state.cited), "solved": self.session.state.won,
            "hints_asked": self.hints, "suspects_seen": len(self.session.state.met),
            "suspects_in_case": len(self.session._case.suspects),
            "finds_in_story": len(done["finds"]), "finds": len(self.session.state.discovered_clues),
            "people_in_story": len(done["people"]), "secret_room_found": self.session.state.secret_found,
        }
