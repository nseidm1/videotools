"""Finds the event in a recorded noise: how loud it is over time, its peaks, and where to cut it."""

from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path
from typing import NamedTuple

import numpy as np

from videotools import ffmpeg

RATE = 16000
STEP = 100  # measurements a second
HELPER = Path(__file__).parent.parent / "macos" / "bin" / "sound-tags"


class Noise(NamedTuple):
    """Length in seconds, dB below the loudest moment, peaks, and (from, to) or None."""

    length: float
    levels: np.ndarray
    peaks: list
    cut: tuple | None


def measure(path):
    """Measure one sound. `cut` is None for an even noise, such as rain: use all of it."""
    samples = ffmpeg.sound(path, RATE)
    size = RATE // STEP
    if len(samples) < RATE // 5 or np.abs(samples).max() < 1e-4:
        raise ValueError(f"{path} has no sound.")
    blocks = samples[: len(samples) // size * size].reshape(-1, size)
    level = np.convolve(np.sqrt((blocks**2).mean(1) + 1e-12), np.ones(3) / 3, "same")
    levels = 20 * np.log10(level / level.max())
    peaks = [
        i / STEP
        for i in range(len(levels))
        if levels[i] > -9 and levels[i] == levels[max(0, i - 12) : i + 13].max()
    ]
    length, quiet = len(samples) / RATE, np.percentile(levels, 20)
    if quiet > -18:
        return Noise(length, levels, peaks, None)
    limit = max(quiet + 8, -26)
    first = last = int(levels.argmax())
    # A sound swells quickly and fades slowly, so a longer pause is bridged behind it.
    while first > 0 and levels[max(0, first - 12) : first].max() > limit:
        first -= 1
    while last < len(levels) - 1 and levels[last + 1 : last + 26].max() > limit:
        last += 1
    return Noise(
        length, levels, peaks, (max(0, first / STEP - 0.02), min(length, last / STEP + 0.06))
    )


def tags(path):
    """What it sounds like, as [(name, likelihood)], or None without the macOS helper."""
    if not HELPER.exists():
        return None
    with tempfile.TemporaryDirectory() as folder:
        long = Path(folder) / "sound.wav"  # the helper needs 3 seconds
        ffmpeg.run(
            "ffmpeg", "-i", path, "-vn", "-ac", 1, "-ar", RATE, "-af", "apad=whole_dur=3.2", long
        )
        done = subprocess.run([HELPER, long], capture_output=True, text=True, check=False)
    if done.returncode:
        return None
    best = {}
    for name, sure in re.findall(r"([^\s,]+) (\d\.\d+)(?=,|$)", done.stdout, re.MULTILINE):
        best[name] = max(best.get(name, 0), float(sure))
    return sorted(best.items(), key=lambda tag: -tag[1])[:4]


def describe(path):
    """Two lines about one sound. The digits are its loudness, one for every tenth of a second."""
    noise, heard = measure(path), tags(path)
    cut = "even: use all of it" if noise.cut is None else "cut {:.2f}-{:.2f} s".format(*noise.cut)
    parts = [f"{Path(path).name}: {noise.length:.1f} s", cut]
    parts.append("peaks " + " ".join(f"{peak:.2f}" for peak in noise.peaks[:6]))
    if heard:
        parts.append(", ".join(f"{name} {sure:.2f}" for name, sure in heard))
    whole = noise.levels[: len(noise.levels) // 10 * 10].reshape(-1, 10).max(1)
    digits = np.clip((whole + 45) / 5, 0, 9).astype(int)
    return " | ".join(parts) + "\n  " + "".join(map(str, digits))
