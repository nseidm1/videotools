"""A square that wanders over a gray picture, filmed in parts that go on from each other."""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

import numpy as np

from videotools import cli, extend, ffmpeg

WIDTH, HEIGHT, FPS = 160, 96, 24


def write(path, first, last, sound=True, offset=0, shade=90):
    """Frames `first` to `last` of the walk, the square `offset` pixels further on."""
    walk = np.full((last - first, HEIGHT, WIDTH, 3), shade, np.uint8)
    for number, frame in zip(range(first, last), walk):
        left = 10 + number // 2 + offset
        frame[30:60, left : left + 30] = 220
    raw = ["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{WIDTH}x{HEIGHT}", "-r", FPS, "-i", "-"]
    length = (last - first) / FPS
    tone = ["-f", "lavfi", "-t", length, "-i", "sine=frequency=300:sample_rate=48000"]
    codec = ["-c:v", "libx264", "-crf", 10, "-pix_fmt", "yuv420p"]
    audio = tone if sound else []
    ffmpeg.run("ffmpeg", "-y", *raw, *audio, *codec, path, stdin=walk.tobytes())


class Extend(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.one, self.two, self.out = (self.folder / f"{n}.mp4" for n in ("one", "two", "out"))
        write(self.one, 0, 72)
        write(self.two, 47, 119)

    def test_parts_become_one_take(self):
        joints = extend.join([self.one, self.two], self.out)
        frames = ffmpeg.frames(self.out, WIDTH, HEIGHT, gray=True)
        self.assertEqual(len(frames), 119)
        for number in (20, 65, 100):
            left = int(np.flatnonzero(frames[number, 45] > 160)[0])
            self.assertLessEqual(abs(left - (10 + number // 2)), 1)
        self.assertEqual(joints[0].second, 3.0)
        self.assertLess(joints[0].jump, 3)
        self.assertAlmostEqual(len(ffmpeg.sound(self.out)) / 16000, 119 / FPS, delta=0.08)

    def test_three_parts_without_sound(self):
        parts = [self.folder / f"{n}.mp4" for n in range(3)]
        for number, part in enumerate(parts):
            write(part, 47 * number, 47 * number + 72, sound=False)
        joints = extend.join(parts, self.out)
        self.assertEqual(len(ffmpeg.frames(self.out, 16, 16)), 166)
        self.assertEqual([round(j.second * FPS) for j in joints], [72, 119])
        self.assertEqual(len(ffmpeg.sound(self.out)), 0)

    def test_a_jump_is_named(self):
        write(self.two, 47, 119, offset=12)
        joints = extend.join([self.one, self.two], self.out, soft=1)
        text, bad = extend.report(joints)
        self.assertEqual(bad, 1)
        self.assertIn("look at it", text)

    def test_parts_that_do_not_fit_are_refused(self):
        write(self.two, 47, 119, shade=130)
        with self.assertRaisesRegex(ValueError, "does not start with"):
            extend.join([self.one, self.two], self.out)
        write(self.two, 47, 119, sound=False)
        with self.assertRaisesRegex(ValueError, "sound"):
            extend.join([self.one, self.two], self.out)
        with self.assertRaisesRegex(ValueError, "two takes"):
            extend.join([self.one], self.out)
        with self.assertRaisesRegex(ValueError, "different file"):
            extend.join([self.one, self.one], self.one)
        with self.assertRaisesRegex(ValueError, "fit into"):
            extend.join([self.one, self.one], self.out, soft=40)
        with self.assertRaisesRegex(ValueError, "longer than"):
            extend.join([self.one, self.one], self.out, overlap=40)
        self.assertFalse(self.out.exists())

    def test_command(self):
        text = io.StringIO()
        with contextlib.redirect_stdout(text):
            code = cli.main(["extend", str(self.out), str(self.one), str(self.two), "--most", "9"])
        self.assertEqual(code, 0)
        self.assertIn("1 joints, 0 that jump", text.getvalue())
