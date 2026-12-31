"""The case file as a web page: typewritten and stamped, with mugshots, a red-string evidence board, the story with
Mara's lines in the margin, tomorrow's headline, the museum as it was that night, the genre compass, the story's
shape and the writing measured."""
from __future__ import annotations

import random
import time
from html import escape
from pathlib import Path

from ai import analysis, notebook
from game.coop import CoopGame

from . import faces, plan

CSS = """
@import url('https://fonts.googleapis.com/css2?family=Special+Elite&family=Caveat:wght@500&family=Old+Standard+TT:wght@400;700&display=swap');
:root { --ink:#26221c; --paper:#f3ecd9; --red:#b3261e; --line:#cdbf9f; --muted:#6f6654; }
* { box-sizing:border-box; }
body { margin:0; padding:32px 16px 64px; background:#2b2622 radial-gradient(circle at 30% 10%, #3a332d, #1f1b18 70%);
       color:var(--ink); font-family:'Special Elite','Courier New',monospace; line-height:1.55; }
.sheet { position:relative; max-width:880px; margin:0 auto; padding:48px 56px 56px; background:var(--paper);
         background-image:radial-gradient(circle at 12% 18%, #00000008 0 2px, transparent 3px),
                          radial-gradient(circle at 76% 62%, #00000007 0 1px, transparent 2px);
         background-size:37px 41px, 23px 29px; box-shadow:0 18px 50px #000a, inset 0 0 90px #b99f6a33; }
.tab { position:absolute; top:-26px; left:40px; padding:6px 18px 4px; background:#d9c79b; font-size:13px;
       letter-spacing:.12em; border-radius:6px 6px 0 0; }
.coffee { position:absolute; width:150px; height:150px; border-radius:50%; pointer-events:none;
          background:radial-gradient(circle, transparent 54%, #7a4e2d33 57%, #7a4e2d22 62%, transparent 66%); }
h1 { margin:0 0 4px; font-size:34px; line-height:1.15; font-weight:400; max-width:68%; }
h2 { margin:38px 0 12px; font-size:15px; letter-spacing:.18em; text-transform:uppercase; font-weight:400;
     border-bottom:1.5px solid var(--ink); padding-bottom:4px; }
.meta { color:var(--muted); font-size:14px; } h1 + .meta { max-width:68%; }
.stamp { position:absolute; top:54px; right:44px; padding:6px 16px; border:4px double; font-size:22px;
         letter-spacing:.14em; transform:rotate(9deg); opacity:.82; text-transform:uppercase; }
.stamp.solved { color:#2e6b3f; } .stamp.wrong { color:var(--red); } .stamp.open { color:#6f6654; }
.lineup { display:flex; flex-wrap:wrap; gap:18px; }
.mug { width:172px; padding:6px 6px 8px; background:#fff; box-shadow:0 3px 9px #0005; font-size:12.5px;
       line-height:1.35; }
.mug:nth-child(odd) { transform:rotate(-1.4deg); } .mug:nth-child(even) { transform:rotate(1.2deg); }
.mug svg { display:block; width:100%; height:auto; margin-bottom:6px; }
.mug small { color:var(--muted); display:block; margin-top:3px; }
.plan { font:12.5px/1.12 'Courier New',monospace; overflow-x:auto; margin:0; padding:14px; background:#fbf8ee;
        box-shadow:0 3px 9px #0004; }
.board { width:100%; height:auto; background:#b08a5a; border:10px solid #5d4126; box-shadow:inset 0 0 40px #0005; }
.story p { margin:0 0 14px; font-size:16.5px; }
.story .note { margin:2px 0 16px 28px; padding-left:14px; border-left:2px solid var(--red); color:#1f3f7a;
               font-family:'Caveat','Segoe Script','Bradley Hand',cursive; font-size:22px; line-height:1.25; }
.story .note b { font-weight:500; color:var(--red); }
.clipping { margin:8px auto 0; max-width:620px; padding:18px 26px 20px; background:#fbf8ee; color:#151515;
            font-family:'Old Standard TT',Georgia,serif; transform:rotate(-1deg); box-shadow:0 5px 14px #0006;
            text-align:center; }
.clipping .mast { font-size:13px; letter-spacing:.3em; text-transform:uppercase; border-bottom:3px double #151515;
                  padding-bottom:6px; margin-bottom:10px; }
.clipping .head { font-size:34px; font-weight:700; line-height:1.08; margin:6px 0 10px; text-transform:uppercase; }
.clipping .lede { font-size:17px; } .clipping .by { margin-top:10px; font-size:12px; color:#666; font-style:italic; }
.bars { display:grid; grid-template-columns:150px 1fr 48px; gap:6px 12px; align-items:center; font-size:14px; }
.bars .bar { height:14px; background:#00000012; } .bars .bar i { display:block; height:100%; background:var(--ink); }
.bars .lead i { background:var(--red); }
.split { display:flex; height:26px; font-size:13px; color:#fff; overflow:hidden; }
.split span { display:flex; align-items:center; padding:0 10px; white-space:nowrap; }
.facts { color:var(--muted); font-size:14px; margin-top:10px; }
.cells { display:grid; grid-template-columns:repeat(auto-fit, minmax(170px, 1fr)); gap:12px; }
.cells div { padding:10px 12px; border:1.5px solid var(--ink); background:#fffdf5; }
.cells b { display:block; font-size:26px; font-weight:400; } .cells span { display:block; letter-spacing:.08em; }
.cells small { display:block; color:var(--muted); font-size:12px; line-height:1.3; margin-top:4px; }
details { margin-top:34px; font-size:13.5px; } summary { cursor:pointer; letter-spacing:.12em; text-transform:uppercase; }
details p { margin:4px 0; } details .who { color:var(--red); }
@media (max-width:640px) { .sheet { padding:40px 20px; } .stamp { position:static; display:inline-block; margin:10px 0; }
  h1, h1 + .meta { max-width:none; } h1 { font-size:26px; } .bars { grid-template-columns:110px 1fr 40px; } }
"""


