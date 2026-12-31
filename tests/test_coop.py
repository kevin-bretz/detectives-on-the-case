"""Offline tests: python -m unittest discover tests"""
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rich.console import Console

from ai import notebook, polish, style
from ai.llm import LLMError
from ai.partner import Partner
from ai.voices import Voices
from game import record
from game.case_generator import generate_case
from game.coop import CoopGame
from game.game_loop import GameSession
from game.museum import neighbours
from ui import casefile, faces
from ui.terminal import Screen


class FakeLLM:
    """Answers with queued replies (dicts become JSON) and remembers every prompt."""
    name = "fake"

    def __init__(self, *replies, default=None):
        self.replies, self.default, self.prompts = list(replies), default or {"say": "Your words work."}, []

    def chat(self, system, user, schema=None, examples=None, **_):
        self.prompts.append(system + "\n" + user)
        reply = self.replies.pop(0) if self.replies else self.default
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, str) else json.dumps(reply)


def new_game(llm=None, seed=1, mode="story"):
    case = generate_case(seed)
    return CoopGame(GameSession(case), Partner(llm, seed=seed), Voices(llm), seed=seed, mode=mode), case


class Echo(FakeLLM):
    """A write-up that puts in everything it was given, word for word."""
    def chat(self, system, user, schema=None, examples=None, **_):
        self.prompts.append(user)
        notes = re.search(r"NOTES: (.*)", user)
        happened = re.findall(r"^- (.*)$", user, re.M)
        return json.dumps({"paragraph": " ".join(x.rstrip(".") + "." for x in ([notes.group(1)] if notes else []) + happened)})


def record_place(case):
    return next(c.location for c in case.clues if c.kind == "record")


def beside(game, room):
    """Put the detective one door away from a room, so the next passage can walk in."""
    if room not in game.session.doors() and room != game.session.state.here:
        game.session.state.here = game.session.doors(room)[0]


def explore(session, place):
    """Walk into a room and look closely at everything in it."""
    session.inspect(place)
    for thing in session.features():
        session.examine(thing)


def look(game, place):
    """Look closely at the thing where the room's find lies (the detective is in the room)."""
    clue = game.session._clue(place)
    return game.write(f"I looked closely at {clue.spot}.") if clue else []


def find(game, suspect):
    beside(game, suspect.room)
    game.write(f"I went to the {suspect.room}.")


def solved(llm=None):
    game, case = new_game(llm)
    for place in case.places:
        beside(game, place)
        game.write(f"I went to the {place}.")
        look(game, place)
    for s in case.suspects:
        game.write(f"I asked {s.name} where they had been.")
    return game, case


class Cases(unittest.TestCase):
    def test_every_case_is_solvable_two_ways_and_they_vary(self):
        pairs, hideouts = set(), set()
        for seed in range(80):
            case = generate_case(seed, oddity=False)
            session = GameSession(case)
            for place in case.places:
                explore(session, place)
            self.assertEqual(notebook.remaining({**session.public_snapshot(), "testimony": []}), [case.culprit])
            for s in case.suspects:                 # coming back now and then, and asking any companion by name
                called = " ".join(a["name"] for a in s.nature.get("agents", []) if a["kind"] != "alter") if s.nature else ""
                for k in range(12):
                    session.state.path.append(f"elsewhere {k}")
                    session.question(s.name, "Where were you, and did you see anyone? " + (called if k % 2 else ""))
            alibis = notebook.alibis(session.public_snapshot())
            self.assertEqual([n for n, a in alibis.items() if a["status"] != "backed"], [case.culprit])
            pairs.add(tuple(sorted(case.suspects[0].traits)))
            hideouts.add(case.hideout["place"])
        self.assertGreaterEqual(len(pairs), 20)
        self.assertGreaterEqual(len(hideouts), 3)

    def test_every_museum_is_different_and_keeps_its_rules(self):
        buildings = set()
        for seed in range(150):
            case = generate_case(seed)
            plan, near = case.museum, neighbours(case.museum)
            self.assertEqual(plan["entrance"][0], plan["rows"] - 1)
            self.assertEqual(plan["cells"]["entrance hall"], [plan["entrance"]])
            self.assertEqual(len(plan["cells"]["gallery"]), 2)
            reach, todo = {"entrance hall"}, ["entrance hall"]
            while todo:
                for n in near[todo.pop()]:
                    if n not in reach:
                        reach.add(n)
                        todo.append(n)
            self.assertEqual(reach, set(case.places))
            self.assertTrue({s.alibi_place for s in case.suspects} | {s.room for s in case.suspects} <= reach)
            self.assertEqual(case.route[0], "gallery")
            self.assertTrue(all(b in near[a] for a, b in zip(case.route, case.route[1:])))
            self.assertTrue({c.location for c in case.clues if c.kind == "trace"} <= set(case.route))
            self.assertNotIn("gallery", {s.room for s in case.suspects})
            buildings.add(frozenset(case.places))
        self.assertGreater(len(buildings), 140)


