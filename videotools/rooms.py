"""Finds shots in which the same place suddenly has another light, colour or contrast.

Only the parts of a shot that stand still are measured, so the people in it do not count. Which
shots show the same place from the same position is found from the small details of the walls.
"""

import json
from typing import NamedTuple, Optional

import numpy as np

from videotools import ffmpeg

WIDTH, HEIGHT = 320, 180
LIMIT = 5.0  # levels of 255 that a viewer can see at a cut
CONTRAST = 0.12  # the same for contrast, as a natural logarithm
ALIKE = 0.60  # correlation from which two backgrounds are the same place
ENOUGH = 0.10  # the part of a picture that has to stand still
PIECE = 1.6  # seconds; a longer shot is measured in pieces, since light can jump inside it
SAMPLES = 12  # frames looked at per piece


class View(NamedTuple):
    """The background of one shot, or of one window of a four-way picture."""

    name: str
    start: float
    picture: np.ndarray
    still: np.ndarray
    detail: np.ndarray
    window: bool


class Change(NamedTuple):
    """How a background differs: levels lighter, levels of tint, times the contrast."""

    light: float
    tint: float
    contrast: float

    @property
    def visible(self):
        """Whether a viewer can see the difference in light or colour."""
        return max(abs(self.light), self.tint) >= LIMIT

    @property
    def harder(self):
        """Whether the contrast differs."""
        return abs(np.log(self.contrast)) >= CONTRAST


def load_shots(path):
    """Read `[{"name": text, "seconds": number, "grid": true}]`; `grid` means four windows."""
    with open(path, encoding="utf-8") as file:
        shots = json.load(file)
    try:
        return [(str(s["name"]), float(s["seconds"]), bool(s.get("grid"))) for s in shots]
    except (AttributeError, KeyError, TypeError):
        raise ValueError(f'{path} is not a list of {{"name": text, "seconds": number}}.') from None


def _blur(picture, radius):
    """A box blur over the first two axes."""
    for axis in (0, 1):
        pad = [(0, 0)] * picture.ndim
        pad[axis] = (radius + 1, radius)
        total = np.cumsum(np.pad(picture, pad, "edge"), axis)
        size, width = picture.shape[axis], 2 * radius + 1
        ends = np.take(total, range(width, width + size), axis)
        picture = (ends - np.take(total, range(size), axis)) / width
    return picture


def view(name, start, frames, window=False):
    """Reduce the frames of a shot to what stands still in them."""
    pictures = frames.astype(np.float32)
    middle = np.median(pictures, 0)
    movement = np.abs(pictures - middle).max(-1)
    still = np.percentile(movement, 80, axis=0) < 7
    if window:  # the line between the windows is no background
        still[:2] = still[-2:] = still[:, :2] = still[:, -2:] = False
    gray = middle.mean(-1)
    return View(name, start, middle, still, gray - _blur(gray, 4), window)


def views(frames, shots, fps):
    """One view per shot, more for a long shot, four for a grid."""
    found = []
    start = 0.0
    for name, seconds, grid in shots:
        pieces = 1 if grid else max(1, round(seconds / PIECE))
        for piece in range(pieces):
            begin = start + seconds * piece / pieces
            first, last = round(begin * fps), round((begin + seconds / pieces) * fps)
            part = frames[min(first + 1, len(frames) - 1) : max(first + 2, last - 1)]
            part = part[np.unique(np.linspace(0, len(part) - 1, SAMPLES).astype(int))]
            if not grid:
                label = f"{name}.{piece + 1}" if pieces > 1 else name
                found.append(view(label, begin, part))
                continue
            half, wide = HEIGHT // 2, WIDTH // 2
            for i in range(4):
                top, left = i // 2 * half, i % 2 * wide
                window = part[:, top : top + half, left : left + wide]
                found.append(view(f"{name}/{i + 1}", begin, window, window=True))
        start += seconds
    return found


