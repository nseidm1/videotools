"""Shows only what is different between two cuts of a film, the old one beside the new one.

A change in the middle of a film moves everything behind it, so shots are compared by their name.
"""

import tempfile
import wave
from pathlib import Path
from typing import NamedTuple

import numpy as np

from videotools import ffmpeg, font, shots

WIDTH, HEIGHT = 160, 90
STRONG = 12  # levels; an encoder changes less
LEAST = 0.002  # part of the picture that has to change
SHORTEST = 1.0  # seconds that stay the same between two changes, or they are shown as one
AROUND = 0.5  # seconds shown before and after a change
RATE = 48000
BAR = 40  # pixels for the text above the pictures


class Change(NamedTuple):
    """Frames from the first to the one behind the last, in the new film and in the old one."""

    start: int
    end: int
    old_start: int
    old_end: int


def _spans(listed, fps, count):
    """{name: (first frame, frame behind the last)} in the order of the film."""
    marks = [min(round(start * fps), count) for start in listed.starts]
    return {shot.name: span for shot, span in zip(listed, zip(marks, marks[1:]))}


def _equal(one, other):
    """For each pair of frames whether they show the same."""
    apart = np.abs(one.astype(np.int16) - other).max(-1) > STRONG
    return apart.mean((1, 2)) < LEAST


def find(old, old_listed, new, new_listed, fps):
    """All changes between two films, given as small frames and their shots."""
    before = _spans(old_listed, fps, len(old))
    runs, at = [[0, 0, 0]], 0  # first frame, the one behind the last, first frame in the old film
    for name, (start, end) in _spans(new_listed, fps, len(new)).items():
        first, last = before.get(name, (0, 0))
        if name not in before or first < at:
            continue  # a new shot, or one that has changed its place
        at, count = last, min(end - start, last - first)
        same = _equal(new[start : start + count], old[first : first + count])
        for k in np.flatnonzero(same):
            here, there = start + int(k), first + int(k)
            if runs[-1][1] == here and here - runs[-1][0] == there - runs[-1][2]:
                runs[-1][1] += 1
            else:
                runs.append([here, here + 1, there])
    runs = [run for run in runs if run[1] - run[0] >= SHORTEST * fps or run[0] == 0]
    runs.append([len(new), len(new), len(old)])
    found = []
    for one, two in zip(runs, runs[1:]):
        change = Change(one[1], two[0], one[2] + one[1] - one[0], two[2])
        if change.end > change.start or change.old_end > change.old_start:
            found.append(change)
    return found


def _wide(change, more, count, old_count):
    """The same change with a little of what comes before and after it."""
    return Change(
        max(0, change.start - more),
        min(count, change.end + more),
        max(0, change.old_start - more),
        min(old_count, change.old_end + more),
    )


def _bar(width, texts):
    bar = np.full((BAR, 2 * width, 3), 24, np.uint8)
    for side, text in enumerate(texts):
        font.draw(bar, text, side * width + 12, 12)
    return bar


def write(old, new, output, width=960):
    """Write a film of the changes, old on the left and new on the right, with the new sound.

    `old` and `new` are (video, edit list). Returns the changes and the frame rate. Nothing is
    written when nothing has changed.
    """
    lists = [shots.load(edit) for _, edit in (old, new)]
    info = [ffmpeg.video_info(video) for video, _ in (old, new)]
    fps = info[1][2]
    if info[0][2] != fps:
        raise ValueError("Both films need the same frame rate.")
    small = [ffmpeg.frames(video, WIDTH, HEIGHT) for video, _ in (old, new)]
    counts = [len(frames) for frames in small]
    found = find(small[0], lists[0], small[1], lists[1], fps)
    if not found:
        return found, fps
    width -= width % 2
    height = round(width * info[1][1] / info[1][0] / 2) * 2
    with tempfile.TemporaryDirectory(prefix="changes-") as folder:
        picture, voice = Path(folder) / "film.rgb", Path(folder) / "film.wav"
        with open(picture, "wb") as film, wave.open(str(voice), "wb") as sound:
            sound.setparams((2, 2, RATE, 0, "NONE", ""))
            heard = ffmpeg.sound(new[0], RATE, 2)
            for change in found:
                wide = _wide(change, round(AROUND * fps), counts[1], counts[0])
                length = max(wide.end - wide.start, wide.old_end - wide.old_start)
                sides, texts = [], []
                for what, video, listed, start, end in (
                    ("OLD", old[0], lists[0], wide.old_start, wide.old_end),
                    ("NEW", new[0], lists[1], wide.start, wide.end),
                ):
                    at = max(0, start / fps - 0.25 / fps)
                    frames = ffmpeg.frames(video, width, height, start=at, count=end - start)
                    sides.append(frames)
                    times = [k / fps for k in range(start, end)]
                    texts.append([f"{what} {time:.2f} {listed.at(time)}" for time in times])
                for k in range(length):
                    # The shorter side waits on its last picture.
                    now = [min(k, len(side) - 1) for side in sides]
                    bar = _bar(width, [text[i] for text, i in zip(texts, now)])
                    film.write(bar.tobytes())
                    film.write(np.hstack([side[i] for side, i in zip(sides, now)]).tobytes())
                part = heard[round(wide.start / fps * RATE) : round(wide.end / fps * RATE)]
                whole = np.zeros((round(length / fps * RATE), 2))
                part = part[: len(whole)]
                whole[: len(part)] = part
                sound.writeframes((whole * 32767).astype("<i2").tobytes())
        source = ["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{2 * width}x{height + BAR}"]
        source += ["-r", fps, "-i", picture, "-i", voice]
        color = "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"
        coder = ["-vf", color, "-c:v", "libx264", "-crf", 18, "-preset", "fast"]
        coder += ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]
        coder += ["-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart"]
        ffmpeg.run("ffmpeg", "-y", *source, *coder, output)
    return found, fps


def describe(found, fps, listed):
    """A line for each change, with the seconds of both films."""
    lines = []
    for change in found:
        start, end, old_start, old_end = (frame / fps for frame in change)
        names = [
            shot.name
            for shot, first, last in zip(listed, listed.starts, listed.starts[1:])
            if first < end - 1e-3 and last > start + 1e-3
        ]
        text = f"{start:7.2f} - {end:6.2f}  (old {old_start:.2f} - {old_end:.2f})"
        lines.append(f"{text}  {', '.join(names) or 'taken out'}")
    lines.append(f"{len(found)} stretches are different" if found else "nothing is different")
    return "\n".join(lines)
