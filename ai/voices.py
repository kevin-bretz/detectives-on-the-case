"""The suspects. Every suspect is their own agent: their own character sheet, their own memory of what they have
told the detective (which no other agent ever sees), their own opinion of whom to suspect, and for one of them, the
knowledge that they took the stone. Each turn their prompt is put together for the moment: what the night has
brought so far (the board), how pressed they feel, and worked examples picked to fit. The engine still decides which
facts a suspect gives away; the model only says them in character. A reply that drops a fact, adds a name or place,
or genders someone is asked for again, then replaced by the plain facts."""
from __future__ import annotations

import json
import random
import re

from . import notebook
from .agents import Board, compose, example, module, pick
from .llm import LLMError

HOTEL = "(Example from another case: the theft of a pearl brooch at the Grand Hotel.)\n"
BANK = [
    example(HOTEL + 'QUESTION: "Where were you around ten last night?"\nFACTS:\n- I was in the laundry all evening, folding sheets.',
            '{"reply": "In the laundry, Detective. All evening, folding sheets until my hands went numb."}', "facts", "alibi"),
    example(HOTEL + 'QUESTION: "Did you see anyone?"\nFACTS:\n- I saw Ruth in the kitchen more than once that evening.',
            '{"reply": "I see everyone, it is my job. Ruth was in the kitchen, more than once that evening, as it happens."}',
            "facts", "saw"),
    example(HOTEL + 'QUESTION: "What do you make of the weather?"\nFACTS: (none)',
            '{"reply": "The weather? You came all the way down to my kitchen to ask about the weather? Ask me something '
            'useful, love."}', "nofacts"),
    example(HOTEL + 'QUESTION: "Explain this pawn ticket with your name on it."\nFACTS:\n- Yes, the ticket is mine. I pawned '
            'my father\'s watch to pay for my sister\'s medicine. It has nothing to do with the brooch.',
            '{"reply": "That ticket is mine, yes. I pawned my father\'s watch for my sister\'s medicine, that is all. It has '
            'nothing to do with the brooch, I swear it."}', "facts", "secret"),
    example(HOTEL + 'You already told the detective where you were.\nQUESTION: "Where were you, again?"\nFACTS:\n- I was in '
            'the laundry all evening, folding sheets.',
            '{"reply": "I told you already: the laundry, all evening, folding sheets. Shall I write it on your hand?"}',
            "facts", "alibi", "repeat"),
    example(HOTEL + 'QUESTION: "Who do you think did it?"\nFACTS:\n- Keep an eye on Otto. Nobody polishes the same spoon for '
            'an hour. (your own opinion: say it your way)',
            '{"reply": "Since you ask, and nobody here ever does: Otto. Nobody polishes the same spoon for an hour, '
            'Detective."}', "facts", "opinion"),
    example(HOTEL + 'QUESTION: "Where were you?"\nFACTS:\n- I was in the laundry all evening, folding sheets.\n- Around ten '
            'somebody hurried past the door. All I saw was a lace glove. (say this in passing, as if it hardly matters)',
            '{"reply": "Folding sheets in the laundry, all evening. Someone did rush past the door around ten, now I think '
            'of it, all I saw was a lace glove. People are always rushing in this place."}', "facts", "alibi", "noticed"),
    example(HOTEL + 'HOW YOU FEEL: rattled. The detective keeps coming back to you.\nQUESTION: "Explain yourself."\nFACTS: (none)',
            '{"reply": "I, look, I have told you everything I know. Why does everyone keep looking at me like that?"}',
            "nofacts", "rattled"),
    example(HOTEL + 'THE NIGHT SO FAR:\n- The lights went out for a full minute.\nQUESTION: "Did you notice anything odd?"\n'
            'FACTS: (none)',
            '{"reply": "In that blackout? I could not see my own hands, Detective, never mind anything odd."}',
            "nofacts", "news"),
    example(HOTEL + 'You took the brooch, and you want the detective to look at Otto instead.\nQUESTION: "Did you take '
            'it?"\nFACTS: (none)',
            '{"reply": "Me? I was up to my elbows in sheets. You might ask Otto where they really were, though. I would."}',
            "nofacts", "guilty"),
    example(HOTEL + 'QUESTION: "It was you."\nFACTS:\n- All right. I took it. I needed the money. It is in the laundry chute.\n'
            'You have been caught: this is your confession.',
            '{"reply": "All right. All right, I took it. I needed the money. It is in the laundry chute, go and look."}',
            "facts", "confession"),
]