class Writing(unittest.TestCase):
    def test_writing_a_place_goes_there(self):
        game, _ = new_game()
        beside(game, "gallery")
        lines = game.write("I took the stairs and went straight to the gallery.")
        self.assertIn("gallery", game.view()["searched"])
        self.assertEqual(lines[0].kind, "scene")

    def test_people_stay_unknown_until_found_in_their_room(self):
        game, case = new_game()
        s = case.suspects[0]
        s = next(x for x in case.suspects if x.room != "entrance hall")
        hall = {x.name for x in case.suspects if x.room == "entrance hall"}
        self.assertEqual(set(game.view()["met"]), hall)
        self.assertEqual([l for l in game.write(f"I asked {s.name} where they had been.") if l.kind == "suspect"], [])
        beside(game, s.room)
        lines = game.write(f"I pushed open the door of the {s.room}.")
        self.assertIn(s.name, [l.who for l in lines if l.kind == "looks"])
        self.assertEqual({x.name for x in case.suspects if x.room == s.room} | hall, set(game.view()["met"]))
        self.assertEqual(game.view()["here"], s.room)

    def test_the_story_starts_in_the_entrance_hall_and_goes_one_door_at_a_time(self):
        game, case = new_game()
        self.assertEqual((game.view()["here"], game.view()["path"]), ("entrance hall", ["entrance hall"]))
        self.assertEqual(game.arrival[0].kind, "scene")
        near = game.session.doors()
        far = next(r for r in case.places if r not in near + ["entrance hall"])
        lines = game.write(f"I went to the {far}.")
        self.assertEqual(game.view()["here"], "entrance hall")
        self.assertIn("No door leads", lines[0].text)
        self.assertTrue(all(r in lines[0].text for r in near))
        nxt = next(r for r in game.session.doors(near[0]) if r != "entrance hall")
        game.write(f"I went to the {near[0]}, and on through to the {nxt}.")
        self.assertEqual(game.view()["path"], ["entrance hall", near[0], nxt])
        self.assertEqual(game.beats[0]["events"][0], ("scene", "entrance hall", game.arrival[0].text))

    def test_a_find_turns_up_only_to_a_close_look_at_the_right_thing(self):
        game, case = new_game()
        beside(game, "gallery")
        lines = game.write("I went into the gallery.")
        self.assertEqual(game.view()["discovered_clues"], {})
        scene = next(l.text for l in lines if l.kind == "scene")
        things = game.session.features()
        self.assertTrue(all(t in scene for t in things))
        spot = game.session._clue("gallery").spot
        other = next(t for t in things if t != spot)
        lines = game.write(f"I looked closely at {other}.")
        self.assertEqual([l.kind for l in lines if l.kind in ("clue", "search")], ["search"])
        self.assertEqual(game.view()["examined"]["gallery"], [other])
        lines = game.write(f"I knelt down and looked at {spot}.")
        self.assertIn("clue", [l.kind for l in lines])
        self.assertIn("gallery", game.view()["discovered_clues"])
        game.write("I searched the whole room.")
        self.assertEqual(len(game.view()["examined"]["gallery"]), 3)

    def test_who_someone_is_is_learned_only_by_talking(self):
        game, case = new_game()
        s = case.suspects[0]
        find(game, s)
        self.assertEqual(next(x["background"] for x in game.view()["suspects"] if x["name"] == s.name), "")
        game.write(f"I asked {s.name} what brought them here tonight.")
        self.assertEqual(next(x["background"] for x in game.view()["suspects"] if x["name"] == s.name), s.background)

    def test_a_room_someone_only_talks_about_is_not_visited(self):
        game, case = new_game()
        room = next(p for p in game.session.doors())
        game.write(f"Nobody said a word. Then the guard told me they had been in the {room}.")
        game.write(f'"The {room}," I repeated.')
        self.assertNotIn(room, game.view()["searched"])

    def test_the_trail_leads_from_the_gallery(self):
        game, case = new_game()
        beside(game, "gallery")
        game.write("I went straight to the gallery.")
        look(game, "gallery")
        self.assertIn(f"the {case.route[1]}", game.view()["discovered_clues"]["gallery"])
        self.assertEqual(notebook.next_step(game.view()), f"follow the trail to the {case.route[1]}")

    def test_what_has_not_reached_the_story_yet(self):
        game, case = new_game()
        beside(game, "gallery")
        game.write("I went straight to the gallery.")
        game.session.examine(game.session._clue("gallery").spot)   # found without a word about it in the story
        game.found_at["gallery"] = game.passages
        game.write("I stood there for a long moment, thinking about the rain.")
        self.assertIn(("find", "gallery"), game.loose_ends())
        clue = game.view()["discovered_clues"]["gallery"]
        value = next(v for vs in case.trait_values.values() for v in vs if re.search(rf"\b{v}\b", clue))
        thing = re.search(r"\b(?:by|near) the ([\w' ]+?)[,:.]", clue).group(1)
        game.write(f"I knelt by the {thing}: {value}, unmistakably.")
        self.assertNotIn(("find", "gallery"), game.loose_ends())

    def test_a_hidden_room_opens_only_to_the_right_touch_in_the_right_room(self):
        game, case = new_game()
        secret, word = case.secret, case.secret["trigger"].split("|")[0]
        game.write(f"I pushed the {word}.")
        beside(game, secret['host'])
        game.write(f"I went to the {secret['host']}. There was a {word} there.")
        self.assertFalse(game.session.state.secret_found)
        self.assertNotIn(secret["room"], game.view()["museum"]["cells"])
        lines = game.write(f"I leaned on the {word} with all my weight.")
        lines += look(game, secret["room"])
        view = game.view()
        self.assertIn("secret", [l.kind for l in lines])
        self.assertIn(secret["room"], view["museum"]["cells"])
        self.assertIn(secret["room"], view["discovered_clues"])
        self.assertEqual(view["here"], secret["room"])

    def test_the_night_moves_people_about(self):
        seed = next(s for s in range(200) if any(t["moves"] for t in generate_case(s).twists))
        game, case = new_game(seed=seed)
        twist = next(t for t in case.twists if t["moves"])
        game.twists, game.twist_at = [twist], [1]
        name, room = next(iter(twist["moves"].items()))
        game.write("I paced the corridor and thought.")
        self.assertEqual(game.session.where(name), room)
        beside(game, room)
        game.write(f"I went to the {room}.")
        self.assertIn(name, game.view()["met"])
        self.assertEqual(next(s["room"] for s in game.view()["suspects"] if s["name"] == name), room)

    def test_a_reader_can_understand_what_keywords_cannot(self):
        game, case = new_game()
        s = case.suspects[0]

        class Reader:
            def read(self, passage, view, people, here, seen=None, doors=None):
                return {"rooms": [s.room], "questions": [{"name": s.name, "topics": ["past"], "evidence": []}]}
        game.reader = Reader()
        beside(game, s.room)
        lines = game.write("I went back to where it all smelled of old wax, sat down beside them and asked about their life.")
        self.assertIn(s.room, game.view()["searched"])
        past = next(st.text for st in s.statements if st.topic == "past")
        self.assertIn(past, next(l for l in lines if l.kind == "suspect").text)

    def test_writing_a_question_gets_an_answer(self):
        game, case = new_game()
        name = case.suspects[0].name
        find(game, case.suspects[0])
        lines = game.write(f"{name} was waiting in the corridor. I asked where they had been that night.")
        answer = next(l for l in lines if l.kind == "suspect")
        self.assertIn(case.suspects[0].alibi_place, answer.text)
        self.assertEqual([l for l in game.write(f"{name} looked tired.") if l.kind == "suspect"], [])

    def test_confronting_in_prose_brings_out_the_secret(self):
        game, case = new_game()
        place = record_place(case)
        beside(game, place)
        game.write(f"I went to the {place}.")
        look(game, place)
        find(game, game.session.suspect(case.culprit))
        game.write(f"I asked {case.culprit} where they had been.")
        lines = game.write(f"I put what we found in the {place} in front of {case.culprit} and asked them to explain.")
        self.assertIn("secret", [t["topic"] for t in game.view()["testimony"] if t["name"] == case.culprit])
        self.assertTrue(any(l.kind == "suspect" for l in lines))

    def test_suspects_tell_their_past_and_why_they_came(self):
        game, case = new_game()
        s = case.suspects[0]
        find(game, s)
        lines = game.write(f"I sat down next to {s.name} and asked them to tell me about themselves.")
        past = next(st.text for st in s.statements if st.topic == "past")
        self.assertIn(past, next(l for l in lines if l.kind == "suspect").text)
        topics = [t["topic"] for t in game.view()["testimony"]]
        self.assertNotIn("alibi", topics)
        game.write(f"I asked {s.name} what brought them here tonight.")
        self.assertIn("visit", [t["topic"] for t in game.view()["testimony"]])

    def test_five_to_eight_suspects_each_put_together_differently(self):
        cases = [generate_case(seed) for seed in range(60)]
        self.assertEqual({len(c.suspects) for c in cases}, {5, 6, 7, 8})
        backgrounds = {s.background for c in cases for s in c.suspects}
        pairs = {(s.background, s.temperament) for c in cases for s in c.suspects}
        self.assertGreaterEqual(len(backgrounds), 18)
        self.assertGreater(len(pairs), 150)

    def test_two_twists_happen(self):
        game, _ = new_game()
        kinds = [l.kind for _ in range(8) for l in game.write("I paced the corridor and thought.")]
        self.assertEqual(kinds.count("twist"), 2)


