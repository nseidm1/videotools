"""A drawn mouth under two nostrils that opens a little, and then much too wide."""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

import numpy as np

from tests.test_lips import OPEN, write_mouth
from videotools import cli, ffmpeg, soften

BOX = (0.3, 0.38, 0.7, 0.95)


def heights(path):
    """How many rows of the middle column are dark below the lip, in every picture."""
    return (ffmpeg.frames(path, 128, 96)[:, 38:90, 64].max(2) < soften.DARK).sum(1)


class Soften(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.clip = Path(folder.name) / "wide.mp4"
        self.calm = Path(folder.name) / "calm.mp4"
        opened = OPEN.copy()
        opened[8:13] = 0.2
        write_mouth(self.clip, opened)

    def test_wide_opening_shrinks_and_small_one_stays(self):
        soften.soften(self.clip, BOX, self.calm)
        before, after = heights(self.clip), heights(self.calm)
        self.assertEqual(len(before), len(after))
        self.assertGreater(before[26], 28)
        self.assertLess(after[26], 0.62 * before[26])
        self.assertGreater(after[26], 0.35 * before[26])
        self.assertLessEqual(abs(int(after[10]) - int(before[10])), 1)

    def test_everything_else_stays(self):
        soften.soften(self.clip, BOX, self.calm)
        before, after = (ffmpeg.frames(p, 128, 96).astype(float) for p in (self.clip, self.calm))
        self.assertLess(abs(after[:, :38] - before[:, :38]).mean(), 1)
        self.assertLess(abs((after[:, :38] - before[:, :38]).mean()), 0.6)
        self.assertLess(abs(after[2] - before[2]).mean(), 1)

    def test_nostrils_are_not_the_mouth(self):
        picture = np.full((60, 60, 3), 180, np.uint8)
        picture[10:14, 18:24] = picture[10:14, 36:42] = 20
        picture[30:42, 15:45] = 20
        self.assertEqual(soften.find_gap(picture, (5, 5, 55, 55)), (30, 42, 15, 45))
        self.assertIsNone(soften.find_gap(picture, (5, 45, 55, 58)))

    def test_closed_mouth_and_wrong_size_are_refused(self):
        with self.assertRaises(ValueError):
            soften.soften(self.clip, BOX, self.calm, most=0)
        with self.assertRaises(ValueError):
            soften.soften(self.clip, (0.0, 0.0, 0.2, 0.3), self.calm)

    def test_command(self):
        text = io.StringIO()
        with contextlib.redirect_stdout(text):
            result = cli.main(["soften", str(self.clip), "0.3,0.38,0.7,0.95", str(self.calm)])
        self.assertEqual(result, 0)
        self.assertIn("the widest opening", text.getvalue())
        self.assertTrue(self.calm.exists())


if __name__ == "__main__":
    unittest.main()
