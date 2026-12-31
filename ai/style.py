"""Extra: a small model of how the human writes, read off their passages without an LLM.
The partner uses it to mimic their voice and to ask for what the story still lacks."""
from __future__ import annotations

import re

# what a passage can appeal to, with words that show it (English)
SENSES = {
    "a sound": "sound heard hear noise quiet silence silent loud echo echoed whisper hum creak groan tick ticked "
               "rang ring voice footsteps rustle click".split(),
    "a smell": "smell smelled smelt scent odour odor stink stank reek perfume wax smoke damp musty".split(),
    "what something felt like to the touch": "cold warm rough smooth wet dry sticky soft hard heavy touch touched "
                                             "felt grip chill dust dusty".split(),
    "a face or a gesture": "face eyes eye smile frown stare stared glance glanced hands hand shrug nod nodded "
                           "look looked watched".split(),
    "what you felt": "afraid fear uneasy nervous tired angry relief relieved hope hoped doubt doubted wondered "
                     "suspected dread calm worried".split(),
}


def passages(story: list[str]) -> list[str]:
    return [s.partition(": ")[2] for s in story if s.startswith("Human:")]


def profile(story: list[str]) -> dict:
    texts = passages(story)
    words = re.findall(r"[a-z']+", " ".join(texts).casefold())
    sentences = [s for s in re.split(r"[.!?]+", " ".join(texts)) if s.strip()]
    first = sum(w in ("i", "my", "me", "we", "our") for w in words)
    third = sum(w in ("he", "she", "his", "her", "detective") for w in words)
    return {
        "passages": len(texts),
        "words_per_sentence": round(len(words) / len(sentences)) if sentences else 0,
        "person": "first" if first >= third else "third",
        "missing": [name for name, cues in SENSES.items() if not set(cues) & set(words)],
    }


PAST = set("""was were had did said went came saw felt knew thought made took found left stood sat ran got kept heard
told brought caught held lay lit led meant met paid rose sang sank slept spoke spent struck swore taught threw understood
wore woke wrote began drank drove ate fell forgot gave grew hid hung""".split())
PRESENT = set("is are am has does".split())
MODAL = set("can could will would shall should may might must do don't can't won't".split())


def voice(story: list[str], least: int = 6) -> dict:
    """How the human writes, from their prose (passages shorter than `least` words, like directions, do not count):
    person, tense, sentence length, habits, and two of their sentences to hear the sound of. Empty until there is
    enough to go on."""
    text = " ".join(t for t in passages(story) if len(t.split()) >= least)
    words = re.findall(r"[a-z']+", text.casefold())
    if len(words) < 25:
        return {}
    sentences = [s.strip() for s in re.split(r"(?<=[.!?…])\s+", text) if s.strip()]
    per = len(words) / len(sentences)
    first = sum(w in ("i", "me", "my", "we", "our", "us") for w in words)
    third = sum(w in ("he", "she", "they", "his", "her", "their", "detective") for w in words)
    past = sum(w in PAST for w in words)
    present = sum(w in PRESENT or w.endswith(("'s", "'re", "'m")) for w in words)
    for verb in re.findall(r"\b(?:i|we|they|you)\s+(?:just\s+|still\s+|only\s+)?([a-z']+)", text.casefold()):
        if verb in PAST or (verb.endswith("ed") and len(verb) > 3):
            past += 1
        elif verb not in MODAL | PRESENT and not verb.endswith("ly"):
            present += 1                                   # "I stand", "they wait"
    habits = ["short, clipped sentences" if per <= 9 else "long, flowing sentences" if per >= 20
              else "sentences of middling length"]
    if sum(len(s.split()) <= 4 for s in sentences) >= 0.2 * len(sentences):
        habits.append("fragments for effect")
    if len(re.findall(r"\b(?:like a|like an|as if|as though)\b", text, re.I)) * 60 >= len(words):
        habits.append("similes and comparisons")
    if re.search(r"[\"“]", text):
        habits.append("dialogue")
    contractions = len(re.findall(r"\w(?:n't|'s|'re|'d|'ll|'m|'ve)\b", text))
    habits.append("contractions, a spoken tone" if contractions * 40 >= len(words) else "few contractions")
    if "!" in text:
        habits.append("exclamations")
    if "?" in text:
        habits.append("questions")
    if re.search(r"—|–| - |;", text):
        habits.append("dashes and semicolons")
    samples = sorted((s for s in sentences if 6 <= len(s.split()) <= 30), key=lambda s: -len(set(s.split())))[:2]
    return {"person": "first" if first >= third else "third", "tense": "present" if present > past else "past",
            "words_per_sentence": round(per), "habits": habits, "samples": samples}


def voice_note(story: list[str], least: int = 6, samples: bool = False) -> str:
    """How lines written for the human's story should sound: like the human. Their own sentences are left out by
    default: a small model copies them instead of hearing them."""
    v = voice(story, least)
    if not v:
        return ""
    sound = " ".join(f'"{s}"' for s in v["samples"]) if samples else ""
    return (f"Write like the detective writes: {v['person']} person, {v['tense']} tense, about "
            f"{v['words_per_sentence']} words a sentence, {', '.join(v['habits'])}."
            + (f" Two of their sentences, for the sound only, not the content: {sound}" if sound else ""))
