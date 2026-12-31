"""Detectives on the Case: write the story of a night at the museum, with Inspector Mara Quill reading over your
shoulder. Whatever you write happens.

    python main.py
"""
import re
import sys
import webbrowser

from ai import analysis, finale, notebook, polish
from ai.genre import Compass
from ai.llm import connect
from ai.partner import Partner
from ai.director import Director
from ai.reader import Reader
from ai.scenery import Scenery
from ai.voices import Voices
from game import record
from game.case_generator import generate_case
from game.coop import CoopGame, Line
from game.game_loop import GameSession
from ui import casefile
from ui.terminal import Screen

GAME_BRIEFING = ("Mara Quill, inspector. The storm has shut the doors, the Starling Sapphire is gone, and whoever "
                 "took it is still in here with us. You lead, and I keep the notes.",)
BRIEFING = ("Mara Quill, inspector. The storm has shut the doors, the Starling Sapphire is gone, and whoever took it is "
            "still in here with us. You write it, and I read over your shoulder.",)
GAME_HINTS = {
    "place": "short directions are enough. Mara writes the scenes up at the end",
    "suspect": "that is their answer. Ask more, or move on",
    "looks": "someone is here: that is what you see of them",
    "twist": "the night has its own plans",
    "accuse": "when you know who did it: /accuse and a name, then say what you confront them with",
}
HINTS = {
    "nothing": "tip: walk through one of the doors listed beside the plan, look closely at something, or "
               "write yourself asking someone a question",
    "place": "the room above is only a sketch: write what you see, in your own words",
    "info": "the plan above follows your story: who you found where, what turned up. info shows it all in full",
    "suspect": "that is their answer. Quote it, twist it or ignore it: it is your story",
    "looks": "someone is here. That is what you notice about them. Who they are on the page is up to you",
    "twist": "the night has its own plans. Write what happens next",
    "idea": "stuck for the next line? /idea gives you three ways in",
    "accuse": "when you know who did it: /accuse and a name, then write the scene",
}


def play_case(screen: Screen, llm) -> None:
    mode = screen.choose_mode()
    if mode is None:
        return
    compass = Compass()
    reader = Reader(llm) if llm else None
    game = CoopGame(GameSession(generate_case()), Partner(llm), Voices(llm), mood=compass.mood, mode=mode, reader=reader,
                    director=Director(llm), scenery=Scenery(llm))
    story = mode == "story"
    quill = lambda: game.written() if story else None
    shown: set[str] = set()

    def act(move, *arguments, what="Mara is reading..."):
        with screen.thinking(what):
            lines = move(*arguments)
        screen.show(lines)
        return lines

    def hint(key: str) -> None:
        if key not in shown:
            shown.add(key)
            if story or key != "idea":
                screen.hint(HINTS[key] if story else GAME_HINTS.get(key, HINTS[key]))

    screen.case_banner(game.view())
    screen.show([Line("partner", text, "Mara") for text in (BRIEFING if story else GAME_BRIEFING)] + game.arrival)
    while not game.finished:
        try:
            raw = screen.ask()
        except (EOFError, KeyboardInterrupt):
            return
        if not raw:
            continue
        command, _, rest = raw.partition(" ")
        command = command.casefold()
        if command in ("/quit", "/exit", "/menu"):
            return
        if command in ("/help", "?", "/?"):
            screen.help()
        elif command in ("/info", "/map", "/notes") or raw.casefold() in ("info", "map"):
            screen.board(game.view(), quill(), game.timeline, full=True)
        elif command == "/idea":
            act(game.idea)
        elif command == "/accuse":
            name = rest.strip()
            if name.casefold() not in (n.casefold() for n in game.view()["met"]) and not game.session.nobody(name):
                screen.note("Accuse whom? /accuse and the name of someone you have found. info shows them.")
                continue
            scene = screen.ask(f"Write the accusation scene: how do you confront {name.title()}, and with what?"
                               if story else f"How do you confront {name.title()}? Name the evidence you show them")
            act(game.accuse, name, scene, what="The room goes quiet...")
        elif command.startswith("/"):
            screen.note("Commands: info, /idea, /accuse <name>, /help, /quit. Anything else is your story.")
        elif re.match(r"mara\b\s*[,:]?", raw, re.I):
            act(game.say, re.sub(r"^mara\b\s*[,:]?\s*", "", raw, flags=re.I) or raw)
        else:
            with screen.thinking("Mara is reading..."):
                lines = game.write(raw)
            screen.board(game.view(), quill(), game.timeline)
            screen.show(lines)
            kinds = {line.kind for line in lines}
            if not kinds & {"scene", "suspect"}:
                hint("nothing")
            for kind in ("scene", "looks", "suspect", "twist"):
                if kind in kinds:
                    hint("place" if kind == "scene" else kind)
            if len(game.view()["searched"]) >= 1:
                hint("info")
            if game.passages >= 3:
                hint("idea")
            if notebook.next_step(game.view()).startswith("set the traces"):
                hint("accuse")
            if compass:
                screen.world(compass.turn_of_the_story(game.view()))
    ending(screen, llm, game, compass)


