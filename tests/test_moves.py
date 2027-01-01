"""Four plain windows, and a camera that must arrive exactly where the next shot begins."""

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from videotools import cli, ffmpeg, moves, shots

FPS = 24
COLORS = np.array([(200, 40, 40), (40, 200, 40), (40, 40, 200), (200, 200, 40)], np.uint8)


def single(window):
    """A picture of one window, with a ramp, so that a shift would show."""
    picture = np.zeros((90, 160, 3), np.float32) + COLORS[window]
    picture += np.linspace(-30, 30, 160)[None, :, None]
    return picture.astype(np.uint8)


def grid():
    picture = np.zeros((90, 160, 3), np.uint8) + np.uint8(moves.EDGE)
    for tile, color in zip(moves.tiles(picture), COLORS):
        tile[:] = color
    return picture


def apart(one, two):
    return float(np.abs(one.astype(float) - two).mean())


class Plan(unittest.TestCase):
    def plan(self, listed, windows, wanted=None):
        return moves.plan(shots.Shots(listed), windows, wanted or {}, FPS)

    def test_each_cut_gets_its_move(self):
        listed = [("a", 2), ("all", 2, True), ("b", 2), ("c", 2), ("d", 2), ("x", 2), ("four", 2)]
        windows = {"a": 3, "b": 0, "c": 1, "d": 1, "four": "all"}
        made = self.plan(listed, windows)
        self.assertEqual(
            [move.kind for move in made], ["out", "in", "glide", "fade", "fade", "fade"]
        )
        self.assertEqual([move.cut for move in made], [48, 96, 144, 192, 240, 288])
        made = self.plan(listed, {**windows, "x": 2})
        self.assertEqual([move.kind for move in made][-2:], ["glide", "out"])

    def test_exceptions(self):
        listed = [("a", 2), ("b", 2), ("c", 2)]
        made = self.plan(listed, {"a": 0, "b": 1, "c": 2}, {"b": "cut", "c": [0.2, 0, 0.8]})
        self.assertEqual([(move.kind, move.cut) for move in made], [("push", 96)])

    def test_a_short_shot_keeps_time_to_itself(self):
        (one, two) = self.plan([("a", 2), ("b", 0.5), ("c", 2)], {"a": 0, "b": 1, "c": 0})
        self.assertLessEqual(one.half + two.half, 8)

    def test_wrong_lists_are_refused(self):
        for windows, wanted in (({"z": 0}, {}), ({"a": 4}, {}), ({"a": 0}, {"z": "cut"})):
            with self.subTest(windows=windows), self.assertRaises(ValueError):
                self.plan([("a", 2), ("b", 2)], windows, wanted)


class Camera(unittest.TestCase):
    def ends(self, kind, before, after, one=None, two=None):
        """How far the first and last moment of a move are from the pictures they join."""
        move = moves.Move(kind, 48, 200, one, two)
        wall = [single(i) for i in range(4)]
        return (
            apart(moves.frame(move, 0.0, before, after, wall), before),
            apart(moves.frame(move, 1.0, before, after, wall), after),
        )

    def test_every_move_begins_and_ends_in_the_shots(self):
        for kind, before, after, one, two in (
            ("glide", single(0), single(3), 0, 3),
            ("glide", single(1), single(0), 1, 0),
            ("in", grid(), single(2), None, 2),
            ("out", single(1), grid(), 1, None),
            ("fade", single(0), single(1), None, None),
            ("push", single(0), single(1), None, (0.2, 0.0, 0.8)),
        ):
            with self.subTest(kind):
                for far in self.ends(kind, before, after, one, two):
                    self.assertLess(far, 1.0)

    def test_it_stays_on_the_wall(self):
        for one in range(4):
            for two in range(4):
                if one == two:
                    continue
                for t in np.linspace(0, 1, 21):
                    seen = moves.view(moves.Move("glide", 0, 5, one, two), t)
                    for middle in (seen.x, seen.y):
                        self.assertGreaterEqual(middle - seen.size / 2, -1e-9)
                        self.assertLessEqual(middle + seen.size / 2, 2 + 1e-9)

    def test_a_glide_passes_the_other_windows(self):
        move = moves.Move("glide", 48, 7, 0, 3)
        wall = [single(i) for i in range(4)]
        seen = moves.frame(move, 0.5, single(0), single(3), wall)
        corners = seen[5, 5], seen[5, -5], seen[-5, 5], seen[-5, -5]
        for corner, color in zip(corners, COLORS):
            self.assertLess(np.abs(corner.astype(int) - color).max(), 45)


