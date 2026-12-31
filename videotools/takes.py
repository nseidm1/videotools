"""Ranks spoken takes of one line: a take with a wrong word is out, the liveliest one is first."""

from typing import NamedTuple

import numpy as np

from videotools import ffmpeg, words

RATE = 16000
BLOCK = 720  # samples, 45 ms


class Take(NamedTuple):
    """One take. The movement of the pitch is in half tones, that of the loudness in dB."""

    path: str
    wrong: int
    pause: float
    pitch: float
    level: float
    heard: str


def _pitch(samples):
    """How much the pitch moves. A line that is read out moves little."""
    found = []
    for start in range(0, len(samples) - BLOCK, 480):
        block = samples[start : start + BLOCK]
        if np.sqrt((block**2).mean()) < 0.015:
            continue
        power = np.abs(np.fft.rfft((block - block.mean()) * np.hanning(BLOCK), 2048)) ** 2
        echo = np.fft.irfft(power)
        delay = 40 + int(echo[40:200].argmax())
        if echo[delay] > 0.4 * echo[0]:
            found.append(RATE / delay)
    return float(12 * np.std(np.log2(found))) if len(found) > 4 else 0.0


def _level(samples):
    size = RATE // 20
    blocks = samples[: len(samples) // size * size].reshape(-1, size)
    level = 20 * np.log10(np.sqrt((blocks**2).mean(1)) + 1e-6)
    level = level[level > -40]
    return float(level.std()) if len(level) else 0.0


def rank(text, paths):
    """Measure all takes of a line, the best first."""
    wanted, found = words.split(text), []
    for path, heard in zip(paths, words.hear(paths)):
        samples = ffmpeg.sound(path, RATE)
        said = " ".join(word.text for word in heard)
        missing, extra = words.differ(wanted, words.split(said))
        pause = max([b.start - a.end for a, b in zip(heard, heard[1:])], default=0.0)
        wrong = max(len(missing), len(extra))
        found.append(Take(str(path), wrong, pause, _pitch(samples), _level(samples), said))
    return sorted(found, key=lambda take: (take.wrong, -take.pitch))


def report(text, paths):
    """A readable list of the takes, and how many have every word right."""
    ranked = rank(text, paths)
    lines = [
        f"{'OUT' if take.wrong else 'ok ':4} {take.wrong} wrong  pause {take.pause:4.2f} s  "
        f"pitch moves {take.pitch:4.1f}  loudness {take.level:4.1f} dB  {take.path}: {take.heard}"
        for take in ranked
    ]
    right = sum(not take.wrong for take in ranked)
    lines.append(f"{right} of {len(ranked)} takes have every word right")
    return "\n".join(lines), right
