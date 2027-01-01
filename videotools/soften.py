"""Makes a mouth that opens too wide open less, and leaves everything else as it was filmed."""

from typing import NamedTuple

import numpy as np

from videotools import ffmpeg, lips

DARK = 74  # the inside of a mouth is darker than this in all three colors
LEAST = 3  # rows; less is a closed mouth


class Gap(NamedTuple):
    """The dark inside of a mouth: its first row, the row behind its last one, its columns."""

    top: float
    bottom: float
    left: float
    right: float


def find_gap(picture, box):
    """The largest dark band inside the box (left, top, right, bottom in pixels), or None.

    Nostrils are dark too. The lip between them and the mouth keeps the bands apart.
    """
    left, top, right, bottom = (max(0, round(edge)) for edge in box)
    dark = picture[top:bottom, left:right].max(2) < DARK
    if not dark.size:
        return None
    rows = dark.sum(1)
    full = np.r_[False, rows > max(2, 0.1 * dark.shape[1]), False]
    starts, ends = np.flatnonzero(full[1:] & ~full[:-1]), np.flatnonzero(full[:-1] & ~full[1:])
    if not len(starts):
        return None
    best = max(range(len(starts)), key=lambda k: rows[starts[k] : ends[k]].sum())
    first, last = int(starts[best]), int(ends[best])
    columns = np.flatnonzero(dark[first:last].any(0))
    if last - first < LEAST:
        return None
    return Gap(top + first, top + last, left + columns[0], left + columns[-1] + 1)


def _calm(values):
    """A light blur over time, so that the change itself never jumps."""
    padded = np.pad(values, 1, "edge")
    return (padded[:-2] + 2 * padded[1:-1] + padded[2:]) / 4


def _ease(values):
    values = np.clip(values, 0, 1)
    return values * values * (3 - 2 * values)


def close(picture, gap, lift, reach):
    """Lift the lower lip by `lift` pixels; the chin below it evens that out over `reach` rows."""
    high, wide = picture.shape[:2]
    across = np.arange(wide) + 0.5
    beside = np.maximum(gap.left - across, across - gap.right)
    lifts = lift * (1 - _ease(beside / (0.4 * (gap.right - gap.left))))
    columns = np.flatnonzero(lifts > 0.01)
    first, last = int(gap.top), min(high, int(gap.bottom + reach) + 2)
    lifts, rows = lifts[columns], np.arange(first, last)[:, None] + 0.0
    tall = gap.bottom - gap.top
    squeezed = gap.top + (rows - gap.top) * tall / (tall - lifts)
    below = rows + lifts * (1 - _ease((rows - gap.bottom + lifts) / reach))
    source = np.where(rows < gap.bottom - lifts, squeezed, below).clip(0, high - 1)
    upper = np.floor(source).astype(int)
    part = (source - upper)[..., None]
    lower = np.minimum(upper + 1, high - 1)
    mixed = picture[upper, columns] * (1 - part) + picture[lower, columns] * part
    result = picture.copy()
    result[first:last, columns] = np.round(mixed).astype(np.uint8)
    return result


def soften(path, box, target, most=0.5):
    """Write the clip with no opening much higher than `most` of its widest one.

    `box` is the mouth in the first picture, as in `lips`. Returns the widest opening
    before and after, in pixels.
    """
    if not 0 < most <= 1:
        raise ValueError("The widest opening is a part of the present one: above 0, up to 1.")
    wide, high, rate = ffmpeg.video_info(path)
    pictures = ffmpeg.frames(path, wide, high)
    boxes = lips.track(path, box)
    boxes = boxes[np.minimum(np.arange(len(pictures)), len(boxes) - 1)] * (wide, high, wide, high)
    gaps = [find_gap(*pair) for pair in zip(pictures, boxes)]
    talls = np.array([gap.bottom - gap.top if gap else 0.0 for gap in gaps])
    widest = float(np.sort(talls)[-3:].mean())
    if widest < LEAST:
        raise ValueError("No open mouth was found in the box.")
    limit = most * widest
    # Small openings stay. Larger ones come closer to the limit the wider they are.
    knee = 0.6 * limit
    over = np.maximum(talls - knee, 0)
    room = limit - knee
    lifts = np.minimum(_calm(over - room * (1 - np.exp(-over / room))), 0.85 * talls)
    found = []
    for picture, place, gap, lift in zip(pictures, boxes, gaps, lifts):
        if gap and lift > 0.3:
            picture = close(picture, gap, lift, max(3.2 * lift, 0.45 * (place[3] - place[1])))
        found.append(picture)
    source = ["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{wide}x{high}", "-r", rate, "-i", "-"]
    # Exact rounding keeps the colors of everything around the mouth.
    exact = "scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int+bicubic"
    colors = ["-vf", exact, "-colorspace", "bt709", "-color_range", "tv"]
    picture = [*colors, "-c:v", "libx264", "-crf", 12, "-pix_fmt", "yuv420p"]
    sound = ["-map", "0:v", "-map", "1:a?", "-c:a", "copy"]
    data = np.stack(found).tobytes()
    ffmpeg.run("ffmpeg", "-y", *source, "-i", path, *sound, *picture, target, stdin=data)
    return widest, float((talls - lifts).max())
