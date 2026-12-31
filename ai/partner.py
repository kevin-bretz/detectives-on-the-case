"""Mara, the AI partner. She only ever sees the public snapshot of the case, never the solution.
The engine offers her moves; she picks and words them. A reply that repeats her, gives the culprit away or
puts facts into the story is asked for once more, then trimmed or replaced by a plain scripted line."""
from __future__ import annotations

import difflib
import json
import random
import re
import time
from dataclasses import dataclass

from . import notebook, prompts
from .llm import LLMError
from .prompts import Brief


PRONOUNS = r"\b(?:he|she|him|her|his|hers|himself|herself)\b"
CONCLUSION = re.compile(r"fits everything|is the one|(?:did|done) it\b|is (?:our|the) (?:killer|thief|culprit)|"
                        r"is guilty|must be\b|all point(?:s)? to|that leaves \w+\b(?! and)|"
                        r"our (?:man|woman|killer|thief)|more like (?:the|our)", re.I)
NARRATION = re.compile(r"(?:^|[.!?]\s+)I (?:paced|crossed|walked|sat|stood|stepped|watched|lit|turned|felt|heard|saw)\b")


@dataclass
class Move:
    say: str = ""
    action: str = "talk"        # talk | search | ask | write
    target: str = ""
    question: str = ""
    story: str = ""
    source: str = "llm"         # llm | scripted
    seconds: float = 0.0
    retry: str = ""             # why the line was asked for again: echo | spoiler | facts | ...
    options: list = None        # for an idea: [next scene, twist, first words]


def _parse(text: str) -> dict:
    for candidate in (text, *re.findall(r"\{.*\}", text, flags=re.S)):
        try:
            data = json.loads(candidate)
            if isinstance(data, dict):
                return data
        except ValueError:
            continue
    return {"say": text}


def _clean(text, limit: int = 3) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    text = re.sub(r"^[A-Z][\w. ]{0,30}:\s+", "", text).strip("\"“” ")
    sentences = re.findall(r"[^.!?…]+[.!?…]+[\"”')]*|[^.!?…]+$", text)
    text = " ".join(s.strip() for s in sentences[:limit]).strip()
    return text[:1].upper() + text[1:]


