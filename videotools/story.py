"""Checks a story before it is made: does every beat follow from an earlier one?

The story is a table with one beat per line. A machine reads only what the table says. It cannot
tell whether a reason is good or a line is funny; it finds the reasons that are missing.
"""

import re
from pathlib import Path
from typing import NamedTuple

TEMPLATE = Path(__file__).parent / "prompts" / "story.txt"
HEAD = ("plot", "hero", "want", "obstacle", "cast")
KINDS = ("say", "do", "sound", "title")
COLUMNS = 9
GREETING = re.compile(r"\b(hello|hi|hey|good morning|i'm here|i am here)\b", re.IGNORECASE)
FILLER = frozenset(
    """
    a an the i i'm you he she it we they is isn't are am was be to of in on at and or but not no
    so this that there here my your his her its our do does how what who all for from with me
    him them up out oh ok okay well just really
    """.split()
)


class Beat(NamedTuple):
    """One thing that happens, why it happens, and what the viewer knows before and after it."""

    id: str
    who: str
    kind: str
    heat: int
    text: str
    because: list
    needs: list
    gives: list
    marks: dict


class Finding(NamedTuple):
    """`wrong` has to be repaired, otherwise a person should look at it."""

    wrong: bool
    rule: str
    beat: str
    text: str


def parse(text, name="story"):
    """Read the head and the beats of a story table."""
    head, beats = {}, []
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "|" not in line:
            key, _, value = line.partition(":")
            head[key.strip()] = value.strip()
            continue
        cells = [cell.strip() for cell in line.split("|")]
        if len(cells) != COLUMNS:
            raise ValueError(f"{name}, line {number}: {len(cells)} columns instead of {COLUMNS}.")
        if cells[2] not in KINDS:
            raise ValueError(f"{name}, line {number}: {cells[2]!r} is none of {', '.join(KINDS)}.")
        if cells[3] not in list("012345"):
            raise ValueError(f"{name}, line {number}: the heat has to be a number from 0 to 5.")
        because, needs, gives, marks = (cell.replace(",", " ").split() for cell in cells[5:])
        pairs = (mark.partition(":") for mark in marks)
        named = {key: value.replace("_", " ") for key, _, value in pairs}
        beats.append(Beat(*cells[:3], int(cells[3]), cells[4], because, needs, gives, named))
    ids = [beat.id for beat in beats]
    if twice := sorted({i for i in ids if ids.count(i) > 1}):
        raise ValueError(f"{name}: more than one beat is called {', '.join(twice)}.")
    return head, beats


def _words(text):
    return {word for word in re.findall(r"[a-z']+", text.lower()) if word not in FILLER}


def _cast(head):
    """The names of the cast, from the weakest to the most powerful."""
    return [name.strip() for name in head.get("cast", "").split(">") if name.strip()]


def _check_causes(beats):
    place = {beat.id: i for i, beat in enumerate(beats)}
    for i, beat in enumerate(beats):
        if not beat.because:
            yield Finding(
                True,
                "cause",
                beat.id,
                "comes after the beat before it, but not because of anything",
            )
        for cause in beat.because:
            if cause == "start":
                if i:
                    yield Finding(True, "cause", beat.id, "only the first beat may start by itself")
            elif cause not in place:
                yield Finding(True, "cause", beat.id, f'its cause "{cause}" is not in the story')
            elif place[cause] >= i:
                yield Finding(True, "cause", beat.id, f'its cause "{cause}" comes later')
        nearest = max((place[c] for c in beat.because if place.get(c, i) < i), default=i)
        if i - nearest > 4:
            yield Finding(
                False,
                "cause",
                beat.id,
                f"its cause is {i - nearest} beats back: is it still in mind?",
            )


def _check_knowledge(beats):
    known = set()
    needed = {fact for beat in beats for fact in beat.needs}
    for i, beat in enumerate(beats):
        for fact in beat.needs:
            if fact not in known:
                yield Finding(True, "set-up", beat.id, f'the viewer cannot know "{fact}" yet')
        if "reveal" in beat.marks:
            signs = {fact for b in beats[:i] if "plant" in b.marks for fact in b.gives}
            if not signs & set(beat.needs):
                yield Finding(True, "plant", beat.id, "a reveal without a small sign before it")
        for fact in beat.gives:
            if fact not in needed and fact not in known:
                yield Finding(False, "pay-off", beat.id, f'"{fact}" is set up and never used')
            known.add(fact)


def _check_lines(beats):
    for i, beat in enumerate(beats):
        if beat.kind != "say":
            continue
        own = [b for b in beats[:i] if b.who == beat.who]
        before = own[-1].heat if own else 1
        pushes = [b for b in beats[max(0, i - 2) : i] if "push" in b.marks and b.who != beat.who]
        if beat.heat - before >= 3 and not any(b.id in beat.because for b in pushes):
            text = f"{beat.who} goes from {before} to {beat.heat} and nobody has pushed"
            yield Finding(True, "trigger", beat.id, text)
        if (
            GREETING.search(beat.text)
            and any(b.kind == "say" for b in own)
            and "echo" not in beat.marks
        ):
            yield Finding(
                True, "greeting", beat.id, f"{beat.who} has spoken already and arrives again"
            )
        for other in (b for b in beats[:i] if b.kind == "say" and b.id != beat.marks.get("echo")):
            one, two = _words(other.text), _words(beat.text)
            if one and two and len(one & two) / len(one | two) >= 0.6:
                yield Finding(False, "repeat", beat.id, f'says nearly the same as "{other.id}"')
        longest = max(len(part.split()) for part in re.split(r"[.!?]+", beat.text))
        if longest > 12:
            yield Finding(False, "length", beat.id, f"{longest} words in one breath")
        if "?" in beat.text and not any(beat.id in b.because for b in beats[i + 1 : i + 5]):
            yield Finding(
                False, "answer", beat.id, "a question that nothing answers, not even a look"
            )


