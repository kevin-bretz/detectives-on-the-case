"""The write-up. In game mode the detective plays in short directions; at the end the night is written up as one
story, part by part. Each part must carry every name, room, find and spoken line of what happened in it, and every
detail of the detective's own words; a part that loses any is written again, then put together plainly instead.
A passage the detective wrote out in full is kept word for word, and the write-up only adds what happened around it."""
from __future__ import annotations

import difflib
import json
import re
from concurrent.futures import ThreadPoolExecutor, as_completed

from . import style
from .llm import LLMError

SYSTEM = """You turn a detective's case notes into a polished detective story, one paragraph at a time. The detective is "I".
Rules:
- Write only this part: every detail of the detective's NOTES and of WHAT HAPPENED, keeping every name, room and object exactly as written. Quote what people said as dialogue, in their own words.
- Add nothing else: no new people, rooms, clues, objects or events, no guesses about who did it, and do not repeat earlier parts.
- Nobody's gender is known: say "they" for everyone but the detective.
- People are where WHAT HAPPENED says the detective found them. The places in what they say are only their claims.
- Flowing prose that follows on from the story so far. No lists, no headings, no game words.
Reply as JSON: {"paragraph": "..."}"""
NOIR = ("Write as a dry, atmospheric detective story: first person (\"I\"), past tense, mostly short sentences, "
        "the odd wry image.")
PROSE = 15                   # a passage this long counts as the detective's prose when hearing how they write
PAST = {"go": "went", "check": "checked", "ask": "asked", "show": "showed", "follow": "followed", "look": "looked",
        "search": "searched", "talk": "talked", "find": "found", "head": "headed", "visit": "visited", "tell": "told",
        "take": "took", "open": "opened", "read": "read", "think": "thought", "wait": "waited", "return": "returned",
        "confront": "confronted", "walk": "walked", "try": "tried", "push": "pushed", "examine": "examined"}
FULL = 30                    # a passage this long is the detective's own prose, kept as written
GENDERED = re.compile(r"\b(?:he|she|him|her|his|hers|himself|herself)\b", re.I)
PLAIN = set("""about after again also back been before being could didn't does down every from have here into just
like more much only over some still that their them then there these they this those through very were what when
where which while with would your room went then next check look looked asked talk tell show find found""".split())


def _words(text: str, least: int = 5) -> set[str]:
    return {w for w in re.findall(r"[a-z']+", text.casefold()) if len(w) >= least and w not in PLAIN}


def _has(word: str, text: str) -> bool:
    """The word, or a word with the same stem, is in the text."""
    stem = word[:max(4, len(word) - 2)]
    return bool(re.search(rf"\b{re.escape(stem)}", text.casefold()))


def _share(words: set[str], text: str) -> float:
    return sum(_has(w, text) for w in words) / len(words) if words else 1.0


def _happened(kind: str, who: str, text: str) -> str:
    return {"scene": f"I went into the {who}. It looked like this: {text}",
            "looks": f"{who} was there. What I saw of them: {text}",
            "clue": f"In the {who} I found: {text}",
            "suspect": f'{who} said: "{text}"',
            "twist": f"Then, out of nowhere: {text}",
            "secret": f"A hidden door: {text} It led into the {who}.",
            "story": f"(Mara's line in the story: {text})",
            "outcome": f"How it ended: {text}",
            "ending": f"Afterwards: {text}"}[kind]


def _told(text: str) -> str:
    """A direction ("check the yard") said as what the detective did ("I checked the yard")."""
    text = text.strip()
    verb = re.match(r"(\w+)\b", text)
    if verb and verb.group(1).casefold() in PAST and len(text.split()) < FULL:
        text = "I " + PAST[verb.group(1).casefold()] + text[verb.end():]
    return text[:1].upper() + text[1:]


def _plain(beat: dict) -> str:
    """The part put together without an LLM: the detective's words, then what happened, as it was."""
    said = [_told(t) for t in re.split(r"(?<=[.!?])\s+", beat["text"]) if t.strip()]
    for kind, who, text in beat["events"]:
        said.append({"scene": f"The {who}: {text}", "looks": f"{who} was there: {text}", "suspect": f'{who} said: "{text}"',
                     "secret": f"{text}", "story": text, "outcome": text}.get(kind, text))
    return " ".join(s if s[-1:] in ".!?\"'”…" else s + "." for s in said)


