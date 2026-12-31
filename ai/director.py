"""The director: the night itself, an agent of its own. Now and then, more often the longer the story has been quiet,
something happens. The engine offers what may happen (someone moves to another room, comes looking for the detective,
makes a noise in a room nobody has searched, tries to leave; or only the weather and the building), all of it safe
for the case; the director picks what serves the story now and tells it in a sentence or two. Its examples are picked
for the options it has; without a model it tells them in plain lines."""
from __future__ import annotations

import json
import random
import re

from .agents import compose, example, module, pick
from .llm import LLMError

SYSTEM = """You are the night itself in a detective story set in a museum after the Starling Sapphire was stolen: the storm, the building, the people still inside it. Now and then you make something happen, to keep the story moving.
<rules>
- You are offered OPTIONS for what can happen next. Pick the one that best serves the story now: its pace, its mood, what the detective has just done.
- Tell it in one or two short sentences, present tense, as a narrator cutting in: concrete, surprising, in the story's mood. At most 40 words.
- Name only the person or room your option names. Say nothing about clues, evidence or who took the sapphire, and do not describe anyone's looks.
- Nobody's gender is known: use names or "they".
</rules>
Reply as JSON: {"choice": <option number>, "text": "..."}"""
BANK = [
    example("OPTIONS:\n1. move: Ruth leaves the kitchen for somewhere else (the detective does not see where)\n"
            "2. weather: the storm", '{"choice": 1, "text": "Somewhere below, a door bangs, and quick footsteps cross the '
            'kitchen floor and are gone. When the house is quiet again, Ruth is no longer at the stove."}', "move"),
    example("OPTIONS:\n1. approach: Otto comes looking for the detective, to tell them something\n2. building: the old house",
            '{"choice": 1, "text": "Otto is suddenly in the doorway, cap in both hands, glancing back down the corridor '
            'as if someone might have followed."}', "approach"),
    example("OPTIONS:\n1. noise: something happens in the laundry, where nobody has looked yet\n2. weather: the storm",
            '{"choice": 1, "text": "A crash from the direction of the laundry, then a silence so complete you can hear '
            'the rain finding its way in."}', "noise"),
    example("OPTIONS:\n1. leave: Sam heads for the front doors\n2. weather: the storm",
            '{"choice": 1, "text": "Someone is rattling the front doors. The porter\'s voice rises, Sam\'s answers it, '
            'and the doors stay shut."}', "leave"),
    example("OPTIONS:\n1. building: the old house\n2. weather: the storm",
            '{"choice": 2, "text": "Thunder walks across the roof. For a moment every chandelier in the hotel trembles, '
            'and nobody says a word."}', "weather", "building"),
]
TOLD = {   # plain lines, for when there is no model or its line will not do
    "move": ("Somewhere a door bangs and footsteps hurry away. When the building settles, {who} is no longer where "
             "they were.", "{who} is not where you left them. Nobody saw them go."),
    "unseen": ("Footsteps cross a floor somewhere above, quick and light, and stop.",
               "A door opens and closes somewhere in the dark, very gently, as if someone hoped nobody would hear.",
               "Somebody is moving about in the building. The floorboards say so, then fall quiet."),
    "approach": ("{who} appears in the doorway, looking for you.", "{who} catches up with you, a little out of breath."),
    "noise": ("A crash from the direction of the {room}, then silence.",
              "Something falls over in the {room}, and somebody swears at it under their breath."),
    "leave": ("Somebody is rattling the front doors. The guard's voice rises, {who}'s answers it, and the doors stay shut.",
              "Someone is trying the front doors. They stay locked, and the someone gives up."),
    "weather": ("Thunder rolls over the roof, and every clock in the building seems to tick louder.",
                "The rain doubles, then doubles again, until it sounds like applause."),
    "building": ("The lights flicker twice, dim, and steady again.",
                 "Deep in the building the heating clanks on, like someone dropping a toolbox down a well."),
}
GENDERED = re.compile(r"\b(?:he|she|him|her|his|hers|himself|herself)\b", re.I)


class Director:
    def __init__(self, llm=None, seed: int | None = None, most: int = 6):
        self.llm, self.rng, self.most = llm, random.Random(seed), most
        self.quiet, self.told, self.rejected = 0, [], []

    def due(self, passages: int, twisted: bool) -> bool:
        """Whether something happens after this passage: never at the very start or on top of a twist, and more
        likely the longer the story has been quiet."""
        if twisted or passages < 3 or len(self.told) >= self.most:
            self.quiet = 0 if twisted else self.quiet + 1
            return False
        if self.rng.random() < min(0.45, 0.08 + 0.07 * self.quiet):
            self.quiet = 0
            return True
        self.quiet += 1
        return False

    def tell(self, options: list[dict], story: list[str], mood: str = "", forbidden: list[str] = ()) -> dict:
        """options: [{'kind', 'who', 'room', 'offer'}]. Returns the chosen option with its 'text'."""
        options = self.rng.sample(options, min(4, len(options)))
        chosen = self.rng.choice(options)
        text = ""
        if self.llm:
            offered = "\n".join(f"{k}. {o['kind']}: {o['offer']}" for k, o in enumerate(options, 1))
            user = compose(module("story_so_far", "\n".join(story[-3:])), module("mood", mood),
                           module("already_happened", "\n".join(f"- {x}" for x in self.told[-3:])),
                           f"OPTIONS:\n{offered}")
            schema = {"type": "object", "required": ["choice", "text"],
                      "properties": {"choice": {"type": "integer", "enum": list(range(1, len(options) + 1))},
                                     "text": {"type": "string"}}}
            try:
                data = json.loads(self.llm.chat(SYSTEM, user, schema=schema, max_tokens=160,
                                                examples=pick(BANK, {o["kind"] for o in options}, 3, self.rng)))
                pick_ = options[int(data["choice"]) - 1]
                said = " ".join(str(data.get("text", "")).split())
                if self._fits(said, pick_, forbidden):
                    chosen, text = pick_, said
                else:
                    self.rejected.append(said)
            except (LLMError, ValueError, KeyError, IndexError, TypeError):
                pass
        if not text:
            key = chosen["kind"] if chosen["kind"] != "move" or chosen.get("seen") else "unseen"
            fresh = [x for x in TOLD[key] if x.format(who=chosen.get("who", ""), room=chosen.get("room", ""))
                     not in self.told] or list(TOLD[key])
            text = self.rng.choice(fresh).format(who=chosen.get("who", ""), room=chosen.get("room", ""))
            if chosen["kind"] == "leave" and not chosen.get("who"):
                text = TOLD["leave"][1]
        self.told.append(text)
        return {**chosen, "text": text}

    @staticmethod
    def _fits(text: str, option: dict, forbidden: list[str]) -> bool:
        """One or two sentences that name nobody and nothing beyond the option, and touch no evidence."""
        if not text or len(text.split()) > 50 or GENDERED.search(text):
            return False
        allowed = {option.get("who", ""), option.get("room", "")} - {""}
        return not any(re.search(rf"\b{re.escape(w)}\b", text, re.I) for w in forbidden if w not in allowed)
