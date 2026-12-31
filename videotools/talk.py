"""Measures the conversation of a cut: waits, pauses, speed and loudness of every spoken line.

The numbers come from the edit list, where every voice is still a file of its own. In the finished
mix a word and the noise under it can no longer be told apart.
"""

import json
import re
from pathlib import Path
from typing import NamedTuple

import numpy as np

from videotools import ffmpeg, shots, words

RATE = 16000
STEP = 100  # values of loudness per second
LATE, EARLY = 0.7, 0.05  # seconds; a longer wait sounds unwilling, a shorter one interrupts
TAIL = 0.15  # seconds of picture that a last word needs behind it
LOUDER = 3.0  # dB between the voices of one conversation
ABOVE = 10.0  # dB a voice needs above the other sounds
SPEED = (3.0, 7.0)  # syllables per second
KINDS = ("say", "soft")
ROOM = re.compile("room|office")  # in the name of a sound that is only the air of a place


class Line(NamedTuple):
    """One spoken line. `kind` is say, or soft for a whisper that may be quieter."""

    who: str
    text: str
    kind: str
    shot: str
    start: float
    end: float
    pause: float
    rate: float
    level: float


class Sound(NamedTuple):
    """Any other sound, with its loudness 100 times a second."""

    name: str
    start: float
    level: np.ndarray


class Note(NamedTuple):
    """Something that stands out. It can be the joke, so a person decides."""

    kind: str
    second: float
    shot: str
    text: str


def _db(value):
    return float(20 * np.log10(max(value, 1e-6)))