class Accusation(unittest.TestCase):
    def test_a_strong_case_gets_a_confession_and_the_sapphire(self):
        game, case = solved()
        cited = game.session.evidence_against(case.culprit)
        lines = game.accuse(case.culprit, "Look at the " + " and the ".join(cited))
        self.assertEqual([l.kind for l in lines[:3]], ["verdict", "suspect", "clue"])
        self.assertIn("Sapphire", lines[2].text)
        self.assertTrue(game.view()["story_history"][-1].startswith("Human: Look at"))

    def test_thin_and_wrong_cases_have_their_own_endings(self):
        game, case = solved()
        self.assertEqual(game.accuse(case.culprit, "Just a feeling.")[1].kind, "ending")
        game, case = solved()
        innocent = next(s.name for s in case.suspects if s.name != case.culprit)
        lines = game.accuse(innocent, "It was them.")
        self.assertNotIn("Correct", lines[0].text)
        self.assertEqual(lines[1].kind, "ending")

    def test_nobody_can_be_accused_before_they_are_found(self):
        game, case = new_game()
        self.assertEqual(game.accuse(case.culprit, "You did it.")[0].kind, "engine")
        self.assertFalse(game.finished)


class Mara(unittest.TestCase):
    def test_she_only_sees_what_is_public(self):
        llm = FakeLLM(default={"say": "Your words work.", "reply": "Hm."})
        game, case = new_game(llm)
        beside(game, "gallery")
        game.write("I went straight to the gallery.")
        beside(game, case.suspects[0].room)
        game.write(f"I went to the {case.suspects[0].room} and asked {case.suspects[0].name} where they had been.")
        hidden = [c.description for c in case.clues if c.location not in game.view()["searched"]] + [case.confession]
        unknown = [s.name for s in case.suspects if s.name not in game.view()["met"] + game.view()["heard"]]
        for prompt in llm.prompts:
            for secret in hidden:
                self.assertNotIn(secret, prompt)
            for name in unknown:
                self.assertNotRegex(prompt, rf"\b{name}\b")

    def test_llm_failure_falls_back_to_plain_lines(self):
        game, _ = new_game(FakeLLM(default=LLMError("down")))
        beside(game, "gallery")
        lines = game.write("I went straight to the gallery.")
        self.assertEqual(lines[-1].kind, "partner")
        self.assertEqual(game.events[-1]["source"], "scripted")

    def test_her_remark_is_about_the_writing(self):
        game, case = new_game()
        game.partner.llm = FakeLLM({"say": "The thief's sapphire is long gone, I bet."},
                                   {"say": "'Went straight' is good: your pace is the story."})
        beside(game, "gallery")
        lines = game.write("I went straight to the gallery, rain on my coat.")
        self.assertEqual(game.events[-1]["retry"], "facts")
        self.assertIn("Went straight", lines[-1].text)

    def test_false_alibi_claims_and_spoilers_are_caught(self):
        game, case = solved()
        innocent = next(s.name for s in case.suspects if s.name != case.culprit)
        game.partner.llm = FakeLLM({"say": f"{innocent}'s alibi is broken, you know."}, {"say": "Look again, you."})
        game.say("Thoughts?")
        self.assertIn(game.events[-1]["retry"], ("false", "spoiler", "steer"))
        self.assertNotIn(innocent, game.events[-1]["text"])

    def test_her_remark_only_names_whom_the_writer_named(self):
        game, case = new_game()
        asked, other = case.suspects[0].name, case.suspects[1].name
        find(game, case.suspects[0])
        find(game, case.suspects[1])
        game.partner.llm = FakeLLM({"say": f"Your line works, but {other} matters more."},
                                   {"say": f"Still, {other} is tense, you see."})
        lines = game.write(f"I asked {asked} where they had been.")
        self.assertEqual(game.events[-1]["source"], "scripted")
        self.assertNotIn(other, lines[-1].text.split(".")[0])
        game.partner.llm = FakeLLM({"say": f"'Where they had been': you let {asked} squirm. Good."})
        game.write(f"I asked {asked} again where they had been.")
        self.assertEqual(game.events[-1]["source"], "llm")

    def test_ideas_come_in_threes(self):
        game, _ = new_game()
        self.assertEqual([l.kind for l in game.idea()], ["partner", "idea", "idea", "idea"])