def _match(one, other):
    """Lay two backgrounds on each other: likeness, the shared still points and the shift."""
    best = (-1.0, None, (0, 0))
    for shift in ((y, x) for y in range(-4, 5, 2) for x in range(-4, 5, 2)):
        shared = one.still & np.roll(other.still, shift, (0, 1))
        shared[:4] = shared[-4:] = shared[:, :4] = shared[:, -4:] = False
        if shared.mean() < ENOUGH:
            continue
        a, b = one.detail[shared], np.roll(other.detail, shift, (0, 1))[shared]
        likeness = float((a * b).sum() / np.sqrt((a * a).sum() * (b * b).sum() + 1e-6))
        if likeness > best[0]:
            best = (likeness, shared, shift)
    return best


def compare(one, other) -> Optional[Change]:
    """How `other` differs from `one`, or None when they do not show the same place."""
    likeness, shared, shift = _match(one, other)
    if likeness < ALIKE:
        return None
    a = _blur(one.picture, 2)[shared]
    b = np.roll(_blur(other.picture, 2), shift, (0, 1))[shared]
    lighter = (b - a).mean(-1)
    usual = np.abs(lighter - np.median(lighter)) < 25  # a new thing on the wall is no light
    a, b = a[usual], b[usual]
    colour = np.median(b - a, 0)
    light = float(colour @ [0.299, 0.587, 0.114])
    spread = [np.subtract(*np.percentile(part.mean(-1), [90, 10])) for part in (a, b)]
    contrast = max(float(spread[1]), 1.0) / max(float(spread[0]), 1.0)
    return Change(light, float(np.abs(colour - light).max()), contrast)


def group(found):
    """Sort views into places. Places that are seen only once are left out."""
    places = []
    for item in found:
        if item.still.mean() < ENOUGH:
            continue
        fits = [
            (max(_match(known, item)[0] for known in place[-4:] + place[:1]), index)
            for index, place in enumerate(places)
            if place[0].window == item.window
        ]
        likeness, index = max(fits, default=(0.0, 0))
        if likeness >= ALIKE:
            places[index].append(item)
        else:
            places.append([item])
    return [place for place in places if len(place) > 1]


def _usual(place):
    """The view that is closest to all others of its place."""

    def far(one):
        changes = (compare(one, other) for other in place if other is not one)
        return float(np.median([abs(c.light) for c in changes if c] or [np.inf]))

    return min(place, key=far)


def _describe(change):
    return f"light {change.light:+5.1f}  tint {change.tint:4.1f}  contrast x{change.contrast:.2f}"


def judge(found):
    """A readable list of the places and the names of the views to look at."""
    lines, odd = [], []
    for number, place in enumerate(group(found), 1):
        usual = _usual(place)
        lines.append(f"Place {number}, {len(place)} views, measured against {usual.name}")
        for before, item in zip([None, *place], place):
            step = compare(before, item) if before else None
            change = compare(usual, item) if item is not usual else None
            marks = []
            if step and step.visible:
                marks.append(f"JUMP after {before.name}")
            if change and (change.visible or change.harder):
                marks.append("UNLIKE THE REST")
            if marks:
                odd.append(item.name)
            text = (
                _describe(change)
                if change
                else "the usual state"
                if item is usual
                else "no comparison"
            )
            lines.append(f"{item.start:7.2f}  {item.name:14} {text}  {', '.join(marks)}".rstrip())
    return "\n".join(lines), odd


def report(path, shots):
    """Compare all shots of a finished video, and count the views to look at."""
    frames = ffmpeg.frames(path, WIDTH, HEIGHT)
    fps = ffmpeg.video_info(path)[2]
    length = sum(seconds for _, seconds, _ in shots)
    if abs(length - len(frames) / fps) > 0.5:
        raise ValueError(f"The shots last {length:.2f} s, the video {len(frames) / fps:.2f} s.")
    text, odd = judge(views(frames, shots, fps))
    return "\n".join(filter(None, [text, f"{len(odd)} views to look at"])), len(odd)
