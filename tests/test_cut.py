"""A small made-up film with an edit list, and one fault at a time put into it."""

import json
import tempfile
import unittest
from pathlib import Path
from typing import ClassVar
from unittest import mock

import numpy as np

from tests.test_talk import tone, write_sound
from videotools import cli, cut, ffmpeg, rooms, talk, words

FPS = 24
LENGTH = 30


def place(seed):
    random = np.random.default_rng(seed)
    wall = rooms._blur(random.uniform(0, 255, (rooms.HEIGHT, rooms.WIDTH, 1)), 3)
    return (120 + (wall - 127) * 1.5) * np.array([1, 0.9, 0.8])


def shot(wall, light=0):
    """Somebody walks slowly through a place."""
    frames = np.repeat((wall + light)[None], LENGTH, 0)
    for i, frame in enumerate(frames):
        frame[60:, 100 + i : 160 + i] = (90, 60, 40)
    return frames.clip(0, 255).astype(np.uint8)


class Film(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        one, two = place(1), place(2)
        self.frames = np.concatenate([shot(wall) for wall in (one, one, two, two, one)])
        names = [[name, LENGTH / FPS, "x.mp4"] for name in "abcde"]
        write_sound(self.folder / "voice.wav", tone(0.8))
        self.sounds = [[str(self.folder / "voice.wav"), "b", 0.2, 0]]
        self.write("edit.json", {"shots": names, "sounds": self.sounds})
        self.write("order.json", [["a", "c"]])
        self.write("talk.json", {"voice.wav": ["Ada", "Look at that!", "say"]})

    def write(self, name, content):
        (self.folder / name).write_text(json.dumps(content))

    def cut(self):
        """The film without a detour through a file, so that only the fault counts."""
        info = mock.patch("videotools.ffmpeg.video_info", return_value=(320, 180, 24.0))
        with info, mock.patch("videotools.ffmpeg.frames", return_value=self.frames):
            return cut.Cut("film.mp4", self.folder / "edit.json")

    def found(self, check):
        return [(one.state, one.shot) for one in check(self.cut())]

    def test_a_good_film_is_clean(self):
        for check in (cut.check_order, cut.check_light, cut.check_picture, cut.check_talk):
            with self.subTest(check.__name__):
                self.assertEqual(self.found(check), [])

    def test_finds_a_darker_shot(self):
        self.frames = self.frames.copy()
        self.frames[LENGTH : 2 * LENGTH] = shot(place(1), light=-9)
        self.assertEqual(self.found(cut.check_light), [("LOOK", "b")])

    def test_finds_a_small_jump_at_a_cut(self):
        self.frames = self.frames.copy()
        self.frames[LENGTH : 2 * LENGTH] = shot(place(1), light=-3)
        self.assertEqual(self.found(cut.check_light), [("LOOK", "b")])

    def test_finds_a_place_that_is_turned_round(self):
        self.frames = self.frames.copy()
        self.frames[LENGTH : 2 * LENGTH] = self.frames[LENGTH : 2 * LENGTH, :, ::-1]
        self.assertIn(("WRONG", "b"), self.found(cut.check_order))

    def test_finds_an_effect_before_its_cause(self):
        self.write("order.json", [["c", "a"]])
        self.assertEqual(self.found(cut.check_order), [("WRONG", "a")])

    def test_finds_a_wrong_frame_and_a_frozen_shot(self):
        self.frames = self.frames.copy()
        self.frames[LENGTH + 15] = self.frames[-1][::-1]
        self.frames[3 * LENGTH : 4 * LENGTH] = self.frames[3 * LENGTH]
        found = self.found(cut.check_picture)
        self.assertIn(("LOOK", "b"), found)
        self.assertIn(("LOOK", "d"), found)
        self.assertEqual({shot for _, shot in found}, {"b", "d"})

    def mimed(self, again):
        """What is found when shot b speaks out of ada.mp4 and shot d shows `again`."""
        sources = ["x.mp4", {"clip": "ada.mp4", "from": 0.5}, "y.mp4", again, "z.mp4"]
        names = [[name, LENGTH / FPS, source] for name, source in zip("abcde", sources)]
        self.write("edit.json", {"shots": names, "sounds": self.sounds})
        return [(one.shot, one.second) for one in cut.check_mimed(self.cut())]

    def test_finds_lips_that_speak_without_a_voice(self):
        # The line begins 0.7 s into the clip, and shot d at 3.75 s.
        windows = ["w.mp4", {"clip": "ada.mp4", "from": 0}, "v.mp4", "u.mp4"]
        for again in (windows, "ada.mp4"):
            with self.subTest(again):
                ((name, second),) = self.mimed(again)
                self.assertEqual(name, "d")
                self.assertAlmostEqual(second, 4.45, delta=0.05)

    def test_a_silent_part_of_the_same_take_is_fine(self):
        self.assertEqual(self.mimed({"clip": "ada.mp4", "from": 1.6}), [])
        self.assertEqual(self.mimed("ben.mp4"), [])

    def test_says_what_it_could_not_check(self):
        for name in ("order.json", "talk.json"):
            (self.folder / name).unlink()
        self.assertEqual(self.found(cut.check_order), [("MISSING", "")])
        self.assertEqual(self.found(cut.check_talk), [("MISSING", "")])


class Words(unittest.TestCase):
    LINES: ClassVar = [
        talk.Line("Ada", "Did you make this?", "say", "a", 1, 2, 0, 4, -20),
        talk.Line("Ben", "From scratch!", "say", "b", 3, 4, 0, 4, -20),
    ]

    def heard(self, text, start=1.0):
        return [words.Word(start + 0.3 * i, word, 0) for i, word in enumerate(text.split())]

    def test_every_word_is_there(self):
        heard = self.heard("Did you make this?") + self.heard("from scratch", 3)
        self.assertEqual(cut.compare_words(self.LINES, heard), ({}, []))

    def test_finds_a_lost_word_and_a_line_too_many(self):
        heard = (
            self.heard("Did you this?") + self.heard("from scratch", 3) + self.heard("go home", 9)
        )
        missing, groups = cut.compare_words(self.LINES, heard)
        self.assertEqual(missing, {0: ["make"]})
        self.assertEqual([[word for _, word in group] for group in groups], [["go", "home"]])


class Report(unittest.TestCase):
    def test_loudness_has_limits(self):
        for level, peak, count in ((-15, -1.5, 0), (-18, -1.5, 1), (-15, -0.2, 1)):
            with self.subTest(level=level, peak=peak):
                self.assertEqual(len(list(cut.check_loudness(level, peak))), count)

    def test_measures_the_loudness(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "tone.wav"
            write_sound(path, tone(3, 0.1, pitch=1000))
            level, peak = cut.loudness(path)
        self.assertAlmostEqual(level, -23, delta=1)
        self.assertAlmostEqual(peak, -20, delta=0.5)

    def test_what_the_old_cut_had_is_only_counted(self):
        old = [cut.Finding("LOOK", "picture", 2.0, "a", "the picture stands still for 1.5 s")]
        new = [
            cut.Finding("LOOK", "picture", 3.0, "a", "the picture stands still for 1.6 s"),
            cut.Finding("WRONG", "order", 4.0, "b", "a must come before it"),
        ]
        text, wrong = cut.describe(new, old)
        self.assertEqual(wrong, 1)
        self.assertNotIn("stands still", text)
        self.assertIn("1 more to look at", text)

    def test_the_whole_command(self):
        """From files to the exit code, with a frozen picture and no lines."""
        with tempfile.TemporaryDirectory() as folder:
            video, edit = Path(folder) / "film.mp4", Path(folder) / "edit.json"
            picture = ["-f", "lavfi", "-i", "color=gray:s=320x180:r=24:d=2"]
            sound = ["-f", "lavfi", "-i", "sine=1000:d=2,volume=6dB"]
            output = ["-shortest", "-pix_fmt", "yuv420p", "-c:a", "aac", video]
            ffmpeg.run("ffmpeg", "-y", *picture, *sound, *output)
            edit.write_text(json.dumps({"shots": [["a", 2, "x.mp4"]]}))
            text, _ = cut.report(video, edit)
            self.assertIn("stands still", text)
            self.assertIn("MISSING", text)
            edit.write_text(json.dumps({"shots": [["a", 9, "x.mp4"]]}))
            self.assertEqual(cli.main(["cut", str(video), str(edit)]), 1)


if __name__ == "__main__":
    unittest.main()