class Film(unittest.TestCase):
    def test_the_rest_of_the_film_stays(self):
        listed = shots.Shots([("a", 2), ("b", 2)])
        before = [single(0)] * 48 + [single(1)] * 48
        made = moves.plan(listed, {"a": 0, "b": 1}, {}, FPS)
        after = list(moves.apply(iter(before), made, listed, {"a": 0, "b": 1}, FPS))
        self.assertEqual(len(after), len(before))
        changed = [i for i in range(96) if apart(before[i], after[i]) > 0.5]
        half = made[0].half
        self.assertTrue(changed)
        self.assertTrue(48 - half <= changed[0] and changed[-1] < 48 + half)
        # No step is left that is as hard as the cut was.
        steps = [apart(one, two) for one, two in zip(after, after[1:])]
        self.assertLess(max(steps), 0.4 * apart(single(0), single(1)))

    def test_drawn_moves_are_used_again(self):
        windows = {"a": 0, "b": 3}
        listed = shots.Shots([("a", 2), ("b", 2)])
        film = [single(0)] * 48 + [single(3)] * 48
        made = moves.plan(listed, windows, {}, FPS)

        def draw(pictures, keep):
            return np.stack(list(moves.apply(iter(pictures), made, listed, windows, FPS, keep)))

        with tempfile.TemporaryDirectory() as folder:
            first = moves.Kept(folder)
            plain = draw(film, None)
            self.assertTrue(np.array_equal(draw(film, first), plain))
            self.assertEqual((first.used, len(list(Path(folder).iterdir()))), (0, 1))
            second = moves.Kept(folder)
            self.assertTrue(np.array_equal(draw(film, second), plain))
            self.assertEqual(second.used, 1)
            # One other picture beside the cut, and the old move is not good any more.
            changed = film.copy()
            changed[47] = single(1)
            third = moves.Kept(folder)
            self.assertTrue(np.array_equal(draw(changed, third), draw(changed, None)))
            self.assertEqual(third.used, 0)
            # A file that broke off is drawn again.
            for file in Path(folder).iterdir():
                file.write_bytes(file.read_bytes()[:2000])
            fourth = moves.Kept(folder)
            self.assertTrue(np.array_equal(draw(film, fourth), plain))
            self.assertEqual(fourth.used, 0)

    def test_the_whole_command(self):
        with tempfile.TemporaryDirectory() as folder:
            video, edit = Path(folder) / "film.mp4", Path(folder) / "edit.json"
            output = Path(folder) / "smooth.mp4"
            picture = ["-f", "lavfi", "-i", "testsrc=s=320x180:r=24:d=2"]
            sound = ["-f", "lavfi", "-i", "sine=1000:d=2"]
            ffmpeg.run("ffmpeg", "-y", *picture, *sound, "-pix_fmt", "yuv420p", video)
            content = {"shots": [["a", 1, "a.mp4"], ["b", 1, "b.mp4"]], "windows": {"a": 0, "b": 3}}
            edit.write_text(json.dumps(content))
            self.assertEqual(cli.main(["moves", str(video), str(edit), str(output)]), 0)
            self.assertEqual(len(ffmpeg.frames(output, 32, 18)), 48)
            self.assertTrue(np.array_equal(ffmpeg.sound(video), ffmpeg.sound(output)))
            self.assertEqual(cli.main(["moves", str(video), str(edit), str(video)]), 2)
            edit.write_text(json.dumps(content["shots"]))
            self.assertEqual(cli.main(["moves", str(video), str(edit), str(output)]), 2)

    def test_the_colors_stay(self):
        """With and without a name for the colors in the file."""
        with tempfile.TemporaryDirectory() as folder:
            video, edit = Path(folder) / "film.mp4", Path(folder) / "edit.json"
            output = Path(folder) / "smooth.mp4"
            content = {"shots": [["a", 1, "a.mp4"], ["b", 1, "b.mp4"]], "windows": {"a": 0, "b": 3}}
            edit.write_text(json.dumps(content))
            source = ["-f", "lavfi", "-i", "color=0x30A040:s=1280x720:r=24:d=2"]
            for name in ([], ["-colorspace", "bt709"]):
                ffmpeg.run("ffmpeg", "-y", *source, "-pix_fmt", "yuv420p", *name, video)
                moves.write(video, edit, output)
                raw = [
                    ffmpeg.run("ffmpeg", "-i", file, "-frames:v", 1, "-f", "rawvideo", "-")
                    for file in (video, output)
                ]
                one, two = (np.frombuffer(part, np.uint8).astype(int) for part in raw)
                self.assertLessEqual(np.abs(one - two).max(), 2)


if __name__ == "__main__":
    unittest.main()
