"""The reader: what a passage makes happen, read by the model instead of by keywords. Where the detective goes, whom
they talk to and about what, and which finds they put in front of whom; in free prose ("I went back up to the bees")
as well as in short directions ("ask the beekeeper where they were"). The engine still decides what any of it
reveals. The answer comes as structured output, so it always parses, and every value must be one the engine offered;
when the model fails, the keyword rules read the passage instead."""
from __future__ import annotations

import json

from .llm import LLMError

TOPICS = {"alibi": "where they were and what they were doing this evening",
          "saw": "whom they saw or heard this evening",
          "visit": "why they are in the museum tonight",
          "motive": "the sapphire itself, money, grudges, reasons anyone might want it",
          "past": "who they are, their life before tonight",
          "opinion": "whom they suspect or distrust, who they think did it"}

SYSTEM = """You read one passage of a detective's story, or one short direction from a player, and say what the detective does in it, for the game engine behind the story. Be literal: only what the passage makes the detective do now.
<rules>
- rooms: the rooms from ROOMS that the detective goes into during this passage, in the order they get there, rooms they pass through on the way included. "Next door", "the door on the left" and the like mean one of the DOORS FROM HERE. Do not count a room that someone only talks about, a room in quoted speech, or a room the detective merely thinks or asks about.
- questions: one entry for each person from PEOPLE whom the detective questions, asks, confronts or talks to in this passage, however they are referred to (by name, by their job, as "them" when it is clear). Leave out people who are only mentioned.
  - topics: what the detective asks them about, from TOPICS. A general "tell me what you know" or "where were you" counts as alibi. Leave topics empty for small talk.
  - evidence: the rooms from FOUND whose find the detective shows them, describes to them or asks them to explain.
- looks_at: each thing the detective looks at closely, searches, opens, touches, moves or looks under or behind in this passage, in a few words as the passage names it ("the radiator", "behind the curtains"). Leave out things they only walk past or mention.
- searches_room: true if the detective searches the room in general without naming what they look at.
</rules>
Reply as JSON."""


class Reader:
    def __init__(self, llm):
        self.llm = llm

    def read(self, passage: str, view: dict, people: list[dict], here: str, seen: dict | None = None,
             doors: list[str] | None = None) -> dict | None:
        """people: [{'name', 'role'}] the passage might mean. Returns {'rooms': [...], 'questions': [{'name', 'topics',
        'evidence'}], 'looks_at': [...], 'searches_room'} or None."""
        rooms, found = list(view["locations"]), list(view["discovered_clues"])
        names = [p["name"] for p in people]
        question = {"type": "object", "additionalProperties": False, "required": ["name", "topics", "evidence"],
                    "properties": {"name": {"type": "string", "enum": names or ["-"]},
                                   "topics": {"type": "array", "items": {"type": "string", "enum": list(TOPICS)}},
                                   "evidence": {"type": "array", "items": {"type": "string", "enum": found or ["-"]}}}}
        schema = {"type": "object", "required": ["rooms", "questions", "looks_at", "searches_room"],
                  "properties": {"rooms": {"type": "array", "items": {"type": "string", "enum": rooms}},
                                 "questions": {"type": "array", "items": question},
                                 "looks_at": {"type": "array", "items": {"type": "string"}},
                                 "searches_room": {"type": "boolean"}}}
        who = ", ".join(f"{p['name']} ({p['role']})" for p in people) or "(nobody)"
        rooms_told = "\n".join(f"- {r}" + (f": {seen[r][:90]}" if seen and r in seen else "") for r in rooms)
        said = "\n".join(f"- {t['name']}: {t['text']}" for t in view.get("testimony", [])[-12:])
        user = (f"ROOMS (with what the detective has seen of them):\n{rooms_told}\n"
                + (f"WHAT PEOPLE HAVE SAID:\n{said}\n" if said else "")
                + f"THE DETECTIVE IS IN: {here or 'the street outside'}\n"
                + (f"DOORS FROM HERE: {', '.join(doors)}\n" if doors else "")
                + f"PEOPLE: {who}\n"
                f"FOUND: {', '.join(found) or '(nothing yet)'}\n"
                f"TOPICS:\n" + "\n".join(f"- {k}: {v}" for k, v in TOPICS.items())
                + f"\n<passage>\n{passage}\n</passage>")
        try:
            data = json.loads(self.llm.chat(SYSTEM, user, schema=schema, max_tokens=300))
        except (LLMError, ValueError, TypeError):
            return None
        out = {"rooms": [r for r in data.get("rooms", []) if r in rooms],
               "questions": [q for q in data.get("questions", []) if q.get("name") in names],
               "looks_at": [str(x) for x in data.get("looks_at", [])][:4],
               "searches_room": bool(data.get("searches_room"))}
        for q in out["questions"]:
            q["topics"] = [t for t in q.get("topics", []) if t in TOPICS]
            q["evidence"] = [e for e in q.get("evidence", []) if e in found]
        return out
