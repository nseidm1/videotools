"""Finds the stretches of a video in which nothing is heard."""

import numpy as np

from videotools import ffmpeg

RATE = 16000
STEP = 0.05


def loudness(path):
    """Loudness in dB for every 50 ms. Digital silence is -120 dB."""
    samples = ffmpeg.sound(path, RATE)
    size = int(RATE * STEP)
    blocks = samples[: len(samples) // size * size].reshape(-1, size)
    return 20 * np.log10(np.sqrt((blocks**2).mean(1)) + 1e-6)


def stretches(levels, quiet=-40.0, shortest=0.7):
    """Start and end, in seconds, of every stretch below `quiet` that lasts `shortest` or longer."""
    edges = np.flatnonzero(np.diff(np.r_[False, levels < quiet, False].astype(int)))
    pairs = edges.reshape(-1, 2) * STEP
    return [(float(a), float(b)) for a, b in pairs if b - a >= shortest - 1e-9]


def report(path, quiet=-40.0, shortest=0.7):
    """A readable list of the silences, with a total on the last line."""
    levels = loudness(path)
    if not len(levels):
        return "This video has no sound."
    found = stretches(levels, quiet, shortest)
    lines = [f"{a:7.2f} to {b:7.2f}   {b - a:.2f} s of silence" for a, b in found]
    total = (levels < quiet).sum() * STEP
    lines.append(f"Quiet for {total:.1f} of {len(levels) * STEP:.1f} s, {len(found)} long silences")
    return "\n".join(lines)
