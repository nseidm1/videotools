"""A board of made-up shots: gray pictures, and cards that only say what happens."""

import tempfile
import unittest
from pathlib import Path

import numpy as np

from videotools import board, cli, ffmpeg, font

WIDE, HIGH = board.WIDTH, board.HEIGHT + (board.LINES + 1) * board.LINE + 8


class Board(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.table = self.folder / "board.txt"

    def sheets(self, text):
        self.table.write_text(text, encoding="utf-8")
        shots, sheets = board.write(self.table, self.folder / "out")
        pictures = []
        for sheet in sheets:
            wide, high = ffmpeg.video_info(sheet)[:2]
            pictures.append(ffmpeg.frames(sheet, wide, high, count=1)[0])
        return shots, pictures

    def test_adds_up_the_seconds_and_guesses_the_missing_ones(self):
        text = "# a remark\n1.5 | a.jpg | |\n\n? | - | one two three four five | x\n? | - | | x"
        shots = board.parse(text)
        self.assertEqual([shot.start for shot in shots][:2], [0, 1.5])
        self.assertAlmostEqual(shots[1].seconds, 5 / board.PACE + board.BREATH)
        self.assertEqual(shots[2].seconds, board.SHORTEST)

    def test_says_which_line_is_wrong(self):
        for line in ("1 | a.jpg | x", "soon | a.jpg | |", "0 | a.jpg | |", "nan | a.jpg | |"):
            with self.assertRaisesRegex(ValueError, "line 2"):
                board.parse("1 | a.jpg | |\n" + line)
        with self.assertRaisesRegex(ValueError, "neither"):
            board.parse("1 | - | words |")
        with self.assertRaisesRegex(ValueError, "no shots"):
            board.parse("# nothing")

    def test_puts_each_picture_in_its_place(self):
        for level in (60, 200):
            picture = np.full((90, 160, 3), level, np.uint8)
            ffmpeg.write_image(self.folder / f"{level}.png", picture)
        _, [sheet] = self.sheets("1 | 60.png | |\n1 | 200.png | |")
        self.assertEqual(sheet.shape[:2], (HIGH, 5 * WIDE))
        for index, level in enumerate((60, 200)):
            found = sheet[board.HEIGHT // 2, index * WIDE + WIDE // 2].mean()
            self.assertAlmostEqual(found, level, delta=3)

    def test_an_upright_picture_keeps_its_shape(self):
        ffmpeg.write_image(self.folder / "a.png", np.full((160, 90, 3), 200, np.uint8))
        _, [sheet] = self.sheets("1 | a.png | |")
        row = sheet[board.HEIGHT // 2, :WIDE].mean(1) > 120
        self.assertAlmostEqual(row.sum(), board.HEIGHT * 90 / 160, delta=3)

    def test_starts_a_new_sheet_after_twenty_five_and_removes_old_ones(self):
        self.assertEqual(len(self.sheets("1 | - | | x\n" * 26)[1]), 2)
        self.assertEqual(len(self.sheets("1 | - | | x\n")[1]), 1)
        self.assertEqual(len(list((self.folder / "out").glob("sheet-*.jpg"))), 1)

    def test_marks_what_did_not_fit(self):
        area = np.zeros((60, 40 * font.WIDTH, 3), np.uint8)
        board._write(area, "word " * 40, 0, (255, 255, 255), 2)
        self.assertTrue(area[board.LINE : 2 * board.LINE].any())
        self.assertFalse(area[2 * board.LINE :].any())

    def test_command(self):
        self.table.write_text("2 | - | hello | a card", encoding="utf-8")
        self.assertEqual(cli.main(["board", str(self.table), str(self.folder / "out")]), 0)
        self.table.write_text("2 | missing.png | |", encoding="utf-8")
        self.assertEqual(cli.main(["board", str(self.table), str(self.folder / "out")]), 2)


if __name__ == "__main__":
    unittest.main()
