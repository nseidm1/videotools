"""Finds shots in which the same place suddenly has another light, colour or contrast.

Only the parts of a shot that stand still are measured, so the people in it do not count. Which
shots show the same place from the same position is found from the small details of the walls.
"""

from __future__ import annotations

from typing import NamedTuple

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
    def size(self):
        """The larger of the differences in light and colour, in levels."""
        return max(abs(self.light), self.tint)

    @property
    def visible(self):
        """Whether a viewer can see the difference in light or colour."""
        return self.size >= LIMIT

    @property
    def harder(self):
        """Whether the contrast differs."""
        return abs(np.log(self.contrast)) >= CONTRAST


class Row(NamedTuple):
    """A view, how it differs from the one before it, and from the usual state of its place."""

    view: View
    before: View | None
    step: Change | None
    change: Change | None

    @property
    def jumps(self):
        """Whether the light jumps between the view before and this one."""
        return bool(self.step and self.step.visible)

    @property
    def unlike(self):
        """Whether this view differs from the rest of its place."""
        return bool(self.change and (self.change.visible or self.change.harder))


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
    for name, seconds, grid, *_ in shots:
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


def _walls(one, other, least):
    """The same points of the background in both views, or None for two places."""
    likeness, shared, shift = _match(one, other)
    if likeness < least:
        return None
    a = _blur(one.picture, 2)[shared]
    b = np.roll(_blur(other.picture, 2), shift, (0, 1))[shared]
    lighter = (b - a).mean(-1)
    usual = np.abs(lighter - np.median(lighter)) < 25  # a new thing on the wall is no light
    return a[usual], b[usual]


def compare(one, other, least=ALIKE) -> Change | None:
    """How `other` differs from `one`, or None when they do not show the same place."""
    walls = _walls(one, other, least)
    if walls is None:
        return None
    a, b = walls
    colour = np.median(b - a, 0)
    light = float(colour @ [0.299, 0.587, 0.114])
    spread = [np.subtract(*np.percentile(part.mean(-1), [90, 10])) for part in (a, b)]
    contrast = max(float(spread[1]), 1.0) / max(float(spread[0]), 1.0)
    return Change(light, float(np.abs(colour - light).max()), contrast)


def repair(one, other):
    """The ffmpeg filter that gives the background of `other` the light and colour of `one`.

    It changes the people as well. Up to about 6 levels skin stays natural; beyond that, correct
    only the wall behind them.
    """
    a, b = _walls(one, other, ALIKE)
    steps = range(5, 96, 5)
    lines = []
    for index, name in enumerate("rgb"):
        now, goal = (np.percentile(part[:, index], steps) for part in (b, a))
        slope, offset = np.polyfit(now, goal, 1)
        lines.append(f"{name}='clip(val*{slope:.3f}{offset:+.1f},0,255)'")
    return "format=gbrp,lutrgb=" + ":".join(lines)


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


def judge(found):
    """For every place its usual view, and a row for each of its views in order."""
    for place in group(found):
        usual = _usual(place)
        rows = []
        for before, item in zip([None, *place], place):
            step = compare(before, item) if before else None
            rows.append(Row(item, before, step, None if item is usual else compare(usual, item)))
        yield usual, rows


def _describe(change):
    return f"light {change.light:+5.1f}  tint {change.tint:4.1f}  contrast x{change.contrast:.2f}"


def describe(judged):
    """A readable list of the places and the names of the views to look at."""
    lines, odd = [], []
    for number, (usual, rows) in enumerate(judged, 1):
        lines.append(f"Place {number}, {len(rows)} views, measured against {usual.name}")
        for row in rows:
            marks = [f"JUMP after {row.before.name}"] if row.jumps else []
            marks += ["UNLIKE THE REST"] if row.unlike else []
            if marks:
                odd.append(row.view.name)
            text = "the usual state" if row.view is usual else "no comparison"
            text = _describe(row.change) if row.change else text
            name = f"{row.view.start:7.2f}  {row.view.name:14}"
            lines.append(f"{name} {text}  {', '.join(marks)}".rstrip())
            if row.unlike:
                lines.append(f"{'':9}repair: {repair(usual, row.view)}")
    return "\n".join(lines), odd


def write_sheet(target, judged, columns=6):
    """Write the views of each place side by side. What moves, and is not measured, is dark."""
    places = [found for usual, found in judged if not usual.window]
    columns = min(columns, max(map(len, places), default=0))
    rows = []
    for views_ in places:
        for first in range(0, len(views_), columns):
            row = np.zeros((HEIGHT, WIDTH * columns, 3), np.uint8)
            for i, (item, *_) in enumerate(views_[first : first + columns]):
                shade = np.where(item.still, 1, 0.55)[..., None]
                row[:, i * WIDTH : (i + 1) * WIDTH] = item.picture * shade
            rows.append(row)
    if not rows:
        raise ValueError("No place is seen twice, so there is nothing to compare on a sheet.")
    ffmpeg.write_image(target, np.concatenate(rows))


def report(path, listed, sheet=None):
    """Compare all shots of a finished video, and count the views to look at."""
    frames = ffmpeg.frames(path, WIDTH, HEIGHT)
    fps = ffmpeg.video_info(path)[2]
    if abs(listed.length - len(frames) / fps) > 0.5:
        raise ValueError(f"The shots last {listed.length:.2f} s, not {len(frames) / fps:.2f} s.")
    judged = list(judge(views(frames, listed, fps)))
    if sheet:
        write_sheet(sheet, judged)
    text, odd = describe(judged)
    return "\n".join(filter(None, [text, f"{len(odd)} views to look at"])), len(odd)
