"""A made-up clip whose frames say their own number in brightness, and pictures of odd shapes."""

import tempfile
import unittest
from pathlib import Path

import numpy as np

from videotools import cli, ffmpeg, sheet

LENGTH, FPS, STEP = 40, 24, 6


class Sheets(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.out = self.folder / "sheet.png"
        self.clip = self.folder / "clip.mkv"
        frames = np.zeros((LENGTH, 36, 64, 3), np.uint8)
        frames[:, :, :32] = (np.arange(LENGTH) * STEP)[:, None, None, None]
        source = ["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "64x36", "-r", FPS, "-i", "-"]
        lossless = ["-c:v", "ffv1", "-pix_fmt", "bgr0"]
        ffmpeg.run("ffmpeg", *source, *lossless, self.clip, stdin=frames.tobytes())

    def cells(self, columns, rows, width=64, height=36):
        high, wide = (
            rows * (height + sheet.GAP) - sheet.GAP,
            columns * (width + sheet.GAP) - sheet.GAP,
        )
        self.assertEqual(ffmpeg.video_info(self.out)[:2], (wide, high))
        found = ffmpeg.frames(self.out, wide, high)[0]
        tops, lefts = (
            np.arange(n) * (s + sheet.GAP) for n, s in ((rows, height), (columns, width))
        )
        return [found[t + height // 2, x + width // 4].mean() / STEP for t in tops for x in lefts]

    def test_shows_exactly_the_frames_asked_for(self):
        sheet.write(self.out, [self.clip], numbers=(17, 21), width=64)
        np.testing.assert_allclose(self.cells(5, 1), range(17, 22), atol=0.4)

    def test_a_second_shows_the_frame_that_is_on_screen(self):
        # Frame 12 appears at 0.5 s and stays until 0.5417 s.
        sheet.write(self.out, [self.clip], at=[0.5, 0.53, 0.55], width=64)
        np.testing.assert_allclose(self.cells(3, 1), [12, 12, 13], atol=0.4)

    def test_spreads_over_the_whole_clip_and_starts_a_row_for_each(self):
        text = sheet.write(self.out, [self.clip, self.clip], count=3, columns=2, width=64)
        np.testing.assert_allclose(self.cells(2, 4), [0, 20, 39, 0] * 2, atol=0.6)
        self.assertEqual(len(text), 4)
        self.assertIn("clip.mkv: 1.62 s (frame 39)", text)

    def test_pictures_keep_their_shape(self):
        tall, wide = self.folder / "tall.png", self.folder / "wide.png"
        ffmpeg.write_image(tall, np.full((40, 20, 3), 240, np.uint8))
        ffmpeg.write_image(wide, np.full((20, 40, 3), 240, np.uint8))
        text = sheet.write(self.out, [tall, wide], width=20)
        found = ffmpeg.frames(self.out, 44, 40)[0]
        self.assertEqual(text, ["tall.png | wide.png"])
        self.assertGreater(found[2, 10].mean(), 200)
        self.assertLess(found[2, 34].mean(), 20)
        self.assertGreater(found[20, 34].mean(), 200)

    def test_a_box_shows_only_that_part(self):
        sheet.write(self.out, [self.clip], numbers=(39, 39), box=(0.5, 0, 1, 1), width=64)
        self.assertLess(self.cells(1, 1, height=72)[0], 1)

    def test_reads_moments(self):
        self.assertEqual(sheet.seconds("1.5,3-4x3"), [1.5, 3, 3.5, 4])
        with self.assertRaises(ValueError):
            sheet.seconds("soon")

    def test_command_and_its_mistakes(self):
        good = ["sheet", str(self.out), str(self.clip), "--at", "0-1x4", "--columns", "2"]
        self.assertEqual(cli.main(good), 0)
        self.assertEqual(cli.main(["compare", str(self.out), str(self.clip), "--count", "2"]), 0)
        # The sheet was forgotten: a clip must never be written over.
        self.assertEqual(cli.main(["sheet", str(self.clip), str(self.clip)]), 2)
        self.assertEqual(cli.main(["sheet", str(self.out), str(self.clip), "--frames", "90-95"]), 2)


if __name__ == "__main__":
    unittest.main()