class Voices_(unittest.TestCase):
    def test_a_reply_must_keep_the_facts(self):
        game, case = new_game(FakeLLM({"reply": "Somewhere, who knows."}, {"reply": "Busy, all evening."}))
        find(game, case.suspects[0])
        lines = game.write(f"I asked {case.suspects[0].name} where they had been.")
        self.assertIn(case.suspects[0].alibi_place, next(l for l in lines if l.kind == "suspect").text)

    def test_no_facts_means_no_invention(self):
        game, case = new_game(FakeLLM(default={"reply": "I saw a bloody knife in the kitchen!", "say": "You."}))
        find(game, case.suspects[0])
        lines = game.write(f"I asked {case.suspects[0].name} about the weather?")
        self.assertNotIn("knife", next(l for l in lines if l.kind == "suspect").text)


class Book(unittest.TestCase):
    def test_full_story_and_case_file(self):
        game, case = solved()
        game.accuse(case.culprit, "the " + " and the ".join(game.session.evidence_against(case.culprit)))
        game.close("We went home as the sun came up.")
        with tempfile.TemporaryDirectory() as folder:
            base = record.save(game, {"llm": "scripted"}, folder=folder)
            page = casefile.save(base, game, {"llm": "scripted"}).read_text(encoding="utf-8")
            for part in ("line-up", "evidence board", "The morning after", "We went home", "the museum"):
                self.assertIn(part, page)
        self.assertTrue(all(len(line) == 13 for line in faces.ascii_art("Casey")))

    def test_info_page(self):
        game, case = new_game()
        s = case.suspects[0]
        beside(game, s.room)
        game.write(f"I went to the {s.room}. {s.name} looked up at me.")
        screen = Screen()
        screen.console = Console(file=io.StringIO(), width=120, record=True)
        screen.board(game.view(), game.written(), game.timeline, full=True)
        page = screen.console.export_text()
        for part in (s.name + " ✎", "security", "▲ way in", "not found yet", "WHO TOOK IT", "The thief acted alone",
                     "doors", "1. went to the", "look closely"):
            self.assertIn(part, page)
        for x in case.suspects:
            if x.name not in game.view()["met"] + game.view()["heard"]:
                self.assertNotRegex(page, rf"\b{x.name}\b")