def ending(screen: Screen, llm, game: CoopGame, compass: Compass) -> None:
    title, news, survey, written = "", None, None, None
    try:
        game.close(screen.ask("Write the last lines of your story (Enter to skip)" if game.mode == "story" else
                              "Any last words for the story? (Enter to skip)"))
        verdict = next(e["text"] for e in game.events if e["type"] == "accuse")
        view = game.view()
        if game.mode == "game":           # the night, written up from the directions and everything that happened
            with screen.thinking("Mara is writing it all up...") as status:
                written = polish.write_up(llm, game, lambda k, n: status and status.update(
                    f"Mara is writing it all up... part {k} of {n}"))
            screen.written_up(written["paragraphs"])
            view = {**view, "story_history": ["Human: " + p for p in written["paragraphs"]]}
        with screen.thinking("The morning paper is going to press..."):
            titles, news = finale.titles(llm, view), finale.headline(llm, view, verdict)
        title = screen.choose_title(titles, game.view()["title"])
        survey = questionnaire(screen)
    except (EOFError, KeyboardInterrupt):
        pass
    story = ["Human: " + p for p in written["paragraphs"]] if written else game.view()["story_history"]
    setup = {"llm": llm.name if llm else "scripted", "title": title, "genre": compass.lead(story), "mode": game.mode}
    measured = {"creativity": analysis.creativity(game.view(), game.events), "uptake": analysis.uptake(game.events),
                "arc": analysis.arc(story), "genre_shares": compass.read(story)}
    if written:
        measured["write_up"] = {"sources": written["sources"], "kept": written["kept"]}
    base = record.save(game, setup, survey, measured, written=written)
    page = casefile.save(base, game, setup, title=title, headline=news, compass=compass.read(story), written=written)
    human, own = game.story_words()
    if written:
        kept = f", with {100 * written['kept']:.0f}% of your own words in it" if written["kept"] is not None else ""
        screen.note(f"\nMara wrote the night up from your {human} words of notes in {len(written['paragraphs'])} "
                    f"paragraphs{kept}. Your book: {page}")
    else:
        screen.note(f"\nYou wrote {human} words of the story, Mara wrote {own}. Your book: {page}")
    if screen.console.is_terminal:
        webbrowser.open(page.resolve().as_uri())


def questionnaire(screen: Screen) -> dict | None:
    if screen.ask(f"Would you answer {len(record.SURVEY)} quick questions about how it went? (y/N)").casefold() != "y":
        return None
    screen.note("Answer 1 (strongly disagree) to 5 (strongly agree), or Enter to skip.")
    answers = {key: (int(r) if (r := screen.ask(statement + " [1-5]")) in list("12345") else None)
               for key, statement in record.SURVEY}
    answers["comment"] = screen.ask("Anything else you want to tell us?")
    return answers


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    screen = Screen()
    llm = connect()
    while True:
        choice = screen.menu(llm.name if llm else None)
        if choice in ("1", "new", ""):
            play_case(screen, llm)
        elif choice in ("2", "q", "quit", "exit", None):
            return


if __name__ == "__main__":
    main()
