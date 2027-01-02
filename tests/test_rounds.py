"""Whole rounds of a small made-up film, with readers whose answers are known."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from videotools import cli, cut, ffmpeg, review, rounds, rubric, shots, talk, timeline, words

BOARD = """
2 | - | ANN: Where is it? | Ann looks for a key
2 | - | - | She finds it in her shoe
"""
QUESTIONS = "stakes | board | yes | Is it shown what is lost?\n"
SAID = {
    "heart": "HEART: 6, nice\nSTAKES: the key,\n  at 1 s\nCOLD: NONE",
    "hold": "FIRST: a hunt, STAY\nPULL: 0-2=4, 2-4=8\nLEAVE: 1, slow",
    "fortune": "FORTUNE: 0=-4, 2=5",
    "rubric": "stakes: YES, 1, the key",
}
MAKE = """
import shutil, sys
shutil.copy(sys.argv[1], sys.argv[2])
print("made it")
"""


class Parts(unittest.TestCase):
    def test_reads_one_line_of_an_answer(self):
        self.assertEqual(rounds.told(SAID["heart"], "STAKES"), "the key, at 1 s")
        self.assertEqual(rounds.told("**HEART 0-10:** 7", "HEART"), "7")
        self.assertEqual(rounds.told(SAID["heart"], "SEND"), "")
        self.assertEqual(rounds.hearts([SAID["heart"], "HEART: none", ""]), [6])

    def test_a_shot_gets_its_share_of_every_stretch(self):
        listed = shots.Shots([("one", 5), ("two", 5), ("late", 5)])
        rows = rounds.pulls(listed, ["PULL: 0-4=2, 4-10=7", "no numbers"])
        self.assertEqual(rows, [(0, "one", 3), (5, "two", 7), (10, "late", None)])

    def test_a_mark_is_missed_by_too_many_readers_or_by_no_answer(self):
        against = {"a": [1, 4], "b": [2, 4], "c": [4, 4]}
        self.assertEqual(rounds.missed({"a": 1, "b": 2}, {}, against), [])
        self.assertEqual(rounds.missed({"b": 1}, {}, against), ["b (2 of 4, at most 1)"])
        self.assertEqual(rounds.missed({"d": 1}, {}, against), ["d (no answer)"])
        self.assertEqual(rounds.missed({"c": 1}, {"c": "a wish"}, against), [])

    def test_every_line_carries_the_number_of_its_voice(self):
        lines = [
            talk.Line(who, text, "say", "", start, start + 1, 0, 0, 0)
            for who, text, start in (
                ("Ada", "Who lied?", 1.0),
                ("Ben", "Me.", 3.0),
                ("Ada", "You?", 5),
            )
        ]
        heard = [(0.6, "who"), (1.2, "lied?"), (3.2, "Mi."), (5.0, "You?")]
        told = " ".join(word for _, word in rounds.voiced(heard, lines))
        self.assertEqual(told, "VOICE 1: who lied? VOICE 2: Mi. VOICE 1: You?")
        self.assertEqual(rounds.voiced(heard, []), heard)

    def test_a_word_heard_too_early_stays_in_its_own_line(self):
        lines = [
            talk.Line("Ada", "Lucky guy.", "say", "", 1.0, 2.0, 0, 0, 0),
            talk.Line("Ben", "Welcome to us!", "say", "", 3.2, 4.0, 0, 0, 0),
        ]
        heard = [(1.1, "lucky"), (1.5, "guy"), (2.1, "welcome"), (3.3, "to"), (4.1, "us")]
        placed = rounds.voiced([*heard, (9.0, "hum")], lines)
        self.assertEqual(placed[3:5], [(3.2, "VOICE 2:"), (3.2, "welcome")])
        self.assertEqual(placed[-2:], [(4.0, "us"), (9.0, "hum")])

    def test_the_table_leaves_open_what_a_round_did_not_ask(self):
        one = {"cut": 1, "stage": "board", "against": {"a": [3, 4]}, "heart": [5, 6], "numbers": {}}
        two = {"cut": 2, "stage": "cut", "against": {}, "heart": [], "numbers": {"pace": 20.0}}
        rows = [row.split() for row in rounds.table([one, two]).splitlines()]
        self.assertEqual(rows[1], ["a", "3/4", "-"])
        self.assertEqual(rows[2][-2:], ["5.5", "-"])
        self.assertEqual(rows[3], ["pace", "-", "20.0"])


class Film(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        kept = tempfile.TemporaryDirectory()
        cls.addClassCleanup(kept.cleanup)
        cls.source = Path(kept.name) / "source.mp4"
        picture = "testsrc2=size=160x90:rate=24:duration=4"
        tone = "sine=frequency=300:duration=4"
        ffmpeg.run(
            *("ffmpeg", "-f", "lavfi", "-i", picture, "-f", "lavfi", "-i", tone),
            *("-pix_fmt", "yuv420p", "-shortest", cls.source),
        )

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        (self.folder / "make.py").write_text(MAKE, encoding="utf-8")
        edit = json.dumps([["hunt", 2], ["found", 2]])
        (self.folder / "film.json").write_text(edit, encoding="utf-8")
        (self.folder / "questions.txt").write_text(QUESTIONS, encoding="utf-8")
        for number in (1, 2):
            (self.folder / f"board-{number}.txt").write_text(BOARD, encoding="utf-8")
        self.said, self.asked = dict(SAID), []
        self.play(review, "ask", self.reader)
        self.play(review, "answer", return_value=review.Review("stakes: 1, 2, 3"))
        self.settings()

    def settings(self, **more):
        step = f"PYTHON '{self.folder / 'make.py'}' '{self.source}' CUT"
        usual = {"build": [step], "rubric": str(self.folder / "questions.txt"), "readers": 3}
        text = json.dumps({**usual, "marks": {"stakes": 0}, **more})
        (self.folder / "round.json").write_text(text, encoding="utf-8")

    def reader(self, folder, kind, count, *_):
        self.asked.append((kind, count))
        self.assertTrue(list(Path(folder).glob("sheet-*.jpg")))
        said = self.said[kind]
        if isinstance(said, list):
            said = said.pop(0)
        return [review.Review(said, "" if said else "it gave no answer") for _ in range(count)]

    def play(self, target, name, *value, **more):
        """Put a played part in the place of a real one until the test ends."""
        patch = mock.patch.object(target, name, *value, **more)
        self.addCleanup(patch.stop)
        return patch.start()

    def round(self, version, *steps):
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed), contextlib.redirect_stderr(printed):
            code = cli.main(["round", str(self.folder), str(version), *steps])
        return code, printed.getvalue()

    def gate(self):
        return json.loads((self.folder / "gate.json").read_text(encoding="utf-8"))

    def test_a_good_board_opens_the_gate(self):
        code, text = self.round(1, "board")
        self.assertEqual(code, 0, text)
        self.assertEqual(self.gate(), {"stage": "board", "cut": 1, "passed": True})
        self.assertIn("stakes: 0 of 3 against it", text)
        self.assertIn("HEART now: 6.0 of [6.0, 6.0, 6.0]", text)
        self.assertIn("For questions.known.txt", text)
        self.assertEqual(sorted(kind for kind, _ in self.asked), ["fortune", "heart", "rubric"])
        kept = (self.folder / "work" / "r1" / "ROUND.txt").read_text(encoding="utf-8")
        self.assertEqual(kept, text)

    def test_a_missed_mark_shuts_the_gate_and_a_granted_wish_does_not(self):
        self.round(1, "board")
        self.said["rubric"] = "stakes: NO, -, nothing is lost"
        code, text = self.round(1, "board")
        self.assertEqual((code, self.gate()["passed"]), (1, False))
        self.assertIn("NOT PASSED: stakes (3 of 3, at most 0)", text)
        self.settings(let_go={"stakes": "it is a joke"})
        code, text = self.round(2, "board")
        self.assertEqual((code, self.gate()["passed"]), (0, True))
        self.assertIn("let go: stakes, it is a joke", text)
        lines = (self.folder / "rounds.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual([json.loads(line)["cut"] for line in lines], [1, 2])

    def test_a_trusted_question_stops_a_version_without_a_mark(self):
        self.settings(marks={})
        self.play(rubric, "ask", return_value=("WRONG  stakes: 3 of 3 against it", True))
        code, text = self.round(1, "board")
        self.assertEqual(code, 1)
        self.assertIn("NOT PASSED: a trusted question is WRONG", text)

    def test_a_board_that_fails_half_way_leaves_the_gate_shut(self):
        self.round(1, "board")
        (self.folder / "board-1.txt").write_text("no table", encoding="utf-8")
        self.assertEqual(self.round(1, "board")[0], 2)
        self.assertFalse(self.gate()["passed"])

    def test_silent_readers_are_replaced_once_and_never_count_as_a_pass(self):
        self.said["heart"] = ["", SAID["heart"]]
        self.assertEqual(self.round(1, "board")[0], 0)
        self.assertEqual(self.asked.count(("heart", 3)), 2)
        self.said["heart"] = ""
        code, text = self.round(1, "board")
        self.assertEqual(code, 1)
        self.assertIn("no usable answer of an open reader", text)

    def test_builds_checks_reads_and_compares(self):
        self.play(words, "recognizer", return_value=["ear"])
        self.play(words, "hear", return_value=[[words.Word(0.5, "where", 0.8)]])
        self.play(cut, "report", return_value=("0 wrong", 0))
        code, text = self.round(1)
        self.assertEqual(code, 0, text)
        self.assertIn("made it", text)
        self.assertNotIn("before", text)
        self.settings(before=1)
        (self.folder / "film.json").write_text(json.dumps([["found", 2], ["end", 2]]))
        self.said["hold"] = ["no numbers", SAID["hold"]]
        code, text = self.round(2)
        self.assertEqual(code, 0, text)
        self.assertIn("HEART before: 6.0", text)
        self.assertRegex(text, r"0\.0  found +8\.0  4\.0  #{8}\n")
        self.assertRegex(text, r"2\.0  end +new  8\.0  #{16}\n")
        self.assertIn("cuts a minute", text)
        self.assertEqual(self.asked.count(("hold", 3)), 3)
        sheets = self.folder / "work" / "r2"
        self.assertTrue((sheets / "sheets-slow" / "sheet-01.jpg").exists())
        self.assertTrue((sheets / "film.json").exists())

    def test_readers_see_whose_voice_it_is(self):
        self.play(words, "recognizer", return_value=["ear"])
        self.play(words, "hear", return_value=[[words.Word(0.5, "where", 0.8)]])
        written = self.play(timeline, "write", wraps=timeline.write)
        edit = {
            "shots": [["hunt", 2], ["found", 2]],
            "sounds": [[str(self.source), "hunt", 0.4, 0]],
        }
        (self.folder / "film.json").write_text(json.dumps(edit), encoding="utf-8")
        said = json.dumps({self.source.name: ["Ada", "where", "say"]})
        (self.folder / "talk.json").write_text(said, encoding="utf-8")
        code, text = self.round(1, "build", "read")
        self.assertEqual(code, 0, text)
        self.assertEqual(written.call_args.kwargs["words"], [(0.4, "VOICE 1:"), (0.5, "where")])

    def test_a_cut_can_be_compared_with_a_board(self):
        self.play(words, "recognizer", return_value=None)
        self.round(1, "board")
        self.settings(before=1)
        code, text = self.round(2, "build", "read")
        self.assertEqual(code, 0, text)
        self.assertIn("nothing here can hear words", text)
        self.assertRegex(text, r"cuts a minute .* before 15\.00")

    def test_no_reader_sees_a_cut_with_a_fault(self):
        self.play(cut, "report", return_value=("WRONG   light   1.0 dark\n1 wrong", 1))
        code, text = self.round(1)
        self.assertEqual((code, self.asked), (1, []))
        self.assertIn("STOPPED: the cut has faults\nWRONG   light", text)

    def test_stops_at_a_step_that_fails(self):
        for step, words_of in (
            ("PYTHON -c 'raise SystemExit(\"no voice\")'", "no voice"),
            ("no-such-program CUT", "there is no program"),
        ):
            self.settings(build=[step])
            code, text = self.round(1)
            self.assertEqual(code, 1)
            self.assertIn(words_of, text)
        for step in ("check", "read"):
            self.assertIn("there is no film", self.round(1, step)[1])

    def test_an_old_word_list_does_not_outlive_a_build(self):
        talk = self.folder / "talk.json"
        talk.write_text("{}", encoding="utf-8")
        self.round(1, "build")
        kept = self.folder / "work" / "r1" / "talk.json"
        self.assertTrue(kept.exists())
        talk.unlink()
        self.round(1, "build")
        self.assertFalse(kept.exists())

    def test_goes_on_when_the_answers_cannot_be_compared(self):
        self.play(rubric, "learn", side_effect=ValueError("no agreement"))
        code, text = self.round(1, "board")
        self.assertEqual(code, 0)
        self.assertIn("no agreement", text)

    def test_works_without_a_rubric(self):
        self.settings(rubric="", marks={})
        code, text = self.round(1, "board")
        self.assertEqual(code, 0)
        self.assertNotIn("questions:", text)

    def test_says_what_it_does_not_know(self):
        self.assertIn("'film' is none of", self.round(1, "film")[1])
        self.settings(colour="red")
        self.assertIn("names colour", self.round(1)[1])
        (self.folder / "round.json").unlink()
        self.assertEqual(rounds.load(self.folder), rounds.FIELDS)


if __name__ == "__main__":
    unittest.main()
