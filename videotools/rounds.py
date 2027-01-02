"""One round of a film in one command: build it, check it, let blind readers see it, compare it.

A round costs the most time when its steps are started by hand, and when nobody can say whether the
new version is better. Here a broken cut never reaches a reader, and every round leaves its numbers
in a table beside the earlier ones. The marks a version has to meet are written down before.

    round.json     what this film needs: see FIELDS
    board-N.txt    the storyboard of version N, judged before anything is filmed
    cut-N.mp4      the film of version N
    rounds.jsonl   the numbers of every round
    gate.json      whether the last board passed, for the programs that order new pictures
    work/rN/       the sheets, the answers and ROUND.txt, a copy of what was printed
"""

import json
import re
import shlex
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean

from videotools import board, cut, measure, review, rubric, shots, talk, timeline, words

FIELDS = {
    "build": [],  # commands that make the film; CUT is the file to write, PYTHON this Python
    "cut": "cut-{}.mp4",  # the name of the film, with {} for the version
    "edit": "film.json",  # its edit list
    "rubric": "",  # your questions for `videotools rubric`
    "name": "",  # goes before the version in the record of the rubric, for a film of many
    "readers": 4,  # how many for each kind of question
    "model": "sonnet",
    "leak": [],  # words no reader may have seen
    "marks": {},  # question of the rubric: how many readers may be against it
    "let_go": {},  # question: why it no longer counts
    "before": None,  # the version to compare with
}
STEPS = ("board", "build", "check", "read")
USUAL = ("build", "check", "read")
FAST, SLOW = 4, 1  # frames a second: to feel the timing, and as tested for the question `hold`
TELL = {
    "heart": ("HEART", "STAKES", "STRONGEST", "COLD", "CHEAP", "LOST", "SEND"),
    "hold": ("FIRST", "AGAIN", "LEAVE", "QUESTION", "RELEVANT", "SEND", "PROMISE"),
}
KEPT = ("cuts a minute", "middle shot length", "cuts with neither", "longest time without change")
BESIDE = ("talk.json", "order.json")  # what `videotools cut` looks for beside an edit list
NEAR = 0.7  # seconds by which a word may be heard outside its line
EARLY = 2.0  # seconds for a word that the line really has
SHOWN = 6  # rounds in the table


class Stopped(Exception):
    """The round ends here, and the reason is for a person to read."""


def load(folder):
    """Read round.json, with the usual value for everything it does not name."""
    path = Path(folder) / "round.json"
    found = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    unknown = sorted(set(found) - set(FIELDS))
    if unknown:
        raise ValueError(f"{path} names {', '.join(unknown)}; it may name {', '.join(FIELDS)}.")
    return {**FIELDS, **found}


def told(text, key):
    """What one reader wrote after KEY, as one line."""
    end = r"(?=^\W*[A-Z][A-Z0-9 -]+\W*:|\Z)"
    found = re.search(rf"^\W*{key}\b[^\n:]*:\W*(.*?){end}", text, re.MULTILINE | re.DOTALL)
    return " ".join(found[1].split()) if found else ""


def _plain(word):
    """A word without its marks, to compare two spellings of it."""
    return re.sub(r"\W", "", word).lower()


def voiced(heard, lines):
    """The heard words, with VOICE 2: before every line of the second voice.

    Readers see sheets and hear nothing. Without this they cannot tell who speaks, and a viewer can.
    A recognizer can hear a word more than a second too early, which puts it under the face of
    somebody else. The sound of a line says when it is spoken, so its words stay inside it.
    """
    numbers, marks, placed = {}, [], []
    for line in lines:
        number = numbers.setdefault(line.who, len(numbers) + 1)
        marks.append((line.start, f"VOICE {number}:"))
    for start, word in heard:
        near = []
        for line in lines:
            away = max(line.start - start, start - line.end, 0)
            own = _plain(word) in [_plain(one) for one in line.text.split()]
            if away <= (EARLY if own else NEAR):
                near.append((not own, away, line.start, line.end))
        if near:
            _, _, first, last = min(near)
            start = min(max(start, first), last)
        placed.append((start, word))
    return sorted([*marks, *placed], key=lambda word: word[0])


