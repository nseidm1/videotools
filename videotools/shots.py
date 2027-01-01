"""Reads where the shots of a video are, so that a finding can name the shot it is in."""

import json
from bisect import bisect_right
from itertools import accumulate
from typing import NamedTuple


class Shot(NamedTuple):
    """One shot. `grid` means a picture of four windows, `clips` are (file, first second)."""

    name: str
    seconds: float
    grid: bool = False
    clips: tuple = ()


class Shots:
    """All shots in the order of the video."""

    def __init__(self, shots):
        self.all = [Shot(*shot) for shot in shots]
        self.starts = [0.0, *accumulate(shot.seconds for shot in self.all)]

    def __iter__(self):
        return iter(self.all)

    def __len__(self):
        return len(self.all)

    @property
    def length(self):
        """Seconds from the first frame to the last."""
        return self.starts[-1]

    def at(self, second):
        """The name of the shot that is seen at this second, empty when there are no shots."""
        if not self.all:
            return ""
        index = bisect_right(self.starts, second + 1e-3) - 1
        return self.all[min(max(index, 0), len(self.all) - 1)].name


def _clips(source):
    """The files a shot shows, each with the second it begins at."""
    found = []
    for one in source if isinstance(source, list) else [source]:
        if isinstance(one, dict) and one.get("clip"):
            found.append((str(one["clip"]), float(one.get("from") or 0)))
        elif isinstance(one, str):
            found.append((one, 0.0))
    return tuple(found)


def _shot(item):
    if isinstance(item, dict):
        name, seconds, source = item["name"], item["seconds"], item.get("source")
        return Shot(str(name), float(seconds), bool(item.get("grid")), _clips(source))
    name, seconds, *rest = item
    source = rest[0] if rest else None
    return Shot(str(name), float(seconds), isinstance(source, list), _clips(source))


def load(path):
    """Read a list of shots, or an edit list that keeps its shots under "shots".

    A shot is {"name": text, "seconds": number, "grid": true} or [name, seconds, source]; a source
    that is itself a list stands for four windows. A source is a file, or {"clip": file, "from":
    second}.
    """
    with open(path, encoding="utf-8") as file:
        found = json.load(file)
    try:
        listed = found["shots"] if isinstance(found, dict) else found
        return Shots(_shot(item) for item in listed)
    except (AttributeError, KeyError, TypeError, ValueError):
        text = f'{path} is not a list of {{"name": text, "seconds": number}}.'
        raise ValueError(text) from None
