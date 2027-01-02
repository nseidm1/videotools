"""Puts numbers on a cut: its rhythm, how well its cuts hide, and the turns of its story.

A number only says what is there, not whether it is good. Every number comes with the range that
chance or the readers' disagreement gives, so that two versions are only called different when the
difference is larger than that.
"""

import itertools
import re
from pathlib import Path
from typing import NamedTuple

import numpy as np

from videotools import blend, board, ffmpeg, shots

WIDE, HIGH = 160, 90
BEFORE = 4  # pictures before a cut in which a movement may start
CALM = 12  # pictures before those, to compare with
STARTS = 1.5  # times more movement than in the calm pictures
MOVES = 1.0  # levels of light that change from one picture to the next when something moves
RATE = 16000
BLOCK = 0.05  # seconds
JUMP = 6.0  # dB by which the sound may change across a cut
HOLE = 12.0  # dB by which it may fall right at the cut
SILENT = -60.0  # dB
TURN = 2.0  # points of 20 that a way needs before it counts
DRAWS = 2000


class Number(NamedTuple):
    """One measured number, with the range in which it may lie by chance."""

    name: str
    value: float
    low: float
    high: float
    unit: str = ""


class Seam(NamedTuple):
    """One cut: its second, the shot before and after, and what helps to hide it."""

    second: float
    before: str
    after: str
    moving: str
    carried: bool


def neighbours(lengths):
    """How much a shot is as long as the one before it, from -1 to 1, on the log of the length."""
    values = np.log(np.asarray(lengths, float))
    if len(values) < 4 or values.std() < 1e-9:
        return 0.0
    return float(np.corrcoef(values[:-1], values[1:])[0, 1])


def rhythm(lengths):
    """Cuts a minute, the usual length, and whether short and long shots come in groups.

    The range of the last one is what the same shots give in a random order.
    """
    lengths = np.asarray(lengths, float)
    pace = 60 * (len(lengths) - 1) / lengths.sum()
    usual = float(np.median(lengths))
    random = np.random.default_rng(1)
    chance = [neighbours(random.permutation(lengths)) for _ in range(DRAWS)]
    low, high = np.percentile(chance, [2.5, 97.5])
    return [
        Number("cuts a minute", pace, pace, pace),
        Number("middle shot length", usual, usual, usual, "s"),
        Number("neighbours alike", neighbours(lengths), float(low), float(high)),
    ]


def motion(frames, cut):
    """What moves right before the picture `cut`: "starts", "moves", or "" for nothing."""
    steps = np.abs(np.diff(frames[max(0, cut - BEFORE - CALM - 1) : cut].astype(float), axis=0))
    steps = steps.reshape(len(steps), -1).mean(1)
    if len(steps) < BEFORE:
        return ""
    now, calm = steps[-BEFORE:].mean(), steps[:-BEFORE]
    if now < MOVES:
        return ""
    return "starts" if len(calm) >= BEFORE and now > STARTS * calm.mean() else "moves"


def _level(samples):
    return 10 * np.log10(np.mean(samples**2) + 1e-12) if len(samples) else -120.0


def carries(samples, second):
    """Whether one sound runs across this second: no jump in its level and no hole."""

    def part(start, end):
        return samples[max(0, int((second + start) * RATE)) : int((second + end) * RATE)]

    before, after = _level(part(-0.3, 0)), _level(part(0, 0.3))
    if min(before, after) < SILENT or abs(before - after) > JUMP:
        return False
    edges = np.arange(-2, 2) * BLOCK
    return min(_level(part(at, at + BLOCK)) for at in edges) > min(before, after) - HOLE


