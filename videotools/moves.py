"""Turns the hard cuts of a film that plays in four windows into moves of a camera.

The windows hang on a wall, two above two. From one face to the next the camera glides over the
wall, and it zooms out to all four and back into one. A cut inside one window becomes a short fade.
Nothing changes its place in time, so the sound stays as it is.
"""

import hashlib
import json
import os
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import NamedTuple

import numpy as np

from videotools import ffmpeg, shots

GLIDE, ZOOM, PUSH, FADE = 14, 18, 14, 6  # frames
ALL = "all"  # instead of a window: the shot shows all four
BACK = 0.12  # how far the camera steps back while it glides
GAP = 2  # pixels between a window and its edge in the picture of four windows
EDGE = (21, 23, 26)
SHUTTER = 0.5  # part of a frame in which the picture is blurred by the move
STEP = 3  # pixels between two moments of the blur, few enough to show no stripes


class Move(NamedTuple):
    """What happens at the cut before frame `cut`, with `half` frames on each side of it."""

    kind: str
    cut: int
    half: int
    before: object = None
    after: object = None


class View(NamedTuple):
    """What the camera sees: its middle on the wall and its width, in windows."""

    x: float
    y: float
    size: float


def _ease(t):
    t = min(max(t, 0.0), 1.0)
    return t * t * (3 - 2 * t)


def _middle(window):
    return window % 2 + 0.5, window // 2 + 0.5