def _missing(text: str, beat: dict, case, own: bool, before: list[str], seen: str = "") -> list[str]:
    """What the paragraph left out of this part, or got wrong."""
    out = []
    source = beat["text"] + " " + " ".join(f"{who} {t}" for _, who, t in beat["events"])
    names = [s.name for s in case.suspects]
    values = [v for vs in case.trait_values.values() for v in vs]
    for kind, who, said in beat["events"]:
        if who in names and not re.search(rf"\b{who}\b", text):
            out.append(who)
        if kind in ("scene", "secret") and who.casefold() not in text.casefold():
            out.append(f"the {who}")
        if kind in ("clue", "looks"):
            out += [v for v in values if re.search(rf"\b{v}\b", said) and not re.search(rf"\b{v}\b", text, re.I)]
        quoted = " ".join(re.findall(r"[\"“‘']([^\"”’]{12,})[\"”’']", text))
        if kind == "suspect" and _share(_words(said), quoted) < 0.5:
            out.append(f"{who}'s own words, in quotation marks, said by {who}")
        if kind in ("clue", "suspect", "twist", "ending") and _share(_words(said), text) < 0.5:
            out.append(f"what {'was found' if kind == 'clue' else who + ' said' if kind == 'suspect' else 'happened'}"
                       f" (\"{said[:60]}...\")")
    if not own and _share(_words(beat["text"], 4), text) < (0.5 if len(beat["text"].split()) < 12 else 0.7):
        out.append(f"the details of the detective's notes (\"{beat['text'][:60]}\")")
    if any(not re.search(rf"\b{w}\b", source, re.I) for w in GENDERED.findall(text)):
        out.append("nobody's gender is known: say they")
    strangers = [n for n in names if not re.search(rf"\b{n}\b", source) and re.search(rf"\b{n}\b", text)]
    if strangers:
        out.append(f"{strangers[0]} is not in this part")
    known = source + " " + seen              # evidence from earlier in the night may come back; new evidence may not
    colours = {"red", "blue", "black", "grey", "silver", "brass"}            # also just colours of things
    marks = [(f"{v} {k}", rf"\b{v}\s+(?:\w+\s+)?{k.rstrip('s')}" if v in colours else rf"\b{v}\b")
             for k, vs in case.trait_values.items() for v in vs]
    marks += [(k, rf"\b{k.rstrip('s')}") for k in case.trait_values if k not in ("hair", "key", "shoes")]
    stray = [label for label, m in marks if re.search(m, text, re.I) and not re.search(m, known, re.I)]
    if stray:
        out.append(f"nothing like a {stray[0]} is in this part")
    for sentence in re.split(r"(?<=[.!?])\s+", text):          # nobody gets a trait they do not have
        for s in case.suspects:
            if re.search(rf"\b{s.name}\b", sentence):
                wrong = [v for k, vs in case.trait_values.items() for v in vs
                         if v != s.traits[k] and re.search(rf"\b{v}\b", sentence, re.I)
                         and not any(re.search(rf"\b{o.name}\b", sentence) for o in case.suspects if o is not s)]
                if wrong:
                    out.append(f"{s.name} does not have anything {wrong[0]}")
    for old in before:
        same = difflib.SequenceMatcher(None, old, text, autojunk=False).find_longest_match()
        if same.size >= 50:
            out.append(f"you repeated an earlier part (\"{old[same.a:same.a + 50]}...\")")
            break
    if not re.search(r"[.!?…][\"”’')]*$", text):
        out.append("finish the last sentence")
    if len(text.split()) > 200:
        out.append("it is too long: at most 160 words")
    if beat["kind"] != "accusation" and re.search(rf"\b{case.culprit}\b[^.]*\b(?:thief|stole|took it|guilty)\b", text):
        out.append("who the thief is: not yet")
    return out


def _repair(text: str, before: list[str]) -> str:
    """Cut the sentences that repeat an earlier part, and a last sentence left unfinished."""
    sentences = re.findall(r"[^.!?…]+[.!?…]+[\"”’')]*|[^.!?…]+$", text)
    keep = [s for s in sentences if not any(difflib.SequenceMatcher(None, old, s, autojunk=False)
                                            .find_longest_match().size >= 40 for old in before)]
    if keep and not re.search(r"[.!?…][\"”’')]*\s*$", keep[-1]):
        keep = keep[:-1]
    return " ".join(s.strip() for s in keep)