def _board(view: dict, found_by: dict) -> str:
    """Evidence and statements on the left, suspects on the right. Red strings: a trace fits a suspect or a record
    breaks their alibi. Green strings: someone backs up their alibi."""
    suspects = view["suspects"]
    notes = list(view["discovered_clues"].items())
    secrets = [(t["name"], t["text"]) for t in view["testimony"] if t["topic"] == "secret"]
    if not notes and not secrets:
        return '<p class="meta">No evidence was found.</p>'
    cards = [(place.upper(), "found by " + ("the detective" if found_by.get(place) == "human" else "Mara"), clue)
             for place, clue in notes] + [(name.upper(), "admitted", text) for name, text in secrets]
    height = max(len(cards) * 112, len(suspects) * 70) + 40
    rng = random.Random(view["title"])
    suspect_y = {s["name"]: 50 + k * (height - 70) / max(1, len(suspects) - 1) for k, s in enumerate(suspects)}
    card_y = [20 + k * (height - 30) / len(cards) for k in range(len(cards))]
    out, strings = [f'<svg class="board" viewBox="0 0 760 {height}" xmlns="http://www.w3.org/2000/svg">'], []
    for (head, who, text), y in zip(cards, card_y):
        out.append(f'<g transform="rotate({rng.uniform(-2, 2):.1f} 190 {y + 46:.0f})"><rect x="24" y="{y:.0f}" '
                   f'width="330" height="92" fill="#fdfbf3" stroke="#0003"/><foreignObject x="34" y="{y + 6:.0f}" '
                   f'width="312" height="82"><div xmlns="http://www.w3.org/1999/xhtml" style="font:12px/1.3 '
                   f'\'Special Elite\',\'Courier New\',monospace;color:#26221c"><b style="letter-spacing:.1em">'
                   f'{escape(head)}</b> <span style="color:#6f6654">{escape(who)}</span><br/>{escape(text)}</div>'
                   f'</foreignObject></g><circle cx="354" cy="{y + 14:.0f}" r="6" fill="#b3261e" stroke="#0006"/>')
    string = lambda y1, name, colour, dash="": strings.append(
        f'<path d="M354 {y1:.0f} Q451 {(y1 + suspect_y[name]) / 2 + 26:.0f} 548 {suspect_y[name]:.0f}" fill="none" '
        f'stroke="{colour}" stroke-width="2.2" opacity=".9" {dash}/>')
    for (place, clue), y in zip(notes, card_y):
        for _, _, names in notebook.clue_matches(clue, suspects):
            for name in names:
                string(y + 14, name, "#b3261e")
    alibis = notebook.alibis(view)
    for name, a in alibis.items():
        if a["status"] == "broken":
            k = next(i for i, (place, _) in enumerate(notes) if f"the {place}" == a["by"])
            string(card_y[k] + 14, name, "#b3261e", 'stroke-dasharray="7 5"')
    for s in suspects:
        y, a = suspect_y[s["name"]], alibis.get(s["name"])
        label = f"alibi: {a['place']} ({a['status']})" if a else "alibi: not asked"
        colour = {"broken": "#b3261e", "backed": "#2e6b3f"}.get(a["status"] if a else "", "#6f6654")
        out.append(f'<g transform="rotate({rng.uniform(-3, 3):.1f} 640 {y:.0f})"><rect x="548" y="{y - 26:.0f}" '
                   f'width="190" height="52" fill="#fff8c9" stroke="#0003"/><text x="643" y="{y - 2:.0f}" '
                   f'text-anchor="middle" font-family="Courier New, monospace" font-size="16" font-weight="bold" '
                   f'fill="#26221c">{escape(s["name"])}</text><text x="643" y="{y + 15:.0f}" text-anchor="middle" '
                   f'font-family="Courier New, monospace" font-size="10.5" fill="{colour}">{escape(label)}</text></g>'
                   f'<circle cx="548" cy="{y:.0f}" r="6" fill="#b3261e" stroke="#0006"/>')
    return "".join(out + strings) + "</svg>"