class Agents(unittest.TestCase):
    def test_everyone_has_an_opinion_and_a_witness_noticed_something(self):
        case = generate_case(3, oddity=False)
        session = GameSession(case)
        for place in case.places:
            explore(session, place)
        views = [session.question(s.name, "Who do you think did it?")["topics"] for s in case.suspects]
        self.assertTrue(all("opinion" in v for v in views))
        noticed = [s for s in case.suspects if any(st.topic == "noticed" for st in s.statements)]
        self.assertTrue(noticed)
        self.assertIn("noticed", session.question(noticed[0].name, "Who did you see this evening?")["topics"])
        thief = session.question(case.culprit, "Anything to add?")
        self.assertTrue(thief["blame"])
        self.assertFalse(any(session.question(s.name, "?")["blame"] for s in case.suspects if s.name != case.culprit))

    def test_the_thief_knows_but_mara_never_does(self):
        llm = FakeLLM(default={"say": "Your words work.", "reply": "Hm."})
        game, case = new_game(llm, seed=3)
        thief = game.session.suspect(case.culprit)
        beside(game, thief.room)
        game.write(f"I went to the {thief.room}.")
        game.write(f"I asked {thief.name} who they thought did it.")
        cards = [p for p in llm.prompts if "You took the Starling Sapphire" in p]
        self.assertTrue(cards and all(f"You are {thief.name}" in p for p in cards))
        self.assertFalse(any("You took the Starling Sapphire" in p for p in llm.prompts if "Mara Quill" in p))

    def test_the_night_makes_things_happen(self):
        from ai.director import Director
        game, case = new_game(seed=2)
        game.director = Director(None, seed=1)
        game.director.due = lambda passages, twisted: passages >= 2
        game.twist_at = []
        beside(game, "gallery")
        game.write("I went straight to the gallery.")
        lines = game.write("I stood there and thought.")
        self.assertEqual([l.kind for l in lines].count("twist"), 1)
        self.assertTrue(game.board.news)
        self.assertIn("event", [e["type"] for e in game.events])

    def test_on_a_rare_night_nobody_did_it(self):
        case = generate_case(5, oddity=True)
        self.assertEqual(case.culprit, "")
        self.assertEqual(case.route[-1], "roof garden")
        session = GameSession(case)
        for place in case.places:
            explore(session, place)
        for s in case.suspects:
            for k in range(12):                     # coming back now and then, for whoever has more than one self
                session.state.path.append(f"elsewhere {k}")
                session.question(s.name, "Where were you, and did you see anyone?")
        self.assertTrue(all(a["status"] == "backed" for a in notebook.alibis(session.public_snapshot()).values()))
        game = CoopGame(GameSession(case), Partner(None), Voices(None))
        lines = game.accuse("the magpie", "It was never a person.")
        self.assertTrue(lines[0].text.startswith("Correct"))
        self.assertIn("magpie", lines[1].text)
        game, case = new_game(seed=2)
        self.assertFalse(game.accuse("nobody")[0].text.startswith("Correct"))


