# Detectives on the Case

*A co-creative detective story you write together with an AI partner, in the terminal.*

A storm has shut the doors of the Starling Museum, the Starling Sapphire is gone from its case, and whoever took it
is still inside. You write the story of the night, and whatever you write happens: walk into the next room and you
are there, look closely at something and you search it, question someone and they answer in their own voice.
Inspector Mara Quill reads over your shoulder, comments on your writing and suggests where to go next, but she never
tells you who did it. Every run is a new case: new people, a new floor plan, new clues.

Project of two for the Computational Creativity course at Leiden University. My teammate came up with the general idea of a
detective case, and I did the implementation.

## Quick start

Needs Python 3.10 or newer.

1. Get the code and install what it needs:
   ```
   git clone https://github.com/kevin-bretz/detectives-on-the-case
   cd detectives-on-the-case
   pip install -r requirements.txt
   ```
2. Add your own API key. The game is built for Claude Haiku 5.5 through the Anthropic API (about two cents a game), and
   no key is included:
   - Make a copy of the file `.env.example` in the `detectives-on-the-case` folder (the same folder as `main.py`) and name the copy
     `.env`. On Windows: `copy .env.example .env`; on Mac or Linux: `cp .env.example .env`.
   - Open `.env` in any text editor. It holds one line:
     ```
     ANTHROPIC_API_KEY=your-key-here
     ```
     Replace `your-key-here` with the key, with no spaces or quotes around it (it starts with `sk-ant-`), and save.
   - `.env` is listed in `.gitignore`, so git never uploads it. Do not paste the key anywhere else.
3. Start the game:
   ```
   python main.py
   ```
   The menu says `partner: anthropic:claude-haiku-5-5` when the key works. If it says `no API key found`, check
   that the file is called exactly `.env` (not `.env.txt`, which Windows Notepad likes to make) and sits next to
   `main.py`. Without a key the game still runs, but Mara and the suspects keep to plain scripted lines.

### Using another model

The game should work with other LLMs too, but it is only tested with Claude Haiku. Every reply waits for the model, often
for several agents per passage, so look for a balance between speed and quality. For another Claude model, change `MODEL`
(and `PRICE`) at the top of `ai/llm.py`. For another provider, add a class with the same `chat` method there and return
it from `connect`.

## How to play

Choose how you want to tell the story:

- **As a game**: give short directions ("go to the gallery", "look closely at the bench", "ask Ellis where they
  were"). At the end Mara writes the whole night up as one story that keeps every detail you gave.
- **As a writer**: write real prose. Your words stay exactly as you wrote them, and the lines Mara adds take on your
  style.

You start in the entrance hall and move through doors, one room at a time. The first time you enter a room you get a
description of it: the layout, the doors, the furniture and objects, and who is there doing what. Most things hide
nothing; a find turns up only when you look closely at the right one. You learn what people look like by being in
the room with them, and who they are only by talking to them.

| you type | what happens |
|---|---|
| your story | it goes into the book and happens: you move, look and question |
| `info` | the full case board: every find and statement word for word, the whole night |
| `Mara, ...` | talk to Mara; the more you ask for help, the more specific her hints get |
| `/idea` | three ways into your next passage |
| `/accuse <name>` | write the accusation scene; name your evidence and the thief may confess |
| `/quit` | back to the menu |

After every passage the case board shows, in layers: the time of night and what is known about the theft; a map of
the museum (people as letters, finds as numbers); the room you are in; everyone you have found, side by side on the
three traits that give the thief away; and your latest finds. Nothing tells you what a find means.

When the case closes, a book opens in your browser: your story with Mara's notes in the margin, tomorrow's
headline, the museum as it really was that night, and a few measures of your writing. It is saved in `sessions/`.

## How it works

The **engine** (`game/`) owns the facts, and the **agents** (`ai/`) only ever see what the detective could know.

- **The case** is generated fresh each run from `data/case_templates.json`: five to eight strange suspects built
  from shuffled parts (role, alibi, temperament, quirk, past, motive), a museum of 16 to 18 rooms joined by doors
  with a hidden room behind one of them, three traits that betray the thief left along their escape route, a red
  herring who fits two of them, and the odd night with no thief at all. Every case can be solved.
- **The agents** each have their own role card and private memory:
  - one **voice per suspect** (`ai/voices.py`) says what the engine allows, in character, and remembers what it told
    you; the thief's voice knows what it did and lies;
  - the **reader** (`ai/reader.py`) works out from your passage where you go, what you look at and whom you ask;
  - the **scenery** (`ai/scenery.py`) describes each room without giving away where a clue is;
  - the **director** (`ai/director.py`) lets the night move on its own: footsteps, the storm, someone trying to leave;
  - **Mara** (`ai/partner.py`) remarks on your writing and suggests a next scene;
  - the **editor** (`ai/polish.py`) writes the game-mode story at the end.

  Every reply is checked against the engine's facts and asked for again, or replaced by a plain line, if it breaks
  them.

```
main.py           start here
game/             case generator, museum plan, rules of the night
ai/               the agents and the model connection (ai/llm.py)
ui/               terminal screen, case board and the end-of-game book
data/             the case material
tests/            python -m unittest discover tests  (offline, no key needed)
tools/playtest.py a scripted detective plays a case, to judge the agents
tools/evaluate.py the measurements in the paper: python tools/evaluate.py cases 1000, then live 10 (needs a key)
tools/audit.py    one scripted game that keeps each suspect reply next to its facts, to read by hand
```
