"""Two cuts of a small film, and what is different between them."""

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from videotools import changes, cli, ffmpeg, shots

FPS = 24
NAMES = "abcd"


def shot(seed, count=48):
    """A pattern in which each frame is a little different, so that a shift would show."""
    random = np.random.default_rng(seed)
    wall = np.repeat(np.repeat(random.integers(40, 200, (9, 16, 3)), 10, 0), 10, 1)
    frames = np.repeat(wall[None], count, 0).astype(np.uint8)
    for k, frame in enumerate(frames):
        frame[:, (3 * k) % 150 : (3 * k) % 150 + 10] = 255
    return frames


def listed(parts):
    return shots.Shots([(name, len(frames) / FPS) for name, frames in parts.items()])


def find(old, new):
    joined = [np.concatenate(list(parts.values())) for parts in (old, new)]
    return changes.find(joined[0], listed(old), joined[1], listed(new), FPS)


class Find(unittest.TestCase):
    def setUp(self):
        self.old = {name: shot(seed) for seed, name in enumerate(NAMES)}

    def test_the_same_film(self):
        self.assertEqual(find(self.old, self.old), [])

    def test_another_take(self):
        self.assertEqual(find(self.old, {**self.old, "b": shot(9)}), [(48, 96, 48, 96)])

    def test_a_longer_shot_does_not_count_what_follows(self):
        self.assertEqual(find(self.old, {**self.old, "b": shot(1, 60)}), [(96, 108, 96, 96)])

    def test_a_new_shot_and_one_taken_out(self):
        new = {"a": self.old["a"], "x": shot(9), **self.old}
        self.assertEqual(find(self.old, new), [(48, 96, 48, 48)])
        self.assertEqual(find(new, self.old), [(48, 48, 48, 96)])

    def test_changes_close_together_are_one(self):
        changed = self.old["b"].copy()
        changed[2:4] = changed[10:12] = 0
        self.assertEqual(find(self.old, {**self.old, "b": changed}), [(50, 60, 50, 60)])


class Write(unittest.TestCase):
    def test_the_command(self):
        old = {name: shot(seed) for seed, name in enumerate(NAMES)}
        new = {**old, "b": shot(9, 60)}
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            command = ["changes"]
            for which, parts in (("old", old), ("new", new)):
                film, edit = folder / f"{which}.mp4", folder / f"{which}.json"
                source = ["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "160x90", "-r", FPS]
                output = ["-i", "-", "-c:v", "libx264", "-crf", 0, film]
                stream = np.concatenate(list(parts.values())).tobytes()
                ffmpeg.run("ffmpeg", "-y", *source, *output, stdin=stream)
                edit.write_text(json.dumps([[one.name, one.seconds] for one in listed(parts)]))
                command += [str(film), str(edit)]
            output = folder / "changes.mp4"
            self.assertEqual(cli.main([*command, str(output)]), 0)
            width, height, fps = ffmpeg.video_info(output)
            self.assertEqual((width, height, fps), (1920, 540 + changes.BAR, FPS))
            # The new shot has 60 frames, and half a second is shown on both sides of it.
            self.assertEqual(len(ffmpeg.frames(output, 32, 18)), 60 + 24)

            same = folder / "same.mp4"
            self.assertEqual(cli.main(["changes", *command[1:3], *command[1:3], str(same)]), 0)
            self.assertFalse(same.exists())
