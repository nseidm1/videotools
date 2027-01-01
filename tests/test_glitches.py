"""A noise picture that grows brighter, with one wrong frame and a second of standstill."""

import tempfile
import unittest
from pathlib import Path

import numpy as np

from videotools import ffmpeg, glitches


class GlitchReport(unittest.TestCase):
    def test_flash_and_freeze_get_their_second(self):
        rng = np.random.default_rng(1)
        film = rng.integers(60, 120, (1, 54, 96, 1)) + np.arange(72).reshape(-1, 1, 1, 1)
        film[24] = 250
        film[48:] = film[48]
        film = np.repeat(film, 3, 3).astype(np.uint8)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "film.mkv"
            raw = ["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "96x54", "-r", 24, "-i", "-"]
            ffmpeg.run("ffmpeg", "-y", *raw, "-c:v", "ffv1", path, stdin=film.tobytes())
            text, count = glitches.report(path)
        self.assertEqual(count, 2)
        self.assertRegex(text, r"1\.00   a single frame")
        self.assertRegex(text, r"2\.00 to +2\.96   the picture stands still")