def hearts(texts):
    """The number from 0 to 10 of every reader who gave one."""
    found = [re.match(r"\d+(?:\.\d+)?", told(text, "HEART")) for text in texts]
    return [float(one[0]) for one in found if one]


def pulls(listed, texts):
    """How strongly each shot holds the readers, 0 to 10, as [(second, name, number or None)]."""
    readers = [found for found in (review.parse_hold(text)["pull"] for text in texts) if found]
    rows = []
    for shot, start, end in zip(listed, listed.starts, listed.starts[1:]):
        seen = []
        for stretches in readers:
            shares = [(max(0, min(end, to) - max(start, at)), pull) for at, to, pull in stretches]
            whole = sum(share for share, _ in shares)
            if whole:
                seen.append(sum(share * pull for share, pull in shares) / whole)
        rows.append((start, shot.name, mean(seen) if seen else None))
    return rows


def missed(marks, let_go, against):
    """The marks that were not met. A question nobody answered is not met either."""
    rows = []
    for name, most in marks.items():
        if name in let_go:
            continue
        if name not in against:
            rows.append(f"{name} (no answer)")
        elif against[name][0] > most:
            bad, of = against[name]
            rows.append(f"{name} ({bad} of {of}, at most {most})")
    return rows


def table(rounds):
    """The last rounds side by side: readers against each question, the heart, the numbers."""
    rounds = rounds[-SHOWN:]

    def row(name, cells):
        return f"  {name:30s}" + "".join(f"{cell:>10}" for cell in cells)

    def every(key):
        return dict.fromkeys(name for one in rounds for name in one[key])

    rows = [row("", [f"{one['stage']} {one['cut']}" for one in rounds])]
    for name in every("against"):
        said = [one["against"].get(name) for one in rounds]
        rows.append(row(name, [f"{pair[0]}/{pair[1]}" if pair else "-" for pair in said]))
    felt = [f"{mean(one['heart']):.1f}" if one["heart"] else "-" for one in rounds]
    rows.append(row("heart, 0 to 10", felt))
    for name in every("numbers"):
        found = [one["numbers"].get(name) for one in rounds]
        rows.append(row(name, ["-" if value is None else f"{value:.1f}" for value in found]))
    return "\n".join(rows)


