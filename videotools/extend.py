"""Joins takes that go on from each other into one long take.

A video model can start a new take from the last frames of the one before. Those frames are then in
both takes. The join turns softly from one to the other inside them, picture and sound alike, and
then measures whether the picture jumps there.
"""

from pathlib import Path
from typing import NamedTuple

import numpy as np

from videotools import ffmpeg

WIDTH, HEIGHT = 160, 90
OVERLAP, SOFT, MOST = 25, 12, 2.0
ALIKE = 8.0
RATE = 48000


class Joint(NamedTuple):
    """Where two takes meet, and the largest step there as a multiple of the usual one."""

    second: float
    jump: float


def _check(takes, output, overlap, soft):
    """The frame rate, the lengths in frames and whether there is sound, or an error."""
    if len(takes) < 2:
        raise ValueError("At least two takes are needed.")
    if not 1 <= soft <= overlap:
        raise ValueError("The soft part must have at least 1 frame and fit into the overlap.")
    if Path(output).resolve() in [Path(take).resolve() for take in takes]:
        raise ValueError("The output must be a different file from the takes.")
    kinds = {ffmpeg.video_info(take) for take in takes}
    if len(kinds) > 1:
        raise ValueError("The takes differ in size or frame rate.")
    heard = {bool(len(ffmpeg.sound(take))) for take in takes}
    if len(heard) > 1:
        raise ValueError("Some takes have sound and some have none.")
    small = [ffmpeg.frames(take, WIDTH, HEIGHT, gray=True).astype(float) for take in takes]
    if min(map(len, small)) <= 2 * overlap:
        raise ValueError(f"Every take must be longer than {2 * overlap} frames.")
    for name, one, two in zip(takes[1:], small, small[1:]):
        apart = np.abs(one[-overlap:] - two[:overlap]).mean()
        if apart > ALIKE:
            raise ValueError(
                f"{name} does not start with the last {overlap} frames of the take before it."
            )
    return kinds.pop()[2], [len(frames) for frames in small], heard.pop()


def jumps(path, places, soft=SOFT):
    """The joints of a joined take; `places` holds the first frame after every overlap."""
    frames = ffmpeg.frames(path, WIDTH, HEIGHT, gray=True).astype(float)
    steps = np.abs(np.diff(frames, axis=0)).mean((1, 2))
    usual = max(float(np.median(steps)), 0.01)
    fps = ffmpeg.video_info(path)[2]
    return [Joint(at / fps, float(steps[at - soft - 1 : at + 1].max()) / usual) for at in places]


def join(takes, output, overlap=OVERLAP, soft=SOFT):
    """Write `takes` as one take to `output` and return its joints."""
    fps, lengths, heard = _check(takes, output, overlap, soft)
    inputs = [part for take in takes for part in ("-i", take)]
    skip, fade = overlap - soft, soft / fps
    chain, places, total = [], [], lengths[0]
    for i in range(len(takes)):
        cut = skip if i else 0
        chain.append(f"[{i}:v]settb=1/{fps},setpts=N,trim=start_frame={cut},setpts=N[v{i}]")
        if heard:
            part = f"atrim=start={cut / fps},asetpts=PTS-STARTPTS"
            chain.append(f"[{i}:a]aresample={RATE},{part}[a{i}]")
    picture, sound = "[v0]", "[a0]"
    for i, length in enumerate(lengths[1:], 1):
        at = (total - soft) / fps
        chain.append(f"{picture}[v{i}]xfade=duration={fade}:offset={at}[x{i}]")
        picture = f"[x{i}]"
        if heard:
            chain.append(f"{sound}[a{i}]acrossfade=d={fade}[y{i}]")
            sound = f"[y{i}]"
        places.append(total)
        total += length - overlap
    audio = ["-map", sound, "-c:a", "aac", "-b:a", "192k"] if heard else []
    video = ["-map", picture, "-r", fps, "-c:v", "libx264", "-crf", 14, "-pix_fmt", "yuv420p"]
    flags = ["-movflags", "+faststart"]
    graph = ["-filter_complex", ";".join(chain)]
    ffmpeg.run("ffmpeg", "-y", *inputs, *graph, *video, *audio, *flags, output)
    return jumps(output, places, soft)


def report(joints, most=MOST):
    """A readable list of the joints, and how many of them jump."""
    lines, bad = [], 0
    for joint in joints:
        seen = joint.jump > most
        bad += seen
        note = "   look at it, or hide it behind a cut" if seen else ""
        lines.append(f"{joint.second:7.2f}   {joint.jump:.1f} times the usual step{note}")
    lines.append(f"{len(joints)} joints, {bad} that jump")
    return "\n".join(lines), bad