def seams(video, listed, blends=()):
    """Every cut of a film and what helps to hide it. `blends` are shots that grow in."""
    fps = ffmpeg.video_info(video)[2]
    frames = ffmpeg.frames(video, WIDE, HIGH, gray=True)
    samples = ffmpeg.sound(video, RATE)
    found = []
    for index, second in enumerate(listed.starts[1:-1]):
        cut = round(second * fps)
        if cut >= len(frames):
            raise ValueError(f"The film ends before the cut at {second:.1f} s.")
        names = listed.all[index].name, listed.all[index + 1].name
        moving = "blends" if names[1] in blends else motion(frames, cut)
        found.append(Seam(second, *names, moving, carries(samples, second)))
    return found


def parse_fortune(text):
    """Read the line FORTUNE of an answer as [(second, number)], empty when it is unusable."""
    line = re.search(r"^\W*FORTUNE\W*:(.*)$", text, re.MULTILINE)
    pairs = re.findall(
        r"(\d+(?:\.\d+)?)\s*s?\s*=\s*([-+\u2212\u2013]?\d+(?:\.\d+)?)", line[1] if line else ""
    )
    found = [(float(at), float(re.sub("[\u2212\u2013]", "-", value))) for at, value in pairs]
    ordered = all(one[0] < two[0] for one, two in zip(found, found[1:]))
    return found if found and ordered and all(abs(value) <= 10 for _, value in found) else []


def line(points, length):
    """One reader's numbers as a value for every second of the film."""
    times = np.array([at for at, _ in points])
    places = np.searchsorted(times, np.arange(int(np.ceil(length))) + 0.5, side="right") - 1
    return np.array([value for _, value in points])[np.maximum(places, 0)]


def turns(values):
    """Seconds and values of the start, of every change of direction, and of the end.

    A way counts from TURN points on; a smaller one is noise and is left out.
    """
    values = np.asarray(values, float)
    found, top, bottom, way = [], 0, 0, 0
    for at, value in enumerate(values):
        if value > values[top]:
            top = at
        if value < values[bottom]:
            bottom = at
        if way >= 0 and values[top] - value >= TURN:
            if way:
                found.append(top)
            way, bottom = -1, at
        elif way <= 0 and value - values[bottom] >= TURN:
            if way:
                found.append(bottom)
            way, top = 1, at
    last = {1: top, -1: bottom, 0: 0}[way]
    places = [0, *(at for at in found if at), *([last] if last else [])]
    return [(at, float(values[at])) for at in dict.fromkeys(places)]


def swing(values):
    """All ways between the turns together, for each minute of the film."""
    heights = [value for _, value in turns(values)]
    return float(np.abs(np.diff(heights)).sum() * 60 / len(values))


def _still(values):
    """The longest stretch in which the fortune changes by less than one point, as (from, to)."""
    best = (0, 0)
    start = 0
    for end in range(1, len(values) + 1):
        while np.ptp(values[start:end]) >= 1:
            start += 1
        if end - start > best[1] - best[0]:
            best = (start, end)
    return best


def agreement(lines):
    """Mean correlation between every two readers; 0 for one reader."""
    pairs = list(itertools.combinations(lines, 2))
    flat = [one.std() < 1e-9 or two.std() < 1e-9 for one, two in pairs]
    found = [0.0 if bad else np.corrcoef(*pair)[0, 1] for pair, bad in zip(pairs, flat)]
    return float(np.mean(found)) if found else 0.0


def _spread(lines, number):
    """The number for the mean of the readers, and its range when other readers had been asked."""
    lines = np.asarray(lines)
    random = np.random.default_rng(1)
    picks = random.integers(0, len(lines), (300, len(lines)))
    low, high = np.percentile([number(lines[pick].mean(0)) for pick in picks], [2.5, 97.5])
    return number(lines.mean(0)), float(low), float(high)


def fortune(lines):
    """The numbers of the story out of one line for each reader."""
    agree = agreement(lines)

    def count(values):
        return float(max(0, len(turns(values)) - 2))

    def longest(values):
        start, end = _still(values)
        return float(end - start)

    return [
        Number("turns of fortune", *_spread(lines, count)),
        Number("swing a minute", *_spread(lines, swing), "points"),
        Number("longest time without change", *_spread(lines, longest), "s"),
        Number("readers agree", agree, agree, agree),
    ]


