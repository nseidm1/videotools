"""Lays a new version of a picture exactly over the old one, so that a cut between them is not seen.

A picture that was drawn or painted again often comes back a few pixels to the side or a little
larger. The shift is measured in many fields by their edges, fields whose content has changed are
left out, and the others give one even shift and stretch.
"""

from typing import NamedTuple

import numpy as np

from videotools import ffmpeg

COLUMNS, ROWS = 7, 5
SURE = 0.2  # fields that are less alike than this tell nothing
FEWEST = 6  # fields that must agree
FAR = 0.13  # the longest shift that is looked for, as a part of a field


class Fields(NamedTuple):
    """Middle of every field, how far the new picture is off there, in pixels, and how sure."""

    places: np.ndarray
    off: np.ndarray
    sure: np.ndarray


def _edges(picture):
    down, across = np.gradient(picture.astype(float).mean(2))
    return np.hypot(down, across)


def _peak(before, top, after):
    bend = before - 2 * top + after
    return 0.5 * (before - after) / bend if bend else 0.0


def _shift(old, new):
    """Where `new` lies when it is looked for in `old`: x, y in parts of a pixel, and likeness."""
    window = np.hanning(old.shape[0])[:, None] * np.hanning(old.shape[1])
    old, new = ((part - part.mean()) * window for part in (old, new))
    down, across = np.fft.fftfreq(old.shape[0])[:, None], np.fft.fftfreq(old.shape[1])
    soft = np.exp(-2 * (np.pi * 1.1) ** 2 * (across**2 + down**2))
    found = np.fft.ifft2(np.fft.fft2(new) * np.conj(np.fft.fft2(old)) * soft).real
    reach = max(3, round(old.shape[0] * FAR))
    found[reach:-reach] = found[:, reach:-reach] = -np.inf
    row, column = np.unravel_index(found.argmax(), found.shape)
    top = found[row, column]
    beside = [found[row, (column + k) % found.shape[1]] for k in (-1, 1)]
    above = [found[(row + k) % found.shape[0], column] for k in (-1, 1)]
    x = column + (_peak(beside[0], top, beside[1]) if np.isfinite(beside).all() else 0)
    y = row + (_peak(above[0], top, above[1]) if np.isfinite(above).all() else 0)
    x, y = (v - n if v > n / 2 else v for v, n in ((x, found.shape[1]), (y, found.shape[0])))
    return x, y, top / (np.sqrt((old**2).sum() * (new**2).sum()) + 1e-9)


def measure(old, new):
    """Compare two pictures of the same size field by field."""
    if old.shape != new.shape:
        raise ValueError("Both pictures must have the same size.")
    high, wide = old.shape[:2]
    size = round(min(high / 3.6, wide / 6.4)) // 2 * 2
    if size < 24:
        raise ValueError("The pictures are too small to compare.")
    one, other, half = _edges(old), _edges(new), size // 2
    places, off, sure = [], [], []
    for y in np.linspace(half, high - half, ROWS).astype(int):
        for x in np.linspace(half, wide - half, COLUMNS).astype(int):
            field = np.s_[y - half : y + half, x - half : x + half]
            across, down, like = _shift(one[field], other[field])
            places.append((x, y))
            off.append((across, down))
            sure.append(like)
    return Fields(np.array(places, float), np.array(off), np.array(sure))


def fit(fields, tight=1.0):
    """An even shift and stretch, as a (3, 2) matrix for (1, x, y), and which fields agree."""
    known = np.c_[np.ones(len(fields.places)), fields.places]
    agree = fields.sure > max(SURE, np.quantile(fields.sure, 0.3))
    if agree.sum() < FEWEST:
        raise ValueError("The pictures are too different: hardly any part looks the same.")
    for limit in (6, 3.5, 2, 1.25, 1):  # the changed fields fall out step by step
        matrix = np.linalg.lstsq(known[agree], fields.off[agree], rcond=None)[0]
        rest = np.linalg.norm(known @ matrix - fields.off, axis=1)
        closer = (rest < limit * 2 * tight) & (fields.sure > SURE)
        if closer.sum() < FEWEST:
            break
        agree = closer
    return np.linalg.lstsq(known[agree], fields.off[agree], rcond=None)[0], agree


def move(picture, matrix):
    """Draw the picture again without the shift and stretch in `matrix`."""
    high, wide = picture.shape[:2]
    y, x = np.mgrid[0:high, 0:wide].astype(float)
    u = np.clip(x + matrix[0, 0] + matrix[1, 0] * x + matrix[2, 0] * y, 0, wide - 1.001)
    v = np.clip(y + matrix[0, 1] + matrix[1, 1] * x + matrix[2, 1] * y, 0, high - 1.001)
    column, row = u.astype(int), v.astype(int)
    right, low = (u - column)[..., None], (v - row)[..., None]
    source = picture.astype(float)
    above = source[row, column] * (1 - right) + source[row, column + 1] * right
    below = source[row + 1, column] * (1 - right) + source[row + 1, column + 1] * right
    return (above * (1 - low) + below * low).round().clip(0, 255).astype(np.uint8)


def _load(path, wide, high):
    found = ffmpeg.frames(path, wide, high, count=1)
    if not len(found):
        raise ffmpeg.MediaError(f"{path} has no picture.")
    return found[0]


def report(old, new, target=None):
    """Say how far the new picture is off, and write it in place to `target`."""
    wide, high = ffmpeg.video_info(old)[:2]
    before, after = _load(old, wide, high), _load(new, wide, high)
    fields = measure(before, after)
    matrix, agree = fit(fields, tight=max(1.0, wide / 1920))
    off = np.linalg.norm(fields.off[agree], axis=1)
    lines = [
        (
            f"{agree.sum()} of {len(agree)} fields agree. "
            f"Off by {off.mean():.1f} pixels, at most {off.max():.1f}."
        )
    ]
    if target:
        done = move(after, matrix)
        ffmpeg.write_image(target, done)
        left = np.linalg.norm(measure(before, done).off[agree], axis=1)
        lines.append(f"{target}: now off by {left.mean():.1f}, at most {left.max():.1f}.")
    return "\n".join(lines)