class Round:
    """Version `version` of the film in `folder`."""

    def __init__(self, folder, version, say=print):
        self.folder, self.version, self.out = Path(folder), version, say
        self.set = load(folder)
        self.work = self._work(version)
        self.cut = self.folder / self.set["cut"].format(version)
        self.printed = []

    def _work(self, version):
        return self.folder / "work" / f"r{version}"

    def say(self, *lines):
        """Print it, and keep it for ROUND.txt."""
        for line in lines:
            self.printed.append(line)
            self.out(line)

    def edit(self, version=None):
        """The edit list of a version: its own copy if there is one."""
        kept = self._work(version or self.version) / "film.json"
        return kept if kept.exists() else self.folder / self.set["edit"]

    def answers(self, kind, version=None):
        """The kept answers of one kind."""
        folder = self._work(version or self.version) / "answers"
        return [path.read_text(encoding="utf-8") for path in sorted(folder.glob(f"{kind}-*.txt"))]

    def build(self):
        """Run the commands one after the other, and keep the edit list they leave."""
        for step in self.set["build"]:
            known = {"PYTHON": sys.executable}
            parts = [known.get(part, part) for part in shlex.split(step)]
            parts = [part.replace("CUT", str(self.cut)) for part in parts]
            try:
                done = subprocess.run(
                    parts, capture_output=True, text=True, check=False, stdin=subprocess.DEVNULL
                )
            except FileNotFoundError:
                raise Stopped(f"there is no program {parts[0]!r} for: {step}") from None
            said = (done.stdout + done.stderr).strip()
            if done.returncode:
                raise Stopped(f"{step}\n{said[-1500:]}")
            self.say(f"build  {step}: {(said.splitlines() or ['done'])[-1][:160]}")
        edit = self.folder / self.set["edit"]
        for source, name in ((edit, "film.json"), *((edit.parent / one, one) for one in BESIDE)):
            (self.work / name).unlink(missing_ok=True)  # never the talk of an older build
            if source.exists():
                shutil.copy(source, self.work / name)

    def check(self):
        """Every check of `videotools cut`. A fault stops the round before a reader sees it."""
        if not self.cut.exists():
            raise Stopped(f"there is no film {self.cut}")
        text, wrong = cut.report(self.cut, self.edit())
        (self.work / "cut.txt").write_text(text + "\n", encoding="utf-8")
        self.say(f"check  {text.splitlines()[-1]}")
        if wrong:
            faults = [line for line in text.splitlines() if line.startswith("WRONG")]
            raise Stopped("\n".join(["the cut has faults", *faults]))

    def _readers(self, folder, kind, stage):
        """Ask one kind of question. Who gave no usable answer is replaced once."""
        who = self.set["model"], self.set["leak"], stage

        def asked(count):
            found = review.ask(folder, kind, count, *who)
            for one in found:
                if kind == "hold" and not one.problem and not review.parse_hold(one.text)["pull"]:
                    one.problem = "it gave no numbers"
            return [one for one in found if not one.problem]

        good = asked(self.set["readers"])
        if len(good) < self.set["readers"]:
            good += asked(self.set["readers"] - len(good))
        review.save(good, self.work / "answers", kind)

    def _ask(self, stage, sheets):
        """All readers at the same time. Returns what the rubric says, and if it is wrong."""
        with ThreadPoolExecutor(len(sheets) + 1) as pool:
            jobs = [pool.submit(self._readers, sheets[kind], kind, stage) for kind in sheets]
            closed = None
            if self.set["rubric"]:
                who = self.set["readers"], self.set["model"], self.set["leak"]
                what = self.set["rubric"], sheets["heart"], self._label(), stage
                closed = pool.submit(rubric.ask, *what, *who)
            for job in jobs:
                job.result()
            return closed.result() if closed else ("", False)

    def _label(self):
        return f"{self.set['name']}-cut{self.version}".lstrip("-")

    def _learn(self):
        """What the open readers named by themselves, for the files of the rubric."""
        files = sorted((self.work / "answers").glob("heart-*.txt"))
        if not self.set["rubric"] or len(files) < 3:
            return
        who = self._label(), self.set["model"], self.set["leak"]
        try:
            self.say("", rubric.learn(self.set["rubric"], files, *who))
        except ValueError as problem:
            self.say("", str(problem))

    def _tell(self, kind):
        """What the readers wrote, line by line, beside the version before."""
        now, old = self.answers(kind), self.answers(kind, self.set["before"])
        self.say("", f"{kind}: {len(now)} usable of {self.set['readers']}")
        versions = (("before", old), ("now", now)) if self.set["before"] else (("now", now),)
        for key in TELL[kind]:
            for name, texts in versions:
                numbers = hearts(texts) if key == "HEART" else []
                said = [told(text, key)[:200] for text in texts]
                if texts:
                    line = f"{mean(numbers):.1f} of {numbers}" if numbers else " | ".join(said)
                    self.say(f"  {key} {name}: {line}")

    def _tell_pull(self):
        """The pull of every shot, old and new."""
        old = {}
        if self.set["before"] and self.answers("hold", self.set["before"]):
            listed = shots.load(self.edit(self.set["before"]))
            old = {
                row[1]: row[2] for row in pulls(listed, self.answers("hold", self.set["before"]))
            }
        self.say("", "pull of every shot, 0 to 10" + (", before and now" if old else ""))
        for second, name, now in pulls(shots.load(self.edit()), self.answers("hold")):
            was = "" if not old else "  new" if old.get(name) is None else f"{old[name]:5.1f}"
            number = "    -" if now is None else f"{now:5.1f}"
            self.say(
                f"  {second:6.1f}  {name[:14]:14s}{was}{number}  {'#' * round((now or 0) * 2)}"
            )

    def _measure(self, edit, video=None):
        """The numbers of this version, and of the one before if it can be measured."""

        def measured(version, listed, film):
            folder = self._work(version) / "answers"
            usable = any(map(measure.parse_fortune, self.answers("fortune", version)))
            return measure.measure(listed, film, folder if usable else None)

        new, old, before = measured(self.version, edit, video), None, self.set["before"]
        if before:
            film = self.folder / self.set["cut"].format(before)
            listed = self._work(before) / "film.json"
            listed = listed if listed.exists() else self.folder / f"board-{before}.txt"
            if listed.exists():
                filmed = video and film.exists() and listed.suffix == ".json"
                old = measured(before, listed, film if filmed else None)
        text = measure.describe(new, old)
        (self.work / "measure.txt").write_text(text + "\n", encoding="utf-8")
        self.say("", text)
        return {one.name: round(one.value, 2) for one in new.numbers if one.name in KEPT}

    def _score(self, stage, closed, numbers):
        """Add this round to the table, and hold it against its marks. Returns if it passed."""
        text, wrong = closed
        answers = re.findall(r"^\S+\s+([\w-]+): (\d+) of (\d+) against", text, re.MULTILINE)
        against = {name: [int(bad), int(of)] for name, bad, of in answers}
        path, old = self.folder / "rounds.jsonl", []
        if path.exists():
            old = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        rounds = [one for one in old if (one["cut"], one["stage"]) != (self.version, stage)]
        felt = hearts(self.answers("heart"))
        this = {"cut": self.version, "stage": stage, "against": against, "heart": felt}
        rounds.append({**this, "numbers": numbers})
        path.write_text("".join(json.dumps(one) + "\n" for one in rounds), encoding="utf-8")
        self.say("", "all rounds (readers against it)", table(rounds), "")
        self.say(*(f"let go: {name}, {why}" for name, why in self.set["let_go"].items()))
        lines = missed(self.set["marks"], self.set["let_go"], against)
        if wrong:
            lines.insert(0, "a trusted question is WRONG, or one has no answer")
        if not self.answers("heart"):
            lines.append("no usable answer of an open reader")
        self.say("NOT PASSED: " + ", ".join(lines) if lines else "PASSED")
        return not lines

    def read(self):
        """Ask the readers about the cut, and put old beside new."""
        if not self.cut.exists():
            raise Stopped(f"there is no film {self.cut}")
        heard = []
        if words.recognizer():
            heard = [(word.start, word.text) for word in words.hear([self.cut])[0]]
            lines = self.edit().parent / "talk.json"
            if lines.exists():
                heard = voiced(heard, talk.load(self.edit(), lines)[1])
        else:
            self.say("read   nothing here can hear words, so the sheets show none")
        fast, slow = self.work / "sheets", self.work / "sheets-slow"
        for folder, rate in ((fast, FAST), (slow, SLOW)):
            shutil.rmtree(folder, ignore_errors=True)
            timeline.write(self.cut, folder, rate, words=heard)
        closed = self._ask("cut", {"heart": fast, "fortune": fast, "hold": slow})
        if closed[0]:
            self.say("", "questions:", closed[0])
        self._learn()
        self._tell("heart")
        self._tell("hold")
        self._tell_pull()
        return self._score("cut", closed, self._measure(self.edit(), self.cut))

    def board(self):
        """Judge the storyboard, and open or close the gate for everything that is filmed."""
        source, gate = self.folder / f"board-{self.version}.txt", self.folder / "gate.json"
        state = {"stage": "board", "cut": self.version, "passed": False}
        gate.write_text(json.dumps(state) + "\n", encoding="utf-8")  # shut until it has passed
        made, _ = board.write(source, self.work / "board")
        self.say(f"board  {len(made)} shots, {made[-1].start + made[-1].seconds:.1f} s")
        sheets = self.work / "board"
        closed = self._ask("board", {"heart": sheets, "fortune": sheets})
        if closed[0]:
            self.say("", "questions:", closed[0])
        self._learn()
        self._tell("heart")
        passed = self._score("board", closed, self._measure(source))
        gate.write_text(json.dumps({**state, "passed": passed}) + "\n", encoding="utf-8")
        return passed

    def run(self, steps=USUAL):
        """Take the steps in their order. Returns whether the version passed them."""
        unknown = [step for step in steps if step not in STEPS]
        if unknown:
            raise ValueError(f"{unknown[0]!r} is none of {', '.join(STEPS)}.")
        self.work.mkdir(parents=True, exist_ok=True)
        passed = True
        try:
            for step in (one for one in STEPS if one in steps):
                passed = getattr(self, step)() is not False and passed
        except Stopped as reason:
            self.say(f"STOPPED: {reason}")
            passed = False
        finally:
            text = "\n".join(self.printed) + "\n"
            (self.work / "ROUND.txt").write_text(text, encoding="utf-8")
        return passed