CARD = """You are {name}, one of the people still inside a museum on the night the Starling Sapphire was stolen. A detective is questioning everyone, and right now they are talking to you.
<character>
Who you are: {background}
How you talk: {temperament}.
When the detective found you: {entrance}
Things you say when you have nothing to give away: {deflect}
</character>
{quirk}{nature}{guilt}<rules>
- Speak only as {name}: spoken words only, one to three sentences, always in your own manner. {stage}
- Each turn you are given the FACTS you give away this time. Put every one of them into your reply in your own words, keeping every name, place and time exactly as written. A fact marked as said in passing, say in passing. An opinion is yours, say it your way.
- Add no other facts: no new people, places, times, objects or events. You know nothing about the theft beyond your FACTS.
- If there are no FACTS, answer in character without giving anything away.
- Remember what you have already told this detective and stay consistent with it. If they ask the same thing again, you may say so, in character.
- You may mention what the whole building knows has happened tonight (THE NIGHT SO FAR), and let HOW YOU FEEL show.
- Nobody's gender is known: call other people by name or "they".
- Never confess to the theft, unless your FACTS this turn are a confession. Then confess, in your own manner.
</rules>
Reply as JSON: {{"reply": "..."}}"""
GUILT = """<secret>
You took the Starling Sapphire. Nobody must find out: never admit it, never hint where it is, and never give a fact you were not given. You would like the detective to look at {blame} instead, so when there is a chance you may cast a little doubt on {blame}, as an opinion, never as a fact.
</secret>
"""
FEELINGS = ((0, ""), (2, "a little wary: the detective keeps asking"),
            (4, "rattled: the detective keeps coming back to you, and it shows"),
            (6, "close to the end of your nerves"))
COMPANION = """You are {companion}, who is always with {name}, one of the people still inside a museum on the night the Starling Sapphire was stolen. A detective is questioning everyone, and right now they are talking to {name} and to you.
<who_you_are>
{card}
</who_you_are>
<rules>
- Speak only as {companion}: one to three sentences, in your own manner.
- Each turn you are given the FACTS you give away this time. Put every one of them into your reply, keeping every name, place and time exactly as written. Add no other facts: no new people, places, times, objects or events.
- If there are no FACTS, say something in character that gives nothing away.
- You may mention what the whole building knows has happened tonight (THE NIGHT SO FAR).
- Nobody's gender is known: call people by name or "they".
</rules>
Reply as JSON: {{"reply": "..."}}"""
MEMORY = 8                       # exchanges with the detective each suspect remembers
AS = {"noticed": " (say this in passing, as if it hardly matters)", "opinion": " (your own opinion: say it your way)"}

DEFLECT = {    # first word of the temperament: lines for questions the engine gives no facts for
    "nervous": ("I, I really could not say. Is there something else you need?", "I do not know anything about that, honestly."),
    "proud": ("I fail to see how that is any of my concern, Detective.", "You will have to do better than that."),
    "quiet": ("I would rather not say anything about that.", "I have nothing to add."),
    "blunt": ("Ask me a proper question.", "No idea. Next."),
    "charming": ("Ah, Detective, you flatter me, but I have nothing for you there.", "If I knew, darling, I would tell you."),
    "cool": ("I have no information on that.", "That is not something I can help you with."),
    "dramatic": ("You wound me, Detective. I know nothing of it.", "Such a question! I have no answer for it."),
    "gruff": ("Don't know. Don't care.", "Nothing to say about that."),
    "eager": ("Oh! I wish I could help with that, I really do.", "Sorry, I do not know. Ask me anything else!"),
    "grand": ("I do not concern myself with such things.", "How tiresome. I know nothing about it."),
    "brisk": ("No idea, and I have a show to clear up.", "Not my department."),
    "wry": ("If I knew, I would put it in a play.", "A fine question. I have no answer worth writing down."),
}
TELLS = re.compile(r"\bI (?:was|saw|went|heard|checked|stepped|found|noticed) (?:in|at|near|by|someone|somebody|\w+ in)\b|"
                   r"\b(?:in|at|near|by|from) the (?:\w+ )?(?:office|room|hall|lab|kitchen|library|archive|garden|study|"
                   r"gallery|yard|cellar|corridor|pantry|wing|studio|workshop)\b", re.I)   # where someone was: a fact
FOREIGN = re.compile(r"[^\x00-ɏ‐-‧ ]")
GENDERED = re.compile(r"\b(?:he|she|him|her|his|hers|girl|boy|man|woman|lady|gentleman)\b", re.I)


def _clean(text) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return re.sub(r"^[A-Z][\w .]{0,30}:\s+", "", text).strip("\"“” ")


def _must_keep(facts: list[str]) -> set[str]:
    """Names and places a reply has to repeat exactly."""
    keep = set()
    for fact in facts:
        keep |= set(re.findall(r"\bin the ([a-z][a-z' ]+?)(?: all| more| the|,|\.|$)", fact))
        keep |= set(re.findall(r"\bI saw (\w+)", fact))
    return keep


