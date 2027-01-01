"""Lays a story out as sheets before anything is filmed: one tile per shot.

A tile holds the picture of the shot, or only what happens in it, then the second at which it
starts, how long it lasts and the words that are spoken. The sheets look like those of `timeline`
and go to the same reviewers, so a story can be judged while a change still costs one line.
"""

import textwrap
from pathlib import Path
from typing import NamedTuple

import numpy as np

from videotools import ffmpeg, font

COLUMNS, ROWS = 5, 5
WIDTH, HEIGHT = 380, 214
LINE = 20
LINES = 4
BACKGROUND, CARD = (17, 17, 17), (38, 38, 38)
SECOND, WORDS, ACT = (150, 205, 255), (255, 255, 255), (225, 225, 225)
PACE, BREATH, SHORTEST = 2.6, 0.6, 1.0
CELLS = 4


class Shot(NamedTuple):
    """One shot: when it starts, how long it lasts, its picture, the words, and what happens."""

    start: float
    seconds: float
    picture: str
    words: str
    act: str


def guess(words):
    """How long a shot lasts whose length nobody has chosen yet: as long as its words need."""
    return max(SHORTEST, len(words.split()) / PACE + BREATH)


def parse(text, name="board"):
    """Read a board: a line `seconds or ? | picture or - | words | what happens` for each shot."""
    shots, now = [], 0.0
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        cells = [cell.strip() for cell in line.split("|")]
        if len(cells) != CELLS:
            raise ValueError(f"{name}, line {number}: {len(cells)} cells instead of {CELLS}.")
        length, picture, words, act = cells
        picture = "" if picture == "-" else picture
        if not picture and not act:
            raise ValueError(f"{name}, line {number}: neither a picture nor what happens.")
        try:
            seconds = guess(words) if length == "?" else float(length)
        except ValueError:
            seconds = 0.0
        if not 0 < seconds < float("inf"):
            raise ValueError(f"{name}, line {number}: {length!r} is no length in seconds.")
        shots.append(Shot(now, seconds, picture, words, act))
        now += seconds
    if not shots:
        raise ValueError(f"{name} has no shots.")
    return shots


def _write(area, text, top, color, lines):
    """Write wrapped text and mark with dots what did not fit."""
    wrapped = textwrap.wrap(text, (area.shape[1] - 8) // (font.WIDTH * 2))
    if len(wrapped) > lines:
        wrapped = [*wrapped[: lines - 1], wrapped[lines - 1][:-3] + "..."]
    for index, line in enumerate(wrapped):
        font.draw(area, line, 4, top + index * LINE, color)


def _picture(path):
    wide, high = ffmpeg.video_info(path)[:2]
    scale = min(WIDTH / wide, HEIGHT / high)
    width, height = max(1, round(wide * scale)), max(1, round(high * scale))
    found = ffmpeg.frames(path, width, height, count=1)
    if not len(found):
        raise ffmpeg.MediaError(f"{path} has no picture.")
    return found[0]


def _tile(shot, folder):
    tile = np.full((HEIGHT + (LINES + 1) * LINE + 8, WIDTH - 4, 3), BACKGROUND, np.uint8)
    if shot.picture:
        picture = _picture(folder / shot.picture)[:, : WIDTH - 4]
        top, left = (HEIGHT - len(picture)) // 2, (WIDTH - 4 - picture.shape[1]) // 2
        tile[top : top + len(picture), left : left + picture.shape[1]] = picture
    else:
        tile[:HEIGHT] = CARD
        _write(tile, shot.act, 10, ACT, HEIGHT // LINE - 1)
    font.draw(tile, f"{shot.start:.1f} s, for {shot.seconds:.1f} s", 4, HEIGHT + 6, SECOND)
    _write(tile, shot.words, HEIGHT + 6 + LINE, WORDS, LINES)
    return tile


def write(path, folder):
    """Write sheet-01.jpg and so on, and return the shots and the sheets written."""
    path, folder = Path(path), Path(folder)
    shots = parse(path.read_text(encoding="utf-8"), path.name)
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("sheet-*.jpg"):
        old.unlink()
    written, per_sheet = [], COLUMNS * ROWS
    for first in range(0, len(shots), per_sheet):
        tiles = [_tile(shot, path.parent) for shot in shots[first : first + per_sheet]]
        high, wide = tiles[0].shape[:2]
        rows = -(-len(tiles) // COLUMNS)
        sheet = np.full((rows * high, COLUMNS * WIDTH, 3), BACKGROUND, np.uint8)
        for index, tile in enumerate(tiles):
            row, column = divmod(index, COLUMNS)
            sheet[row * high : (row + 1) * high, column * WIDTH : column * WIDTH + wide] = tile
        target = folder / f"sheet-{first // per_sheet + 1:02d}.jpg"
        ffmpeg.write_image(target, sheet)
        written.append(target)
    return shots, written