def _loudness(samples):
    size = RATE // STEP
    blocks = samples[: len(samples) // size * size].reshape(-1, size)
    return np.sqrt((blocks**2).mean(1) + 1e-12)


def _runs(level):
    """Start and end of everything that is spoken, down to 24 dB under the loudest moment."""
    loud = np.flatnonzero(level > level.max() * 0.06)
    parts = np.split(loud, np.flatnonzero(np.diff(loud) > 12) + 1)
    return [(int(part[0]), int(part[-1])) for part in parts if len(part) > 5]


def _wanted(known, name, begin):
    """Who says what in this file. A file with two lines has a list of [from second, ...]."""
    found = known.get(name)
    if found and isinstance(found[0], list):
        found = [line for line in found if line[0] <= begin + 0.3][-1][1:]
    if found and (len(found) != 3 or found[2] not in KINDS):
        raise ValueError(f"{name}: a line is [who, words, {' or '.join(KINDS)}].")
    return found


def load(edit, lines):
    """The spoken lines in order, and all other sounds, from an edit list and a list of lines.

    The edit list has {"sounds": [[file, shot, seconds into the shot, dB, begin, length], ...]},
    the last two are optional. The lines are {"file.wav": [who, words, "say"]}.
    """
    listed = shots.load(edit)
    with open(edit, encoding="utf-8") as file:
        sounds = json.load(file)
    sounds = sounds.get("sounds") if isinstance(sounds, dict) else None
    if not sounds:
        raise ValueError(f'{edit} has no "sounds", so there is no conversation to measure.')
    with open(lines, encoding="utf-8") as file:
        known = json.load(file)
    begins = {shot.name: start for shot, start in zip(listed, listed.starts)}
    spoken, others = [], []
    for path, shot, offset, gain, *part in sounds:
        begin = part[0] if part else 0
        level = _loudness(ffmpeg.sound(path, RATE, 1, *part)) * 10 ** (gain / 20)
        at, name = begins[shot] + offset, Path(path).name
        wanted = _wanted(known, name, begin)
        runs = _runs(level) if wanted and len(level) else []
        if not runs:
            others.append(Sound(name, at, level))
            continue
        who, text, kind = wanted
        voice = np.concatenate([level[a : b + 1] for a, b in runs])
        pause = max([b[0] - a[1] for a, b in zip(runs, runs[1:])], default=0) / STEP
        rate = words.syllables(text) * STEP / len(voice)
        start, end = at + runs[0][0] / STEP, at + runs[-1][1] / STEP
        loud = _db(np.sqrt((voice**2).mean()))
        spoken.append(Line(who, text, kind, shot, start, end, pause, rate, loud))
    return listed, sorted(spoken, key=lambda line: line.start), others


def _above(line, others):
    """How far a voice is above the sounds that run under it."""
    under = np.zeros(int((line.end - line.start) * STEP) + 1)
    for sound in others:
        places = np.arange(len(under)) + round((line.start - sound.start) * STEP)
        inside = (places >= 0) & (places < len(sound.level))
        under[inside] += sound.level[places[inside]] ** 2
    return line.level - _db(np.sqrt(under.mean()))


def _middle(spoken):
    levels = [line.level for line in spoken if line.kind == "say"]
    return float(np.median(levels or [line.level for line in spoken]))


def _filled(before, line, others):
    """Whether something else is heard between two lines."""
    return any(
        len(sound.level)
        and not ROOM.search(sound.name)
        and before.end - 0.2 < sound.start < line.start - 0.1
        for sound in others
    )


def check(listed, spoken, others):
    """Everything in the conversation that stands out, line by line."""
    middle = _middle(spoken) if spoken else 0
    ends = {shot.name: end for shot, end in zip(listed, listed.starts[1:])}
    for before, line in zip([None, *spoken], spoken):

        def note(kind, text, line=line):
            return Note(kind, line.start, line.shot, f'{line.who}, "{line.text}": {text}')

        wait = line.start - before.end if before else None
        if before and wait > LATE and not _filled(before, line, others):
            yield note("WAIT", f"{wait:.2f} s after {before.who}, and nothing is heard in between")
        if before and wait < EARLY:
            yield note("WAIT", f"only {wait:.2f} s after {before.who}")
        tail = ends[line.shot] - line.end
        if tail < TAIL:
            yield note("CUTOFF", f"the cut comes {tail:.2f} s after the last word")
        if line.kind == "say" and abs(line.level - middle) > LOUDER:
            yield note("LOUD", f"{line.level - middle:+.1f} dB against the other lines")
        above = _above(line, others)
        if above < ABOVE:
            yield note("BURIED", f"only {above:.1f} dB above the sounds under it")
        if not SPEED[0] <= line.rate <= SPEED[1]:
            kind = "FAST" if line.rate > SPEED[1] else "SLOW"
            yield note(kind, f"{line.rate:.1f} syllables a second")
    speaking = {line.shot for line in spoken}
    silent = [(shot, at) for shot, at in zip(listed, listed.starts) if shot.name not in speaking]
    usual = float(np.median([shot.seconds for shot, _ in silent])) if silent else 0
    for shot, at in silent:
        if shot.seconds > 1.7 * usual:
            text = (
                f"{shot.seconds:.2f} s without a word, the silent shots usually last {usual:.2f} s"
            )
            yield Note("HELD", at, shot.name, text)


def report(edit, lines):
    """A readable table of the lines, then what stands out."""
    listed, spoken, others = load(edit, lines)
    if not spoken:
        return f"None of the sounds in {edit} is in {lines}."
    ends = {shot.name: end for shot, end in zip(listed, listed.starts[1:])}
    text = ["     at   wait   tail  pause  syl/s     dB  above  line"]
    for before, line in zip([None, *spoken], spoken):
        wait = line.start - (before.end if before else 0)
        above = _above(line, others)
        text.append(
            f"{line.start:7.2f} {wait:6.2f} {ends[line.shot] - line.end:6.2f} {line.pause:6.2f} "
            f"{line.rate:6.1f} {line.level:6.1f} {above:6.1f}  {line.who}: {line.text}"
        )
    text.append("")
    text += [
        f"{note.kind:7}{note.second:7.2f}  [{note.shot}] {note.text}"
        for note in check(listed, spoken, others)
    ]
    share = 100 * sum(line.end - line.start for line in spoken) / listed.length
    text.append(f"{len(spoken)} lines, spoken {share:.0f} % of {listed.length:.2f} s")
    return "\n".join(text)
