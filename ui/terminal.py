"""The terminal: banner, typewritten dialogue, evidence cards, the museum plan and the notebook."""
from __future__ import annotations

import contextlib
import re
import textwrap
import time

from rich.console import Console, Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from ai import notebook

from . import plan

AMBER, MARA, SUSPECT, RED = "#e0b060", "#7fd4e8", "#e2a3c7", "#d9534f"
HOW_GAME = "go through a door · look closely at things · ask whoever you find · Mara, ... for help · /accuse <name>"
HOW_STORY = "write what you do: go through a door, look closely, ask whoever you find · Mara, ... · /idea · /accuse <name>"
COMMANDS = (
    ("just write", "your story. Walk into a room next door and you are there. Look closely at something and you "
                   "search it. Write yourself asking someone, and they answer"),
    ("Mara, ...", "talk to Mara"),
    ("/idea", "three ways into your next passage"),
    ("/info", "the museum plan in full: every find and statement word for word, every passage"),
    ("/accuse <name>", "write the accusation scene and close the case"),
    ("/quit", "back to the menu"),
)

def _gist(view: dict, place: str, width: int = 90) -> str:
    """A find in a few words, as it was found: what it means is the detective's to work out."""
    first = re.split(r"(?<=[.!?])\s+", view["discovered_clues"][place])[0]
    return first if len(first) <= width else first[:width - 2].rsplit(" ", 1)[0] + "…"


