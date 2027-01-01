"""Every check of a finished cut in one go, with the shot and the second of each finding.

WRONG breaks a fixed rule. LOOK is for a person to decide, because it can be the joke. MISSING
could not be checked. It measures: whether people move, act and speak well still needs a person.
"""

import json
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import NamedTuple

import numpy as np

from videotools import delivery, ffmpeg, glitches, joins, rooms, shots, talk, words

LOUDNESS = (-16.0, -13.0)  # LUFS, for a film that is watched on a phone
PEAK = -1.0  # dB
JOIN = 2.0  # levels of light that may change at a cut inside one place
STILL = 1.0  # seconds without any movement
MIMED = 0.2  # seconds in which lips may move without their voice


class Finding(NamedTuple):
    """One thing that was found."""

    state: str
    kind: str
    second: float
    shot: str
    text: str


class Cut:
    """A finished video, its edit list and the two files that say what should be in it."""

    def __init__(self, video, edit, lines=None, order=None):
        self.video, self.edit = str(video), str(edit)
        self.shots = shots.load(edit)
        self.lines = lines or _beside(edit, "talk.json")
        order = order or _beside(edit, "order.json")
        self.order = json.loads(Path(order).read_text(encoding="utf-8")) if order else None
        self.fps = ffmpeg.video_info(video)[2]
        self.frames = ffmpeg.frames(video, rooms.WIDTH, rooms.HEIGHT)

    def span(self, index):
        """First frame of a shot and the one behind its last."""
        first, last = (round(at * self.fps) for at in self.shots.starts[index : index + 2])
        return min(first, len(self.frames) - 1), min(last, len(self.frames))

    def found(self, state, kind, second, text):
        """A finding in the shot that is seen at this second."""
        return Finding(state, kind, float(second), self.shots.at(second), text)


def _beside(edit, name):
    path = Path(edit).with_name(name)
    return path if path.exists() else None


def loudness(video):
    """The loudness of the whole video in LUFS and its highest peak in dB."""
    command = ["ffmpeg", "-nostdin", "-hide_banner", "-i", video, "-vn"]
    command += ["-af", "ebur128=peak=true", "-f", "null", "-"]
    text = subprocess.run(command, capture_output=True, text=True, check=False).stderr
    text = text[text.rfind("Summary:") :]
    found = [re.search(rf"{name}:\s+(-?[\d.]+|-inf)", text) for name in ("I", "Peak")]
    return tuple(float(match[1]) if match else float("-inf") for match in found)


def check_loudness(level, peak):
    """Whether a video is about as loud as others, and has room to its peak."""
    low, high = LOUDNESS
    if not low <= level <= high:
        text = f"the loudness is {level} LUFS, wanted {low:.0f} to {high:.0f}"
        yield Finding("WRONG", "file", 0, "", text)
    if peak > PEAK:
        yield Finding("WRONG", "file", 0, "", f"the peak is {peak} dB, wanted {PEAK} or lower")


def check_file(cut):
    """What `delivery` finds, the loudness, and whether the edit list belongs to the video."""
    result = delivery.check(cut.video, cut.shots.at)[0]
    for text in result.faults:
        yield Finding("WRONG", "file", 0, "", text)
    longer = len(cut.frames) / cut.fps - cut.shots.length
    if abs(longer) > 0.1:
        text = f"the video is {longer:+.2f} s longer than its edit list: doubt every second below"
        yield Finding("WRONG", "file", 0, "", text)
    yield from check_loudness(*loudness(cut.video))


def check_talk(cut):
    """What `talk` finds in the conversation."""
    if not cut.lines:
        yield Finding("MISSING", "talk", 0, "", "no talk.json beside the edit list")
        return
    for note in talk.check(*talk.load(cut.edit, cut.lines)):
        # A line may run on over a cut on purpose. Speed and length are for `talk` itself.
        if note.kind in ("WAIT", "LOUD", "BURIED") or (
            note.kind == "CUTOFF" and "comes -" not in note.text
        ):
            yield Finding("LOOK", "talk", note.second, note.shot, note.text)


def find_mimed(listed, spoken):
    """Moments of a clip in which somebody speaks, shown a second time without the voice.

    It happens when a take with a line also fills a silent shot, often in a small window.
    """
    spans = list(zip(listed, listed.starts, listed.starts[1:]))
    for line in spoken:
        for shot, start, end in spans:
            first, last = max(start, line.start), min(end, line.end)
            if shot.grid or len(shot.clips) != 1 or last - first < MIMED:
                continue
            clip, begin = shot.clips[0]
            moved = begin - start  # from a second of the film to a second of the clip
            for other, from_, to in spans:
                for again, at in other.clips:
                    low = max(first + moved, at) - at + from_
                    high = min(last + moved, at + to - from_) - at + from_
                    heard = low < line.end and line.start < high
                    if again == clip and high - low >= MIMED and not heard:
                        yield low, other.name, line


