import re

from . import museum as plan, natures
from .models import Case, Clue, SharedState

# which kind of statement a question asks for
TOPICS = {
    "alibi": r"\bwhere (?:were|had|have) (?:you|they)\b|where .{0,20}\b(?:been|was|were)\b|\bwhen\b|evening|\bnight\b|alibi|"
             r"whereabouts|at the time|o'clock|\bwere you\b|all along",
    "saw": r"\bsee\b|\bsaw\b|seen|notice|anyone|anybody|someone|somebody|hear|heard|witness|who else|with you",
    "visit": r"why (?:are|were) (?:you|they) (?:here|in the building)|what (?:brings|brought) (?:you|them)|here tonight|"
             r"doing here|why (?:did )?(?:you|they) (?:had )?c[oa]me|reason for being",
    "motive": r"\bwhy\b|motive|money|debt|angry|hate|reason|want|sapphire|jewel|stone|steal|stole|"
              r"dismiss|promot|overtime|rent|grudge|director|museum",
    "opinion": r"who (?:do you think|did it|took it|would)|suspect|your (?:opinion|guess|money|bet)|think (?:it was|did)|"
               r"\btrust\b|anyone (?:odd|strange|suspicious)|who'?s? (?:lying|guilty)|culprit|thief",
    "past": r"yourself|themselves|who (?:are you|they were|they are)|(?:your|their) (?:past|life|story|family)|"
            r"background|grew up|growing up|childhood|before this|used to|c[oa]me from|life story|how long|"
            r"what (?:did you|they had|they did) do before|tell me about you",
}


# words too common to count as showing a piece of evidence
COMMON = set("""the and was were you your what about this that with from have they them then when where night last
evening did does see saw seen anyone here there tell know why how who all any for not out its his her she him one two
ten nine eleven after before again room time thing said says show look see did can could would should been being
into over just very more some came come went seems appears think explain this these those our we are is it""".split())


