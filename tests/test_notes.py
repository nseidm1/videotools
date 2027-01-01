"""The page for notes has to find the film, and has to stay one safe file."""

import json
import re
import tempfile
import unittest
from pathlib import Path

from videotools import cli, ffmpeg, notes, shots


def data(page):
    return json.loads(re.search(r'type="application/json">(.*?)</script>', page, re.DOTALL)[1])


class Notes(unittest.TestCase):
    def test_a_name_cannot_end_the_script(self):
        listed = shots.Shots([("</script><script>alert(1)", 2), ("two", 1)])
        page = notes.page("film.mp4", "film", listed, 24.0)
        self.assertEqual(data(page)["shots"], [["</script><script>alert(1)", 0], ["two", 2]])

    def test_it_loads_nothing_from_elsewhere(self):
        text = notes.PAGE.read_text(encoding="utf-8")
        for word in ("http:", "https:", "fetch(", "innerHTML"):
            self.assertNotIn(word, text)

    def test_the_command(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            (folder / "pages").mkdir()
            film, page = folder / "my film #1.mp4", folder / "pages" / "notes.html"
            ffmpeg.run("ffmpeg", "-f", "lavfi", "-i", "color=s=64x36:r=24:d=0.5", film)
            self.assertEqual(cli.main(["notes", str(film), str(page)]), 0)
            found = data(page.read_text(encoding="utf-8"))
            self.assertEqual(found["source"], "../my%20film%20%231.mp4")
            self.assertEqual((found["fps"], found["shots"]), (24.0, []))
            self.assertEqual(cli.main(["notes", str(film), str(film)]), 2)
