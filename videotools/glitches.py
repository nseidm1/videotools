"""Finds single wrong frames and frozen stretches in a finished video."""

import numpy as np

from videotools import ffmpeg

WIDTH, HEIGHT = 192, 108


def find_flashes(frames):
    """Frames unlike the one before and the one after, while those two are alike."""
    pictures = frames.astype(np.int16)
    near = np.abs(pictures[1:] - pictures[:-1]).mean((1, 2))
    across = np.abs(pictures[2:] - pictures[:-2]).mean((1, 2))
    smaller = np.minimum(near[:-1], near[1:])
    return [int(i) + 1 for i in np.flatnonzero((smaller > 6) & (across < 0.5 * smaller))]


def find_freezes(frames, shortest):
    """First and last frame of every stretch of at least `shortest` changes without movement."""
    pictures = frames.astype(np.int16)
    still = np.abs(pictures[1:] - pictures[:-1]).mean((1, 2)) < 0.02
    edges = np.flatnonzero(np.diff(np.r_[False, still, False].astype(int))).reshape(-1, 2)
    return [(int(a), int(b)) for a, b in edges if b - a >= shortest]


def report(path, freeze=0.5):
    """A readable list of flashes and freezes, and how many there are."""
    fps = ffmpeg.video_info(path)[2]
    frames = ffmpeg.frames(path, WIDTH, HEIGHT, gray=True)
    flashes = find_flashes(frames)
    freezes = find_freezes(frames, max(1, round(freeze * fps)))
    lines = [f"{i / fps:7.2f}   a single frame that does not belong" for i in flashes]
    lines += [f"{a / fps:7.2f} to {b / fps:7.2f}   the picture stands still" for a, b in freezes]
    lines.append(f"{len(frames)} frames, {len(flashes)} flashes, {len(freezes)} freezes")
    return "\n".join(lines), len(flashes) + len(freezes)
