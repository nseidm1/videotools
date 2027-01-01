"""Thin wrappers around ffmpeg and ffprobe: frames and sound in, numpy arrays out."""

import subprocess
from fractions import Fraction

import numpy as np


class MediaError(RuntimeError):
    """ffmpeg or ffprobe is missing, or could not read or write a file."""


def run(tool, *args, stdin=None):
    """Run ffmpeg or ffprobe and return its standard output as bytes."""
    options = ["-nostdin"] if tool == "ffmpeg" and stdin is None else []
    command = [tool, *options, "-v", "error", *map(str, args)]
    try:
        done = subprocess.run(command, input=stdin, capture_output=True, check=False)
    except FileNotFoundError:
        raise MediaError(f"{tool} was not found. Install ffmpeg and try again.") from None
    if done.returncode:
        message = done.stderr.decode(errors="replace").strip()
        raise MediaError(f"{tool} failed: {message[-500:]}")
    return done.stdout


def duration(path):
    """Length of a media file in seconds."""
    return float(run("ffprobe", "-show_entries", "format=duration", "-of", "csv=p=0", path))


def _streams(path, kind, entries):
    options = ["-select_streams", kind, "-show_entries", f"stream={entries}", "-of", "csv=p=0"]
    lines = run("ffprobe", *options, path).decode().split()
    return lines[0].strip(",").split(",") if lines else None


def video_info(path):
    """Width, height and frame rate of the first video stream."""
    found = _streams(path, "v:0", "width,height,r_frame_rate")
    if not found:
        raise MediaError(f"{path} has no video stream.")
    return int(found[0]), int(found[1]), float(Fraction(found[2]))


def color_space(path):
    """The color matrix that the first video stream names, or "unknown"."""
    return (_streams(path, "v:0", "color_space") or ["unknown"])[0]


def _crop(box):
    left, top, right, bottom = box
    if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
        raise ValueError("A box is left,top,right,bottom, as parts of the picture from 0 to 1.")
    return f"crop=iw*{right - left:.4f}:ih*{bottom - top:.4f}:iw*{left:.4f}:ih*{top:.4f}"


def frames(path, width, height, fps=None, start=0.0, count=None, gray=False, box=None):
    """Decode frames into an array of shape (n, height, width) or (n, height, width, 3).

    `box` cuts out a part first: left, top, right, bottom, each from 0 to 1.
    """
    # round=up picks the frame that is on screen at each moment, not the nearest one.
    chain = ([f"fps={fps}:round=up"] if fps else []) + ([_crop(box)] if box else [])
    # Without exact rounding, ffmpeg turns most clips into RGB about two levels too dark.
    chain += [f"scale={width}:{height}:flags=area+accurate_rnd+full_chroma_int"]
    seek = ["-ss", f"{start:.3f}"] if start else []
    limit = ["-frames:v", count] if count else []
    pixels = "gray" if gray else "rgb24"
    output = ["-vf", ",".join(chain), *limit, "-pix_fmt", pixels, "-f", "rawvideo", "-"]
    raw = run("ffmpeg", *seek, "-i", path, *output)
    shape = (-1, height, width) if gray else (-1, height, width, 3)
    return np.frombuffer(raw, np.uint8).reshape(shape)


def frame_times(path):
    """The second at which each frame of the first video stream is shown, in order."""
    options = ["-select_streams", "v:0", "-show_entries", "packet=pts_time", "-of", "csv=p=0"]
    found = (line.strip(",") for line in run("ffprobe", *options, path).decode().split())
    return np.array(sorted(float(time) for time in found if time and time != "N/A"))


def sound(path, rate=16000, channels=1, start=0.0, length=None):
    """Decode the sound to samples between -1 and 1. Empty when there is no sound.

    One channel comes back as (n,), more as (n, channels).
    """
    shape = (-1,) if channels == 1 else (-1, channels)
    if not _streams(path, "a:0", "codec_name"):
        return np.zeros(0).reshape(shape)
    part = (["-ss", start] if start else []) + (["-t", length] if length else [])
    raw = run("ffmpeg", *part, "-i", path, "-vn", "-ac", channels, "-ar", rate, "-f", "s16le", "-")
    return np.frombuffer(raw, np.int16).reshape(shape) / 32768


def write_image(path, picture):
    """Write an RGB array to a .jpg or .png file."""
    height, width = picture.shape[:2]
    source = ["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{width}x{height}", "-i", "-"]
    run("ffmpeg", "-y", *source, "-frames:v", 1, "-q:v", 2, path, stdin=picture.tobytes())
