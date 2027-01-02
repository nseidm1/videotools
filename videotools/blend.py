"""Lets the first pictures of a shot grow out of the last ones of the shot before it.

For a change of place or time that should be felt and not jump. The length stays the same: the
shot before goes on behind its cut while it disappears, so no sound has to be moved.
"""

import json

import numpy as np

from videotools import ffmpeg

LIGHT = 2.2  # pictures are added as light, so the middle of the change is not darker


def load(edit):
    """{name of a shot: how many pictures it grows over}, the "blends" of an edit list."""
    if str(edit).endswith(".txt"):
        return {}
    with open(edit, encoding="utf-8") as file:
        found = json.load(file)
    found = found.get("blends") if isinstance(found, dict) else None
    return {str(name): int(count) for name, count in (found or {}).items()}


def weights(count):
    """How much of the new shot is seen in each picture: a soft begin and a soft end."""
    at = np.arange(1, count + 1) / (count + 1)
    return at * at * (3 - 2 * at)


def mix(before, after):
    """`after`, whose first pictures come out of `before`. A short `before` holds its last one."""
    count = len(before)
    if not 0 < count <= len(after):
        raise ValueError(
            "The change needs at least one picture, and no more than the new shot has."
        )
    result = after.copy()
    for index, weight in enumerate(weights(count)):
        old, new = (one[index] / 255.0 for one in (before, after))
        light = old**LIGHT * (1 - weight) + new**LIGHT * weight
        result[index] = np.round(255 * light ** (1 / LIGHT)).astype(np.uint8)
    return result


def blend(before, after, target, at=None, count=12):
    """Write `after` with its first `count` pictures growing out of `before`.

    `at` is the second where `before` was cut; without it, its last picture is held.
    """
    wide, high, rate = ffmpeg.video_info(after)
    pictures = ffmpeg.frames(after, wide, high)
    at = ffmpeg.duration(before) if at is None else at
    old = ffmpeg.frames(before, wide, high, fps=rate, start=at, count=count)
    if not len(old):
        old = ffmpeg.frames(before, wide, high, fps=rate)[-1:]
    old = old[np.minimum(np.arange(count), len(old) - 1)]
    source = ["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{wide}x{high}", "-r", rate, "-i", "-"]
    exact = "scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int+bicubic"
    exact += ",setparams=range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709"
    picture = ["-vf", exact, "-c:v", "libx264", "-crf", 12, "-pix_fmt", "yuv420p"]
    sound = ["-map", "0:v", "-map", "1:a?", "-c:a", "copy"]
    data = mix(old, pictures).tobytes()
    ffmpeg.run("ffmpeg", "-y", *source, "-i", after, *sound, *picture, target, stdin=data)
    return target
