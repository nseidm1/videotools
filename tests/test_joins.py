"""A figure in a room, and the three kinds of cuts that look like a fault."""

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from videotools import cli, ffmpeg, joins, rooms, shots

FPS = 24
LENGTH = 12


def room(seed, size=1.0, figure=80):
    """A wall with a pattern and somebody in front of it."""
    random = np.random.default_rng(seed)
    shape = (joins.HEIGHT, joins.WIDTH, 1)
    wall = 127 + 2 * (rooms._blur(random.uniform(0, 255, shape), 2) - 127)
    wall = np.repeat(wall, 3, -1).astype(np.float32)
    wall[40:, figure : figure + 30] = (200, 60, 40)
    return joins._resized(wall, size).clip(0, 255).astype(np.uint8)


def film(*pictures):
    return np.concatenate([np.repeat(one[None], LENGTH, 0) for one in pictures])


class Joins(unittest.TestCase):
    def faults(self, before, after, kind):
        listed = shots.Shots([("one", LENGTH / FPS), ("two", LENGTH / FPS)])
        found = joins.find(film(before, after), listed, FPS, {LENGTH: kind})
        return [(fault, name) for fault, _, name, _ in found]

    def test_a_fade_over_two_poses_is_a_ghost(self):
        self.assertEqual(self.faults(room(1), room(1, figure=110), "fade"), [("ghost", "two")])

    def test_a_hard_cut_over_two_poses_is_a_hop(self):
        self.assertEqual(self.faults(room(1), room(1, figure=110), "cut"), [("hop", "two")])

    def test_a_slightly_larger_view_is_a_zoom(self):
        self.assertEqual(self.faults(room(1), room(1, 1.12), "cut"), [("zoom", "two")])

    def test_good_cuts_are_left_alone(self):
        for name, after, kind in (
            ("nothing changes", room(1), "fade"),
            ("another place", room(2), "cut"),
            ("another camera", room(1, 1.9), "cut"),
            ("the camera travels", room(1, figure=110), "push"),
        ):
            with self.subTest(name):
                self.assertEqual(self.faults(room(1), after, kind), [])

    def test_somebody_who_moves_anyway_does_not_hop(self):
        steps = [room(1, figure=20 + 16 * k) for k in range(8)]
        listed = shots.Shots([("one", 4 / FPS), ("two", 4 / FPS)])
        self.assertEqual(joins.find(np.stack(steps), listed, FPS), [])

    def test_the_command(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            edit = {"shots": [["one", 0.5], ["two", 0.5]], "windows": {"one": 0, "two": 0}}
            (folder / "edit.json").write_text(json.dumps(edit))
            for after, code in ((room(1, figure=110), 1), (room(1), 0)):
                size = f"{joins.WIDTH}x{joins.HEIGHT}"
                source = ["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", size, "-r", FPS, "-i", "-"]
                output = ["-c:v", "libx264", "-crf", 10, folder / "film.mp4"]
                ffmpeg.run("ffmpeg", "-y", *source, *output, stdin=film(room(1), after).tobytes())
                command = ["joins", str(folder / "film.mp4"), str(folder / "edit.json")]
                self.assertEqual(cli.main(command), code)
