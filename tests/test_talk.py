"""A made-up conversation of tones, with a fault put into it at a known line."""

import json
import tempfile
import unittest
from pathlib import Path
from typing import ClassVar
from unittest import mock

import numpy as np

from videotools import cli, ffmpeg, takes, talk, words


def write_sound(path, samples, rate=16000):
    raw = (np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes()
    ffmpeg.run("ffmpeg", "-y", "-f", "s16le", "-ar", rate, "-ac", 1, "-i", "-", path, stdin=raw)


def tone(seconds, level=0.3, rate=16000, pitch=150):
    return level * np.sin(2 * np.pi * pitch * np.arange(round(seconds * rate)) / rate)


class Conversation(unittest.TestCase):
    LINES: ClassVar = {
        "ask.wav": ["Ada", "Did you make this yourself?", "say"],
        "lie.wav": ["Ben", "From scratch, I promise!", "say"],
    }

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        write_sound(self.folder / "ask.wav", tone(1.4))
        write_sound(self.folder / "lie.wav", tone(1.3))
        write_sound(self.folder / "loud.wav", tone(1.3, 0.8))
        write_sound(self.folder / "bang.wav", tone(0.3))

    def files(self, *sounds, lines=LINES):
        """An edit of three shots: a question, an answer, and one without a word."""
        edit = {
            "shots": [["one", 2, "a.mp4"], ["two", 4, "b.mp4"], ["end", 1, "c.mp4"]],
            "sounds": [[str(self.folder / name), *rest] for name, *rest in sounds],
        }
        paths = self.folder / "edit.json", self.folder / "talk.json"
        for path, content in zip(paths, (edit, lines)):
            path.write_text(json.dumps(content))
        return paths

    def kinds(self, *sounds, lines=LINES):
        found = talk.check(*talk.load(*self.files(*sounds, lines=lines)))
        return [(note.kind, note.shot) for note in found]

    def test_a_good_conversation_has_no_notes(self):
        self.assertEqual(self.kinds(("ask.wav", "one", 0.3, 0), ("lie.wav", "two", 0.1, 0)), [])

    def test_finds_a_late_answer_unless_something_happens(self):
        late = [("ask.wav", "one", 0.3, 0), ("lie.wav", "two", 1.5, 0)]
        self.assertEqual(self.kinds(*late), [("WAIT", "two")])
        self.assertEqual(self.kinds(*late, ("bang.wav", "two", 0.5, 0)), [])

    def test_finds_an_answer_that_interrupts(self):
        early = [("ask.wav", "one", 0.6, 0), ("lie.wav", "two", 0, 0)]
        self.assertIn(("WAIT", "two"), self.kinds(*early))
        self.assertIn(("CUTOFF", "one"), self.kinds(*early))

    def test_finds_a_buried_line(self):
        under = ("loud.wav", "two", 0.1, 0)
        found = self.kinds(("ask.wav", "one", 0.3, 0), ("lie.wav", "two", 0.1, 0), under)
        self.assertEqual(found, [("BURIED", "two")])

    def test_finds_a_loud_voice(self):
        lines = {**self.LINES, "loud.wav": ["Tom", "What are you two doing?", "say"]}
        sounds = [("ask.wav", "one", 0.3, 0), ("lie.wav", "two", 0.1, 0)]
        found = self.kinds(*sounds, ("loud.wav", "two", 1.6, 0), lines=lines)
        self.assertEqual(found, [("LOUD", "two")])

    def test_a_part_of_a_file_is_the_line_that_begins_there(self):
        write_sound(self.folder / "both.wav", np.r_[tone(1), np.zeros(16000), tone(1)])
        lines = {"both.wav": [[0, "Ada", "One.", "say"], [2, "Ben", "Two.", "say"]]}
        paths = self.files(("both.wav", "one", 0, 0, 2, 1), lines=lines)
        self.assertEqual([line.who for line in talk.load(*paths)[1]], ["Ben"])

    def test_the_command(self):
        edit, lines = self.files(("ask.wav", "one", 0.3, 0))
        self.assertEqual(cli.main(["talk", str(edit), str(lines)]), 0)
        edit.write_text('[{"name": "one", "seconds": 1}]')
        self.assertEqual(cli.main(["talk", str(edit), str(lines)]), 2)


class Words(unittest.TestCase):
    def test_splits_and_counts(self):
        self.assertEqual(words.split("Don't! It’s 2027…"), ["dont", "its", "2027"])
        self.assertEqual(words.syllables("Did you make this yourself?"), 6)

    def test_finds_lost_and_added_words(self):
        self.assertEqual(words.differ(list("abcd"), list("abxd")), ([2], [2]))
        self.assertEqual(words.differ(list("abc"), list("abc")), ([], []))

    def test_any_program_can_hear_the_words(self):
        with tempfile.TemporaryDirectory() as folder:
            sound, program = Path(folder) / "a.wav", Path(folder) / "hear.sh"
            write_sound(sound, tone(1))
            program.write_text("""echo '[{"start": 0.7, "end": 0.9, "word": "Hey"}]'""")
            with mock.patch.dict("os.environ", VIDEOTOOLS_WORDS=f"sh {program}"):
                heard = words.hear([sound])[0]
        self.assertEqual([word.text for word in heard], ["Hey"])
        self.assertAlmostEqual(heard[0].start, 0.2)

    def test_without_a_program_it_says_what_is_missing(self):
        with mock.patch("videotools.words.recognizer", return_value=None):
            self.assertEqual(cli.main(["takes", "Hello", "a.wav"]), 2)


class Takes(unittest.TestCase):
    def test_a_wrong_word_is_out_and_the_lively_one_is_first(self):
        with tempfile.TemporaryDirectory() as folder:
            paths = [Path(folder) / f"{name}.wav" for name in ("flat", "wrong", "lively")]
            write_sound(paths[0], tone(1))
            write_sound(paths[1], tone(1))
            write_sound(paths[2], np.r_[tone(0.5, pitch=120), tone(0.5, pitch=200)])
            heard = [[words.Word(0, text, 1)] for text in ("Hello there.", "Yellow", "Hello there")]
            with mock.patch("videotools.words.hear", return_value=heard):
                ranked = takes.rank("Hello there!", paths)
        self.assertEqual([Path(take.path).stem for take in ranked], ["lively", "flat", "wrong"])
        self.assertEqual([take.wrong for take in ranked], [0, 0, 2])


if __name__ == "__main__":
    unittest.main()
