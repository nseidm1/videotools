"""The list of shots that names where a finding is."""

import json
import tempfile
import unittest
from pathlib import Path

from videotools import delivery, shots


class List(unittest.TestCase):
    def load(self, content):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "shots.json"
            path.write_text(json.dumps(content))
            return shots.load(path)

    def test_both_forms_give_the_same_shots(self):
        plain = [{"name": "a", "seconds": 1.5}, {"name": "b", "seconds": 2, "grid": True}]
        edit = {"shots": [["a", 1.5, "a.mp4", 0], ["b", 2, ["a", "b", "c", "d"]]]}
        plain, listed = self.load(plain), self.load(edit)
        self.assertEqual([shot[:3] for shot in plain], [shot[:3] for shot in listed])
        self.assertEqual(self.load(edit).length, 3.5)

    def test_knows_the_clips_of_a_shot(self):
        window = {"clip": "b.mp4", "from": 1.5}
        listed = self.load([["a", 1, "a.mp4"], ["b", 2, ["still", window]], ["c", 1]])
        clips = [shot.clips for shot in listed]
        self.assertEqual(clips, [(("a.mp4", 0),), (("still", 0), ("b.mp4", 1.5)), ()])

    def test_names_the_shot_at_a_second(self):
        listed = shots.Shots([("a", 1.5), ("b", 2)])
        self.assertEqual([listed.at(t) for t in (0, 1.49, 1.5, 3.4, 9)], list("aabbb"))
        self.assertEqual(shots.Shots([]).at(1), "")

    def test_anything_else_is_refused(self):
        for wrong in ([{"name": "a"}], [["a"]], {"a": 1}, [["a", "long"]], 3):
            with self.subTest(wrong), self.assertRaisesRegex(ValueError, "not a list"):
                self.load(wrong)

    def test_a_fault_names_its_shot(self):
        listed = shots.Shots([("a", 1), ("b", 2)])
        self.assertEqual(delivery._when(1.2, listed.at), "1.20 s [b]")


if __name__ == "__main__":
    unittest.main()
