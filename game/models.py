#data structures

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Statement:
    topic: str            # alibi | visit | saw | motive | past | secret | opinion | noticed
    text: str             # what the suspect says, in the first person
    unlocked_by: str = "" # for a secret: the place whose clue makes them admit it


@dataclass(frozen=True)
class Suspect:
    name: str
    traits: dict          # e.g. {"scarf": "red", "key": "silver"}
    background: str
    temperament: str = ""
    statements: tuple = ()
    alibi_place: str = ""
    entrance: str = ""    # what the detective notices about them on first sight
    deflect: tuple = ()   # what they say, in their manner, when they have nothing to give away
    room: str = ""        # where the detective will find them
    quirk: str = ""       # a small habit, for their agent's card
    shows: str = ""       # how the quirk shows when the detective first sees them
    doing: str = ""       # what they are busy with when found in their own room
    nature: dict = field(default_factory=dict)   # a rare, elaborate quirk: more agents in one person (game.natures)


@dataclass(frozen=True)
class Clue:
    location: str
    description: str
    kind: str = "trace"   # trace | record | herring | trail | junk | secret | quirk
    spot: str = ""        # the thing in the room it lies at: found only by looking there


@dataclass(frozen=True)
class Case:
    title: str
    premise: str
    suspects: tuple
    clues: tuple
    culprit: str
    crime: str = ""
    culprit_word: str = "culprit"
    places: dict = field(default_factory=dict)        # place -> what it looks like
    trait_labels: dict = field(default_factory=dict)  # trait -> how to call it
    confession: str = ""                              # what the culprit says when the case against them is strong
    hideout: dict = field(default_factory=dict)       # {"place", "found"}: where the loot turns up after a confession
    twists: tuple = ()                                # events that happen during the story: {"text", "moves": {name: room}}
    trait_values: dict = field(default_factory=dict)  # trait -> its possible values (public knowledge)
    trait_phrases: dict = field(default_factory=dict) # trait -> {"looks", "thief", "has"} phrasings
    endings: dict = field(default_factory=dict)       # {"thin", "wrong"}: what happens after a weak or wrong accusation
    oddity: dict = field(default_factory=dict)        # when nobody did it: {"explanation", "answers", "ending", "wrong"}
    aliases: dict = field(default_factory=dict)       # place -> other words for it in a passage
    museum: dict = field(default_factory=dict)        # the floor plan (game.museum)
    route: tuple = ()                                 # the thief's way from the gallery, room by room
    secret: dict = field(default_factory=dict)        # a hidden room: {"room", "host", "cell", "trigger", "opens", "scene", "clue", "spot"}
    features: dict = field(default_factory=dict)      # place -> the things in it a detective can look at closely
    known: str = ""                                   # what everyone knows about the thief from the start
    clock: dict = field(default_factory=dict)         # {"day", "alarm", "arrive"}: the night, in minutes after midnight


@dataclass
class SharedState:
    discovered_clues: dict[str, str] = field(default_factory=dict)
    searched: list[str] = field(default_factory=list)
    testimony: list[dict] = field(default_factory=list)   # {"name", "topic", "text"}
    story_history: list[str] = field(default_factory=list)
    finished: bool = False
    won: bool | None = None
    accused: str = ""
    cited: list[str] = field(default_factory=list)        # the evidence the detective's case named
    met: list[str] = field(default_factory=list)          # suspects the detective has found, in that order
    here: str = ""                                        # the room the story was last in
    overheard: list[str] = field(default_factory=list)    # what else the detective has been told: the twists
    positions: dict = field(default_factory=dict)         # suspect -> room, for whoever has moved since the start
    path: list[str] = field(default_factory=list)         # every room the story has been in, in order
    secret_found: bool = False
    front: dict = field(default_factory=dict)             # for a person of several agents: who is speaking now
    talks: dict = field(default_factory=dict)             # how often the detective has talked to each suspect
    talked_at: dict = field(default_factory=dict)         # how far the detective's path was at the last talk
    shown: dict = field(default_factory=dict)             # whether anyone has put a find to them
    withheld: list = field(default_factory=list)          # what the last answer's speaker could not tell
    examined: dict = field(default_factory=dict)          # place -> the things looked at closely there
    minutes: int = 0                                      # the time now, in minutes after the midnight before