NATURES = ("many", "nameless_vow", "notebook_keeper", "ventriloquist", "secret_lodger", "word_taster")


def with_nature(nature, seed=0):
    case = generate_case(seed, oddity=False, nature=nature)
    return case, next(s for s in case.suspects if s.nature)


class Quirks(unittest.TestCase):
    def test_everyone_has_a_quirk_and_every_rare_one_keeps_the_case_solvable(self):
        case = generate_case(1)
        self.assertTrue(all(s.quirk or s.nature for s in case.suspects))
        for nature in NATURES:
            for seed in range(6):
                case, odd = with_nature(nature, seed)
                session = GameSession(case)
                for place in case.places:
                    explore(session, place)
                for s in case.suspects:
                    called = " ".join(a["name"] for a in s.nature.get("agents", []) if a["kind"] != "alter") if s.nature else ""
                    for k in range(12):
                        session.state.path.append(f"elsewhere {k}")
                        session.question(s.name, "Where were you, and did you see anyone? " + (called if k % 2 else ""))
                alibis = notebook.alibis(session.public_snapshot())
                self.assertEqual([n for n, a in alibis.items() if a["status"] != "backed"], [case.culprit], nature)
                self.assertTrue(any(c.kind == "quirk" for c in case.clues), nature)

    def test_several_people_in_one_take_turns_when_the_detective_comes_back(self):
        case, odd = with_nature("many", 2)
        session = GameSession(case)
        session.inspect(odd.room)
        first = session.question(odd.name, "Where were you this evening?")
        self.assertIsNone(first["speaker"])
        self.assertNotIn("alibi", first["topics"])
        seen = set()
        for k in range(10):
            session.state.path.append(f"elsewhere {k}")
            answer = session.question(odd.name, "Where were you this evening?")
            seen.add(answer["speaker"]["name"] if answer["speaker"] else odd.name)
        self.assertEqual(len(seen), 3)
        names = odd.nature["everyone"]
        self.assertTrue(all(n in next(c.description for c in case.clues if c.kind == "quirk") for n in names))
        others = [st.text for s in case.suspects if s is not odd for st in s.statements]
        self.assertFalse(any(n in text for n in names[1:] for text in others))

    def test_each_agent_in_a_person_has_its_own_card_and_memory(self):
        llm = FakeLLM(default={"say": "Your words work.", "reply": "Hm."})
        case, odd = with_nature("ventriloquist", 1)
        game = CoopGame(GameSession(case), Partner(llm), Voices(llm))
        beside(game, odd.room)
        game.write(f"I went to the {odd.room}.")
        lines = game.write(f"I asked {odd.name} where they had been all evening.")
        figure = odd.nature["agents"][0]["name"]
        self.assertIn(figure, [l.who for l in lines if l.kind == "suspect"])
        self.assertTrue(any(f"You are {figure}" in p for p in llm.prompts))
        self.assertIn(f"{odd.name}#{figure}", game.voices.minds)

    def test_a_companion_answers_when_spoken_to_and_a_taste_hides_the_word(self):
        case, odd = with_nature("secret_lodger", 3)
        session = GameSession(case)
        session.inspect(odd.room)
        owl = odd.nature["agents"][0]["name"]
        self.assertEqual(session.question(odd.name, f"{owl}, what did you see?")["speaker"]["name"], owl)
        case, taster = with_nature("word_taster", 3)
        glimpse = next(st.text for st in taster.statements if st.topic == "noticed")
        self.assertIn("tastes of", glimpse)
        self.assertFalse(any(re.search(rf"\b{v}\b", glimpse) for vs in case.trait_values.values() for v in vs))


