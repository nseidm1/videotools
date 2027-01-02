"""Lets new readers say, scene by scene, what a long first version can do without.

A film that is cut short from the start leaves nothing to choose from. So the long version comes
first, and every scene is then judged by readers who know neither the plan nor each other. Each of
them gives every scene a number and one of three words. What goes is decided by counting, with a
limit that was there before the answers.
"""

import json
import re
from pathlib import Path
from statistics import mean
from typing import NamedTuple

from videotools import review, shots

WORDS = ("KEEP", "TRIM", "CUT")
WISH = "stays"  # behind a scene that somebody has asked for
ROW = re.compile(
    r"^\W*(\d+)\W+(?:PULL\W*)?(\d+(?:\.\d+)?)[^|]*\|\W*(KEEP|TRIM|CUT)\b[^\w\"“\n]*(.*)$",
    re.MULTILINE,
)


class Scene(NamedTuple):
    """A run of shots, from `start` to `end` in seconds."""

    name: str
    start: float
    end: float
    wish: bool = False


class Verdict(NamedTuple):
    """What the readers made of one scene. `what` is KEEP, SHORTER, OUT or WISH."""

    scene: Scene
    pull: float
    counts: dict
    what: str
    reasons: list


def load(path, listed):
    """Read `FIRST SHOT | what happens` lines. A scene ends where the next one begins."""
    starts = dict(zip((shot.name for shot in listed), listed.starts))
    found = []
    for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        first, *rest = (cell.strip() for cell in line.split("|"))
        if first not in starts:
            raise ValueError(f"{path}, line {number}: the film has no shot {first!r}.")
        if not rest or not rest[0] or rest[1:] not in ([], [WISH]):
            raise ValueError(f"{path}, line {number}: FIRST SHOT | what happens [| {WISH}]")
        if found and starts[first] <= found[-1][1]:
            raise ValueError(f"{path}, line {number}: {first!r} comes before the scene above it.")
        found.append((rest[0], starts[first], rest[1:] == [WISH]))
    if not found:
        raise ValueError(f"{path} names no scene.")
    ends = [*(start for _, start, _ in found[1:]), listed.length]
    return [Scene(name, start, end, wish) for (name, start, wish), end in zip(found, ends)]


def prompt_for(scenes, stage="cut"):
    """The question, with every scene and its seconds."""
    rows = [
        f"{number}. {scene.start:.0f} to {scene.end:.0f} s: {scene.name}"
        for number, scene in enumerate(scenes, 1)
    ]
    asked = (review.PROMPTS / "trim.md").read_text(encoding="utf-8")
    asked = asked.replace("{sheets}", review.STAGES[stage]).replace("{scenes}", "\n".join(rows))
    return asked.replace("{count}", str(len(scenes)))


def parse(text, count):
    """The answer as [(pull, word, reason)], or None when a scene is missing or there twice."""
    rows = [
        (int(number), float(pull), word, why.strip())
        for number, pull, word, why in ROW.findall(text)
    ]
    right = [row[0] for row in rows] == list(range(1, count + 1))
    return [row[1:] for row in rows] if right and all(row[1] <= 10 for row in rows) else None


def missing(text):
    """The scene a reader would add, or nothing."""
    found = re.search(r"^\W*MISSING[^\w\"“\n]*(.+)$", text, re.MULTILINE)
    said = found[1].strip() if found else ""
    return "" if re.fullmatch(r"(nothing|none)\W*", said, re.IGNORECASE) else said


def decide(scenes, answers):
    """Half of the readers decide: for CUT the scene is out, for TRIM or CUT it gets shorter."""
    if not answers:
        raise ValueError("No reader gave a usable answer.")
    found = []
    for scene, said in zip(scenes, zip(*answers)):
        counts = {word: sum(one[1] == word for one in said) for word in WORDS}
        what = "KEEP"
        if 2 * counts["CUT"] >= len(answers):
            what = "WISH" if scene.wish else "OUT"
        elif 2 * (counts["CUT"] + counts["TRIM"]) >= len(answers):
            what = "SHORTER"
        why = [one[2] for one in said if one[1] != "KEEP" and one[2]]
        found.append(Verdict(scene, mean(one[0] for one in said), counts, what, why))
    return found


def describe(verdicts, wanted=()):
    """One line per scene, the reasons under those that lose something, and what is missing."""
    rows = [f"{'':9}{'pull':>5}  keep trim  cut   second"]
    for one in verdicts:
        counts = "".join(f"{one.counts[word]:5d}" for word in WORDS)
        rows.append(
            f"{one.what:9}{one.pull:5.1f} {counts}   {one.scene.start:5.1f}  {one.scene.name[:60]}"
        )
        if one.what != "KEEP":
            rows += [f"{'':17}{reason[:100]}" for reason in one.reasons[:4]]
    rows += [f"missing: {said}" for said in wanted]
    return "\n".join(rows)


def ask(edit, scenes, folder, count=8, model="sonnet", leaks=(), stage="cut"):
    """Ask `count` readers about the sheets in `folder`. Returns the verdicts and all answers.

    Who leaves a scene out is marked as not usable, and the count goes on without that reader.
    """
    scenes = load(scenes, shots.load(edit))
    found = review.ask(folder, "trim", count, model, leaks, stage, prompt_for(scenes, stage))
    for one in found:
        if not one.problem and parse(one.text, len(scenes)) is None:
            one.problem = "it did not answer for every scene"
    usable = [parse(one.text, len(scenes)) for one in found if not one.problem]
    return decide(scenes, usable), found


def save(verdicts, path):
    """Keep the numbers, to compare the next version with them."""
    rows = [
        {"scene": one.scene.name, "pull": round(one.pull, 2), "what": one.what, **one.counts}
        for one in verdicts
    ]
    Path(path).write_text(json.dumps(rows, indent=1) + "\n", encoding="utf-8")
