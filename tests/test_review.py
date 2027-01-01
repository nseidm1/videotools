"""The readers themselves are played here: what they get, what may go wrong, and what is kept."""

import contextlib
import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from videotools import cli, review

RUN = "videotools.review.subprocess.run"


class Reader:
    """Stands in for the claude command: notes what it was given and answers as it is told."""

    def __init__(self, *opens, answer="It drags at 4 s.", code=0, error=""):
        self.opens, self.answer, self.code, self.error = opens, answer, code, error
        self.runs = []

    def __call__(self, command, **given):
        folder = Path(given["cwd"])
        found = {path.name: path.read_bytes() for path in folder.iterdir()}
        self.runs.append(SimpleNamespace(command=command, prompt=given["input"], files=found))
        opened = self.opens or found
        parts = [{"type": "tool_use", "input": {"file_path": str(folder / one)}} for one in opened]
        events = [{"type": "assistant", "message": {"content": parts}}]
        events += [{"type": "result", "result": self.answer}]
        said = "\n".join(map(json.dumps, events))
        return SimpleNamespace(stdout=said, stderr=self.error, returncode=self.code)


class Folder(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.sheets = self.folder / "sheets"
        self.sheets.mkdir()
        for name in ("sheet-02.jpg", "sheet-01.jpg", "silences.txt", "our-opinion.txt"):
            (self.sheets / name).write_text(name, encoding="utf-8")


class Asking(Folder):
    def ask(self, reader, *args, **more):
        with mock.patch(RUN, reader):
            return review.ask(self.sheets, *args, **more)

    def test_a_reader_gets_the_sheets_and_nothing_else(self):
        reader = Reader()
        found = self.ask(reader, "heart", 2)
        self.assertEqual([one.problem for one in found], ["", ""])
        self.assertEqual(found[0].text, "It drags at 4 s.")
        self.assertEqual(len(reader.runs), 2)
        for run in reader.runs:
            self.assertEqual(
                run.files, {"sheet-01.jpg": b"sheet-01.jpg", "sheet-02.jpg": b"sheet-02.jpg"}
            )
            self.assertIn("sheet-01.jpg, sheet-02.jpg.", run.prompt)
            self.assertIn(review.STAGES["cut"], run.prompt)

    def test_a_reader_starts_without_settings_or_memory(self):
        reader = Reader()
        self.ask(reader, count=1, model="some-model")
        command = reader.runs[0].command
        self.assertEqual(command[command.index("--model") + 1], "some-model")
        self.assertEqual(command[command.index("--setting-sources") + 1], "")
        self.assertEqual(command[command.index("--tools") + 1], "Read")
        self.assertIn("--strict-mcp-config", command)
        self.assertIn("--no-session-persistence", command)

    def test_only_the_question_of_timing_comes_with_the_silences(self):
        reader = Reader()
        self.ask(reader, "timing", 1)
        self.ask(reader, "heart", 1)
        self.assertIn("silences.txt", reader.runs[0].files)
        self.assertNotIn("silences.txt", reader.runs[1].files)

    def test_an_own_question_takes_the_place_of_the_usual_ones(self):
        reader = Reader()
        self.ask(reader, "rubric", 1, prompt="Is the lamp on?")
        self.assertTrue(reader.runs[0].prompt.startswith("Is the lamp on?\nThe files are"))

    def test_throws_out_who_skipped_a_sheet_or_heard_an_opinion(self):
        skipped = self.ask(Reader("sheet-01.jpg"), "heart", 1)[0]
        self.assertEqual(skipped.problem, "it did not open sheet-02.jpg")
        biased = self.ask(Reader(answer="Too slow, as you say."), "heart", 1, leaks=["too slow"])
        self.assertIn("'too slow'", biased[0].problem)

    def test_a_folder_without_sheets_is_an_error(self):
        with self.assertRaisesRegex(ValueError, "No sheets"):
            review.ask(self.folder)

    def test_says_why_a_reader_failed(self):
        for failure, words in (
            (FileNotFoundError(), "not found"),
            (subprocess.TimeoutExpired("claude", 900), "15 minutes"),
            (Reader(code=1, error="not signed in\n"), "an error: not signed in"),
        ):
            with self.subTest(words), mock.patch(RUN, side_effect=failure):
                self.assertIn(words, review.ask(self.sheets, "heart", 1)[0].problem)


class Answers(Folder):
    def test_reads_transcripts_of_every_shape(self):
        inner = [{"type": "text", "text": "a note"}, "stray"]
        events = [
            ["not", "an", "event"],
            {"type": "system", "message": "no parts"},
            {"message": {"content": ["bare", {"type": "thinking", "thinking": "hm"}]}},
            {"message": {"content": [{"type": "tool_result", "content": "one line"}]}},
            {"message": {"content": [{"type": "tool_result", "content": inner}]}},
            {"type": "result", "result": None},
        ]
        answer, seen, opened = review.read_transcript([json.dumps(one) for one in events])
        self.assertEqual((answer, opened), ("", set()))
        self.assertEqual(seen.split("\n"), ["bare", "hm", "one line", "a note", ""])

    def test_keeps_only_usable_answers_and_drops_the_old_ones(self):
        kept = self.folder / "kept"
        good, bad = review.Review("good"), review.Review("bad", "it gave no answer")
        review.save([good, good, good], kept, "heart")
        review.save([bad, review.Review("new")], kept, "heart")
        review.save([good], kept, "hold")
        self.assertEqual(sorted(one.name for one in kept.iterdir()), ["heart-1.txt", "hold-1.txt"])
        self.assertEqual((kept / "heart-1.txt").read_text(encoding="utf-8"), "new\n")

    def command(self, reader, *more):
        printed = io.StringIO()
        with mock.patch(RUN, reader), contextlib.redirect_stdout(printed):
            code = cli.main(["review", str(self.sheets), "--kind", "heart", "--count", "2", *more])
        return code, printed.getvalue()

    def test_the_command_prints_and_keeps_what_they_say(self):
        code, text = self.command(Reader(), "--save", str(self.folder / "kept"))
        self.assertEqual(code, 0)
        self.assertIn("## Reviewer 2 (usable)\n\nIt drags", text)
        self.assertTrue((self.folder / "kept" / "heart-2.txt").exists())

    def test_the_command_fails_when_no_answer_is_usable(self):
        code, text = self.command(Reader(answer=""))
        self.assertEqual(code, 1)
        self.assertIn("NOT USABLE, it gave no answer", text)


if __name__ == "__main__":
    unittest.main()
