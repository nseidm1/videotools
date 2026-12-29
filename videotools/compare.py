"""Puts several clips on one sheet, a row each, spread evenly over each clip's own length."""

import numpy as np

from videotools import ffmpeg


def write(target, clips, count=8, width=320, height=180):
    """Write one sheet with `count` frames from every clip."""
    rows = []
    for clip in clips:
        length = ffmpeg.duration(clip)
        step = 1 / ffmpeg.video_info(clip)[2]
        moments = np.linspace(0, max(0, length - 2 * step), count)
        found = [ffmpeg.frames(clip, width, height, start=t, count=1) for t in moments]
        blank = np.zeros((1, height, width, 3), np.uint8)
        rows.append(np.concatenate([(f if len(f) else blank)[0] for f in found], axis=1))
    ffmpeg.write_image(target, np.concatenate(rows, axis=0))
