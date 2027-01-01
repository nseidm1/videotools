"""The example story passes, and every rule finds the fault that is put into it."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar
from unittest import mock

from videotools import cli, review, story

EXAMPLE = story.TEMPLATE.read_text(encoding="utf-8")


def change(beat, **cells):
    """The example with other cells in one beat."""
    lines = []
    for line in EXAMPLE.splitlines():
        parts = [part.strip() for part in line.split("|")]
        if parts[0] == beat and len(parts) == story.COLUMNS:
            for name, value in cells.items():
                parts[story.Beat._fields.index(name)] = value
            line = " | ".join(parts)
        lines.append(line)
    return "\n".join(lines)


def without(beat):
    """The example with one beat taken out."""
    return "\n".join(x for x in EXAMPLE.splitlines() if x.split("|")[0].strip() != beat)


def rules(text, wrong=True):
    """The names of the rules that object to a table."""
    return {found.rule for found in story.check(*story.parse(text)) if found.wrong == wrong}


class Rules(unittest.TestCase):
    def test_the_example_has_no_findings(self):
        self.assertEqual(story.check(*story.parse(EXAMPLE)), [])

    def test_every_fault_is_found(self):
        cases = {
            "cause": change("ask", because=""),
            "set-up": change("lie", needs="rain"),
            "plant": change("label", marks=""),
            "trigger": change("ask", heat="5"),
            "greeting": change("proud", text="Hello, Ben."),
            "want": change("box", marks=""),
            "caught": change("eats", marks=""),
            "end": change("end", needs="she_lies_too"),
            "head": EXAMPLE.replace("hero: Ben", "hero: ?"),
        }
        for rule, text in cases.items():
            with self.subTest(rule):
                self.assertIn(rule, rules(text))

    def test_what_a_person_should_look_at(self):
        cases = {
            "pay-off": change("eats", gives="hunger"),
            "repeat": change("proud", text="Did you make this yourself, Ada?"),
            "length": change("lie", text="word " * 13),
            "answer": change("lie", because="label"),
            "needless": change("end", because="eats", needs="bought"),
            "cast": EXAMPLE.replace("Ben > Ada", "Ben > Ada > Tom"),
        }
        for rule, text in cases.items():
            with self.subTest(rule):
                self.assertIn(rule, rules(text, wrong=False))

    def test_a_missing_cause_is_named(self):
        found = [finding.text for finding in story.check(*story.parse(without("finds")))]
        self.assertIn('its cause "finds" is not in the story', found)

    def test_a_push_by_somebody_else_allows_an_outburst(self):
        outburst = change("finds", kind="say", heat="5")
        self.assertNotIn("trigger", rules(outburst))
        self.assertIn("trigger", rules(outburst.replace("| push", "|")))


class Joke(unittest.TestCase):
    HEAD: ClassVar = {"cast": "Ben > Ada > Tom", "joke": "Nobody listens"}

    def found(self, *people, head=HEAD):
        beats = [SimpleNamespace(marks={"joke": person}) for person in people]
        return [finding.text for finding in story._check_joke(head, beats)]

    def test_a_joke_that_ends_with_the_most_powerful_is_right(self):
        self.assertEqual(self.found("Ben", "Ada", "Tom"), [])
        self.assertEqual(self.found(head={}), [])

    def test_a_joke_that_does_not_grow_is_found(self):
        self.assertIn("the running joke reaches nobody", self.found())
        self.assertIn("the running joke never reaches Tom", self.found("Ben", "Ada"))
        self.assertIn(
            "the running joke reaches 2 people, three make a row", self.found("Ben", "Ada")
        )
        text = "the running joke ends with Ben and not with Tom"
        self.assertEqual(self.found("Ada", "Tom", "Ben"), [text])


class Readers(unittest.TestCase):
    def test_the_readers_get_the_script_and_no_tools(self):
        done = SimpleNamespace(returncode=0, stdout="A fine story.", stderr="")
        with mock.patch("videotools.review.subprocess.run", return_value=done) as run:
            answers = review.read("1. BEN: Hello.", 2)
        self.assertEqual([answer.text for answer in answers], ["A fine story."] * 2)
        self.assertEqual([answer.problem for answer in answers], ["", ""])
        command = run.call_args.args[0]
        self.assertEqual(command[command.index("--tools") + 1], "")
        self.assertIn("1. BEN: Hello.", run.call_args.kwargs["input"])

    def test_no_answer_is_a_problem(self):
        done = SimpleNamespace(returncode=0, stdout=" ", stderr="")
        with mock.patch("videotools.review.subprocess.run", return_value=done):
            self.assertEqual(review.read("x", 1)[0].problem, "it gave no answer")


class Table(unittest.TestCase):
    def test_a_broken_line_is_named(self):
        broken = (
            "a | b | say",
            "a | b | sing | 1 | la | start | | |",
            "a | b | say | x | la | start | | |",
        )
        for line in broken:
            with self.subTest(line), self.assertRaisesRegex(ValueError, "line 2"):
                story.parse(f"hero: b\n{line}")

    def test_two_beats_with_one_name_are_refused(self):
        with self.assertRaisesRegex(ValueError, "more than one beat"):
            story.parse(EXAMPLE + "\n" + EXAMPLE)

    def test_a_table_without_beats_is_wrong(self):
        self.assertEqual(rules("plot: a"), {"head"})

    def test_a_change_touches_what_leans_on_it(self):
        old = story.parse(EXAMPLE)[1]
        self.assertEqual(story.ripple(old, old), {})
        new = story.parse(change("lie", text="Of course!"))[1]
        self.assertEqual(story.ripple(old, new), {"finds": ['its cause "lie" is changed']})
        gone = story.ripple(old, story.parse(without("label"))[1])
        self.assertIn('nothing tells the viewer "label" any more', gone["finds"])

    def test_the_script_hides_the_reasons(self):
        text = story.script(story.parse(EXAMPLE)[1])
        self.assertIn('4. BEN: "From scratch!"', text)
        self.assertNotIn("push", text)

    def test_the_command(self):
        with tempfile.TemporaryDirectory() as folder:
            table = Path(folder) / "story.txt"
            self.assertEqual(cli.main(["story", str(table), "--new"]), 0)
            self.assertEqual(cli.main(["story", str(table), "--new"]), 2)
            self.assertEqual(cli.main(["story", str(table)]), 0)
            self.assertEqual(cli.main(["story", str(table), "--script"]), 0)
            table.write_text(change("ask", because=""), encoding="utf-8")
            self.assertEqual(cli.main(["story", str(table)]), 1)


if __name__ == "__main__":
    unittest.main()