def _check_shape(head, beats):
    leading = {cause for beat in beats for cause in beat.because}
    needed = {fact for beat in beats for fact in beat.needs}
    for beat in beats[:-1]:
        if beat.id not in leading and not needed & set(beat.gives) and "react" not in beat.marks:
            yield Finding(False, "needless", beat.id, "nothing follows from it")
    wants = [i for i, beat in enumerate(beats) if "want" in beat.marks]
    if not wants:
        yield Finding(True, "want", "-", "nowhere do we see what the hero wants")
    elif wants[0] > max(3, 0.15 * len(beats)):
        text = f"we see what the hero wants only at beat {wants[0] + 1} of {len(beats)}"
        yield Finding(True, "want", beats[wants[0]].id, text)
    caught = [i for i, beat in enumerate(beats) if "caught" in beat.marks]
    if not caught:
        yield Finding(True, "caught", "-", "the hero is never caught, so nothing is at stake")
    for i in caught:
        if not any(b.who == head.get("hero") and "acts" in b.marks for b in beats[i + 1 : i + 5]):
            yield Finding(
                True, "caught", beats[i].id, "the hero does nothing about it in the next four beats"
            )
    for name in _cast(head):
        if not any(beat.who == name or beat.who.startswith(f"{name}'") for beat in beats):
            yield Finding(False, "cast", "-", f"{name} is in the cast and does nothing")
    last = beats[-1]
    early = {fact for beat in beats[: int(0.4 * len(beats)) + 1] for fact in beat.gives}
    if "last" not in last.marks:
        yield Finding(True, "end", last.id, 'the last beat is not marked "last"')
    elif not early & set(last.needs):
        yield Finding(True, "end", last.id, "the end pays off nothing from the first part")


def _check_joke(head, beats):
    """A running joke has to reach three people, everybody in the cast, and the last one last."""
    reached = [beat.marks["joke"] for beat in beats if beat.marks.get("joke")]
    if not reached:
        if head.get("joke"):
            yield Finding(False, "joke", "-", "the running joke reaches nobody")
        return
    if len(set(reached)) < 3:
        text = f"the running joke reaches {len(set(reached))} people, three make a row"
        yield Finding(False, "joke", "-", text)
    cast = _cast(head)
    for name in cast:
        if name not in reached:
            yield Finding(False, "joke", "-", f"the running joke never reaches {name}")
    if cast and cast[-1] in reached and reached[-1] != cast[-1]:
        text = f"the running joke ends with {reached[-1]} and not with {cast[-1]}"
        yield Finding(False, "joke", "-", text)


def check(head, beats):
    """All findings, those that have to be repaired first."""
    missing = [key for key in HEAD if head.get(key, "?").startswith("?") or not head[key]]
    found = [Finding(True, "head", "-", f'"{key}" is not named') for key in missing]
    if not beats:
        return [*found, Finding(True, "head", "-", "there are no beats")]
    found += [
        *_check_causes(beats),
        *_check_knowledge(beats),
        *_check_lines(beats),
        *_check_shape(head, beats),
        *_check_joke(head, beats),
    ]
    return sorted(found, key=lambda finding: not finding.wrong)


def ripple(old, new):
    """The beats that lean on something changed, added or taken out, each with the reasons."""
    before, after = {beat.id: beat for beat in old}, {beat.id: beat for beat in new}
    changed = {i for i in before if i not in after or after[i].text != before[i].text}
    added = set(after) - set(before)
    lost = {fact for beat in old for fact in beat.gives} - {
        fact for beat in new for fact in beat.gives
    }
    found = {}
    for previous, beat in zip([None, *new], new):
        former = before.get(beat.id)
        causes = dict.fromkeys([*beat.because, *(former.because if former else [])])
        reasons = []
        for cause in causes:
            if cause in changed or cause in added:
                state = "new" if cause in added else "changed" if cause in after else "gone"
                reasons.append(f'its cause "{cause}" is {state}')
        reasons += [
            f'nothing tells the viewer "{f}" any more'
            for f in (former.needs if former else [])
            if f in lost
        ]
        if not reasons and previous and previous.id in changed | added and beat.kind == "say":
            reasons.append(f'it now follows "{previous.id}"')
        if reasons:
            found[beat.id] = reasons
    return found


def script(beats):
    """The bare script, as a stranger gets it: no reasons and no marks."""
    lines = []
    for number, beat in enumerate(beats, 1):
        text = {"say": f'{beat.who.upper()}: "{beat.text}"', "title": f"[writing] {beat.text}"}
        lines.append(f"{number}. {text.get(beat.kind, f'({beat.text})')}")
    return "\n".join(lines)


def report(path, old=None):
    """A readable list of the findings, and how many have to be repaired."""
    head, beats = parse(Path(path).read_text(encoding="utf-8"), path)
    found = check(head, beats)
    lines = [
        f"{'WRONG' if f.wrong else 'look':5}  {f.rule:8}  {f.beat:10}  {f.text}" for f in found
    ]
    if old:
        former = parse(Path(old).read_text(encoding="utf-8"), old)[1]
        for beat, reasons in ripple(former, beats).items():
            lines.append(f"again  {'ripple':8}  {beat:10}  {'; '.join(reasons)}")
    wrong = sum(finding.wrong for finding in found)
    lines.append(f"{len(beats)} beats, {wrong} wrong, {len(found) - wrong} to look at")
    return "\n".join(lines), wrong


def start(path):
    """Write an example table to fill in. An existing file is never replaced."""
    with open(path, "x", encoding="utf-8") as file:
        file.write(TEMPLATE.read_text(encoding="utf-8"))
