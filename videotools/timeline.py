"""Turns a video into sheets that show its timing: frame, second, loudness and spoken words."""

import json
from pathlib import Path

import numpy as np

from videotools import ffmpeg, font, silence

COLUMNS, ROWS = 5, 5
LABEL = 48
BACKGROUND = (17, 17, 17)
SOUND, QUIET, SECOND = (240, 190, 60), (100, 100, 100), (150, 205, 255)


def load_words(path):
    """Read word times: a JSON list of {"start": seconds, "word": text}."""
    entries = json.loads(Path(path).read_text(encoding="utf-8"))
    return [(float(entry["start"]), str(entry["word"])) for entry in entries]


def _tile(frame, second, level, words, quiet):
    height, width = frame.shape[:2]
    tile = np.full((height + LABEL, width, 3), BACKGROUND, np.uint8)
    tile[:height] = frame
    bar = int(np.clip((level + 60) / 60, 0, 1) * (width - 8))
    tile[height + 6 : height + 16, 4 : 4 + bar] = SOUND if level >= quiet else QUIET
    stamp = f"{second:.2f}"
    font.draw(tile, stamp, 4, height + 24, SECOND)
    font.draw(tile, " ".join(words), 4 + (len(stamp) + 1) * font.WIDTH * 2, height + 24)
    return tile


def write(path, folder, fps=4.0, width=380, words=(), quiet=-40.0):
    """Write sheet-01.jpg and so on, plus silences.txt, and return the paths written."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    source_width, source_height, _ = ffmpeg.video_info(path)
    height = round(width * source_height / source_width / 2) * 2
    levels, step = silence.loudness(path), silence.STEP
    per_sheet = COLUMNS * ROWS
    total = max(1, int(ffmpeg.duration(path) * fps))
    written = []
    for first in range(0, total, per_sheet):
        count = min(per_sheet, total - first)
        batch = ffmpeg.frames(path, width, height, fps, start=first / fps, count=count)
        rows = -(-len(batch) // COLUMNS)
        sheet = np.full((rows * (height + LABEL), COLUMNS * width, 3), BACKGROUND, np.uint8)
        for index, frame in enumerate(batch):
            begin = (first + index) / fps
            end = begin + 1 / fps
            heard = levels[int(begin / step) : max(int(begin / step) + 1, int(end / step))]
            level = heard.max() if len(heard) else -120.0
            spoken = [word for start, word in words if begin <= start < end]
            row, column = divmod(index, COLUMNS)
            top, left = row * (height + LABEL), column * width
            tile = _tile(frame, begin, level, spoken, quiet)
            sheet[top : top + height + LABEL, left : left + width] = tile
        target = folder / f"sheet-{first // per_sheet + 1:02d}.jpg"
        ffmpeg.write_image(target, sheet)
        written.append(target)
    notes = folder / "silences.txt"
    notes.write_text(silence.report(path, quiet) + "\n", encoding="utf-8")
    return [*written, notes]
