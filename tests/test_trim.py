"""What readers say about the scenes of a small made-up film, and what is done with it."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from videotools import cli, review, shots, trim

EDIT = {"shots": [["door", 2, "a"], ["key", 3, "b"], ["shoe", 1, "c"], ["home", 4, "d"]]}
SCENES = (
    "# a small film\ndoor | She looks for the key\nshoe | It is in her shoe | stays\nhome | Tea\n"
)
GOOD = (
    "1: PULL 6 | KEEP | clear\n2: PULL 9 | KEEP | funny\n3: PULL 2 | CUT | slow\nMISSING: nothing"
)
HARD = "1: 4 | TRIM | too long\n**2:** PULL 3.5 | CUT | silly\n3: PULL 1 | CUT |\nMISSING: her cat"


class Trim(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.edit, self.table = self.folder / "film.json", self.folder / "scenes.txt"
        self.edit.write_text(json.dumps(EDIT), encoding="utf-8")
        self.table.write_text(SCENES, encoding="utf-8")

    def scenes(self):
        return trim.load(self.table, shots.load(self.edit))

    def test_a_scene_lasts_until_the_next_one(self):
        spans = [(one.start, one.end, one.wish) for one in self.scenes()]
        self.assertEqual(spans, [(0, 5, False), (5, 6, True), (6, 10, False)])

    def test_a_wrong_table_is_named_with_its_line(self):
        for text, said in (
            ("cellar | dark", "no shot 'cellar'"),
            ("door", "what happens"),
            ("shoe | a\ndoor | b", "comes before"),
            ("door | a | maybe", "stays"),
            ("# nothing", "no scene"),
        ):
            self.table.write_text(text, encoding="utf-8")
            with self.subTest(text), self.assertRaisesRegex(ValueError, said):
                self.scenes()

    def test_the_question_names_every_scene(self):
        asked = trim.prompt_for(self.scenes())
        self.assertIn("2. 5 to 6 s: It is in her shoe", asked)
        self.assertIn("exactly 3 lines", asked)
        self.assertNotRegex(asked, r"\{\w+\}")

    def test_an_answer_counts_only_with_all_its_scenes(self):
        self.assertEqual(trim.parse(HARD, 3)[1], (3.5, "CUT", "silly"))
        self.assertIsNone(trim.parse(HARD, 4))
        self.assertIsNone(trim.parse("1: PULL 11 | KEEP | wow", 1))
        self.assertEqual((trim.missing(GOOD), trim.missing(HARD)), ("", "her cat"))

    def test_a_reason_keeps_its_quote_marks_and_ends_with_its_line(self):
        self.assertEqual(trim.parse('1: 5 | KEEP | "Yes" is good', 1)[0][2], '"Yes" is good')
        self.assertEqual(trim.parse(HARD, 3)[2], (1.0, "CUT", ""))

    def test_half_of_the_readers_decide_and_a_wish_stays(self):
        verdicts = trim.decide(self.scenes(), [trim.parse(one, 3) for one in (GOOD, HARD)])
        self.assertEqual([one.what for one in verdicts], ["SHORTER", "WISH", "OUT"])
        self.assertEqual(verdicts[0].pull, 5)
        told = trim.describe(verdicts, ["her cat"])
        self.assertIn("too long", told)
        self.assertIn("missing: her cat", told)
        with self.assertRaises(ValueError):
            trim.decide(self.scenes(), [])

    def test_the_command_leaves_out_who_skipped_a_scene(self):
        said = [review.Review(GOOD), review.Review("1: PULL 5 | CUT | no")]
        kept = self.folder / "answers"
        with (
            mock.patch.object(review, "ask", return_value=said),
            mock.patch("builtins.print") as out,
        ):
            parts = ["trim", str(self.edit), str(self.table), "sheets", "--save", str(kept)]
            self.assertEqual(cli.main(parts), 0)
        self.assertIn("did not answer", " ".join(str(one) for one in out.call_args_list))
        rows = json.loads((kept / "trim.json").read_text(encoding="utf-8"))
        self.assertEqual([row["what"] for row in rows], ["KEEP", "KEEP", "OUT"])
        self.assertEqual(len(list(kept.glob("trim-*.txt"))), 1)
