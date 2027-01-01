"""Made-up readers whose answers are known, so that the record of a question can be checked."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from videotools import cli, review, rubric

QUESTIONS = """
stakes | words | yes | Is it shown what is lost?
advert | board | no | Could a shot be an advertisement?
blink | cut | no | Does a picture flash by?
"""


class Rubric(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.path = self.folder / "rubric.txt"
        self.path.write_text(QUESTIONS, encoding="utf-8")

    def ask(self, version, *texts, stage="board", problems=()):
        answers = [review.Review(text) for text in texts]
        answers += [review.Review("", problem) for problem in problems]
        with mock.patch.object(review, "ask", return_value=answers) as asked:
            result = rubric.ask(self.path, "sheets", version, stage, len(answers))
        self.prompt = asked.call_args[0][-1]
        return result

    def know(self, *lines):
        self.path.with_suffix(".known.txt").write_text("\n".join(lines), encoding="utf-8")

    def state(self, name, stage="board"):
        checks = rubric.load(self.path)
        answers = rubric.load_answers(self.path, checks)
        check = next(check for check in checks if check.name == name)
        return rubric.standing(check, stage, answers, rubric.load_known(self.path, checks))[0]

    def test_asks_only_what_the_stage_can_answer(self):
        self.ask("one", "stakes: YES, 3, rent\nadvert: NO, -, none")
        self.assertIn("stakes: Is it shown", self.prompt)
        self.assertIn("storyboard", self.prompt)
        self.assertNotIn("blink", self.prompt)
        self.assertNotIn("{sheets}", self.prompt)

    def test_reads_answers_in_any_dress(self):
        checks = rubric.load(self.path)
        text = "**stakes**: **No**, -, nothing\n- advert: yes, 17, bars\nblink: maybe"
        found = rubric.parse(text, checks)
        self.assertEqual(found["stakes"], (False, "nothing"))
        self.assertEqual(found["advert"], (True, "17, bars"))
        self.assertNotIn("blink", found)

    def test_a_question_on_trial_cannot_stop_a_version(self):
        text, wrong = self.ask("one", *["stakes: NO, -, x\nadvert: NO, -, x"] * 4)
        self.assertFalse(wrong)
        self.assertIn("LOOK       stakes: 4 of 4", text)

    def test_a_question_earns_trust_and_then_stops_a_version(self):
        self.ask("one", *["stakes: NO, -, x\nadvert: NO, -, x"] * 4)
        self.assertEqual(self.state("stakes"), rubric.NEW)
        self.ask("two", *["stakes: YES, 9, rent\nadvert: NO, -, x"] * 4)
        self.know("stakes | one | fault")
        self.assertEqual(self.state("stakes"), rubric.NEW)
        self.know("stakes | one | fault", "stakes | two | fine")
        self.assertEqual(self.state("stakes"), rubric.TRUSTED)
        self.assertEqual(self.state("stakes", "cut"), rubric.NEW)
        bad, good = (f"stakes: {word}, 9, x\nadvert: NO, -, x" for word in ("NO", "YES"))
        text, wrong = self.ask("three", bad, bad, good, good)
        self.assertTrue(wrong)
        self.assertIn("WRONG      stakes: 2 of 4", text)

    def test_loses_trust_when_it_was_wrong(self):
        self.ask("one", "stakes: NO, -, x\nadvert: NO, -, x")
        self.ask("two", "stakes: YES, -, x\nadvert: YES, 5, x")
        self.know("stakes | one | fine", "advert | one | fault", "advert | two | fault")
        self.assertEqual(self.state("stakes"), rubric.NOISY)
        self.assertEqual(self.state("advert"), rubric.BLIND)

    def test_a_new_wording_starts_again(self):
        self.ask("one", "stakes: NO, -, x\nadvert: NO, -, x")
        self.ask("two", "stakes: YES, -, x\nadvert: NO, -, x")
        self.know("stakes | one | fault", "stakes | two | fine")
        self.assertEqual(self.state("stakes"), rubric.TRUSTED)
        self.path.write_text(QUESTIONS.replace("what is lost", "what he loses"), encoding="utf-8")
        self.assertEqual(self.state("stakes"), rubric.NEW)

    def test_asking_again_replaces_the_answer(self):
        self.ask("one", "stakes: NO, -, x\nadvert: NO, -, x")
        self.ask("one", "stakes: YES, 4, x\nadvert: NO, -, x")
        found = rubric.load_answers(self.path, rubric.load(self.path))
        self.assertEqual([e["bad"] for e in found if e["name"] == "stakes"], [0])

    def test_too_few_answers_are_no_pass(self):
        text, wrong = self.ask("one", "stakes: YES, 1, x\nadvert: NO, -, x", problems=["late"] * 3)
        self.assertTrue(wrong)
        self.assertIn("NO ANSWER  stakes: only 1 of 4", text)
        self.assertIn("left out: late", text)
        self.assertFalse(rubric.load_answers(self.path, rubric.load(self.path)))

    def test_reports_how_early_faults_were_found(self):
        self.ask("one", "stakes: NO, -, x\nadvert: YES, 7, x")
        self.ask("two", "stakes: YES, -, x\nadvert: YES, 7, x\nblink: NO, -, x", stage="cut")
        self.know("stakes | one | fault", "advert | one | fault", "blink | two | fault")
        text = rubric.report(self.path)
        self.assertIn("Real faults: 3", text)
        self.assertIn("1 found at the earliest stage: advert in one", text)
        self.assertIn("1 found later than possible: stakes in one", text)
        self.assertIn("1 not found by its question: blink in two", text)

    def learn(self, text, count=4, problem=""):
        files = []
        for number in range(count):
            files.append(self.folder / f"open-{number}.txt")
            files[-1].write_text(f"COLD: {number}", encoding="utf-8")
        with mock.patch.object(review, "answer", return_value=review.Review(text, problem)) as read:
            result = rubric.learn(self.path, files, "one")
        self.assertIn("Viewer 4:\nCOLD: 3", read.call_args[0][1])
        return result

    def test_learns_what_most_readers_named_by_themselves(self):
        self.know("advert | one | fine")
        text = self.learn("stakes: 1, 2\n**advert**: 1, 3, 4, 4, 9\nblink: NONE")
        self.assertIn("# stakes | one | open", text)
        self.assertRegex(text, r"(?m)^advert \| one \| fault   <- the file says otherwise +3 of 4$")
        self.assertRegex(text, r"(?m)^# blink \| one \| fine +0 of 4$")
        self.assertIn("does not cover:\nnone", text)

    def test_offers_a_question_only_if_most_readers_named_the_fault(self):
        text = self.learn(
            "NEW | 1, 2, 3 | Tone! | Is a line hard to take? | at 9\nNEW | 4 | odd | Is it odd? | x"
        )
        self.assertIn("tone | board | no | Is a line hard to take?\n    # at 9", text)
        self.assertNotIn("odd", text)
        self.assertNotIn("none", text)

    def test_does_not_learn_from_too_few_or_from_a_failed_comparison(self):
        with self.assertRaisesRegex(ValueError, "Three readers"):
            rubric.learn(self.path, ["a", "b"], "one")
        with self.assertRaisesRegex(ValueError, "could not be compared"):
            self.learn("", problem="it gave no answer")

    def test_says_which_line_is_wrong(self):
        lines = "x | words | yes", "x | now | yes | q?", "x | cut | maybe | q?", "X | cut | no | q"
        for line in lines:
            self.path.write_text("\n" + line, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "line 2"):
                rubric.load(self.path)
        self.path.write_text("a | cut | no | q?\na | cut | no | q?", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "twice"):
            rubric.load(self.path)
        self.path.write_text(QUESTIONS, encoding="utf-8")
        self.know("nobody | one | fault")
        with self.assertRaisesRegex(ValueError, "nobody"):
            rubric.report(self.path)

    def test_command(self):
        new = self.folder / "new.txt"
        self.assertEqual(cli.main(["rubric", str(new), "--new"]), 0)
        self.assertTrue(rubric.load(new))
        self.assertEqual(cli.main(["rubric", str(new), "--new"]), 2)
        self.assertEqual(cli.main(["rubric", str(new)]), 0)
        self.assertEqual(cli.main(["rubric", str(new), "--ask", str(self.folder)]), 2)


class Prompts(unittest.TestCase):
    def test_every_kind_says_what_is_seen(self):
        for stage in review.STAGES:
            for kind in (*review.KINDS, "rubric"):
                self.assertNotIn("{sheets}", review.prompt_for(kind, stage))
            self.assertIn(review.STAGES[stage], review.prompt_for("heart", stage))


if __name__ == "__main__":
    unittest.main()
