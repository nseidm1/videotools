"""Checks a finished file for what a viewer's eyes, a player or an upload would trip over."""

from typing import NamedTuple

import numpy as np

from videotools import ffmpeg

WIDTH, HEIGHT = 192, 108
RATE = 48000
SWING = 0.10  # a change of relative luminance that counts towards a flash (WCAG 2.3.1)
AREA = 0.25  # the part of the picture that has to swing together
FLASHES = 3  # allowed in any one second


class Result(NamedTuple):
    """`faults` have to be repaired, `notes` are for a person to judge."""

    faults: list
    notes: list


def luminance(frames):
    """Relative luminance between 0 and 1 of every sRGB pixel."""
    value = np.arange(256) / 255
    linear = np.where(value <= 0.04045, value / 12.92, ((value + 0.055) / 1.055) ** 2.4)
    table = linear.astype(np.float32)
    return sum(table[frames[..., i]] * part for i, part in enumerate((0.2126, 0.7152, 0.0722)))


def count_flashes(light, fps):
    """The number of flashes in the second that starts at each frame.

    A pixel swings when it turns lighter or darker by SWING while its darker side is below 0.8. The
    picture swings when AREA of its pixels do so the same way within three frames, so a shaken
    camera in steady light is no flash. Two opposite swings make one flash.
    """
    count = len(light)
    turn = light[0].copy()
    way = np.zeros(light[0].shape, np.int8)
    rising, falling = np.zeros(count), np.zeros(count)
    for i in range(1, count):
        change = light[i] - turn
        up = (change >= SWING) & (turn < 0.8)
        down = (change <= -SWING) & (light[i] < 0.8)
        rising[i] = (up & (way != 1)).mean()
        falling[i] = (down & (way != -1)).mean()
        way = np.where(up, 1, np.where(down, -1, way)).astype(np.int8)
        peak = np.where(way == 1, np.maximum(turn, light[i]), turn)
        peak = np.where(way == -1, np.minimum(turn, light[i]), peak)
        turn = np.where(up | down, light[i], peak)

    swings = np.zeros(count)
    last = 0
    for i in range(count):
        up, down = (part[max(0, i - 2) : i + 1].sum() for part in (rising, falling))
        now = 1 if up >= AREA and up >= down else -1 if down >= AREA else 0
        if now and now != last:
            swings[i] = 1
            last = now
    total = np.r_[0, np.cumsum(swings)]
    second = round(fps)
    starts = range(max(1, count - second + 1))
    return np.array([total[min(count, i + second)] - total[i] for i in starts]) / 2


def _runs(flags, shortest):
    """Start and end of every run of True that is at least `shortest` long."""
    edges = np.flatnonzero(np.diff(np.r_[False, flags, False].astype(int))).reshape(-1, 2)
    return [(int(a), int(b)) for a, b in edges if b - a >= shortest]


def _nowhere(_second):
    return ""


def _when(second, at):
    shot = at(second)
    return f"{second:.2f} s" + (f" [{shot}]" if shot else "")


def check_picture(frames, times, at=_nowhere):
    """Flashes, black ends, dark stretches and gaps between the frames.

    `at` gives the name of the shot that is seen at a second.
    """
    if len(frames) < 2 or len(times) < 2:
        return Result(["fewer than two frames"], [])
    faults, notes = [], []
    fps = 1 / float(np.median(np.diff(times)))
    light = luminance(frames)
    flashes = count_flashes(light, fps)
    worst = int(flashes.argmax())
    text = f"{flashes[worst]:.1f} flashes in the second from {_when(worst / fps, at)}"
    text += f" (limit {FLASHES})"
    (faults if flashes[worst] > FLASHES else notes).append(text)

    level = light.mean((1, 2))
    faults += [
        f"the {name} frame is black" for name, i in (("first", 0), ("last", -1)) if level[i] < 0.004
    ]
    for a, b in _runs(level < 0.012, fps / 2):
        notes.append(f"hardly anything to see for {(b - a) / fps:.2f} s at {_when(a / fps, at)}")

    gaps = np.flatnonzero(np.abs(np.diff(times) - 1 / fps) > 0.3 / fps)
    if len(gaps):
        faults.append(f"{len(gaps)} gaps between frames, the first at {_when(times[gaps[0]], at)}")
    if len(times) != len(frames):
        faults.append(f"{len(times)} frames in the file, but {len(frames)} can be decoded")
    return Result(faults, notes)


def find_clicks(samples):
    """Seconds at which a few samples are far sharper than all that surrounds them."""
    size = RATE // 100
    bend = np.abs(samples[2:] - 2 * samples[1:-1] + samples[:-2])
    blocks = bend[: len(bend) // size * size].reshape(-1, size)
    if not len(blocks):
        return []
    top = blocks.max(1)
    usual = np.partition(blocks, size - 6, axis=1)[:, size - 6]
    around = np.maximum(np.r_[usual[1:], usual[-1:]], np.r_[usual[:1], usual[:-1]])
    sharp = (top > 0.12) & (top > 12 * np.maximum(usual, around))
    return [float(i) * size / RATE for i in np.flatnonzero(sharp)]


def check_sound(samples, length, at=_nowhere):
    """Clicks, clipping, an offset, dead silence and a length other than the picture's.

    `samples` has the shape (n, channels), `length` is that of the picture in seconds.
    """
    if not len(samples):
        return Result([], ["the file has no sound"])
    faults, notes = [], []
    longer = len(samples) / RATE - length
    if abs(longer) > 0.10:
        side = "longer" if longer > 0 else "shorter"
        faults.append(f"the sound is {abs(longer):.2f} s {side} than the picture")
    peak = np.abs(samples)
    notes.append(f"the highest sample is {20 * np.log10(max(peak.max(), 1e-9)):.1f} dB")
    if clipped := int((peak >= 0.999).sum()):
        faults.append(f"{clipped} clipped samples")
    if (offset := np.abs(samples.mean(0)).max()) > 0.003:
        faults.append(f"the sound sits off the middle by {offset:.4f}")
    mono = samples.mean(1)
    if clicks := find_clicks(mono):
        faults.append("clicks at " + ", ".join(_when(t, at) for t in clicks[:8]))
    size = RATE // 10
    blocks = mono[: len(mono) // size * size].reshape(-1, size)
    for a, b in _runs(np.sqrt((blocks**2).mean(1)) < 1e-5, 5):
        notes.append(f"dead silence for {(b - a) / 10:.1f} s at {_when(a / 10, at)}")
    return Result(faults, notes)


def check(path, at=_nowhere):
    """All faults and notes of a file, how many frames it has and how long they last."""
    frames = ffmpeg.frames(path, WIDTH, HEIGHT)
    times = ffmpeg.frame_times(path)
    picture = check_picture(frames, times, at)
    length = len(frames) * float(np.median(np.diff(times))) if len(times) > 1 else 0.0
    sound = check_sound(ffmpeg.sound(path, RATE, channels=2), length, at)
    result = Result(picture.faults + sound.faults, picture.notes + sound.notes)
    return result, len(frames), length


def report(path, at=_nowhere):
    """A readable list of faults and notes, and how many faults there are."""
    (faults, notes), count, length = check(path, at)
    lines = [f"FAULT  {text}" for text in faults]
    lines += [f"note   {text}" for text in notes]
    lines.append(f"{count} frames, {length:.2f} s, {len(faults)} faults")
    return "\n".join(lines), len(faults)