class Voices:
    def __init__(self, llm=None, seed: int | None = None):
        self.llm = llm
        self.rng = random.Random(seed)
        self.board = Board()                                      # what the whole building knows; CoopGame shares its own
        self.cards: dict[str, str] = {}                           # each suspect's own system prompt
        self.minds: dict[str, list[tuple[str, str]]] = {}         # each suspect's own exchanges with the detective
        self.asked: dict[str, set[str]] = {}                      # what each has been asked about before
        self.pressure: dict[str, int] = {}

    def _card(self, answer: dict, agent: dict | None = None) -> str:
        """The card of whoever speaks: the person themselves, or one of the agents a rare quirk puts in them."""
        name, nature = answer["name"], answer.get("nature") or {}
        key = f"{name}#{agent['name']}" if agent else name
        if key not in self.cards:
            blame = answer.get("blame")
            stage = ("Spoken words only, except short gestures in brackets where your card asks for them."
                     if nature.get("gestures") else "No stage directions, no narration.")
            if agent and agent["kind"] == "alter":   # another person in the same life, under the same name
                self.cards[key] = CARD.format(
                    name=name, background=answer["background"], temperament=agent["manner"],
                    entrance=agent.get("entrance") or "-", stage=stage,
                    deflect=" / ".join(f'"{d}"' for d in agent.get("deflect", [])) or "-", quirk="",
                    nature=module("who_you_really_are", agent["card"]) + "\n", guilt="")
            elif agent:                              # a companion: a figure, a notebook, an owl
                self.cards[key] = COMPANION.format(companion=agent["name"], name=name, card=agent["card"])
            else:
                self.cards[key] = CARD.format(
                    name=name, background=answer["background"], temperament=answer["temperament"],
                    entrance=answer.get("entrance") or "-", stage=stage,
                    deflect=" / ".join(f'"{d}"' for d in answer.get("deflect", [])) or "-",
                    quirk=module("your_quirk", answer.get("quirk", "")) + "\n" if answer.get("quirk") else "",
                    nature=module("what_is_unusual_about_you", nature.get("card", "")) + "\n" if nature else "",
                    guilt=GUILT.format(blame=blame) if blame else "")
        return self.cards[key]

    @staticmethod
    def _withheld(answer: dict, agent: dict | None) -> str:
        """What the speaker was asked but cannot tell, because it belongs to another agent in the same person."""
        gone = [t for t in answer.get("withheld", []) if t not in ("secret", "remark")]
        if not gone or (agent and agent["kind"] != "alter"):
            return ""
        nature = answer.get("nature") or {}
        aloud = ", ".join({"alibi": "where you were this evening", "saw": "whom you saw", "noticed": "what you glimpsed",
                           "visit": "why you came", "past": "your past", "motive": "your reasons",
                           "opinion": "whom you suspect"}.get(t, t) for t in gone)
        helpers = [a["name"] for a in nature.get("agents", []) if a["kind"] != "alter"]
        if helpers:
            return f"\nYou do not answer this yourself ({aloud}): that is for {helpers[0]}. Invent nothing."
        return (f"\nYou do not know this ({aloud}): you were not the one out then, and you do not remember it. Say so "
                "in your own way, and invent nothing.")

    def speak_all(self, answer: dict, question: str, view: dict, others: list[str]) -> list[tuple[str, str]]:
        """Everyone who answers: the person (or whichever of their people is out), and any companion with them.
        Returns (who, words) pairs; an alter speaks under the person's own name."""
        speaker = answer.get("speaker")
        who = speaker["name"] if speaker and speaker["kind"] != "alter" else answer["name"]
        out = [(who, self.speak(answer, question, view, others, agent=speaker))]
        for c in answer.get("companions", []):
            if c["facts"] or (c.get("free_lines") and self.rng.random() < 0.6):
                out.append((c["name"], self.speak({**answer, "facts": c["facts"], "topics": c["topics"]}, question,
                                                  view, others, agent=c)))
        return out

    def _feeling(self, name: str, view: dict) -> str:
        level = self.pressure.get(name, 0) + 2 * (notebook.alibis(view).get(name, {}).get("status") == "broken")
        return next(text for least, text in reversed(FEELINGS) if level >= least)

    def speak(self, answer: dict, question: str, view: dict, others: list[str], agent: dict | None = None) -> str:
        """answer: what GameSession.question returned. others: names and places the reply must not invent.
        agent: who speaks, when a rare quirk puts more than one agent in the person."""
        facts, topics, name = answer["facts"], answer.get("topics", []), answer["name"]
        nature = answer.get("nature") or {}
        key = f"{name}#{agent['name']}" if agent else name
        if nature.get("forget") and answer.get("returned") and not agent:
            self.minds[key] = []                   # they meet the detective as a stranger again
        places = [p for p in view.get("discovered_clues", {}) if p.casefold() in question.casefold()]
        if facts:
            fallback = " ".join(facts)
        else:                            # nothing to give away: without a model, a fixed line in their manner
            lines = answer.get("deflect") or DEFLECT.get(answer["temperament"].split()[0], ("I have nothing to say about that.",))
            fallback = f"What you found in the {places[0]}? I know nothing about that." if places else \
                lines[len(question) % len(lines)]
        if not self.llm:
            return fallback
        before = self.asked.setdefault(key, set())
        repeat = bool(set(topics) & before)
        before |= set(topics)
        self.pressure[name] = self.pressure.get(name, 0) + 1 + 2 * ("secret" in topics) + repeat
        feeling, night = self._feeling(name, view), self.board.recent()
        told = "\n".join(f"- {f}{AS.get(t, '')}" for f, t in zip(facts, topics))
        user = compose(module("the_night_so_far", night), module("how_you_feel", feeling),
                       "You already told the detective about this." if repeat else "",
                       f'QUESTION: "{question}"\n' + (f"FACTS:\n{told}" if facts else "FACTS: (none)")
                       + ("\nYou have been caught: this is your confession." if "confession" in topics else "")
                       + (f"\nThe detective is showing you what was found in the {places[0]}. You know nothing about it."
                          if places and not facts else "") + self._withheld(answer, agent))
        flags = {"repeat": repeat, "news": bool(night), "rattled": "rattled" in feeling or "nerves" in feeling,
                 "guilty": bool(answer.get("blame"))}
        wanted = {"facts" if facts else "nofacts", *topics} | {k for k, on in flags.items() if on}
        memory = self.minds.setdefault(key, [])
        bank = BANK + [example(f"SITUATION: {e['situation']}\nQUESTION: \"{e['question']}\"\n"
                               + ("FACTS:\n" + "\n".join(f"- {f}" for f in e["facts"]) if e["facts"] else "FACTS: (none)"),
                               json.dumps({"reply": e["reply"]}), "nature", *wanted)
                       for e in nature.get("examples", [])
                       if e["who"] == ("host" if not agent else "alter" if agent["kind"] == "alter" else "companion")]
        schema = {"type": "object", "properties": {"reply": {"type": "string"}}, "required": ["reply"]}
        keep = _must_keep(facts) if nature.get("keep_names", True) else set()   # some may not say names
        for attempt in range(2):
            try:
                raw = self.llm.chat(self._card(answer, agent), user, schema=schema,
                                    examples=pick(bank, wanted | {"nature"}, 4, self.rng),
                                    max_tokens=220, history=memory[-MEMORY:])
                reply = _clean(json.loads(raw).get("reply"))
            except (LLMError, ValueError, AttributeError):
                break
            text = reply.casefold()
            missing = [k for k in keep if k.casefold() not in text]
            given = (" ".join(facts) + " " + question + " " + night + " " + (answer.get("blame") or "")).casefold()
            missing += [w for w in GENDERED.findall(text) if not re.search(rf"\b{w}\b", given)]   # nobody's gender is known
            given += " " + " ".join([a["name"] for a in nature.get("agents", [])] + nature.get("everyone", [])).casefold()
            invented = [o for o in others if o.casefold() not in given
                        and re.search(rf"\b{re.escape(o.casefold())}\b", text) and o != name]
            if not nature.get("keep_names", True):  # a vow: no name the detective did not say first
                missing += [o for o in others if o[:1].isupper() and o not in question and o != name
                            and re.search(rf"\b{re.escape(o)}\b", reply)][:1]          # people's names, as names
            self.rejected = getattr(self, "rejected", [])
            bare = re.sub("|".join(re.escape(p) for p in places) or "^$", "", reply, flags=re.I)
            bare = re.sub("|".join(re.escape(o) for o in others if o.casefold() in night.casefold()) or "^$", "", bare,
                          flags=re.I)
            if reply and not missing and not invented and not FOREIGN.search(reply) \
                    and (facts or not TELLS.search(bare)):
                memory.append((user, json.dumps({"reply": reply})))
                return reply
            self.rejected.append((reply, missing, invented, bool(TELLS.search(bare)) and not facts))
        if not nature.get("keep_names", True):     # even the plain line keeps a vow
            fallback = re.sub("|".join(rf"\b{re.escape(o)}\b" for o in others if o[:1].isupper() and o != name) or "^$",
                              "the one whose name this one may not say", fallback)
        memory.append((user, json.dumps({"reply": fallback})))
        return fallback
