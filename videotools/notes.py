"""Writes a page on which a person marks what they want changed, right on the film.

They stop the film, draw a box round the place and type a note. The page turns the notes into
lines with second, shot and box, so that nobody has to guess what "the thing at 13 seconds" is.
It is one file without a server, and it sends nothing anywhere.
"""

import json
import os
from pathlib import Path
from urllib.parse import quote

from videotools import ffmpeg, shots

PAGE = Path(__file__).with_name("notes.html")


def page(source, title, listed, fps):
    """The page for a film at `source`, an address the browser can open from the page."""
    names = [[shot.name, round(start, 4)] for shot, start in zip(listed, listed.starts)]
    data = json.dumps({"source": source, "title": title, "shots": names, "fps": fps})
    # No name of a shot can end the script it stands in.
    return PAGE.read_text(encoding="utf-8").replace("{{DATA}}", data.replace("<", "\\u003c"))


def write(video, output, edit=None):
    """Write the page beside the film, or anywhere from where it can find the film."""
    video, output = Path(video).resolve(), Path(output).resolve()
    if video == output:
        raise ValueError("The page must be a different file from the film.")
    listed = shots.load(edit) if edit else shots.Shots([])
    source = quote(Path(os.path.relpath(video, output.parent)).as_posix())
    fps = ffmpeg.video_info(video)[2]
    output.write_text(page(source, video.stem, listed, fps), encoding="utf-8")