class Modes(unittest.TestCase):
    def play(self, llm=None, detail=""):
        game, case = new_game(llm, seed=2, mode="game")
        s = case.suspects[0]
        beside(game, "gallery")
        game.write("go to the gallery")
        game.write(f"look at {game.session._clue('gallery').spot}")
        beside(game, s.room)
        game.write(detail or f"go to the {s.room}")
        game.write(f"ask {s.name} where they were")
        game.write("think")
        game.accuse(s.name, "show them the gallery find")
        game.close("home by dawn")
        return game, case, s

    def test_in_game_mode_her_notes_need_no_llm_and_she_writes_no_story(self):
        llm = FakeLLM(default={"say": "Your words work.", "move": "write", "story": "Rain."})
        game, _ = new_game(llm, mode="game")
        beside(game, "gallery")
        lines = game.write("go to the gallery")
        self.assertEqual(llm.prompts, [])
        self.assertEqual(lines[-1].kind, "partner")
        self.assertTrue(all(s.startswith("Human:") for s in game.view()["story_history"]))

    def test_the_write_up_keeps_every_name_room_find_and_answer(self):
        game, case, s = self.play(Echo())
        written = polish.write_up(game.partner.llm, game)
        text = " ".join(written["paragraphs"])
        self.assertEqual(set(written["sources"]), {"llm"})
        clue = game.view()["discovered_clues"]["gallery"]
        for part in [s.name, s.room, "gallery", "home by dawn"] + [v for vs in case.trait_values.values() for v in vs
                                                                    if re.search(rf"\b{v}\b", clue)]:
            self.assertIn(part, text)
        self.assertIn(s.alibi_place, text)
        self.assertEqual(written["kept"], 1.0)

    def test_a_write_up_that_forgets_is_replaced_by_the_facts(self):
        game, case, s = self.play(FakeLLM(default={"paragraph": "It was a dark and stormy night, and she knew it."}))
        written = polish.write_up(game.partner.llm, game)
        self.assertNotIn("llm", written["sources"])
        text = " ".join(written["paragraphs"])
        self.assertIn(s.name, text)
        self.assertIn(game.view()["discovered_clues"]["gallery"], text)
        self.assertNotIn("stormy", text)

    def test_a_passage_written_out_in_full_is_kept_word_for_word(self):
        detail = (f"I went to the {generate_case(2).suspects[0].room} with my collar up and my patience gone, counting "
                  "the drips from the ceiling as I walked, thinking of my sister, of the last train home, and of "
                  "the coffee I never got to finish.")
        game, _, _ = self.play(Echo(), detail=detail)
        self.assertTrue(any(p.startswith(detail) for p in polish.write_up(game.partner.llm, game)["paragraphs"]))

    def test_mara_hears_how_the_detective_writes(self):
        story = ["Human: I walk in. It is cold. Nobody looks up. The clocks tick like a room full of hearts.",
                 "Human: I wait. Rain. I count the clocks, and the clocks count me back, as if they know."]
        v = style.voice(story)
        self.assertEqual((v["person"], v["tense"]), ("first", "present"))
        self.assertIn("short, clipped sentences", v["habits"])
        self.assertIn("similes and comparisons", v["habits"])
        self.assertIn("present tense", style.voice_note(story))

    def test_the_book_of_a_game_is_the_write_up(self):
        game, _, _ = self.play(Echo())
        written = polish.write_up(game.partner.llm, game)
        page = casefile.build(game, {"llm": "fake"}, written=written)
        self.assertIn("Your notes, as played", page)
        self.assertIn(written["paragraphs"][0][:40], page)


if __name__ == "__main__":
    unittest.main()