def _museum(game: CoopGame) -> str:
    """The plan as it really was: everyone where they were found, what lay in each room, the thief's way out."""
    view, case = game.view(), game.session._case
    mark = plan.letters([s.name for s in case.suspects])
    secret, museum = case.secret, case.museum
    if secret:
        museum = {**museum, "cells": {**museum["cells"], secret["room"]: [secret["cell"]]},
                  "doors": museum["doors"] + [secret["door"]]}
    rooms = {r: ("", [(mark[s.name], "") for s in case.suspects if game.session.where(s.name) == r]
                 + ([("✱", "")] if any(c.location == r and c.kind != "junk" for c in case.clues) else [])
                 + ([("»", "")] if r in case.route else [])) for r in museum["cells"]}
    hidden = (f"the hidden {escape(secret['room'])} behind the {escape(secret['host'])}: "
              + ("found" if game.session.state.secret_found else "never found") + "<br/>") if secret else ""
    key = " &middot; ".join(f"{mark[s.name]} {escape(s.name)}" + (" (the thief)" if s.name == case.culprit else "")
                            for s in case.suspects) + ("" if case.culprit else
                                                       f" &middot; nobody did it: a {escape(case.oddity['explanation'])}")
    return (f'<pre class="plan">{escape(plan.draw(museum, rooms).plain)}</pre><p class="meta">{key}<br/>{hidden}'
            f'✱ evidence &middot; » the thief&rsquo;s way out, from the gallery to the {escape(case.route[-1])} &middot; '
            f'{len(view["searched"])} of {len(case.places)} rooms searched</p>')


