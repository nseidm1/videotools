"""This repository holds tools. Films, sounds and pictures of a production live elsewhere."""

import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ALLOWED = {"assets/timeline.jpg"}  # test bars, shown in the README
MEDIA = set(
    ".aac .aif .aiff .avi .blend .flac .gif .heic .jpeg .jpg .m4a .m4v .mkv .mov .mp3 .mp4 "
    ".ogg .opus .png .psd .srt .tif .tiff .vtt .wav .webm .webp".split()
)
FOLDERS = {"films", "productions", "projects", "prototypes"}


def content(names):
    """The files that belong to a film and not to a tool."""
    paths = [Path(name) for name in names if name not in ALLOWED]
    return [
        path.as_posix()
        for path in paths
        if path.suffix.lower() in MEDIA or FOLDERS & {part.lower() for part in path.parts[:-1]}
    ]


class Repository(unittest.TestCase):
    def test_knows_content_from_tools(self):
        film = ["prototypes/a/story.txt", "a/film.MP4", "assets/other.jpg"]
        tools = ["videotools/cut.py", "assets/timeline.jpg", "docs/reviewing.md"]
        self.assertEqual(content(film + tools), film)

    @unittest.skipUnless(shutil.which("git") and (ROOT / ".git").exists(), "not a git checkout")
    def test_holds_no_content(self):
        # New files count too, so that content is found before it is committed.
        command = ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"]
        listed = subprocess.run(command, cwd=ROOT, capture_output=True, check=True, text=True)
        names = [name for name in listed.stdout.split("\0") if name and (ROOT / name).exists()]
        self.assertEqual(content(names), [], "Keep films and their files out of this repository.")


if __name__ == "__main__":
    unittest.main()
