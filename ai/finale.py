"""Extra: the end of a case. The partner proposes titles for the human's story and the local paper runs a
headline. Both come from the LLM and are labelled as such; without one there are plain fallbacks."""
from __future__ import annotations

import json

from .llm import LLMError


def _ask(llm, task: str, view: dict, fields: list[str]) -> dict:
    story = "\n".join(s.partition(": ")[2] for s in view.get("story_history", []))
    schema = {"type": "object", "properties": {f: {"type": "string"} for f in fields}, "required": fields}
    prompt = (f"Case: {view.get('title', '')}. {view.get('premise', '')}\n\nThe story the detective wrote:\n"
              f"{story or '(nothing yet)'}\n\n{task}\nReply as JSON with the fields: {', '.join(fields)}.")
    try:
        data = json.loads(llm.chat("You are an editor with a taste for mystery fiction. Be brief and vivid.",
                                   prompt, schema=schema, max_tokens=200))
        return {f: " ".join(str(data.get(f, "")).split()).strip('"“” ') for f in fields}
    except (LLMError, ValueError, AttributeError):
        return {}


def titles(llm, view: dict) -> list[str]:
    """Three titles the human can pick from (or ignore)."""
    found = _ask(llm, "Propose three different titles for this story, each at most six words, in the story's "
                      "own mood. Use details from the story.", view, ["first", "second", "third"]) if llm else {}
    return [t for t in found.values() if t][:3]


def headline(llm, view: dict, verdict: str) -> dict:
    """What tomorrow's paper says: {'headline', 'lede'}."""
    found = _ask(llm, f"How the case ended: {verdict}\nWrite tomorrow's newspaper headline about it (at most ten "
                      "words, tabloid style, and it must say how the case ended) and one sentence of lede that "
                      "borrows a detail from the detective's story.", view, ["headline", "lede"]) if llm else {}
    if found.get("headline"):
        return found
    solved = verdict.startswith("Correct")
    return {"headline": f"{view.get('title', 'The case')}: {'case closed' if solved else 'culprit walks free'}",
            "lede": verdict}
