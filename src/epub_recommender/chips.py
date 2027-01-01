"""Shows how a request was understood, as short words that the reader can take off one by one (UI-4)."""
from __future__ import annotations

from typing import NamedTuple

from .errors import AppError
from .profiles import RATINGS
from .wishes import NOT_SAID, Wishes

SCALES = {  # when a low level is wanted, and when a high one is
    "pacing": ("slow pace", "fast pace"),
    "characterization": ("plot over characters", "deep characters"),
    "humor_level": ("not funny", "funny"),
    "politics": ("not political", "political"),
    "reading_weight": ("easy read", "demanding read"),
    "profanity": ("little swearing", "lots of swearing"),
    "violence": ("little violence", "violent"),
    "sexual_content": ("little sexual content", "steamy"),
    "romance": ("little romance", "lots of romance"),
    "emotional_intensity": ("light on heartache", "moving"),
}
NONE = {"profanity": "no swearing", "violence": "no violence", "sexual_content": "no sexual content", "romance": "no romance"}
LISTS = {
    "genres": "{}", "not_genres": "not {}", "tones": "{}", "not_tones": "not {}", "styles": "{} style", "not_styles": "not {} style",
    "humor_styles": "{} humor", "not_humor_styles": "no {} humor", "avoid": "no {}", "worlds": "set in {}", "eras": "set in the {}",
    "endings": "{} ending", "audiences": "for {} readers", "lengths": "{} length", "subjects": "about {}",
}
VERSIONS = {"cleaned": "cleaned copies only", "original": "original copies only"}
CHOICES = {  # what the reader can set beside the words
    "mode": {NOT_SAID: "Either", "new": "Something new", "continue": "The next in a series I started"},
    "format": {NOT_SAID: "Any", "digital": "Ebook", "audio": "Audiobook", "paper": "Paper"},
    "version": {NOT_SAID: "Any copy"} | VERSIONS,
    "highest_rating": {rating: f"{rating} at most" for rating in RATINGS},
}


class Chip(NamedTuple):
    code: str  # "field:value"
    label: str


def shown(wishes: Wishes) -> list[Chip]:
    chips = [Chip(f"scales:{wish['scale']}", _scale(wish)) for wish in wishes["scales"]]
    chips += [Chip(f"{field}:{value}", label.format(value)) for field, label in LISTS.items() for value in wishes[field]]
    if wishes["highest_rating"] != NOT_SAID:
        chips.append(Chip("highest_rating:", f"{wishes['highest_rating']} at most"))
    if wishes["short_stories"]:
        chips.append(Chip("short_stories:", "short stories"))
    if wishes["version"] != NOT_SAID:
        chips.append(Chip("version:", VERSIONS[wishes["version"]]))
    return [Chip(chip.code, chip.label[0].upper() + chip.label[1:]) for chip in chips]


def _scale(wish: Wishes) -> str:
    low, high = SCALES[wish["scale"]]
    if wish["highest"] == 0 and wish["scale"] in NONE:
        return NONE[wish["scale"]]
    if wish["highest"] <= 1:
        return low
    if wish["lowest"] >= 2:
        return high
    return f"{wish['scale'].replace('_', ' ')} {wish['lowest']} to {wish['highest']} of 3"


def without(wishes: Wishes, code: str) -> tuple[Wishes, str]:
    """The wishes after taking one off, and its label."""
    label = dict(shown(wishes)).get(code)
    if label is None:
        raise AppError("That word was already taken off.")
    field, value = code.split(":", 1)
    if field == "scales":
        left = [wish for wish in wishes["scales"] if wish["scale"] != value]
    elif field in LISTS:
        left = [other for other in wishes[field] if other != value]
    else:
        left = False if field == "short_stories" else NOT_SAID
    return wishes | {field: left}, label


def choose(wishes: Wishes, choices: dict[str, str]) -> Wishes:
    if any(not isinstance(value, str) or value not in CHOICES.get(name, ()) for name, value in choices.items()):
        raise AppError("The app doesn't know that choice. Refresh the page and try again.")
    return wishes | choices
