"""Player Interests used for tailored Questions."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date


TAILORED_WEEKDAY = 4  # Friday
ROTATION_START = date(2027, 1, 1)


@dataclass(frozen=True)
class PlayerInterest:
    """A subject Players know well, with specific areas and how deep to go."""

    name: str
    focuses: tuple[str, ...]
    depth: str


@dataclass(frozen=True)
class TailoredTopic:
    """One focus within a Player Interest, chosen for a Day."""

    interest: str
    focus: str
    depth: str


PLAYER_INTERESTS = (
    PlayerInterest(
        "Hometown Knowledge",
        (
            "Helena, Montana",
            "Butte, Montana",
            "Montana Tech or Montana State University",
            "Montana history, places, and traditions",
            "Wisconsin, Arizona, or Virginia",
        ),
        "Local knowledge is fair for Montana: landmarks, town history, traditions, and campus lore. "
        "Keep Wisconsin, Arizona, and Virginia to things a former resident would know.",
    ),
    PlayerInterest(
        "Video Games",
        (
            "League of Legends or Teamfight Tactics",
            "Age of Empires",
            "Civilization",
            "Minecraft",
            "colony sims such as RimWorld or Dwarf Fortress",
            "Stardew Valley",
            "Star Wars games, especially Battlefront",
            "racing games",
        ),
        "Players have played these games. Mechanics, characters, items, maps, and lore are fair; "
        "patch numbers, exact statistics, and esports rosters are not.",
    ),
    PlayerInterest(
        "Western History",
        (
            "ancient Greece and Rome",
            "medieval and Renaissance Europe",
            "the Enlightenment, revolutions, and empires",
            "United States history",
            "the twentieth century",
        ),
        "Players have a solid grasp of major people, events, causes, and consequences, and can place "
        "them in order. Less familiar stories connected to them are fair.",
    ),
    PlayerInterest(
        "Books",
        (
            "Brandon Sanderson's Cosmere",
            "Harry Potter",
            "The Lord of the Rings and Tolkien's Middle-earth",
            "Eragon and the Inheritance Cycle",
            "Dune",
        ),
        "Players have read these books. Characters, places, magic systems, and plot details are fair; "
        "name the book or series. Avoid spoiling the endings of recent releases.",
    ),
    PlayerInterest(
        "Sports",
        (
            "the Green Bay Packers",
            "the Dallas Cowboys",
            "American football",
            "soccer",
            "Formula 1",
            "endurance racing such as IMSA and WEC",
        ),
        "Players follow these sports. Rules, strategy, rivalries, famous figures, venues, and memorable "
        "moments are fair; box-score statistics are not.",
    ),
    PlayerInterest(
        "Science & Math",
        (
            "engineering and physics",
            "statistics and probability",
            "mathematics",
            "computer programming and computing history",
            "chemistry, geology, or earth science",
        ),
        "Players know undergraduate basics in science, math, or statistics and basic programming. "
        "Concepts, famous results, and the stories behind them are fair; a question must not need "
        "written calculation.",
    ),
    PlayerInterest(
        "Movies & Shows",
        (
            "the Marvel Cinematic Universe",
            "Star Wars films",
            "Star Wars television series",
        ),
        "Players have watched these closely. Characters, places, objects, and behind-the-scenes "
        "stories are fair.",
    ),
    PlayerInterest(
        "Culture & Geography",
        ("Colombia", "Argentina", "Mexico", "Cuba", "Europe"),
        "Players know more than the basics about these places. Regions, cities, food, customs, music, "
        "and landmarks are fair.",
    ),
    PlayerInterest(
        "Music",
        (
            "country and folk music",
            "rock and metal",
            "classical music",
            "contemporary pop",
            "movie and video game soundtracks",
        ),
        "Players listen widely in these genres. Well-known artists, composers, songs, instruments, and "
        "the stories behind them are fair; chart positions and session credits are not.",
    ),
)


def tailored_topic_for_day(day: date) -> TailoredTopic | None:
    """Return the Day's tailored topic, or None when the Day is not scheduled for one."""

    if day.weekday() != TAILORED_WEEKDAY:
        return None
    week = (day - ROTATION_START).days // 7
    interest = PLAYER_INTERESTS[week % len(PLAYER_INTERESTS)]
    cycle = week // len(PLAYER_INTERESTS)
    return TailoredTopic(
        interest=interest.name,
        focus=interest.focuses[cycle % len(interest.focuses)],
        depth=interest.depth,
    )
