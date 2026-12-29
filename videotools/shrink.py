"""Fits a video under a file size with a two-pass encode."""

import os
import tempfile
from pathlib import Path

from videotools import ffmpeg

AUDIO = 128


def bitrate(size_mib, seconds):
    """Video bitrate in kbit/s that leaves room for the sound and the container."""
    rate = int(size_mib * 8388.608 / seconds * 0.98 - AUDIO)
    if rate < 100:
        raise ValueError(f"{size_mib} MiB is too small for {seconds:.0f} s of video.")
    return rate


def write(source, target, size_mib, height=None):
    """Encode `source` to `target` and return the size reached, in MiB."""
    if Path(source).resolve() == Path(target).resolve():
        raise ValueError("The output must be a different file from the input.")
    rate = bitrate(size_mib, ffmpeg.duration(source))
    scale = [f"scale=-2:{height}:flags=lanczos"] if height else []
    video = ["-vf", ",".join([*scale, "format=yuv420p"]), "-c:v", "libx264", "-b:v", f"{rate}k"]
    with tempfile.TemporaryDirectory() as folder:
        log = ["-passlogfile", os.path.join(folder, "pass")]
        ffmpeg.run("ffmpeg", "-y", "-i", source, *video, "-pass", 1, *log, "-an", "-f", "null", "-")
        limits = ["-maxrate", f"{rate * 2}k", "-bufsize", f"{rate * 4}k"]
        audio = ["-c:a", "aac", "-b:a", f"{AUDIO}k", "-movflags", "+faststart"]
        ffmpeg.run(
            "ffmpeg", "-y", "-i", source, *video, *limits, "-pass", 2, *log, *audio, target
        )
    return Path(target).stat().st_size / 2**20
