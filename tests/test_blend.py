"""A dark shot that turns into a light one."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from videotools import blend, cli, ffmpeg


class Blend(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.dark, self.light = (self.folder / name for name in ("dark.mp4", "light.mp4"))
        for path, color in ((self.dark, "0x202020"), (self.light, "0xd0d0d0")):
            source = f"color={color}:s=64x48:r=24:d=1"
            ffmpeg.run("ffmpeg", "-f", "lavfi", "-i", source, "-pix_fmt", "yuv420p", path)

    def levels(self, path):
        return ffmpeg.frames(path, 64, 48, gray=True).reshape(24, -1).mean(1)

    def test_the_new_shot_grows_out_of_the_old_one(self):
        for second in (None, 0.9):  # the old shot is over, or has only two pictures left
            target = blend.blend(self.dark, self.light, self.folder / "out.mp4", second, 8)
            found = self.levels(target)
            self.assertLess(found[0], 90)
            self.assertTrue((np.diff(found[:9]) > 0).all(), found[:9])
            self.assertLess(abs(found[8:] - self.levels(self.light)[8:]).max(), 2)

    def test_what_cannot_be_done_is_refused(self):
        pictures = np.zeros((4, 2, 2, 3), np.uint8)
        for count in (0, 5):
            with self.assertRaises(ValueError):
                blend.mix(np.zeros((count, 2, 2, 3), np.uint8), pictures)

    def test_an_edit_list_names_its_changes(self):
        edit = self.folder / "edit.json"
        edit.write_text(json.dumps({"shots": [], "blends": {"home": 12}}), encoding="utf-8")
        self.assertEqual(blend.load(edit), {"home": 12})
        edit.write_text("[]", encoding="utf-8")
        self.assertEqual(blend.load(edit), {})
        self.assertEqual(blend.load("board-1.txt"), {})

    def test_command(self):
        target = self.folder / "out.mp4"
        with contextlib.redirect_stdout(io.StringIO()):
            code = cli.main(
                ["blend", str(self.dark), str(self.light), str(target), "--frames", "6"]
            )
        self.assertEqual(code, 0)
        self.assertEqual(len(self.levels(target)), 24)


if __name__ == "__main__":
    unittest.main()
