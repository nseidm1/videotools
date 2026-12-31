"""Puts moments of clips, or single pictures, on one sheet to look at."""

import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from videotools import ffmpeg

STILL = {".bmp", ".jpeg", ".jpg", ".png", ".tif", ".tiff", ".webp"}
GAP = 4  # pixels between two pictures
WIDEST = 10  # pictures in a row, unless the caller says otherwise


def seconds(text):
    """Read "1.5,3-4x5": single seconds, and ranges with a number of moments spread over them."""
    found = []
    for part in text.split(","):
        match = re.fullmatch(r"([\d.]+)(?:-([\d.]+)x(\d+))?", part.strip())
        if not match:
            raise ValueError(f'"{part}" is no moment. Write seconds, 1.5, or a range, 3-4x5.')
        first, last, count = match.groups()
        many = (
            [float(first)] if last is None else np.linspace(float(first), float(last), int(count))
        )
        found += map(float, many)
    return found


def pick(times, count=8, at=None, numbers=None):
    """Numbers of the frames to show from a clip whose frames appear at `times`.

    `at` lists seconds, `numbers` is (first, last), and without them `count` frames
    are spread over the whole clip.
    """
    end = len(times) - 1
    if numbers:
        return list(range(max(0, numbers[0]), min(end, numbers[1]) + 1))
    if at:
        shown = np.searchsorted(times, np.array(at) + 1e-6, side="right") - 1
        return [int(n) for n in shown.clip(0, end)]
    return [int(n) for n in np.linspace(0, end, count).round()]


def _size(path, width, box):
    wide, high = ffmpeg.video_info(path)[:2]
    if box:
        wide, high = wide * (box[2] - box[0]), high * (box[3] - box[1])
    return max(1, round(width * high / wide))


def _still(path):
    return Path(path).suffix.lower() in STILL


def write(target, files, count=8, at=None, numbers=None, box=None, columns=None, width=320):
    """Write the sheet, and return a line for every row that says what is on it.

    Each clip starts a new row. Pictures follow one another. Files may have different
    sizes and shapes: every picture keeps its shape.
    """
    if Path(target).suffix.lower() not in STILL:
        raise ValueError(f"{target} is no picture. The sheet to write comes first, then the files.")
    with ThreadPoolExecutor(8) as pool:
        heights = list(pool.map(lambda path: _size(path, width, box), files))
        times = list(
            pool.map(lambda path: None if _still(path) else ffmpeg.frame_times(path), files)
        )
        jobs, groups = [], []
        for path, height, shown in zip(files, heights, times):
            name = Path(path).name
            if shown is None:
                cells = [(path, height, 0, name)]
            elif len(shown):
                shown = shown - shown[0]
                # A quarter of a frame early, so that rounding cannot skip the frame.
                early = 0.25 * (shown[-1] / (len(shown) - 1) if len(shown) > 1 else 0)
                chosen = pick(shown, count, at, numbers)
                if not chosen:
                    raise ValueError(f"{name} has only {len(shown)} frames.")
                cells = [
                    (path, height, max(0, shown[n] - early), f"{shown[n]:.2f} s (frame {n})")
                    for n in chosen
                ]
            else:
                raise ffmpeg.MediaError(f"{path} has no frames.")
            if shown is None and groups and groups[-1][0] is None:
                groups[-1][1].extend(cells)
            else:
                groups.append((None if shown is None else name, cells))
            jobs += cells
        images = iter(list(pool.map(lambda j: _picture(j[0], width, j[1], j[2], box), jobs)))
    columns = columns or min(WIDEST, max(len(cells) for _, cells in groups))
    high, rows, text = max(heights), [], []
    for name, cells in groups:
        for start in range(0, len(cells), columns):
            part = cells[start : start + columns]
            row = np.zeros((high + GAP, columns * (width + GAP), 3), np.uint8)
            for i, cell in enumerate(part):
                top, left = (high - cell[1]) // 2, i * (width + GAP)
                row[top : top + cell[1], left : left + width] = next(images)
            rows.append(row)
            text.append((f"{name}: " if name else "") + " | ".join(cell[3] for cell in part))
    ffmpeg.write_image(target, np.concatenate(rows)[:-GAP, :-GAP])
    return text


def _picture(path, width, height, start, box):
    found = ffmpeg.frames(path, width, height, start=start, count=1, box=box)
    if not len(found):
        raise ffmpeg.MediaError(f"{path} has no picture at {start:.2f} s.")
    return found[0]