def load_answers(folder, length):
    """The lines of all usable answers fortune-*.txt in a folder."""
    texts = [path.read_text(encoding="utf-8") for path in Path(folder).glob("fortune-*.txt")]
    found = [points for points in map(parse_fortune, texts) if points]
    if not found:
        raise ValueError(f"{folder} holds no usable fortune-*.txt.")
    return [line(points, length) for points in found]


def _shots(edit):
    """The shots of an edit list, or of a board."""
    if str(edit).endswith(".txt"):
        parsed = board.parse(Path(edit).read_text(encoding="utf-8"), Path(edit).name)
        return shots.Shots((Path(shot.picture or "card").stem, shot.seconds) for shot in parsed)
    return shots.load(edit)


class Measured(NamedTuple):
    """Everything measured about one version."""

    numbers: list
    seams: list
    line: np.ndarray
    shots: shots.Shots


def measure(edit, video=None, answers=None):
    """Measure an edit list or a board, its film if there is one, and the readers' answers."""
    listed = _shots(edit)
    if not len(listed):
        raise ValueError(f"{edit} has no shots.")
    numbers, found, mean = rhythm([shot.seconds for shot in listed]), [], np.zeros(0)
    if video:
        found = seams(video, listed, blend.load(edit))
        for name, good in (
            ("cuts on a movement or blend", [bool(seam.moving) for seam in found]),
            ("cuts with sound across", [seam.carried for seam in found]),
            ("cuts with neither", [not seam.moving and not seam.carried for seam in found]),
        ):
            share = 100 * float(np.mean(good)) if good else 0.0
            numbers.append(Number(name, share, share, share, "%"))
    if answers:
        lines = load_answers(answers, listed.length)
        numbers += fortune(lines)
        mean = np.mean(lines, axis=0)
    return Measured(numbers, found, mean, listed)


def _change(old, new):
    """What the numbers of two versions allow us to say."""
    if old.name in ("neighbours alike", "readers agree"):
        return ""  # the first compares itself with chance, the second has no range
    if new.low > old.high:
        return "more"
    if new.high < old.low:
        return "less"
    return "the same, as far as this can tell"


def describe(new, old=None):
    """The table of numbers, then the places behind them."""
    before = {number.name: number for number in old.numbers} if old else {}
    rows = []
    for number in new.numbers:
        row = f"{number.name:28s} {number.value:7.2f} {number.unit:6s}"
        if number.high - number.low > 1e-9:
            row += f" ({number.low:.2f} to {number.high:.2f})"
        if number.name == "neighbours alike":
            inside = number.low <= number.value <= number.high
            alike = "short and long in groups" if number.value > 0 else "short and long in turn"
            row += " by chance: no pattern" if inside else f" by chance: {alike}"
        if number.name in before:
            was = before[number.name]
            change = _change(was, number)
            row = f"{row:66s} before {was.value:.2f}{', ' if change else ''}{change}"
        rows.append(row.rstrip())
    bare = [seam for seam in new.seams if not seam.moving and not seam.carried]
    if bare:
        rows += ["", "Cuts that nothing hides (fine where the place changes on purpose):"]
        rows += [f"  {seam.second:6.1f}  {seam.before} | {seam.after}" for seam in bare]
    if len(new.line):
        rows += ["", "Fortune of the main figure, -10 to 10, shot by shot:"]
        for shot, start, end in zip(new.shots, new.shots.starts, new.shots.starts[1:]):
            first = min(int(start), len(new.line) - 1)
            value = float(new.line[first : max(first + 1, int(end))].mean())
            left, right = max(0, round(-value)), max(0, round(value))
            bar = " " * (10 - left) + "-" * left + "|" + "+" * right
            rows.append(f"  {start:6.1f}  {shot.name[:14]:14s} {value:5.1f}  {bar}")
        start, end = _still(new.line)
        rows.append(f"  Nothing changes from {start} to {end} s.")
    return "\n".join(rows)