def build(game: CoopGame, setup: dict, title: str = "", headline: dict | None = None,
          compass: dict | None = None, written: dict | None = None) -> str:
    view, stats, mara = game.view(), game.stats(), game.partner.name
    verdict = next((ev for ev in game.events if ev["type"] == "accuse"), None)
    solution = game.session._case.culprit if game.finished else ""
    accused = view.get("accused", "")
    stamp = ("solved", "Case closed") if stats["solved"] else ("wrong", "Wrong suspect") if verdict else ("open", "Open case")
    rng = random.Random(view["title"] + str(setup.get("seed")))
    e = escape
    page = [f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, '
            f'initial-scale=1"><title>{e(title or view["title"])}</title><style>{CSS}</style></head><body><div class="sheet">',
            f'<div class="tab">CASE FILE No. {rng.randrange(100, 999)}/{time.strftime("%y")}</div>',
            f'<div class="coffee" style="right:{rng.randrange(30, 220)}px; bottom:{rng.randrange(60, 420)}px"></div>',
            f'<div class="stamp {stamp[0]}">{stamp[1]}</div>',
            f'<h1>{e(title or view["title"])}</h1>',
            f'<div class="meta">{e(view["title"]) + " &middot; " if title else ""}{time.strftime("%d %B %Y")} &middot; '
            f'lead detective: you &middot; partner: {e(game.partner.full_name)} ({e(str(setup.get("llm", "scripted")))})</div>',
            f'<p class="meta">{e(view["premise"])}</p>', '<div class="story">']
    if written:                      # game mode: the write-up is the story, the directions are kept beside it
        page += [f'<p>{e(text)}</p>' for text in written["paragraphs"]]
        page.append('</div><details><summary>Your notes, as played</summary>' + "".join(
            f'<p>{e(s.partition(": ")[2])}</p>' for s in view["story_history"]) + '</details>'
            + (f'<p class="meta">Written up by {e(mara)} from your notes and everything that happened. '
               f'{100 * written["kept"]:.0f}% of your own words are in it.</p>' if written["kept"] is not None else ""))
    else:
        for passage in view["story_history"]:
            author, _, text = passage.partition(": ")
            page.append(f'<p>{e(text)}</p>' if author == "Human" else f'<div class="note"><b>{e(author)}:</b> {e(text)}</div>')
        if not view["story_history"]:
            page.append('<p class="meta">Nobody wrote anything down.</p>')
        page.append('</div>')
    if verdict:
        news = headline or {"headline": verdict["text"], "lede": ""}
        page.append(f'<h2>The morning after</h2><div class="clipping"><div class="mast">The Daily Coconut</div>'
                    f'<div class="head">{e(news["headline"])}</div><div class="lede">{e(news.get("lede", ""))}</div>'
                    f'<div class="by">Verdict: {e(verdict["text"])}'
                    + (' &middot; headline by Mara' if headline and setup.get("llm") not in (None, "scripted") else "")
                    + '</div></div>')
    page.append('<h2>Case notes: line-up</h2><div class="lineup">')
    alibis = notebook.alibis(view)
    for s in view["suspects"]:
        traits = notebook.traits(s)
        mark = ("both" if s["name"] == accused else "culprit") if s["name"] == solution else \
            ("accused" if s["name"] == accused else "")
        known = ", ".join(f"{notebook.label(k)}: {v}" for k, v in traits.items())
        a = alibis.get(s["name"])
        page.append(f'<div class="mug">{faces.svg(s["name"], traits, mark)}{e(game.session.suspect(s["name"]).background)}'
                    f'<small>{e(known)}</small>'
                    + (f'<small>alibi: {e(a["place"])} ({e(a["status"])})</small>' if a else "") + '</div>')
    page += ['</div>', '<h2>Case notes: evidence board</h2>', _board(view, game.found_by),
             '<h2>Case notes: the museum that night</h2>', _museum(game)]
    if compass:
        lead = max(compass, key=compass.get)
        page.append('<h2>Genre compass</h2><div class="bars">' + "".join(
            f'<div>{e(g)}</div><div class="bar{" lead" if g == lead else ""}"><i style="width:{100 * v:.0f}%"></i></div>'
            f'<div>{100 * v:.0f}%</div>' for g, v in sorted(compass.items(), key=lambda kv: -kv[1])) + '</div>')
    shape = analysis.arc(["Human: " + p for p in written["paragraphs"]] if written else view["story_history"])
    if shape:
        page.append(f'<h2>The shape of the story</h2><p class="meta">Sentiment of each sentence (VADER), smoothed. '
                    f'Closest of the six basic shapes of Reagan et al. (2016): <b>{e(shape["shape"])}</b>, '
                    f'{e(shape["blurb"])} (fit {shape["fit"]:.2f}).</p>{analysis.arc_svg(shape)}')
    measures, took = analysis.creativity(view, game.events), analysis.uptake(game.events)
    if measures["fluency"]:
        pct = lambda v: "-" if v is None else f"{100 * v:.0f}%"
        cells = [("Fluency", str(measures["fluency"]), "passages you wrote"),
                 ("Flexibility", f'{measures["flexibility"]} of 5', "kinds of sensory detail"),
                 ("Originality", pct(measures["originality"]), "of your words came from neither the case nor Mara"),
                 ("Elaboration", str(measures["elaboration"]), "words per passage"),
                 ("You took up", pct(took["human_takes_up_partner"]), f"of the time, a word {mara} had just used"),
                 (f"{mara} took up", pct(took["partner_takes_up_human"]), "of the time, a word you had just used")]
        page.append('<h2>The writing, measured</h2><div class="cells">' + "".join(
            f'<div><b>{v}</b><span>{k}</span><small>{d}</small></div>' for k, v, d in cells) + "</div>")
    human, own = stats["human_story_words"], stats["partner_story_words"]
    if human + own:
        page.append(f'<h2>Who wrote what</h2><div class="split"><span style="flex:{max(human, 1)};background:#26221c">'
                    f'you: {human} words</span>' + (f'<span style="flex:{own};background:#1f3f7a">{mara}: {own}'
                                                    '</span>' if own else '') + '</div>')
    page.append(f'<div class="facts">{stats["human_passages"]} passages in {stats["minutes"]} minutes &middot; '
                f'{stats["places_visited"]} places visited &middot; {stats["answers"]} answers from suspects &middot; '
                f'{stats["finds_in_story"]} of {stats["finds"]} finds written into the story &middot; '
                f'{stats["twists"]} twists &middot; {stats["ideas_asked"]} ideas asked for</div>')
    page.append('<details><summary>Transcript</summary>')
    for event in game.events:
        who = {"human": "you", "partner": mara}.get(event["actor"], event.get("target") or "the night")
        text = event["text"] + (f' [{event["target"]}: {event["reply"]}]' if event.get("reply") else "") \
            + (f' [story: {event["story"]}]' if event.get("story") else "")
        page.append(f'<p><span class="who">{e(who)} &middot; {e(event["type"])}</span> {e(text)}</p>')
    page.append('</details></div></body></html>')
    return "".join(page)


def save(base: Path, game: CoopGame, setup: dict, **parts) -> Path:
    path = Path(base).with_suffix(".html")
    path.write_text(build(game, setup, **parts), encoding="utf-8")
    return path
