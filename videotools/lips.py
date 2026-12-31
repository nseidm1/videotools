"""Finds the take whose lips are on the voice, and shows all takes of a mouth under the sound."""

from typing import NamedTuple

import numpy as np

from videotools import ffmpeg

FPS = 24
RATE = 48000
WIDTH = 72  # pixels of one mouth on the sheet
ROW = 20  # pictures in one row of the sheet
BEFORE, AFTER = 6, 10  # pictures shown around the voice
BAR = 26
SMALL = 240  # width of the picture in which a face is followed
SIZES = (0.88, 1.0, 1.13, 1.27)  # a face that leans in grows


class Voice(NamedTuple):
    """Vowels and hiss from 0 to 1 for every picture, and the first and last one with a voice."""

    vowels: np.ndarray
    hiss: np.ndarray
    first: int
    last: int


class Mouth(NamedTuple):
    """How well one take fits. `late` counts pictures, the other numbers go from 0 to 1."""

    path: str
    score: float
    follows: float
    late: int
    before: float
    after: float
    shut: float
    pictures: np.ndarray
    opened: np.ndarray


def _band(blocks, low, high):
    power = np.abs(np.fft.rfft(blocks * np.hanning(blocks.shape[1]), 4096)) ** 2
    place = np.fft.rfftfreq(4096, 1 / RATE)
    return np.sqrt(power[:, (place >= low) & (place < high)].sum(1) + 1e-12)