def check_mimed(cut):
    """Whether lips speak a line in a shot in which it is not heard."""
    if not cut.lines:
        return
    for second, shot, line in find_mimed(*talk.load(cut.edit, cut.lines)[:2]):
        text = f'{line.who} is seen saying "{line.text}" without a sound, the take of {line.shot}'
        yield Finding("LOOK", "lips", second, shot, text)


def _hear_again(video, spoken, missing):
    """Hear a line alone. A recognizer loses words in a mix that a person understands."""
    with tempfile.TemporaryDirectory(prefix="cut-") as folder:
        files = []
        for index in missing:
            start = max(0, spoken[index].start - 0.1)
            end = start + 1.1 + 0.5 * len(words.split(spoken[index].text))
            if index + 1 < len(spoken):
                end = min(end, spoken[index + 1].start - 0.05)
            files.append(Path(folder) / f"{index}.wav")
            part = ["-ss", f"{start:.2f}", "-t", f"{max(end - start, 0.2):.2f}", "-i", video]
            ffmpeg.run("ffmpeg", *part, "-vn", "-ac", 1, files[-1])
        again = words.hear(files)
    left = {}
    for (index, lost), heard in zip(missing.items(), again):
        known = {bare for word in heard for bare in words.split(word.text)}
        lost = [word for word in lost if word not in known]
        if lost:
            left[index] = lost
    return left


def compare_words(spoken, heard):
    """Words of each line that were not heard, and words that are in no line, in groups."""
    wanted = [(i, word) for i, line in enumerate(spoken) for word in words.split(line.text)]
    known = [(word.start, bare) for word in heard for bare in words.split(word.text)]
    lost, extra = words.differ([word for _, word in wanted], [word for _, word in known])
    missing = {}
    for place in lost:
        index, word = wanted[place]
        missing.setdefault(index, []).append(word)
    groups = []
    for second, word in (known[place] for place in extra):
        # Close to a line it is a slip of the recognizer, which writes another word.
        if any(
            line.start - 0.6 <= second <= line.start + 0.6 + 0.45 * len(words.split(line.text))
            for line in spoken
        ):
            continue
        if groups and second - groups[-1][-1][0] < 1.5:
            groups[-1].append((second, word))
        else:
            groups.append([(second, word)])
    return missing, groups


def check_words(cut):
    """Whether every line can be understood in the finished mix, and nobody says anything else."""
    if not cut.lines:
        return
    if not words.recognizer():
        yield Finding("MISSING", "words", 0, "", "nothing here can hear words, see `takes --help`")
        return
    spoken = talk.load(cut.edit, cut.lines)[1]
    missing, groups = compare_words(spoken, words.hear([cut.video])[0])
    for index, lost in (_hear_again(cut.video, spoken, missing) if missing else {}).items():
        line = spoken[index]
        text = f'{line.who}, "{line.text}": not understood: {" ".join(lost)}'
        yield Finding("LOOK", "words", line.start, line.shot, text)
    for group in groups:
        said = " ".join(word for _, word in group)
        text = f'"{said}" is heard here, but is in none of the lines'
        yield cut.found("WRONG" if len(group) > 1 else "LOOK", "words", group[0][0], text)