def plan(listed, windows, wanted, fps):
    """One move for every cut.

    `windows` is {shot: 0 to 3}, or "all" for a clip that shows all four. `wanted` is
    {shot: "cut"} to leave the cut before a shot alone, or {shot: [x, y, width]} when it shows
    this part of the shot before it, from 0 to 1.
    """
    listed = list(listed)
    names = {shot.name for shot in listed}
    for name in [*windows, *wanted]:
        if name not in names:
            raise ValueError(f"There is no shot {name}.")
    if any(window != ALL and window not in range(4) for window in windows.values()):
        raise ValueError('A window is 0, 1, 2 or 3, two above and two below, or "all".')
    moves, at = [], 0.0
    for before, after in zip(listed, listed[1:]):
        at += before.seconds
        one, two = (ALL if shot.grid else windows.get(shot.name) for shot in (before, after))
        special = wanted.get(after.name)
        if special == "cut" or one == two == ALL:
            continue
        if special:
            kind, count, one, two = "push", PUSH, None, tuple(special)
        elif one == ALL and two is not None:
            kind, count, one = "in", ZOOM, None
        elif two == ALL and one is not None:
            kind, count, two = "out", ZOOM, None
        elif None in (one, two) or one == two:
            kind, count = "fade", FADE
        else:
            kind, count = "glide", GLIDE
        # Every shot keeps a third of its time to itself.
        short = min(before.seconds, after.seconds) * fps / 3
        moves.append(Move(kind, round(at * fps), max(1, min(count // 2, int(short))), one, two))
    return moves


def view(move, t):
    """Where the camera is at `t`, from 0 to 1."""
    eased = _ease(t)
    if move.kind == "glide":
        (x, y), (to_x, to_y) = _middle(move.before), _middle(move.after)
        size = 1 + BACK * np.sin(np.pi * eased) ** 2
        # It never looks over the edge of the wall.
        x = min(max(x + (to_x - x) * eased, size / 2), 2 - size / 2)
        y = min(max(y + (to_y - y) * eased, size / 2), 2 - size / 2)
        return View(x, y, size)
    if move.kind == "in":
        eased = 1 - eased
    x, y = _middle(move.before if move.kind == "out" else move.after)
    return View(x + (1 - x) * eased, y + (1 - y) * eased, 1 + eased)


def _sample(picture, x, y):
    """The picture at columns `x` and rows `y`, between its pixels too."""
    height, width = picture.shape[:2]
    x, y = np.clip(x, 0, width - 1), np.clip(y, 0, height - 1)
    left, top = np.minimum(x.astype(int), width - 2), np.minimum(y.astype(int), height - 2)
    right = (x - left).astype(np.float32)[:, None]
    low = (y - top).astype(np.float32)[:, None, None]
    first = top[0]
    part = picture[first : top[-1] + 2, left[0] : left[-1] + 2].astype(np.float32)
    left, top = left - left[0], top - first
    part = part[:, left] * (1 - right) + part[:, left + 1] * right
    return part[top] * (1 - low) + part[top + 1] * low


def _places(middle, size, count, window, gap):
    """The pixels of a row or column that show a window, and where in the window each one is."""
    at = middle + ((np.arange(count) + 0.5) / count - 0.5) * size - window
    seen = np.flatnonzero((at > gap) & (at < 1 - gap))
    return seen, (at[seen] - gap) / (1 - 2 * gap)


def draw(camera, wall, gap, shape):
    """What the camera sees. `wall` has for each window [(picture, weight), ...]."""
    height, width = shape
    seen = np.empty((height, width, 3), np.float32)
    seen[:] = EDGE
    for window, pictures in enumerate(wall):
        columns, x = _places(camera.x, camera.size, width, window % 2, gap * GAP * 2 / width)
        rows, y = _places(camera.y, camera.size, height, window // 2, gap * GAP * 2 / height)
        if not len(columns) or not len(rows):
            continue
        seen[rows[0] : rows[-1] + 1, columns[0] : columns[-1] + 1] = sum(
            weight * _sample(picture, x * picture.shape[1] - 0.5, y * picture.shape[0] - 0.5)
            for picture, weight in pictures
            if weight > 0
        )
    return seen


def tiles(picture):
    """The four windows of a picture that shows all of them, without their edges."""
    height, width = (size // 2 for size in picture.shape[:2])
    return [
        picture[y + GAP : y + height - GAP, x + GAP : x + width - GAP]
        for y in (0, height)
        for x in (0, width)
    ]


def _blurred(move, t, width, render):
    """The mean of a few moments while the shutter is open, more of them in a fast move."""
    opened = SHUTTER / (2 * move.half)
    one, two = view(move, t - opened / 2), view(move, t + opened / 2)
    way = max(abs(one.x - two.x), abs(one.y - two.y), abs(one.size - two.size))
    count = int(np.clip(way * width / STEP, 1, 64))
    moments = t + opened * ((np.arange(count) + 0.5) / count - 0.5)
    return sum(render(moment) for moment in moments) / count


def _push(before, after, part, t):
    """Into the part of the old picture that the new one shows."""
    height, width = before.shape[:2]
    x, y, size = part
    eased = _ease(t)
    scale = 1 + (size - 1) * eased
    columns = x * eased + (np.arange(width) + 0.5) / width * scale
    rows = y * eased + (np.arange(height) + 0.5) / height * scale
    old = _sample(before, columns * width - 0.5, rows * height - 0.5)
    inside_x, inside_y = (columns - x) / size, (rows - y) / size
    new = _sample(after, inside_x * width - 0.5, inside_y * height - 0.5)
    # The edge of the new picture is soft while the old one is still seen around it.
    full = 20 * max(0, eased - 0.95)
    across = np.clip(np.minimum(inside_x, 1 - inside_x) / 0.12 + full, 0, 1)
    down = np.clip(np.minimum(inside_y, 1 - inside_y) / 0.12 + full, 0, 1)
    weight = (down[:, None] * across)[..., None] * _ease((t - 0.35) / 0.3)
    return old * (1 - weight) + new * weight


def frame(move, t, before, after, wall):
    """One picture of a move. `wall` is what was last seen in each window."""
    shape = before.shape[:2]
    if move.kind == "fade":
        seen = before + (after.astype(np.float32) - before) * _ease(t)
    elif move.kind == "push":
        seen = _push(before, after, move.after, t)
    else:
        mixed = _ease((t - 0.2) / 0.6)
        if move.kind == "glide":
            wall = [[(picture, 1)] for picture in wall]
            wall[move.before], wall[move.after] = [(before, 1)], [(after, 1)]
        elif move.kind == "in":
            wall = [[(picture, 1)] for picture in tiles(before)]
            wall[move.after] = [(wall[move.after][0][0], 1 - mixed), (after, mixed)]
        else:
            wall = [[(picture, 1)] for picture in tiles(after)]
            wall[move.before] = [(before, 1 - mixed), (wall[move.before][0][0], mixed)]

        def render(moment):
            camera = view(move, moment)
            gap = np.sin(np.pi * _ease(moment)) if move.kind == "glide" else camera.size - 1
            return draw(camera, wall, gap, shape)

        seen = _blurred(move, t, shape[1], render)
    return (seen + 0.5).clip(0, 255).astype(np.uint8)


def _remember(wall, picture, shot, windows):
    """What hangs in each window after a shot."""
    if shot.grid or windows.get(shot.name) == ALL:
        return tiles(picture)
    wall = list(wall or [np.full((2, 2, 3), EDGE, np.uint8)] * 4)
    if shot.name in windows:
        wall[windows[shot.name]] = picture
    return wall


class Kept:
    """Moves that were drawn before, in a folder, without any loss.

    The name of a file is a fingerprint of everything its pictures depend on: the pictures before
    and after the cut, the windows on the wall, the move and this program. So nothing old is ever
    shown by mistake, and the folder may be emptied at any time.
    """

    def __init__(self, folder):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.program = Path(__file__).read_bytes()
        self.used = 0

    def file(self, move, pictures, wall):
        """Where the pictures of this move are, or would be."""
        name = hashlib.sha256(self.program)
        name.update(repr((move.kind, move.half, move.before, move.after)).encode())
        for picture in [*pictures, *(wall if move.kind == "glide" else ())]:
            name.update(repr(picture.shape).encode())
            name.update(np.ascontiguousarray(picture))
        return self.folder / f"move-{name.hexdigest()[:32]}.mkv"

    def load(self, file, count, shape):
        """The pictures, or None when they are not there or not complete."""
        if not file.exists():
            return None
        try:
            raw = ffmpeg.run("ffmpeg", "-i", file, "-f", "rawvideo", "-pix_fmt", "rgb24", "-")
        except ffmpeg.MediaError:
            return None
        if len(raw) != count * int(np.prod(shape)):
            return None
        self.used += 1
        return list(np.frombuffer(raw, np.uint8).reshape(count, *shape))

    def save(self, file, pictures):
        """Keep the pictures. The file gets its name when it is complete."""
        height, width = pictures[0].shape[:2]
        source = ["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{width}x{height}", "-i", "-"]
        coder = ["-c:v", "libx264rgb", "-preset", "ultrafast", "-qp", 0]
        with tempfile.TemporaryDirectory(dir=self.folder) as folder:
            new = Path(folder) / "new.mkv"
            stream = b"".join(picture.tobytes() for picture in pictures)
            ffmpeg.run("ffmpeg", "-y", *source, *coder, new, stdin=stream)
            new.replace(file)


def apply(pictures, moves, listed, windows, fps, keep=None):
    """The same number of pictures, with the moves in them. `keep` is a `Kept` or None."""
    starts = {round(start * fps): shot for shot, start in zip(listed, listed.starts)}
    wall, shot, last, kept = None, None, None, []
    waiting = iter(moves)
    move = next(waiting, None)
    with ThreadPoolExecutor(min(16, os.cpu_count() or 1)) as pool:
        for i, picture in enumerate(pictures):
            if i in starts:
                if shot is not None:
                    wall = _remember(wall, last, shot, windows)
                shot = starts[i]
            last = picture
            if move is None or i < move.cut - move.half:
                yield picture
                continue
            kept.append(picture)
            count = 2 * move.half
            if len(kept) < count:
                continue
            # Over the cut each shot holds its last or first picture.
            file = keep.file(move, kept, wall) if keep else None
            drawn = keep.load(file, count, picture.shape) if keep else None
            if drawn:
                yield from drawn
                move, kept = next(waiting, None), []
                continue
            old, new = kept[move.half - 1], kept[move.half]
            jobs = [
                pool.submit(
                    frame,
                    move,
                    (k + 0.5) / count,
                    one if k < move.half else old,
                    new if k < move.half else one,
                    wall,
                )
                for k, one in enumerate(kept)
            ]
            drawn = [job.result() for job in jobs]
            if keep:
                keep.save(file, drawn)
            yield from drawn
            move, kept = next(waiting, None), []
    yield from kept


def _read(video, width, height):
    """The frames of a video one after the other, because a film does not fit into memory."""
    command = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(video)]
    if height >= 720 and ffmpeg.color_space(video) == "unknown":
        # A player shows a large picture that does not name its colors as BT.709.
        command += ["-vf", "scale=in_color_matrix=bt709"]
    command += ["-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    size = width * height * 3
    with subprocess.Popen(command, stdout=subprocess.PIPE, bufsize=size) as process:
        while len(raw := process.stdout.read(size)) == size:
            yield np.frombuffer(raw, np.uint8).reshape(height, width, 3)


def write(video, edit, output, keep=None):
    """Write `video` with a move at every cut, and return the moves.

    With a `Kept` in `keep`, moves that were drawn before are not drawn again.
    """
    if Path(video).resolve() == Path(output).resolve():
        raise ValueError("The output must be a different file from the input.")
    listed = shots.load(edit)
    with open(edit, encoding="utf-8") as file:
        found = json.load(file)
    windows = found.get("windows") if isinstance(found, dict) else None
    if not windows:
        raise ValueError(f'{edit} has no "windows": {{"shot": 0 to 3}}.')
    width, height, fps = ffmpeg.video_info(video)
    moves = plan(listed, windows, found.get("moves", {}), fps)
    command = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24"]
    command += ["-s", f"{width}x{height}", "-r", str(fps), "-i", "-", "-i", str(video)]
    command += ["-map", "0:v", "-map", "1:a?", "-c:a", "copy"]
    command += ["-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"]
    command += ["-c:v", "libx264", "-crf", "12", "-preset", "fast", "-color_range", "tv"]
    command += ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]
    command += ["-movflags", "+faststart", str(output)]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as process:
        for picture in apply(_read(video, width, height), moves, listed, windows, fps, keep):
            process.stdin.write(picture.tobytes())
        process.stdin.close()
        if process.wait():
            raise ffmpeg.MediaError(f"ffmpeg could not write {output}.")
    return moves
