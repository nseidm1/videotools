"""Numbers with a known answer: made-up lengths, stories, pictures and sounds."""

import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

from videotools import cli, ffmpeg, measure, review, shots

RATE = measure.RATE


class Rhythm(unittest.TestCase):
    def named(self, lengths):
        return {number.name: number for number in measure.rhythm(lengths)}

    def test_counts_cuts_and_finds_the_middle(self):
        found = self.named([1, 2, 3, 4])
        self.assertAlmostEqual(found["cuts a minute"].value, 18)
        self.assertEqual(found["middle shot length"].value, 2.5)

    def test_tells_groups_from_turns_and_from_chance(self):
        groups = self.named([1, 1.1, 0.9, 1, 1.2, 1] * 2 + [4, 4.2, 3.9, 4, 4.1, 4] * 2)
        alike = groups["neighbours alike"]
        self.assertGreater(alike.value, alike.high)
        alike = self.named([1, 4] * 10)["neighbours alike"]
        self.assertLess(alike.value, alike.low)
        lengths = np.random.default_rng(5).uniform(1, 4, 40)
        alike = self.named(lengths)["neighbours alike"]
        self.assertTrue(alike.low < alike.value < alike.high)

    def test_an_even_beat_has_no_pattern(self):
        self.assertEqual(measure.neighbours([2] * 9), 0)
        self.assertEqual(measure.neighbours([1, 2]), 0)


class Cuts(unittest.TestCase):
    def test_sees_a_movement_that_starts(self):
        still = np.full((20, 9, 16), 50, np.uint8)
        self.assertEqual(measure.motion(still, 20), "")
        starts = still.copy()
        starts[16:] += np.arange(1, 5, dtype=np.uint8)[:, None, None] * 10
        self.assertEqual(measure.motion(starts, 20), "starts")
        steady = still + np.arange(20, dtype=np.uint8)[:, None, None] * 5
        self.assertEqual(measure.motion(steady, 20), "moves")
        self.assertEqual(measure.motion(starts, 2), "")

    def test_hears_whether_the_sound_runs_on(self):
        tone = 0.2 * np.sin(np.arange(2 * RATE) * 0.1)
        self.assertTrue(measure.carries(tone, 1))
        hole, jump = tone.copy(), tone.copy()
        hole[int(0.95 * RATE) : int(1.05 * RATE)] = 0
        jump[RATE:] *= 0.3
        self.assertFalse(measure.carries(hole, 1))
        self.assertFalse(measure.carries(jump, 1))
        self.assertFalse(measure.carries(np.zeros(2 * RATE), 1))
        self.assertFalse(measure.carries(np.zeros(0), 1))


class Fortune(unittest.TestCase):
    def test_reads_an_answer(self):
        text = "FIGURE: a man\n**FORTUNE:** 0=2, 6=\u22125, 14 = +1\nTURNS: 6=-9"
        self.assertEqual(measure.parse_fortune(text), [(0, 2), (6, -5), (14, 1)])
        for bad in ("", "FORTUNE: NONE", "FORTUNE: 0=2, 0=3", "FORTUNE: 0=2, 5=40"):
            self.assertEqual(measure.parse_fortune(bad), [])

    def test_lays_the_numbers_on_the_seconds(self):
        self.assertEqual(list(measure.line([(0, 1), (2, 5)], 3.5)), [1, 1, 5, 5])
        self.assertEqual(list(measure.line([(1, 3)], 2)), [3, 3])

    def test_counts_only_turns_that_are_large_enough(self):
        values = [0, 3, 2, 5, -4, -3, -6, 1]
        self.assertEqual(measure.turns(values), [(0, 0), (3, 5), (6, -6), (7, 1)])
        self.assertAlmostEqual(measure.swing(values), (5 + 11 + 7) * 60 / 8)
        self.assertEqual(measure.turns([1, 1, 2, 1, 1]), [(0, 1)])
        self.assertEqual(measure.swing([4] * 10), 0)
        self.assertEqual(measure.turns([1, 0, 5]), [(0, 1), (2, 5)])

    def test_finds_the_longest_time_without_change(self):
        self.assertEqual(measure._still(np.array([0, 3, 3, 3, 3, 9, 9])), (1, 5))

    def test_the_range_shows_how_far_readers_disagree(self):
        one, two = np.array([0.0, 5, -5, 5]), np.array([0.0, -5, 5, -5])
        same = {number.name: number for number in measure.fortune([one, one])}
        self.assertEqual(same["swing a minute"].low, same["swing a minute"].high)
        self.assertAlmostEqual(same["readers agree"].value, 1)
        other = {number.name: number for number in measure.fortune([one, two])}
        self.assertLess(other["swing a minute"].low, other["swing a minute"].high)
        self.assertLess(other["readers agree"].value, 0)
        self.assertEqual(measure.agreement([one]), 0)


class Whole(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def answers(self, name, line):
        folder = self.folder / name
        review.save([review.Review(f"FORTUNE: {line}")] * 2, folder, "fortune")
        return str(folder)

    def board(self, name="board.txt"):
        path = self.folder / name
        path.write_text("2 | - | | a\n2 | b.jpg | | \n4 | - | | c\n", encoding="utf-8")
        return str(path)

    def test_measures_a_board_and_compares_two(self):
        flat, lively = self.answers("flat", "0=1"), self.answers("lively", "0=1, 2=-8, 5=9")
        old = measure.measure(self.board(), answers=flat)
        text = measure.describe(measure.measure(self.board(), answers=lively), old)
        self.assertRegex(text, r"turns of fortune +1\.00.*before 0\.00, more")
        self.assertRegex(text, r"cuts a minute .*the same")
        self.assertIn("Nothing changes from", text)
        self.assertEqual(cli.main(["measure", self.board(), "--old", *"abcd"]), 2)
        line = ["measure", self.board(), "--fortune", lively, "--old", self.board(), flat]
        self.assertEqual(cli.main(line), 0)

    def test_names_the_cut_that_nothing_hides(self):
        frames = np.full((48, 90, 160, 3), 60, np.uint8)
        frames[24:] = 120
        frames[20:24] += np.arange(1, 5, dtype=np.uint8)[:, None, None, None] * 12
        raw, sound, film = (self.folder / name for name in ("raw", "a.wav", "film.mp4"))
        raw.write_bytes(frames.tobytes())
        with wave.open(str(sound), "wb") as file:
            file.setparams((1, 2, RATE, 0, "NONE", ""))
            file.writeframes(np.zeros(2 * RATE, np.int16).tobytes())
        picture = ["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "160x90", "-r", 24, "-i", raw]
        ffmpeg.run("ffmpeg", "-v", "error", *picture, "-i", sound, "-pix_fmt", "yuv420p", film)
        listed = shots.Shots([("a", 0.5), ("b", 0.5), ("c", 1.0)])
        first, second = measure.seams(film, listed)
        self.assertEqual((first.moving, first.carried), ("", False))
        self.assertEqual((second.moving, second.carried), ("starts", False))
        edit = self.folder / "edit.json"
        edit.write_text('[["a", 0.5], ["b", 0.5], ["c", 1.0]]', encoding="utf-8")
        text = measure.describe(measure.measure(edit, film))
        self.assertIn("0.5  a | b", text)
        self.assertNotIn("b | c", text)
        edit.write_text('[["a", 5], ["b", 5]]', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "ends before"):
            measure.measure(edit, film)


if __name__ == "__main__":
    unittest.main()