def _keywords(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{3,}", text.casefold()) if w not in COMMON}


def _time(minutes: int) -> str:
    return f"{minutes // 60 % 24:02d}:{minutes % 60:02d}"


class GameSession:
    def __init__(self, case: Case):
        self._case = case  #secrets stay out of public_snapshot().
        self.state = SharedState()
        self.rooms = dict(case.places)       # the rooms the detective can go to: a hidden one joins once found
        self.state.minutes = case.clock.get("arrive", 0)

    def where(self, name: str) -> str:
        suspect = self.suspect(name)
        return self.state.positions.get(suspect.name, suspect.room) if suspect else ""

    def move(self, name: str, room: str) -> None:
        self.state.positions[name] = room

    def reveal_secret(self) -> str:
        """Open the hidden room: it joins the plan and can be searched. Returns its name."""
        secret = self._case.secret
        if secret and not self.state.secret_found:
            self.state.secret_found = True
            self.rooms[secret["room"]] = secret["scene"]
        return secret.get("room", "")

    def museum(self) -> dict:
        """The plan as the detective knows it: with the hidden room once it is found."""
        c = self._case
        if not self.state.secret_found:
            return c.museum
        return {**c.museum, "cells": {**c.museum["cells"], c.secret["room"]: [c.secret["cell"]]},
                "doors": c.museum["doors"] + [c.secret["door"]], "secret": c.secret["room"]}

    def doors(self, room: str = "") -> list[str]:
        """The rooms one door away from a room (from where the detective is, by default)."""
        return sorted(plan.neighbours(self.museum()).get(room or self.state.here, []))

    def public_snapshot(self) -> dict:
        #the case information that human/ai player are allowed to know: only the people they have found
        c, s = self._case, self.state
        met = [x for name in s.met for x in c.suspects if x.name == name]
        museum = self.museum()
        told = {t["name"] for t in s.testimony if t["topic"] in ("visit", "past")}   # who they are: only by talking
        said = " ".join(list(s.discovered_clues.values()) + [t["text"] for t in s.testimony] + s.overheard)
        return {
            "title": c.title,
            "premise": c.premise,
            "known": c.known,
            "day": c.clock.get("day", ""),
            "time": _time(s.minutes),
            "missing": (f"The sapphire was in its case on the nine o'clock round. The case alarm went at "
                        f"{_time(c.clock['alarm'])}, and the case was empty.") if c.clock else "",
            "crime": c.crime,
            "culprit_word": c.culprit_word,
            "suspects": [{"name": x.name, "background": x.background if x.name in told else "", "temperament": x.temperament,
                          "room": self.where(x.name), **{c.trait_labels.get(t, t): v for t, v in x.traits.items()}} for x in met],
            "met": list(s.met),
            "unmet": len(c.suspects) - len(met),
            "heard": [x.name for x in c.suspects if x.name not in s.met and re.search(rf"\b{x.name}\b", said)],
            "museum": museum,
            "here": s.here,
            "doors": self.doors() if s.here else [],
            "path": list(s.path),
            "trait_values": {c.trait_labels.get(t, t): list(v) for t, v in c.trait_values.items()},
            "trait_phrases": {c.trait_labels.get(t, t): dict(p) for t, p in c.trait_phrases.items()},
            "locations": list(self.rooms),
            "searched": list(s.searched),
            "examined": {p: list(t) for p, t in s.examined.items()},
            "discovered_clues": s.discovered_clues.copy(),
            "testimony": [dict(t) for t in s.testimony],
            "story_history": s.story_history.copy(),
            "finished": s.finished,
            "won": s.won,
            "accused": s.accused,
        }

    def _place(self, text: str) -> str | None:
        text = text.strip().casefold().removeprefix("the ")
        return next((p for p in self.rooms if p.casefold() == text), None) or \
            next((p for p in self.rooms if text and text in p.casefold()), None)

    def suspect(self, name: str):
        name = name.strip().casefold()
        return next((x for x in self._case.suspects if x.name.casefold() == name), None)

    def features(self, place: str = "") -> list[str]:
        """The things in a room that can be looked at closely."""
        return list(self._case.features.get(place or self.state.here, []))

    def examine(self, thing: str) -> str | None:
        """Look closely at one thing in the room the detective is in: the find that lies there, if any."""
        place = self.state.here
        seen = self.state.examined.setdefault(place, [])
        if thing not in seen:
            seen.append(thing)
        clue = self._clue(place)
        if clue and clue.spot == thing:
            self.state.discovered_clues.setdefault(place, clue.description)
            return clue.description
        return None

    def _clue(self, place: str):
        if self._case.secret and place == self._case.secret["room"]:
            return Clue(place, self._case.secret["clue"], "secret", self._case.secret["spot"])
        return next((x for x in self._case.clues if x.location == place), None)

    def inspect(self, location: str) -> dict:
        """Walk into a room: {'place', 'scene', 'people': [what each person found there looks like], 'new'}
        or {'error'}. Everyone in the room is met. A find in the room turns up only when its spot is examined."""
        if self.state.finished:
            return {"error": "The case is already closed."}
        place = self._place(location)
        if place is None:
            return {"error": "Unknown place. Type 'places' to see where you can search."}
        new = place not in self.state.searched
        self.state.here = place
        if not self.state.path or self.state.path[-1] != place:
            self.state.path.append(place)
        if new:
            self.state.searched.append(place)
        people = [looks for x in self._case.suspects if self.where(x.name) == place and (looks := self.meet(x.name))]
        return {"place": place, "scene": self.rooms[place], "people": people, "new": new}

    def meet(self, name: str) -> str:
        """Finding a suspect: what they look like (their traits). Empty if already met."""
        suspect = self.suspect(name)
        if suspect is None or suspect.name in self.state.met:
            return ""
        self.state.met.append(suspect.name)
        looks = [self._case.trait_phrases.get(t, {}).get("looks", "{value} " + t).format(value=v)
                 for t, v in suspect.traits.items()]
        return f"{suspect.name}: " + ", ".join(looks) + ". " + suspect.entrance + (" " + suspect.shows if suspect.shows else "")

    def question(self, name: str, question: str, topics: list[str] | None = None,
                 evidence: list[str] | None = None) -> dict:
        """What a suspect is willing to say about a question: {'name', 'facts': [statement texts], 'topics'}.
        The engine picks the facts; a voice may only put them into words. topics and evidence (rooms whose find is
        put to them), when the reader gives them, replace reading the question by keywords."""
        if self.state.finished:
            return {"error": "The case is already closed."}
        suspect = self.suspect(name)
        if suspect is None or suspect.name not in self.state.met:
            return {"error": "Nobody of that name has been found yet."}
        asked = question.casefold()
        asks, facts, topics = topics, [], []
        name, state = suspect.name, self.state
        earlier = state.talks.get(name, 0)
        alone = not any(self.where(x.name) == self.where(name) for x in self._case.suspects if x.name != name)
        shown = state.shown.get(name, False) or bool(evidence)
        gates = suspect.nature.get("gates", {})
        open_ = {"always": True, "second_talk": earlier >= 1, "after_evidence": shown, "alone": alone,
                 "never_directly": True}
        for st in suspect.statements:
            if not open_.get(gates.get(st.topic, "always"), True):
                continue
            if st.topic == "remark":                # what they make of someone, when asked about people
                if (set(asks) & {"opinion", "saw", "past"}) if asks is not None else \
                        re.search(TOPICS["opinion"] + "|" + TOPICS["saw"], asked):
                    facts.append(st.text)
                    topics.append("remark")
                continue
            if st.topic == "secret":
                clue = self.state.discovered_clues.get(st.unlocked_by)
                shown = clue and (st.unlocked_by in evidence if evidence is not None else
                                  st.unlocked_by.casefold() in asked or len(_keywords(clue) & _keywords(asked)) >= 2)
                if shown:
                    facts.append(st.text)
                    topics.append("secret")
            elif st.topic == "noticed":           # said in passing, whenever they talk about their evening
                if (set(asks) & {"saw", "alibi"}) if asks is not None else \
                        re.search(TOPICS["saw"] + "|" + TOPICS["alibi"], asked):
                    facts.append(st.text)
                    topics.append("noticed")
            elif (st.topic in asks) if asks is not None else re.search(TOPICS[st.topic], asked):
                facts.append(st.text)
                topics.append(st.topic)
        if "secret" in topics:                  # confronted with evidence, they talk about that, not small talk
            facts, topics = [f for f, t in zip(facts, topics) if t == "secret"], ["secret"]
        speaker, companions = None, []
        state.withheld = []
        if suspect.nature:                      # several agents in one person: only the one speaking can tell
            facts, topics, speaker, companions = natures.split(suspect, state, facts, topics, earlier,
                                                               len(state.path), bool(evidence) or "secret" in topics,
                                                               asked)
        returned = bool(earlier) and len(state.path) > state.talked_at.get(name, 0)
        for c in companions:                    # what a companion says is testimony too
            for text, topic in zip(c["facts"], c["topics"]):
                entry = {"name": name, "topic": topic, "text": text}
                if entry not in state.testimony:
                    state.testimony.append(entry)
        state.talks[name], state.talked_at[name] = earlier + 1, len(state.path)
        state.shown[name] = shown or "secret" in topics
        for text, topic in zip(facts, topics):
            entry = {"name": suspect.name, "topic": topic, "text": text}
            if entry not in self.state.testimony:
                self.state.testimony.append(entry)
        blame = next((s.name for s in self._case.suspects for c in self._case.clues
                      if c.kind == "herring" and re.search(rf"\b{s.name}\b", c.description)), "") \
            if suspect.name == self._case.culprit else ""          # only the thief's own agent knows, and whom to blame
        return {"name": suspect.name, "facts": facts, "topics": topics, "background": suspect.background, "blame": blame,
                "temperament": suspect.temperament, "deflect": list(suspect.deflect), "entrance": suspect.entrance,
                "quirk": suspect.quirk, "nature": suspect.nature, "speaker": speaker, "companions": companions,
                "returned": returned if suspect.nature else False, "withheld": list(state.withheld)}

    def write(self, narration: str, author: str = "Human") -> str:
        if self.state.finished and author != "Human":
            return "The case is already closed."
        narration = narration.strip()
        if not narration:
            return "Write some narration after the 'write' command."

        #writing is recorded without changing the case facts
        self.state.story_history.append(f"{author}: {narration}")
        return "Added to the shared story."

    def evidence_against(self, name: str) -> list[str]:
        """The pieces of found evidence that really point at this suspect: their traces and a broken alibi."""
        suspect, found = self.suspect(name), self.state.discovered_clues
        if suspect is None:
            return []
        pieces = [f"{value} {trait}" for trait, value in suspect.traits.items()
                  if any(re.search(rf"\b{re.escape(value)}\b", clue) for clue in found.values())]
        record = next((c for c in self._case.clues if c.kind == "record" and c.location in found), None)
        if record and suspect.alibi_place in record.description and any(
                t["name"] == suspect.name and t["topic"] == "alibi" for t in self.state.testimony):
            pieces.append(f"the {record.location} record that breaks their alibi")
        return pieces

    def nobody(self, name: str) -> bool:
        """Whether an accusation names no person (nobody, a bird...) rather than a suspect."""
        words = set(self._case.oddity.get("answers", ())) | {"nobody", "no one", "noone"}
        return name.strip().casefold() in words

    def accuse(self, suspect_name: str, argument: str = "") -> str:
        """Close the case. The argument is the detective's case in their own words; the evidence it names
        decides whether the culprit confesses. On the rare night nobody did it, naming nobody (or what did it) wins."""
        if self.state.finished:
            return "The case is already closed."
        if self.nobody(suspect_name):
            self.state.finished, self.state.accused = True, suspect_name.strip()
            self.state.won = not self._case.culprit
            if self.state.won:
                return f"Correct! Nobody here is the {self._case.culprit_word}. Something else took the Starling Sapphire."
            return (f"Not quite. Somebody did take it: the {self._case.culprit_word} was {self._case.culprit}. "
                    "Case closed.")
        suspect = self.suspect(suspect_name)
        if suspect is None or suspect.name not in self.state.met:
            return "Nobody of that name has been found yet. Type info to see whom you have met."

        self.state.finished = True
        self.state.accused = suspect.name
        self.state.won = suspect.name == self._case.culprit
        said = argument.casefold()
        cited = []
        for piece in self.evidence_against(suspect.name):
            words = [w for w in re.findall(r"[a-z]{4,}", piece.casefold()) if w not in ("that", "their", "breaks", "alibi", "record")]
            place = suspect.alibi_place.casefold()
            if any(w in said for w in words) or ("record" in piece and (place in said or "alibi" in said or "log" in said)):
                cited.append(piece)
        self.state.cited = cited
        if self.state.won and len(cited) >= 2:
            return f"Correct! {suspect.name} is the {self._case.culprit_word}, and your case holds: {', '.join(cited)}."
        if self.state.won:
            return (f"Correct, {suspect.name} is the {self._case.culprit_word}. But your case named "
                    f"{'only ' + cited[0] if cited else 'no evidence'}: {suspect.name} says nothing, and the "
                    "lawyers will have a field day.")
        if not self._case.culprit:
            return f"Not quite. You accused {suspect.name}, but nobody here took the stone. Case closed."
        return f"Not quite. You accused {suspect.name}, but the {self._case.culprit_word} was {self._case.culprit}. Case closed."