class Partner:
    name = prompts.SHORT
    full_name = prompts.NAME

    def __init__(self, llm=None, seed: int | None = None):
        self.llm = llm
        self.rng = random.Random(seed)
        self.said: list[str] = []
        self.flavours: list[str] = []

    def turn(self, view: dict, brief: Brief) -> Move:
        fresh = [f for f in prompts.FLAVOURS if f not in self.flavours[-5:]]
        brief.flavour = self.rng.choice(fresh)
        self.flavours.append(brief.flavour)
        move = self._turn(view, brief)
        reason, complaint = self._objection(view, brief, move)
        if reason and move.source == "llm":
            again = self._turn(view, brief, "\n" + complaint)
            still = self._objection(view, brief, again)[0]
            if still == "story" or (still == "facts" and brief.focus not in ("idea", "craft")):
                again.action, again.story = "talk", ""                # keep her remark, drop her line of story
            elif still == "echo":
                pass                                    # repeating itself is dull, not wrong: keep the second try
            elif still:
                again = self._scripted(view, brief)
            again.seconds, again.retry = round(again.seconds + move.seconds, 2), reason
            move = again
        self.said.append(move.say)
        return move

    def _turn(self, view: dict, brief: Brief, extra: str = "") -> Move:
        if not self.llm:
            return self._scripted(view, brief)
        started = time.time()
        try:
            raw = self.llm.chat(prompts.SYSTEM, prompts.turn(view, brief) + extra, schema=prompts.schema(brief),
                                examples=prompts.examples_for(brief, self.rng, bool(self._tired_words(brief))),
)
        except LLMError:
            return self._scripted(view, brief)
        data = _parse(raw)
        data["say"] = re.split(r"\b(?:Move|Story):", str(data.get("say", "")))[0]
        move = Move(say=_clean(data.get("say"), limit=2 if brief.focus == "craft" else 3),
                    seconds=round(time.time() - started, 2))
        if brief.focus == "idea":
            beat, twist = _clean(data.get("beat"), 2), _clean(data.get("twist"), 2)
            starter = _clean(data.get("starter"), 1).rstrip(".…")
            if not (beat and twist and starter):
                return self._scripted(view, brief)
            move.options = [beat, twist, f"{starter}..."]
            move.say = move.say or "Three ways in."
        wanted, target = str(data.get("move", "talk")).casefold(), str(data.get("target", "")).strip()
        if wanted == "search" and brief.can_search:
            move.action, move.target = "search", target if target in brief.can_search else brief.can_search[0]
            if move.target not in move.say:
                move.say = f"I will take the {move.target} myself."
        elif wanted == "ask" and brief.can_ask and _clean(data.get("question"), 1):
            move.action, move.question = "ask", _clean(data.get("question"), limit=1)
            move.target = target if target in brief.can_ask else brief.can_ask[0]
        elif wanted == "write" and brief.can_write and _clean(data.get("story"), 2):
            move.action, move.story = "write", _clean(data.get("story"), limit=2)
        if not move.say:
            return self._scripted(view, brief)
        return move

    @staticmethod
    def _facts(view: dict) -> set[str]:
        """Words that belong to the evidence: suspects, their traits, the objects in the clues."""
        places = {w for p in view.get("locations", []) for w in p.casefold().split()}
        facts = {s["name"].casefold() for s in view.get("suspects", [])}
        facts |= {w for s in view.get("suspects", []) for v in notebook.traits(s).values()
                  for w in str(v).casefold().split()}
        for clue in view.get("discovered_clues", {}).values():
            facts |= {w for w in re.findall(r"[a-z]+", clue.casefold()) if len(w) > 3} - places
        return facts - {"there", "their", "which", "appears", "still", "every", "after", "until", "shows", "with",
                        "from", "that", "this", "have", "been", "seen", "came", "case", "door", "room", "into", "back",
                        "fresh", "night", "says"}

    @staticmethod
    def _false_claims(view: dict, text: str) -> str:
        """A sentence that ties a suspect to a found trace they do not fit."""
        suspects = view.get("suspects", [])
        found = [(attribute, value, names) for clue in view.get("discovered_clues", {}).values()
                 for attribute, value, names in notebook.clue_matches(clue, suspects)]
        last = None                                     # the suspect a he / she / they refers to
        for sentence in re.split(r"(?<=[.!?])\s+", text):
            named = [s for s in suspects if re.search(rf"\b{s['name']}\b", sentence)]
            about = named or ([last] if last and re.search(r"\b(?:he|she|his|her|they|their)\b", sentence, re.I) else [])
            last = named[-1] if named else last
            if not re.search(r"\b(?:match|matches|fit|fits|points?|wear|wore|had|has)\b", sentence, re.I):
                continue
            for s in about:
                for attribute, value, names in found:
                    words = [value] + notebook.label(attribute).split()[:1]
                    if s["name"] not in names and any(re.search(rf"\b{re.escape(w)}\b", sentence, re.I) for w in words):
                        return f"{s['name']} does not fit the {value} {notebook.label(attribute)}"
        return ""

    def _tired_words(self, brief: Brief) -> list[str]:
        """Distinctive words Mara used in two of her last four notes and is about to use again unprompted."""
        recent = [set(re.findall(r"[a-z]{6,}", line.casefold())) for line in self.said[-4:]]
        common = {w for w in set().union(*recent) if sum(w in r for r in recent) >= 2} if recent else set()
        given = set(re.findall(r"[a-z]{6,}", (brief.event + " " + brief.point + " " + brief.step).casefold()))
        return sorted(common - given - {"detective", "because", "something", "nothing", "anyone", "really"})

    def _checked(self, text: str, brief: Brief) -> list[str]:
        return [w for w in self._tired_words(brief) if re.search(rf"\b{w}\b", text, re.I)]

    @staticmethod
    def _false_alibis(view: dict, text: str) -> str:
        """A sentence that says someone's alibi is broken (or has holes) when the notebook says otherwise."""
        known = notebook.alibis(view)
        for sentence in re.split(r"(?<=[.!?])\s+", text):
            if not re.search(r"alibi|story|lying|\blie\b|holes|squirm", sentence, re.I):
                continue
            if not re.search(r"broke|broken|holes|lying|\blie\b|falls apart|does not hold|doesn't hold|crack|shaky|"
                             r"thin|doubt|suspicious|squirm", sentence, re.I):
                continue
            for s in view.get("suspects", []):
                if re.search(rf"\b{s['name']}\b", sentence) and known.get(s["name"], {}).get("status") != "broken":
                    return f"nothing has broken {s['name']}'s alibi"
        return ""

    @staticmethod
    def _unfounded(view: dict, text: str) -> list[str]:
        """Trait values the line relies on although no clue about that trait has been found."""
        suspects = view.get("suspects", [])
        found = {attribute for clue in view.get("discovered_clues", {}).values()
                 for attribute, _, _ in notebook.clue_matches(clue, suspects)}
        return sorted({v for s in suspects for k, v in notebook.traits(s).items()
                       if k not in found and re.search(rf"\b{re.escape(v)}\b", text, re.I)})

    def _objection(self, view: dict, brief: Brief, move: Move) -> tuple[str, str]:
        gendered = [w for w in re.findall(PRONOUNS, " ".join([move.say, move.story] + (move.options or [])), re.I)
                    if not re.search(rf"\b{w}\b", brief.event, re.I)]
        if gendered:
            return "pronoun", (f"You wrote \"{gendered[0]}\". Nobody's gender is known here: say \"they\" for the "
                               "suspects and \"you\" for the detective.")
        if move.action == "write" and move.story:
            hit = sorted(self._facts(view) & set(re.findall(r"[a-z]+", move.story.casefold())))
            elsewhere = [p for p in view.get("locations", []) if p != view.get("here")
                         and re.search(rf"\b{re.escape(p)}\b", move.story, re.I)]
            if hit or elsewhere:
                return "story", (f"Your story sentence mentions {', '.join(hit + elsewhere)}. A story sentence may only "
                                 "add atmosphere or what you do, here, nothing about evidence, suspects or other rooms. "
                                 "Write a different one.")
        if brief.focus == "craft":
            names = {s["name"].casefold() for s in view.get("suspects", [])}
            traits = {w for k, values in view.get("trait_values", {}).items() for v in values
                      for w in (k + " " + str(v)).casefold().split()} | {"thief's", "sapphire"}
            said = set(re.findall(r"[a-z']+", move.say.casefold()))
            theirs = set(re.findall(r"[a-z']{4,}", brief.event.casefold())) - {"detective", "wrote"}
            own = re.split(r'" (?:\w+ answered:|Then this happened:)', brief.event)[0].casefold()   # their passage only
            named = {n for n in set(re.findall(r"[a-z]+", move.say.casefold())) & names
                     if not re.search(rf"\b{n}\b", own)}
            addressed = re.search(r"(?:^|[.!?]\s+)(\w+),|,\s*(\w+)[?.!]", move.say)
            if named or (said & traits) - theirs or (addressed and (addressed.group(1) or addressed.group(2) or "").casefold() in names):
                return "facts", "Only talk about their writing: no suspects, no evidence."
            if len(said & theirs) < 2:
                return "echo", "Pick up some of their own words: quote a few of them."
            low = move.say.casefold()
            same = difflib.SequenceMatcher(None, low, brief.event.casefold()).find_longest_match()
            if same.size > 0.6 * len(low):
                return "echo", "Do not only quote them: say in your own words what works, or ask them something."
            if NARRATION.search(move.say) or not re.search(r"\b(?:you|your)\b|\?|'", move.say, re.I):
                return "narration", "Talk to the detective about their writing, as \"you\"."
            tired = self._checked(move.say, brief)
            return ("echo", f"Find a different image than \"{tired[0]}\".") if tired else ("", "")
        if brief.focus == "idea" and move.options:
            suspects = view.get("suspects", [])
            risky = {w for s in suspects for k, v in notebook.traits(s).items()
                     for w in (k + " " + str(v)).casefold().split()}
            ideas = " ".join(move.options[1:]).casefold()          # the twist and the first words
            hit = sorted((risky - {"colour", "material"}) & set(re.findall(r"[a-z]+", ideas)))
            if hit:
                return "facts", (f"Your prompt mentions {', '.join(hit)}. A writing prompt may not touch the evidence "
                                 "or the suspects: only mood, senses, memory or the detective's own feelings.")
        names = [s["name"] for s in view.get("suspects", [])]
        if brief.focus == "answer":           # asked for her view, she must not tilt the detective towards anyone
            singled = [n for n in names if re.search(rf"\b{n}\b", move.say) and not re.search(rf"\b{n}\b", brief.event)]
            if singled and not brief.point.startswith("Between us"):
                return "steer", (f"You singled out {singled[0]}, whom the detective did not ask about. Say nothing "
                                 "about any one suspect.")
        if brief.focus in ("passage", "answer", "verdict") and not re.search(r"\b(?:you|your)\b|\?", move.say, re.I):
            return "narration", "Speak to the detective, as \"you\". Do not narrate the story yourself."
        if brief.focus == "passage" and difflib.SequenceMatcher(
                None, move.say.casefold()[:80], brief.event.casefold()[22:102]).ratio() > 0.7:
            return "echo", "Do not repeat their sentence back to them: respond to it."
        tired = self._checked(move.say, brief)
        if tired:
            return "echo", f"You keep coming back to \"{tired[0]}\". Find a different image this time."
        false = self._false_claims(view, move.say) or self._false_alibis(view, move.say)
        if not false and brief.step.startswith("put what turned up"):
            known = notebook.alibis(view)
            aimed = re.findall(r"(?:in front of|confront|show|ask)\s+(\w+)", move.say, re.I)
            wrong = [n for n in aimed if n in names and known.get(n, {}).get("status") != "broken"]
            false = f"{wrong[0]} is not the one whose alibi broke" if wrong else ""
        if brief.point.startswith("The evidence now points to a single suspect") and any(
                re.search(rf"\b{n}\b", move.say) for n in names):
            return "spoiler", "Name nobody: the detective has everything they need to decide."
        if false:
            return "false", f"That is not true: {false}. Only repeat what the POINT says."
        steer = [n for n in names if re.search(rf"(?:look(?:ing)? at|focus(?:ing)? on|suspect|eye on|so) {n}\b",
                                                 move.say, re.I)]
        if brief.focus != "verdict" and not brief.teaching and (CONCLUSION.search(move.say) or steer):
            return "conclusion", ("Do not conclude who did it or who is cleared. Say only what the POINT says, and "
                                  "suggest the NEXT STEP.")
        if NARRATION.search(move.say):
            return "narration", "Talk to the detective in the present tense. Do not narrate the story yourself."
        told = re.search(r"\baccuse\s+(\w+)", move.say, re.I)
        if told and told.group(1) in names and brief.focus != "verdict":
            return "accuse", "Do not tell the detective whom to accuse. Say only that it is time to accuse."
        addressed = [n for n in names if re.search(rf"(?:^|[.!?]\s+){n},|,\s*{n}[?.!]", move.say)]
        if addressed:
            return "addressed", (f"You spoke to {addressed[0]} directly. You only talk to the detective. The detective "
                                 "questions the suspects.")
        early = self._unfounded(view, move.say) if brief.focus != "verdict" else []
        if early:
            return "unfounded", (f"You mentioned {', '.join(early)}, but no clue about that has been found yet. "
                                 "Only use what is in EVIDENCE, TESTIMONY and NOTEBOOK.")
        alike = lambda a, b: difflib.SequenceMatcher(None, a.casefold(), b.casefold()).ratio() > 0.8
        sentences = lambda text: [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.split()) >= 5]
        step_words = set(re.findall(r"[a-z']{4,}", brief.step.casefold())) - {"about", "where", "were", "they", "whom"}
        mine = [s for s in sentences(move.say) if not (step_words and step_words <= set(re.findall(r"[a-z']{4,}", s.casefold())))]
        echo = next((old for line in self.said[-8:] for old in sentences(line)
                     if any(alike(old, new) for new in mine)), None)
        if echo:
            return "echo", f'You already said: "{echo}" Say something new.'
        one = notebook.prime(view)
        if one and brief.focus != "verdict" and not brief.teaching and one not in brief.event \
                and re.search(rf"\b{one}\b", move.say + move.story):
            return "spoiler", f"You named {one}. Do not name them: let the detective put the clues together."
        return "", ""

    # ---- without an LLM: plain lines that still use the notebook ----

    def _scripted(self, view: dict, brief: Brief) -> Move:
        todo = [p for p in view.get("locations", []) if p not in view.get("searched", [])]
        pick, leads = self.rng.choice, notebook.leads(view)
        hint = f" Next: {brief.step}." if brief.step else ""
        point = (brief.point + " ") if brief.point and not notebook.prime(view) else ""
        nudge = pick(["How does that go into the story?", "Write it down while it is fresh: what was the place like?",
                      "Put it in your own words before we move on."])
        move = Move(source="scripted")
        if brief.focus == "open":
            move.say = f"Right. I would start with the {todo[0]}." if todo else "Where do you want to begin?"
        elif brief.focus in ("clue", "testimony"):
            move.say = (point or "Noted. ") + (nudge if brief.invite else hint.strip())
        elif brief.focus == "nothing":
            move.say = "Nothing there." + hint
        elif brief.focus == "story":
            move.say = pick(["Good. That goes in the file as you wrote it.", "I can see it. Keep going."]) + hint
        elif brief.focus == "idea":
            move.say = "Three ways in."
            move.options = [f"Next scene: {brief.step}." if brief.step else "Go back to a place you have only glanced at.",
                            brief.card, pick(["I had not noticed until then that", "It was the smallest thing:",
                                              "Nobody in that building", "For a moment I let myself"]) + "..."]
        elif brief.focus == "craft":
            move.say = pick(["Keep that line.", "I can see it.", "Good, that is the night as it was.",
                             "That one goes in the file as you wrote it.", "Short and sharp. I like it."])
        elif brief.focus == "passage":
            move.say = pick(["Good. That goes in the file as you wrote it.", "I can see it.",
                             "Keep that line.", "That is the night, all right."])
            move.say = re.sub(r"\s+", " ", move.say + " " + point + hint).strip()
        elif brief.focus == "open":
            move.say = "Right, let us get to work." + hint
        elif brief.focus == "verdict":
            move.say = "Case closed, then. The last page is yours to write."
        else:
            move.say = re.sub(r"\s+", " ", (point or pick(["Let me think about that.", "Fair question.",
                                                            "Hm. Give me a second."])) + hint).strip()
        return move