def listen(path, early=0):
    """Measure the voice for every picture, as if it began `early` pictures sooner."""
    samples, size = ffmpeg.sound(path, RATE), RATE // FPS
    shift = np.zeros(abs(early) * size)
    if early:
        samples = np.r_[samples[len(shift) :], shift] if early > 0 else np.r_[shift, samples]
    blocks = samples[: len(samples) // size * size].reshape(-1, size)
    if len(blocks) < 4 or np.abs(blocks).max() < 1e-4:
        raise ValueError(f"{path} has no voice in it.")
    low, high = _band(blocks, 120, 3200), _band(blocks, 4200, 11000)
    loudest = np.sort(low)[-4:].mean()
    vowels = np.clip(1 + 20 * np.log10(low / loudest + 1e-9) / 30, 0, 1)
    hiss = np.clip(1 + 20 * np.log10(high / loudest + 1e-9) / 40, 0, 1)
    spoken = np.flatnonzero(vowels > 0.25)
    return Voice(vowels, hiss, int(spoken[0]), int(spoken[-1]))


def _opened(pictures, voice):
    """How far a mouth is open: what is dark now and is not dark when the lips are closed."""
    dark = pictures.max(3) < 74
    count = dark.sum((1, 2))
    closed = dark[count <= np.percentile(count, 12)].mean(0) > 0.5
    opened = (dark & ~closed).sum((1, 2)).astype(float)
    spoken = opened[voice.first : voice.last + 1]
    if not len(spoken):
        raise ValueError("The clip ends before the voice begins.")
    opened = np.clip(opened / max(np.percentile(spoken, 92), 1), 0, 1.3)
    size = len(voice.vowels)
    return np.pad(opened[:size], (0, max(0, size - len(opened))), "edge")


def _follow(vowels, opened, first, last):
    """The best correlation of mouth and voice, and by how many pictures the mouth is late."""
    found = []
    for late in range(-4, 7):
        a, b = first + late, last + 1 + late
        if a < 0 or b > len(opened):
            continue
        one, other = vowels[first : last + 1], opened[a:b]
        if one.std() and other.std():
            found.append((float(np.corrcoef(one, other)[0, 1]), -abs(late), late))
    follows, _, late = max(found, default=(0.0, 0, 0))
    return follows, late


def _scaled(picture, size):
    high, wide = (max(4, round(n * size)) for n in picture.shape)
    rows = (np.arange(high) * picture.shape[0] / high).astype(int)
    return picture[rows][:, (np.arange(wide) * picture.shape[1] / wide).astype(int)]


def _likeness(picture, part):
    """How much every place of the picture looks like the part, from -1 to 1, by its corner."""
    part = part - part.mean()
    shape = tuple(n - m + 1 for n, m in zip(picture.shape, part.shape))
    found = np.fft.irfft2(
        np.fft.rfft2(picture) * np.conj(np.fft.rfft2(part, picture.shape)), picture.shape
    )[: shape[0], : shape[1]]

    def total(values):
        sums = np.pad(values.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
        high, wide = part.shape
        return sums[high:, wide:] - sums[:-high, wide:] - sums[high:, :-wide] + sums[:-high, :-wide]

    spread = np.maximum(total(picture**2) - total(picture) ** 2 / part.size, 1)
    return found / np.sqrt(spread * (part**2).sum())


def track(path, box):
    """The box of the mouth in every picture, as (n, 4) parts of 1.

    `box` is right for the first picture. The nose and eyes above it are looked for in
    all others, because a mouth changes its shape and they hardly do.
    """
    wide, high = ffmpeg.video_info(path)[:2]
    tall = round(SMALL * high / wide)
    pictures = ffmpeg.frames(path, SMALL, tall, fps=FPS, gray=True).astype(float)
    if not len(pictures):
        raise ffmpeg.MediaError(f"{path} has no frames.")
    left, top, right, bottom = np.array(box) * (SMALL, tall, SMALL, tall)
    across, down = right - left, bottom - top
    x0, x1 = int(max(0, left - 0.35 * across)), int(min(SMALL, right + 0.35 * across))
    y0, y1 = int(max(0, top - 1.6 * down)), int(min(tall, top + 0.1 * down))
    part = pictures[0, y0:y1, x0:x1]
    still = np.tile(np.array(box, float), (len(pictures), 1))
    if min(part.shape) < 8 or part.std() < 4:
        return still
    parts = [(size, _scaled(part, size)) for size in SIZES]
    parts = [(size, one) for size, one in parts if one.shape[0] < tall and one.shape[1] < SMALL]
    boxes = []
    x, y, size = float(x0), float(y0), 1.0
    for picture in pictures:
        best = (0.45, x, y, size)  # less than this is not the same face: stay
        for each, one in parts:
            like = _likeness(picture, one)
            # A face is near its last place. It is still looked for everywhere, so that one
            # that was hidden or turned away is found again.
            middle = (y1 - y0) * (size - each) / 2, (x1 - x0) * (size - each) / 2
            rows, columns = np.ogrid[: like.shape[0], : like.shape[1]]
            like = like - np.hypot(rows - y - middle[0], columns - x - middle[1]) / SMALL * 0.6
            row, column = np.unravel_index(like.argmax(), like.shape)
            best = max(best, (float(like[row, column]), float(column), float(row), each))
        _, x, y, size = best
        corner = np.array([x + (left - x0) * size, y + (top - y0) * size])
        boxes.append([*corner, *(corner + np.array([across, down]) * size)])
    return np.array(boxes) / (SMALL, tall, SMALL, tall)


def _cut_out(path, boxes, width, height):
    """The part of every picture that lies in its box, all in the same size."""
    wide, high = ffmpeg.video_info(path)[:2]
    full = min(960, round(width / (boxes[0][2] - boxes[0][0])))
    pictures = ffmpeg.frames(path, full, round(full * high / wide), fps=FPS)
    found = []
    for picture, (left, top, right, bottom) in zip(pictures, boxes):
        rows = (top + (bottom - top) * (np.arange(height) + 0.5) / height) * picture.shape[0]
        columns = (left + (right - left) * (np.arange(width) + 0.5) / width) * picture.shape[1]
        rows = rows.astype(int).clip(0, picture.shape[0] - 1)
        found.append(picture[rows][:, columns.astype(int).clip(0, picture.shape[1] - 1)])
    return np.stack(found)


def measure(path, voice, box, height):
    """Compare the mouth in `box` (left, top, right, bottom as parts of 1) with the voice.

    The box belongs to the first picture and follows the face from there.
    """
    pictures = _cut_out(path, track(path, box), WIDTH * 2, height * 2)
    opened = _opened(pictures, voice)
    first, last = voice.first, voice.last
    follows, late = _follow(voice.vowels, opened, first, last)
    before = float(opened[max(0, first - 6) : max(1, first - 1)].max())
    after = float(opened[last + 3 : last + 13].max(initial=0))
    pause = [k for k in range(first + 2, last - 1) if voice.vowels[k] < 0.22]
    shut = float(opened[max(0, pause[0] - 1) : pause[-1] + 3].min()) if pause else float("nan")
    score = follows - 0.06 * abs(late) - 0.5 * max(0, before - 0.12) - 0.5 * max(0, after - 0.12)
    return Mouth(str(path), score, follows, late, before, after, shut, pictures, opened)


def _bars(voice, places):
    bar = np.full((BAR + 4, WIDTH * ROW, 3), 24, np.uint8)
    for column, k in enumerate(places):
        x = column * WIDTH
        for level, a, b, colour in (
            (voice.vowels[k], 6, 40, (215, 215, 215)),
            (voice.hiss[k], 44, 62, (70, 130, 255)),
        ):
            bar[BAR + 2 - int(level * BAR) : BAR + 2, x + a : x + b] = colour
        if k == voice.first:
            bar[:, x : x + 4] = (255, 40, 40)
        if k == voice.last + 1:
            bar[:, x : x + 4] = (40, 230, 70)
    return bar


def write_sheet(target, voice, mouths):
    """All takes under each other: the voice in bars, an orange line for how open a mouth is."""
    height = mouths[0].pictures.shape[1] // 2
    first = max(0, voice.first - BEFORE)
    last = min(len(voice.vowels), voice.last + 1 + AFTER)
    rows = []
    for start in range(first, last, ROW):
        places = range(start, min(last, start + ROW))
        rows.append(_bars(voice, places))
        for mouth in mouths:
            row = np.full((height + 5, WIDTH * ROW, 3), 24, np.uint8)
            for column, k in enumerate(places):
                x = column * WIDTH
                picture = mouth.pictures[min(k, len(mouth.pictures) - 1)]
                row[:height, x : x + WIDTH] = picture[::2, ::2]
                wide = int(min(mouth.opened[k], 1) * (WIDTH - 4))
                row[height : height + 4, x + 2 : x + 2 + wide] = (255, 170, 40)
            rows.append(row)
        rows.append(np.full((10, WIDTH * ROW, 3), 90, np.uint8))
    sheet = np.concatenate(rows)
    ffmpeg.write_image(target, sheet[: len(sheet) // 2 * 2])


def report(target, sound, box, clips, early=0):
    """Write the sheet, and list the takes with the best one first."""
    voice = listen(sound, early)
    wide, high = ffmpeg.video_info(clips[0])[:2]
    left, top, right, bottom = box
    height = max(8, round(WIDTH * (bottom - top) * high / ((right - left) * wide) / 2) * 2)
    mouths = [measure(clip, voice, box, height) for clip in clips]
    mouths.sort(key=lambda mouth: -mouth.score)
    write_sheet(target, voice, mouths)
    return "\n".join(
        f"score {m.score:5.2f}  follows {m.follows:5.2f}  late {m.late:+d}  before {m.before:.2f}  "
        f"after {m.after:.2f}  shut in the pause {m.shut:.2f}  {m.path}"
        for m in mouths
    )