class Screen:
    def __init__(self):
        self.console = Console(highlight=False)
        self.fast = not self.console.is_terminal

    # ---- output ----

    def menu(self, llm_name: str | None) -> str | None:
        try:
            import pyfiglet
            art = pyfiglet.figlet_format("Detectives\non the Case", font="small").rstrip("\n")
        except ImportError:
            art = "DETECTIVES ON THE CASE"
        self.console.print()
        self.console.print(Text(art, style=f"bold {AMBER}"))
        self.console.print(Text("You write the story. Whatever you write happens. Inspector Mara Quill reads over "
                                "your shoulder.\n", style="italic grey70"))
        options = Table(box=None, padding=(0, 2, 0, 0), show_header=False)
        options.add_row(Text("1", style=f"bold {AMBER}"), "New story", Text("one night, one sapphire, a different "
                                                                            "case every time", style="grey50"))
        options.add_row(Text("2", style=f"bold {AMBER}"), "Exit", "")
        self.console.print(Panel(options, border_style=AMBER, padding=(1, 3), expand=False))
        self.note(f"partner: {llm_name}" if llm_name else "no API key found (see README): Mara and the suspects "
                                                          "keep to plain lines")
        try:
            return self.ask("Choose 1 or 2").casefold()
        except (EOFError, KeyboardInterrupt):
            return None

    def choose_mode(self) -> str | None:
        """Game or writing tool: who writes the story."""
        options = Table(box=None, padding=(0, 2, 0, 0), show_header=False)
        options.add_row(Text("1", style=f"bold {AMBER}"), Text("Play it as a game", style="bold"),
                        Text("Give short directions: \"go to the gallery\", \"ask Ellis where they were\". At the end "
                             "Mara writes the whole night up as a story, keeping every detail you gave.", style="grey62"))
        options.add_row("", "", "")
        options.add_row(Text("2", style=f"bold {AMBER}"), Text("Write it yourself", style="bold"),
                        Text("A co-creative writing tool: you write the story in your own words and they stay exactly "
                             "as you wrote them.",
                             style="grey62"))
        self.console.print(Panel(options, title="How do you want to tell it?", title_align="left", border_style=AMBER,
                                 padding=(1, 3)))
        try:
            reply = self.ask("Choose 1 or 2 (Enter for 1)").casefold()
        except (EOFError, KeyboardInterrupt):
            return None
        return "story" if reply in ("2", "write", "story", "writing") else "game"

    def written_up(self, paragraphs: list[str]) -> None:
        self.console.print(Panel(Text("\n\n".join(paragraphs)), title="THE STORY, AS MARA WROTE IT UP",
                                 title_align="left", border_style=MARA, padding=(1, 2)))

    def hint(self, text: str) -> None:
        self.console.print(Text(f"  ({text})", style="italic grey50"))

    def case_banner(self, view: dict) -> None:
        self.console.print(Panel(Text(view["premise"]), title=view["title"], title_align="left", border_style=AMBER,
                                 padding=(1, 2)))
        self.board(view, None, [])

    def show(self, lines) -> None:
        for line in lines:
            kind, text = line.kind, line.text
            if kind == "partner":
                self._type(f"{line.who}> ", text, MARA)
            elif kind == "suspect":
                self._type(f"{line.who}> ", text, SUSPECT)
            elif kind == "looks":
                self.console.print(Text(f"[{line.who}] ", style=f"bold {SUSPECT}") + Text(text, style="italic grey70"))
            elif kind == "scene":
                self.console.print(Text(f"[{line.who}] ", style=f"bold {AMBER}") + Text(text, style="italic grey70"))
            elif kind == "search":
                self.console.print(Text("  " + text, style="grey50"))
            elif kind == "clue":
                self.console.print(Panel(Text(text), title=f"EVIDENCE · {line.who}", title_align="left",
                                         border_style=AMBER))
            elif kind == "story":
                self.console.print(Panel(Text(text, style="italic"), title=f"{line.who} adds to the story",
                                         title_align="left", border_style=MARA))
            elif kind == "secret":
                self.console.print(Panel(Text(text, style="italic"), title="SOMETHING GIVES", title_align="left",
                                         border_style=RED))
            elif kind == "twist":
                self.console.print(Panel(Text(text, style="italic"), title="MEANWHILE", title_align="left",
                                         border_style=RED))
            elif kind == "ending":
                self.console.print(Text(text, style=f"italic {AMBER}"))
            elif kind == "idea":
                label = {"1": "next scene", "2": "twist", "3": "first words"}.get(line.who, "")
                self.console.print(Text(f"   {line.who}. ", style=f"bold {AMBER}") + Text(f"{label}: ", style="grey50")
                                   + Text(text, style=MARA))
            elif kind == "verdict":
                self.console.print(Panel(Text(text, style="bold"), border_style="green" if "Correct" in text else RED))
            else:
                self.console.print(Text(text, style="grey62"))

    def _type(self, label: str, text: str, colour: str) -> None:
        width = max(40, min(self.console.width, 100) - len(label) - 1)
        for k, part in enumerate(textwrap.wrap(text, width) or [""]):
            self.console.print(label if k == 0 else " " * len(label), end="", style=f"bold {colour}", markup=False)
            if self.fast:
                self.console.print(part, style=colour, markup=False)
                continue
            for letter in part:
                self.console.print(letter, end="", style=colour, markup=False)
                time.sleep(0.006)
            self.console.print()

    def world(self, text: str | None) -> None:
        if text:
            self.console.print(Text(text, style=f"italic {AMBER}"))

    def thinking(self, what: str = "..."):
        if not self.console.is_terminal:
            return contextlib.nullcontext()
        return self.console.status(Text(what, style="grey50"), spinner="dots")

    def help(self) -> None:
        table = Table(box=None, padding=(0, 2, 0, 0), show_header=False)
        for command, what in COMMANDS:
            table.add_row(Text(command, style=f"bold {AMBER}"), what)
        self.console.print(table)

    def board(self, view: dict, written: dict, timeline: list[str], full: bool = False) -> None:
        """The case at a glance, in layers. On top what we are looking for: who took the sapphire, and the three
        things everyone knows matter. Left the museum from above (people as letters, finds as numbers, @ you).
        Right the here and now (the room, its doors, who is in it, what you have looked at), then everyone found, side
        by side on those three things, and the finds in a line each. Below the way you came and the last thing that
        happened, and how to play. In full (info), every find and everything each person said, word for word."""
        quill = written is not None          # only a story being written has a quill: what is already in it
        written = written or {"people": set(), "finds": set()}
        mark, said = plan.letters(view["met"]), notebook.alibis(view)
        number = {p: k for k, p in enumerate(view["discovered_clues"], 1)}
        rooms = {}
        for room in view["museum"]["cells"]:
            marks = [(mark[s["name"]], f"bold {SUSPECT}") for s in view["suspects"] if s["room"] == room]
            marks += [(str(number[room]), f"bold {AMBER}")] if room in number else []
            marks += [("·", "grey50")] if room in view["searched"] and not marks else []
            marks += [("@", f"bold {MARA}")] if room == view["here"] else []
            style = f"bold {RED}" if room == view["museum"].get("secret") else \
                "bold" if room in view["searched"] else "grey50"
            rooms[room] = (style, marks)
        sketch = plan.draw(view["museum"], rooms)
        quills = lambda done: Text(" ✎" if done and quill else "", style=AMBER)

        here = Text()                                                     # the here and now
        if view["here"]:
            here.append(view["here"].upper(), style=f"bold {MARA}")
            here.append("\ndoors  ", style="grey50")
            here.append(" · ".join(view.get("doors", [])), style=MARA)
            people_here = [s["name"] for s in view["suspects"] if s["room"] == view["here"]]
            if people_here:
                here.append("\nhere   ", style="grey50")
                here.append(", ".join(f"{mark[n]} {n}" for n in people_here), style=SUSPECT)
            looked = view.get("examined", {}).get(view["here"], [])
            here.append("\nlooked at  ", style="grey50")
            here.append(", ".join(looked) if looked else "nothing closely yet", style="grey70" if looked else "grey50")
        traits = list(view["trait_values"])
        people = Table(box=None, padding=(0, 1, 0, 0), show_header=True, header_style="bold grey70", show_edge=False)
        people.add_column("PEOPLE", no_wrap=True)
        for t in traits:
            people.add_column(t, style="grey82", no_wrap=True)
        people.add_column("says they were", style="grey62", no_wrap=not full)
        if full:
            people.add_column("who", style="grey62")
        people.add_row(Text("the thief", style=f"bold {RED}"), *[Text("?", style=RED) for _ in traits], "",
                       *([""] if full else []))
        for s in view["suspects"]:
            name = Text(f"{mark[s['name']]} {s['name']}", style=f"bold {SUSPECT}") + quills(s["name"] in written["people"])
            values = notebook.traits(s)
            role = re.sub(r"^(?:A|An|The) ", "", s["background"].split(", here tonight")[0])
            people.add_row(name, *[values.get(t, "") for t in traits],
                           said[s["name"]]["place"] if s["name"] in said else Text("not asked", style="grey42"),
                           *([role or Text("not told yet", style="grey42")] if full else []))
        more = view["unmet"] - len(view["heard"])
        missing = Text()
        for name in view["heard"]:
            missing.append(f"? {name}", style=SUSPECT)
            missing.append(" heard of, not found\n", style="grey50")
        if more > 0:
            missing.append(f"{'+ ' if view['suspects'] else ''}{more} {'person' if more == 1 else 'people'} not found "
                           "yet\n", style="grey50")
        missing.rstrip()
        finds = Text("FINDS", style="bold grey70")
        shown = list(number.items()) if full else list(number.items())[-5:]
        if len(shown) < len(number):
            finds.append(f"   {len(number) - len(shown)} earlier ones in info", style="grey42")
        for place, k in shown:
            finds.append(f"\n{k} ", style=f"bold {AMBER}")
            finds.append(place, style=AMBER)
            finds.append_text(quills(place in written["finds"]))
            gist = view["discovered_clues"][place] if full else _gist(view, place, 58 - len(place))
            finds.append(("\n  " if full else "  ") + gist, style="grey82" if full else "grey70")
        if not number:
            finds.append("\nnothing yet: things in a room give up their secrets only to a closer look", style="grey50")
        side = Group(here, Text(), people, missing, Text(), finds) if missing.plain else \
            Group(here, Text(), people, Text(), finds)
        if self.console.width >= 120:
            body = Table.grid(padding=(0, 3))
            body.add_row(sketch, side)
        else:
            body = Group(sketch, Text(), side)

        top = Text()
        if view.get("day"):
            top.append(f"{view['day'].upper()} · {view['time']}", style=f"bold {AMBER}")
            top.append("   the storm has shut the doors and nobody has left\n", style="grey50")
        top.append("when   ", style="grey50")
        top.append(view.get("missing", "") + "\n", style="grey82")
        top.append("known  ", style="grey50")
        top.append(view.get("known", ""), style="grey82")
        under = Text()
        if view["path"]:
            way = view["path"] if full or len(view["path"]) <= 6 else ["…"] + view["path"][-5:]
            under.append("way   ", style="grey50")
            under.append(" → ".join(way) + "\n", style="grey62")
        for k, line in enumerate(timeline if full else timeline[-1:]):
            under.append(("night " if full else "last  ") if k == 0 else "      ", style="grey50")
            under.append(line + "\n", style="grey62")
        under.append("how   ", style="grey50")
        under.append((HOW_STORY if quill else HOW_GAME) + "\n", style="grey50")
        under.append("map   ", style="grey50")
        under.append("A B people · 1 2 finds · @ you · · been there" + (" · ✎ in your story" if quill else ""),
                     style="grey50")
        self.console.print(Panel(Group(top, Text(), body, Text(), under), title=f"{view['title'].upper()} · WHO TOOK IT?",
                                 title_align="left", border_style="grey39",
                                 subtitle=None if full else "info: everything in full", subtitle_align="right"))
        if not full or not view["testimony"]:
            return
        heard = Table(box=None, padding=(0, 2, 0, 0), show_header=False)
        for s in view["suspects"] + [{"name": n} for n in {t["name"] for t in view["testimony"]}
                                     if n not in view["met"]]:
            lines = [t["text"] for t in view["testimony"] if t["name"] == s["name"]]
            if lines:
                heard.add_row(Text(s["name"], style=f"bold {SUSPECT}"), Text("\n".join(lines)))
                heard.add_row("", "")
        self.console.print(Panel(heard, title="WHAT EACH OF THEM SAID", title_align="left", border_style=SUSPECT))

    def story(self, view: dict) -> None:
        if not view["story_history"]:
            self.console.print(Text("The story has not been written yet: write <your text>", style="grey62"))
            return
        body = Text()
        for passage in view["story_history"]:
            author, _, text = passage.partition(": ")
            body.append((text + "\n\n") if author == "Human" else f"{text}  ({author})\n\n",
                        style="" if author == "Human" else f"italic {MARA}")
        body.rstrip()
        self.console.print(Panel(body, title="THE STORY SO FAR", title_align="left", border_style="grey50",
                                 padding=(1, 2)))

    def note(self, text: str, style: str = "grey62") -> None:
        self.console.print(Text(text, style=style))

    # ---- input ----

    def ask(self, prompt: str = "") -> str:
        return self.console.input(Text(f"\n{prompt}> " if prompt else "\n> ", style=f"bold {AMBER}")).strip()

    def choose_title(self, titles: list[str], default: str) -> str:
        if titles:
            self.note("\nMara has three ideas for a title:", MARA)
            for k, title in enumerate(titles, 1):
                self.note(f"  {k}. {title}", MARA)
        reply = self.ask("Name your story (a number, your own title, or Enter)")
        if reply.isdigit() and 1 <= int(reply) <= len(titles):
            return titles[int(reply) - 1]
        return reply or default
