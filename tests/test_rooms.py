"""Two made-up places with somebody moving in front of them, and shots in another light."""

import json
import re
import tempfile
import unittest
from pathlib import Path

import numpy as np

from videotools import cli, ffmpeg, rooms
from videotools.shots import load

FPS = 24
LENGTH = 10


class Places(unittest.TestCase):
    def setUp(self):
        self.random = np.random.default_rng(1)
        self.one, self.two = self.place(1), self.place(2)

    def place(self, seed):
        random = np.random.default_rng(seed)
        wall = rooms._blur(random.uniform(0, 255, (rooms.HEIGHT, rooms.WIDTH, 1)), 2)
        return 60 + (wall - 60) * np.array([1, 0.9, 0.8])

    def shot(self, place, light=0, tint=(0, 0, 0), contrast=1):
        picture = (place - place.mean()) * contrast + place.mean() + light + np.array(tint)
        frames = np.repeat(picture[None], LENGTH, 0)
        left = self.random.integers(90, 150)
        for i, frame in enumerate(frames):
            frame[60:, left + 3 * i : left + 3 * i + 90] = self.random.uniform(0, 255, 3)
        noisy = frames + self.random.normal(0, 1, frames.shape)
        return noisy.clip(0, 255).astype(np.uint8)

    def judge(self, **shots):
        listed = [(name, LENGTH / FPS, False) for name in shots]
        found = rooms.views(np.concatenate(list(shots.values())), listed, FPS)
        return rooms.describe(rooms.judge(found))[1]

    def test_the_same_light_everywhere_is_fine(self):
        shots = {f"a{i}": self.shot(self.one) for i in range(4)}
        shots.update(b1=self.shot(self.two), b2=self.shot(self.two, light=2))
        self.assertEqual(self.judge(**shots), [])

    def test_places_are_told_apart(self):
        order = (self.one, self.two, self.one, self.two)
        listed = [(name, LENGTH / FPS, False) for name in "abcd"]
        found = rooms.views(np.concatenate([self.shot(p) for p in order]), listed, FPS)
        names = [[view.name for view in place] for place in rooms.group(found)]
        self.assertEqual(names, [["a", "c"], ["b", "d"]])

    def test_finds_a_brighter_shot_and_the_jump_back(self):
        a, b, c, d = (self.shot(self.one) for _ in range(4))
        bright = self.shot(self.one, light=9)
        self.assertEqual(self.judge(a=a, b=b, bright=bright, c=c, d=d), ["bright", "c"])

    def test_finds_another_tint(self):
        a, b, c = (self.shot(self.one) for _ in range(3))
        tinted = self.shot(self.one, tint=(8, 0, -8))
        self.assertEqual(self.judge(a=a, b=b, tinted=tinted, c=c), ["tinted", "c"])

    def test_finds_another_contrast(self):
        a, b, c = (self.shot(self.one) for _ in range(3))
        hard = self.shot(self.one, contrast=1.3)
        self.assertIn("hard", self.judge(a=a, b=b, hard=hard, c=c))

    def test_the_repair_brings_the_light_back(self):
        listed = [(name, LENGTH / FPS, False) for name in "ab"]
        frames = np.concatenate([self.shot(self.one), self.shot(self.one, light=8)])
        a, b = rooms.views(frames, listed, FPS)
        filter_ = rooms.repair(a, b)
        self.assertTrue(filter_.startswith("format=gbrp,lutrgb=r='clip(val*"))
        slope, offset = re.search(r"r='clip\(val\*([\d.]+)([+-][\d.]+)", filter_).groups()
        self.assertAlmostEqual(128 * float(slope) + float(offset), 120, delta=1.5)

    def test_a_grid_gives_four_windows(self):
        found = rooms.views(self.shot(self.one), [("all", LENGTH / FPS, True)], FPS)
        self.assertEqual([view.name for view in found], ["all/1", "all/2", "all/3", "all/4"])


class Command(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.video = Path(folder.name) / "film.mp4"
        self.shots = Path(folder.name) / "shots.json"
        random = np.random.default_rng(3)
        wall = rooms._blur(random.uniform(0, 255, (rooms.HEIGHT, rooms.WIDTH, 1)), 2)
        wall = np.repeat(wall, 3, 2)
        light = np.repeat([0, 0, 12, 0], FPS)[:, None, None, None]
        raw = (wall[None] + light).clip(0, 255).astype(np.uint8).tobytes()
        size = f"{rooms.WIDTH}x{rooms.HEIGHT}"
        source = ["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", size, "-r", FPS, "-i", "-"]
        output = ["-crf", 10, "-pix_fmt", "yuv420p", self.video]
        ffmpeg.run("ffmpeg", "-y", *source, *output, stdin=raw)

    def run_with(self, shots):
        self.shots.write_text(json.dumps(shots))
        return cli.main(["rooms", str(self.video), str(self.shots)])

    def test_finds_the_brighter_second(self):
        shots = [{"name": name, "seconds": 1} for name in ("a", "b", "bright", "c")]
        self.assertEqual(self.run_with(shots), 1)
        text, found = rooms.report(self.video, load(self.shots))
        self.assertIn("JUMP after b", text)
        self.assertEqual(found, 2)

    def test_writes_a_sheet(self):
        self.shots.write_text(json.dumps([{"name": n, "seconds": 1} for n in "abcd"]))
        sheet = self.video.with_name("sheet.png")
        command = ["rooms", str(self.video), str(self.shots), "--sheet", str(sheet)]
        self.assertEqual(cli.main(command), 1)
        width, height = ffmpeg.video_info(sheet)[:2]
        self.assertEqual((width, height), (rooms.WIDTH * 4, rooms.HEIGHT))

    def test_shots_that_do_not_fit_the_video_are_an_error(self):
        self.assertEqual(self.run_with([{"name": "a", "seconds": 9}]), 2)
        self.assertEqual(self.run_with([{"name": "a"}]), 2)


if __name__ == "__main__":
    unittest.main()