def _part(llm, beat: dict, before: list[str], case, voice: str, seen: str = "", lead: str = "",
          first: bool = False) -> tuple[str, str, list[str]]:
    last = " ".join(re.split(r"(?<=[.!?])\s+", before[-1])[-2:]) if before else ""
    own = len(beat["text"].split()) >= FULL
    if not llm or (own and not beat["events"]) or (not beat["text"] and not beat["events"]):
        return (beat["text"] if own else _plain(beat)), "kept" if own else "plain", []
    told = "\n".join(f"- {_happened(*e)}" for e in beat["events"]) or "- nothing else"
    user = (f"CASE: {case.premise}\n"
            + (f"THE STORY SO FAR ENDS: ...{last}\n" if before else
               "This is the opening paragraph: set the scene of the night first.\n" if first else
               f"THE PART JUST BEFORE THIS ONE, written separately (for continuity only, do not retell it): {lead}\n")
            + (f"THE DETECTIVE'S OWN PARAGRAPH, KEPT AS WRITTEN (do not repeat it, continue after it):\n{beat['text']}\n"
               if own else f"THE DETECTIVE'S NOTES: {beat['text'] or '(none)'}\n")
            + f"WHAT HAPPENED:\n{told}\n"
            + (f"(Already told, for context only: {beat['context']} This is the last paragraph.)\n"
               if beat.get("context") else "")
            + f"VOICE: {voice}\n"
            + ("Write the paragraph that follows it." if own else "Write this part as one paragraph of 60 to 160 words."))
    schema = {"type": "object", "properties": {"paragraph": {"type": "string"}}, "required": ["paragraph"]}
    extra, missing = "", []
    for attempt in range(2):
        try:
            raw = llm.chat(SYSTEM, user + extra, schema=schema, max_tokens=450)
            text = " ".join(str(json.loads(raw).get("paragraph", "")).split()).strip('"“” ')
        except (LLMError, ValueError, AttributeError):
            break
        text = _repair(text, before)
        missing = _missing(text, beat, case, own, before, seen) if text else ["everything"]
        if not missing:
            return (beat["text"] + " " + text if own else text), "llm", []
        extra = f"\nYour last try left out or got wrong: {', '.join(missing[:6])}. Write it again with all of it."
    return (beat["text"] + " " + _plain({**beat, "text": ""}) if own else _plain(beat)), "plain", missing


def _grouped(beats: list[dict]) -> list[dict]:
    """A passage where nothing happened joins the next one, so the write-up does not stop and start."""
    out, waiting = [], []
    for beat in beats:
        if beat["kind"] == "passage" and not beat["events"] and len(beat["text"].split()) < FULL:
            waiting.append(beat["text"])
            continue
        out.append({**beat, "text": " ".join(waiting + [beat["text"]]).strip()})
        waiting = []
    if waiting:
        out.append({"kind": "passage", "text": " ".join(waiting), "known": beats[-1]["known"], "events": []})
    return out


def write_up(llm, game, progress=None) -> dict:
    """{'paragraphs', 'sources' (llm | plain | kept, per paragraph), 'kept' (share of the detective's own words that
    made it into the write-up)}."""
    case, story = game.session._case, game.view()["story_history"]
    heard = style.voice(story, PROSE)        # their style, only if they wrote real prose, and never their content
    voice = style.voice_note(story, PROSE, samples=False) if len(" ".join(
        t for t in style.passages(story) if len(t.split()) >= PROSE).split()) >= 60 and heard else NOIR
    beats = _grouped(game.beats)
    seen = [" ".join(f"{b['text']} " + " ".join(e[2] for e in b["events"]) for b in beats[:k]) for k in range(len(beats))]
    leads = [""] + [_plain(b)[-300:] for b in beats[:-1]]
    parts, done = [None] * len(beats), 0
    with ThreadPoolExecutor(8) as pool:                     # every part at once; continuity comes after
        jobs = {pool.submit(_part, llm, beat, [], case, voice, seen[k], leads[k], k == 0): k
                for k, beat in enumerate(beats)}
        for job in as_completed(jobs):
            parts[jobs[job]] = job.result()
            done += 1
            if progress:
                progress(done, len(beats))
    paragraphs, sources, why = [], [], []
    for k, (text, source, missing) in enumerate(parts):    # a part that repeats the ones before it is cut or redone
        before = paragraphs[-3:]
        if source == "llm" and len(beats[k]["text"].split()) < FULL:
            fixed = _repair(text, before)
            if fixed != text:
                text = fixed
                if _missing(text, beats[k], case, False, before, seen[k]):
                    text, source, missing = _part(llm, beats[k], before, case, voice, seen[k])
        paragraphs.append(text)
        sources.append(source)
        why += missing
    mine = _words(" ".join(style.passages(story)), 4)
    return {"paragraphs": paragraphs, "sources": sources, "why": why,
            "kept": round(_share(mine, " ".join(paragraphs)), 2) if mine else None}