def check_order(cut):
    """Whether each cause comes before its effect, and no place is shown the wrong way round."""
    names = [shot.name for shot in cut.shots]
    if cut.order is None:
        text = 'no order.json beside the edit list, [["cause", "effect"], ...]'
        yield Finding("MISSING", "order", 0, "", text)
    for cause, effect in cut.order or []:
        if cause in names and effect in names and names.index(cause) > names.index(effect):
            second = cut.shots.starts[names.index(effect)]
            yield Finding("WRONG", "order", second, effect, f"{cause} must come before it")
    middles = np.stack([cut.frames[sum(cut.span(i)) // 2] for i in range(len(names))])
    small = middles.reshape(-1, rooms.HEIGHT // 4, 4, rooms.WIDTH // 4, 4, 3).mean((2, 4))

    def bare(pictures):
        flat = pictures.reshape(len(pictures), -1)
        flat = flat - flat.mean(1, keepdims=True)
        return flat / np.maximum(np.linalg.norm(flat, axis=1, keepdims=True), 1e-6)

    alike = bare(small) @ bare(small).T
    turned = bare(small[:, :, ::-1]) @ bare(small).T
    np.fill_diagonal(alike, -1)
    np.fill_diagonal(turned, -1)
    for i in np.flatnonzero((turned.max(1) > 0.6) & (turned.max(1) > alike.max(1) + 0.1)):
        text = "left and right are changed against the other shots of this place"
        yield Finding("WRONG", "order", cut.shots.starts[i], names[i], text)


def check_light(cut):
    """What `rooms` finds, and smaller jumps at a cut inside one place, where they show most."""
    seen = set()
    places = rooms.judge(rooms.views(cut.frames, cut.shots, cut.fps))
    judged = [row for _, found in places for row in found]
    unlike = {row.view.name for row in judged if row.unlike}
    for row in judged:
        shot = cut.shots.at(row.view.start)
        # The way back from a wrong shot is no second fault.
        back = row.jumps and not row.unlike and row.before.name in unlike
        if not (row.jumps or row.unlike) or back or shot in seen:
            continue
        seen.add(shot)
        change = row.change if row.unlike else row.step
        than = "than usual in this place" if row.unlike else f"than in {row.before.name}"
        text = f"light {change.light:+.1f}, tint {change.tint:.1f} {than}"
        text += f", contrast x{change.contrast:.2f}"
        yield Finding("LOOK", "light", row.view.start, shot, text)
    listed = list(cut.shots)
    for i in range(1, len(listed)):
        if listed[i].grid or listed[i - 1].grid or listed[i].name in seen:
            continue
        (first, last), (start, end) = cut.span(i - 1), cut.span(i)
        before = rooms.view("", 0, cut.frames[max(first, last - 5) : last - 1])
        after = rooms.view("", 0, cut.frames[start + 1 : min(end, start + 5)])
        change = rooms.compare(before, after, least=0.8)
        if change and change.size > JOIN:
            text = f"the light jumps at the cut: {change.light:+.1f}, tint {change.tint:.1f}"
            yield Finding("LOOK", "light", cut.shots.starts[i], listed[i].name, text)


def check_picture(cut):
    """Single wrong frames, jumps inside a shot, and shots that stand still."""
    frames = cut.frames[..., 1]
    frames = frames.reshape(-1, rooms.HEIGHT // 2, 2, rooms.WIDTH // 2, 2)
    frames = frames.mean((2, 4), dtype=np.float32)
    for i in glitches.find_flashes(frames):
        yield cut.found("LOOK", "picture", i / cut.fps, "a single frame that does not belong")
    apart = np.abs(np.diff(frames, axis=0))
    moved, moving = apart.mean((1, 2)), (apart > 6).mean((1, 2))
    for i, shot in enumerate(cut.shots):
        first, last = cut.span(i)
        steps, latest = moved[first : last - 1], -1.0
        for k in range(1, len(steps) - 2):
            usual = max(float(np.median(steps[max(0, k - 4) : k + 5])), 0.15)
            second = (first + k + 1) / cut.fps
            if steps[k] > max(3.2 * usual, 1.2):
                if second - latest > 0.35:
                    yield Finding("LOOK", "picture", second, shot.name, "the picture jumps")
                latest = second
        run = longest = 0
        for moves in moving[first : last - 1]:
            run = run + 1 if moves < 0.0005 else 0
            longest = max(longest, run)
        if longest > STILL * cut.fps:
            text = f"the picture stands still for {longest / cut.fps:.1f} s"
            yield Finding("LOOK", "picture", cut.shots.starts[i], shot.name, text)


def check_joins(cut):
    """Two poses laid over each other, hops and false zooms at the cuts, as `joins` finds them."""
    planned = joins.kinds(cut.edit, cut.shots, cut.fps)
    for fault, second, name, join in joins.find(cut.frames, cut.shots, cut.fps, planned):
        yield Finding("LOOK", "join", second, name, joins.explain(fault, join))


CHECKS = (
    check_file,
    check_talk,
    check_mimed,
    check_words,
    check_order,
    check_light,
    check_picture,
    check_joins,
)


def check(cut):
    """All findings in the order of the video."""
    with ThreadPoolExecutor(len(CHECKS)) as pool:
        parts = list(pool.map(lambda one: list(one(cut)), CHECKS))
    return sorted((found for part in parts for found in part), key=lambda found: found.second)


def _key(found):
    """What makes two findings the same one, although a number in them has changed a little."""
    return found.kind, found.shot, re.sub(r"[-+]?[\d.]+", "", found.text)


def describe(found, old=()):
    """A readable list, and how many are WRONG. A LOOK that was in the old cut is only counted."""
    known = {_key(one) for one in old}
    lines = []
    for state in ("WRONG", "MISSING", "LOOK"):
        some = [one for one in found if one.state == state]
        new = [one for one in some if state != "LOOK" or _key(one) not in known]
        for one in new:
            place = f"{one.second:7.2f}  [{one.shot}] " if one.shot else " " * 9
            lines.append(f"{state:8}{one.kind:8}{place}{one.text}")
        if len(new) < len(some):
            lines.append(f"{'':8}{len(some) - len(new)} more to look at, as in the old cut")
    wrong = sum(one.state == "WRONG" for one in found)
    look = sum(one.state == "LOOK" for one in found)
    missing = sum(one.state == "MISSING" for one in found)
    lines.append(f"{wrong} wrong, {look} to look at, {missing} checks could not run")
    return "\n".join(lines), wrong


def report(video, edit, lines=None, order=None, old=None):
    """Check a cut, and compare it with an older one when `old` is (video, edit list)."""
    before = check(Cut(*old)) if old else ()
    return describe(check(Cut(video, edit, lines, order)), before)
