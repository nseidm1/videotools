"""Sorts takes of a line by how close their voice is to a reference recording."""

from typing import NamedTuple

import numpy as np

from videotools import ffmpeg

RATE = 16000
WINDOW = 1024
HOP = 160
LOWEST, HIGHEST = 65, 320  # Hz, the pitch of speaking voices


class Voice(NamedTuple):
    """Pitch in Hz (0 when none is found) and the shape of the spectrum in dB."""

    pitch: float
    top: float
    colour: np.ndarray


def measure(path):
    """Measure the voice in a file, leaving out its pauses."""
    samples = ffmpeg.sound(path, RATE)
    if len(samples) < WINDOW:
        raise ValueError(f"{path} has no sound, or too little to measure.")
    blocks = np.lib.stride_tricks.sliding_window_view(samples, WINDOW)[::HOP]
    level = np.sqrt((blocks**2).mean(1))
    if level.max() < 1e-4:
        raise ValueError(f"{path} is silent.")
    blocks = blocks[level > level.max() * 0.12]
    power = np.abs(np.fft.rfft(blocks * np.hanning(WINDOW), 2 * WINDOW)) ** 2

    # The pitch is the delay at which a block resembles itself most.
    echo = np.fft.irfft(power)
    echo = echo / echo[:, :1]
    first, last = RATE // HIGHEST, RATE // LOWEST
    delay = echo[:, first:last].argmax(1) + first
    voiced = echo[:, first:last].max(1) > 0.45
    pitch, top = np.percentile(RATE / delay[voiced], [50, 90]) if voiced.any() else (0.0, 0.0)

    frequencies = np.fft.rfftfreq(2 * WINDOW, 1 / RATE)
    edges = np.geomspace(100, 7500, 21)
    average = power.mean(0)
    bands = [
        average[(frequencies >= a) & (frequencies < b)].mean() for a, b in zip(edges, edges[1:])
    ]
    colour = 10 * np.log10(np.array(bands) + 1e-12)
    return Voice(float(pitch), float(top), colour - colour.mean())


def distance(one, other):
    """How far two voices are apart in colour, in dB. The same recording is 0."""
    return float(np.sqrt(((one.colour - other.colour) ** 2).mean()))


def report(reference, takes):
    """A readable list of the takes, the closest voice first."""
    goal = measure(reference)
    found = [
        (distance(goal, voice), voice, take) for take, voice in ((t, measure(t)) for t in takes)
    ]
    lines = [
        f"          pitch {goal.pitch:4.0f} Hz  top {goal.top:4.0f} Hz   {reference} (reference)"
    ]
    for apart, voice, take in sorted(found, key=lambda row: row[0]):
        lines.append(
            f"{apart:5.1f} dB  pitch {voice.pitch:4.0f} Hz  top {voice.top:4.0f} Hz   {take}"
        )
    return "\n".join(lines)
