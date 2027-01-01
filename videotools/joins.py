"""Finds joins between two shots that a viewer takes for a fault of the picture.

A ghost is a fade inside one view while a figure has another pose on each side: for a moment it is
seen twice, half transparent. A hop is the same with a hard cut. A zoom is a cut to nearly the same
view, a little larger or smaller: it reads as a sudden zoom and not as another camera.

It reads the film before its moves and plans them like `moves`, so it can warn before they are drawn.
"""

import json
from concurrent.futures import ThreadPoolExecutor
from typing import NamedTuple

import numpy as np

from videotools import ffmpeg, moves, rooms, shots

WIDTH, HEIGHT = 192, 108
SIZES = np.geomspace(0.75, 1 / 0.75, 25)
SHIFT = 5  # a view may have moved by this part of the picture, a fifth
NEAR = 0.18  # from here on it is the same place; two different places reach 0.13
SAME = 0.5  # from here on it is the same view, from the same camera
SIZE = 0.04  # a smaller change of the size, as a logarithm, does not show
WIDEST = 0.27  # a larger one is a real change of the camera
STRONG = 24  # levels of difference between two poses
POSE = 0.02  # part of the picture in which the pose may differ in a fade
HOP = 0.05  # the same at a hard cut, where a little movement is expected
NEIGHBOURS = 4  # pictures on each side whose own movement hides a hop
TEXT = {
    "ghost": "the fade lays two poses over each other, in {part:.0%} of the picture",
    "hop": "the view stays the same, but {part:.0%} of the picture jumps",
    "zoom": "the cut shows the same view {size:.2f} times as large: it reads as a zoom",
}


class Join(NamedTuple):
    """How two pictures on both sides of a cut fit together."""

    alike: float
    size: float
    part: float
    motion: float = 0.0  # the largest step of the movement on either side


def _edges(picture):
    """Strength and direction of the edges, as complex numbers."""
    gray = rooms._blur(picture.astype(np.float32).mean(-1, keepdims=True), 1)[..., 0]
    edges = gray[1:-1, 2:] - gray[1:-1, :-2] + 1j * (gray[2:, 1:-1] - gray[:-2, 1:-1])
    strength = np.abs(edges)
    return edges * np.minimum(strength, 20) / np.maximum(strength, 1e-6)


def _resized(picture, size):
    """The picture `size` times as large, seen through a frame of the same shape."""
    height, width = picture.shape[:2]
    x = (np.arange(width) + 0.5 - width / 2) / size + width / 2 - 0.5
    y = (np.arange(height) + 0.5 - height / 2) / size + height / 2 - 0.5
    return moves._sample(picture, x, y)


def _fit(one, other):
    """The best correlation of two sets of edges over all shifts up to a fifth."""
    height, width = one.shape
    shape = 2 * height, 2 * width
    match = np.fft.ifft2(np.fft.fft2(one, shape).conj() * np.fft.fft2(other, shape)).real
    y, x = height // SHIFT, width // SHIFT
    match = np.roll(match, (y, x), (0, 1))[: 2 * y + 1, : 2 * x + 1]
    return float(match.max() / max(np.linalg.norm(one) * np.linalg.norm(other), 1e-6))


def _changed(one, other):
    """The part of the picture that differs strongly."""
    return float((np.abs(one.astype(np.float32) - other).max(-1) > STRONG).mean())


def compare(before, after):
    """Measure the last picture of a shot against the first of the next one."""
    target = _edges(after)
    fits = [_fit(_edges(_resized(before, size)), target) for size in SIZES]
    best = int(np.argmax(fits))
    return Join(float(fits[best]), float(SIZES[best]), _changed(before, after))


def _motion(frames, cut, ends):
    """The largest step between two pictures near the cut, inside the two shots."""
    first, last = max(ends[0], cut - NEIGHBOURS), min(ends[1], cut + NEIGHBOURS)
    steps = [k for k in range(first + 1, last) if k != cut]
    return max((_changed(frames[k - 1], frames[k]) for k in steps), default=0.0)


def judge(join, kind):
    """The name of the fault, or None. `kind` is the move at this cut, "cut" for none."""
    resized = abs(np.log(join.size))
    if kind not in ("cut", "fade"):
        return None  # the camera leaves the old view, so nothing lies over it
    if join.alike > NEAR and SIZE < resized < WIDEST:
        return "zoom"
    if join.alike > SAME and resized < SIZE:
        if kind == "fade" and join.part > POSE:
            return "ghost"
        if kind == "cut" and join.part > max(HOP, join.motion):
            return "hop"
    return None


def kinds(edit, listed, fps):
    """{first frame of a shot: the move that leads into it}."""
    with open(edit, encoding="utf-8") as file:
        found = json.load(file)
    windows = found.get("windows") if isinstance(found, dict) else None
    if not windows:
        return {}
    planned = moves.plan(listed, windows, found.get("moves", {}), fps)
    return {move.cut: move.kind for move in planned}


def find(frames, listed, fps, planned=None):
    """[(fault, second, name of the shot behind the cut, measured join)] in order."""
    planned = planned or {}
    marks = [0, *(round(start * fps) for start in listed.starts[1:]), len(frames)]
    cuts = [
        (shot.name, start, mark, (marks[number - 1], marks[number + 1]))
        for number, (shot, start, mark) in enumerate(zip(listed, listed.starts, marks))
        if 0 < mark < len(frames)
    ]

    def measure(cut):
        _, _, mark, ends = cut
        join = compare(frames[mark - 1], frames[mark])
        return join._replace(motion=_motion(frames, mark, ends))

    with ThreadPoolExecutor(8) as pool:
        joins = list(pool.map(measure, cuts))
    found = [
        (judge(join, planned.get(mark, "cut")), start, name, join)
        for (name, start, mark, _), join in zip(cuts, joins)
    ]
    return [one for one in found if one[0]]


def explain(fault, join):
    """What the viewer sees at this join."""
    return TEXT[fault].format(size=join.size, part=join.part)


def describe(found, cuts):
    """A line for each fault."""
    lines = [
        f"{second:7.2f}  {fault:6}[{name}] {explain(fault, join)}"
        for fault, second, name, join in found
    ]
    lines.append(f"{cuts} cuts, {len(found)} of them show")
    return "\n".join(lines)


def report(video, edit):
    """A readable list, and how many joins show."""
    fps = ffmpeg.video_info(video)[2]
    listed = shots.load(edit)
    found = find(ffmpeg.frames(video, WIDTH, HEIGHT), listed, fps, kinds(edit, listed, fps))
    return describe(found, max(0, len(listed) - 1)), len(found)
