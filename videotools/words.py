"""Spoken words: which were heard and when, and how they differ from the ones that were wanted.

Hearing them needs a program that prints `[{"start": seconds, "word": text}]` for a sound file: the
macOS helper `word-times`, or any other one named in the environment variable VIDEOTOOLS_WORDS.
"""

import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from pathlib import Path
from typing import NamedTuple

from videotools import ffmpeg

HELPER = Path(__file__).parent.parent / "macos" / "bin" / "word-times"


class Word(NamedTuple):
    """One word that was heard."""

    start: float
    text: str
    end: float


def split(text):
    """The bare words of a text: small letters, no punctuation."""
    text = re.sub(r"['’]", "", text.lower())
    return re.findall(r"[^\W_]+", text)


def syllables(text):
    """About how many syllables an English text has."""
    count = 5 * len(re.findall(r"\d{4}", text))  # a year
    for word in re.findall(r"[a-z']+", text.lower()):
        count += max(1, len(re.findall(r"[aeiouy]+", re.sub(r"(?<=[^aeiou])e(?=s?$)", "", word))))
    return count


def recognizer():
    """The command that hears words, or None when there is none on this computer."""
    named = os.environ.get("VIDEOTOOLS_WORDS")
    if named:
        return shlex.split(named)
    found = shutil.which("word-times") or (str(HELPER) if HELPER.exists() else None)
    return [found] if found else None


def _hear(command, path):
    with tempfile.TemporaryDirectory(prefix="words-") as folder:
        sound = Path(folder) / "sound.wav"
        # A little silence around it: a recognizer easily loses a first or last word.
        chain = "adelay=500:all=1,apad=pad_dur=0.8"
        ffmpeg.run("ffmpeg", "-i", path, "-vn", "-af", chain, "-ar", 16000, "-ac", 1, sound)
        done = subprocess.run([*command, str(sound)], capture_output=True, text=True, check=False)
    if done.returncode:
        raise ffmpeg.MediaError(f"{command[0]} failed: {done.stderr.strip()[-300:]}")
    return [
        Word(max(0.0, word["start"] - 0.5), word["word"], word.get("end", word["start"]) - 0.5)
        for word in json.loads(done.stdout)
    ]


def hear(paths):
    """The words in every file, each file on its own. Needs `recognizer()`."""
    command = recognizer()
    if not command:
        raise ValueError(
            "Nothing here can hear words: build macos/word-times, or set VIDEOTOOLS_WORDS."
        )
    with ThreadPoolExecutor(3) as pool:
        return list(pool.map(lambda path: _hear(command, path), paths))


def differ(wanted, heard):
    """Where two lists of words differ: positions missing in the first, too many in the second."""
    missing, extra = [], []
    for kind, a, b, x, y in SequenceMatcher(None, wanted, heard, False).get_opcodes():
        if kind != "equal":
            missing += range(a, b)
            extra += range(x, y)
    return missing, extra
