"""A rubric that learns: questions for blind readers, and a record of what each one is worth.

A question is a line in a text file. Every answer is kept beside it. When people later say what was
really wrong with a version, that goes into a third file, and the record shows which questions saw
it. Only a question that has caught a real fault and has left a good version alone is trusted to
stop a version, and it earns that at each stage anew: a board can hide what a cut shows. So each
round makes the next one sharper, and no question gets power by sounding clever.

`learn` closes the circle. It reads what open readers wrote before they saw any question, says which
faults most of them named, and offers a question for each one that the list does not cover yet.

    NAME.txt         the questions
    NAME.jsonl       the answers, a line for each version and question
    NAME.known.txt   what is really true: `name | version | fault or fine`
"""

import json
import re
from pathlib import Path
from typing import NamedTuple

from videotools import review

TEMPLATE = Path(__file__).parent / "prompts" / "rubric.txt"
ORDER = tuple(review.STAGES)
SHARE = 0.5
NAMED = 0.75
TRUSTED, NOISY, BLIND, NEW = "trusted", "cries wolf", "blind", "on trial"


class Check(NamedTuple):
    """One question. `stage` is the earliest at which it can be answered, `good` is yes or no."""

    name: str
    stage: str
    good: str
    question: str


def _rows(path, width):
    """The lines of a table with `width` cells, without remarks and empty lines."""
    for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        cells = [cell.strip() for cell in line.split("|")]
        if len(cells) != width or not all(cells):
            raise ValueError(f"{Path(path).name}, line {number}: it needs {width} filled cells.")
        yield number, cells


def _one_of(path, number, value, allowed):
    if value not in allowed:
        raise ValueError(f"{path.name}, line {number}: {value!r} is none of {', '.join(allowed)}.")


def load(path):
    """Read the questions."""
    path, checks = Path(path), {}
    for number, cells in _rows(path, 4):
        check = Check(*cells)
        _one_of(path, number, check.stage, ORDER)
        _one_of(path, number, check.good, ("yes", "no"))
        if not re.fullmatch(r"[a-z][a-z0-9-]*", check.name):
            raise ValueError(f"{path.name}, line {number}: a name is one word in small letters.")
        if check.name in checks:
            raise ValueError(f"{path.name}, line {number}: {check.name!r} is there twice.")
        checks[check.name] = check
    if not checks:
        raise ValueError(f"{path.name} has no questions.")
    return list(checks.values())


def load_known(path, checks):
    """Read what is really true, as {(name, version): True if it is a fault}."""
    path, names = Path(path).with_suffix(".known.txt"), [check.name for check in checks]
    known = {}
    if path.exists():
        for number, (name, version, truth) in _rows(path, 3):
            _one_of(path, number, name, names)
            _one_of(path, number, truth, ("fault", "fine"))
            known[name, version] = truth == "fault"
    return known


def load_answers(path, checks):
    """Read the kept answers, the last one for each version, stage and question.

    An answer to a question that was worded differently says nothing about the present one.
    """
    path, asked = Path(path).with_suffix(".jsonl"), {check.name: check for check in checks}
    kept = {}
    for line in path.read_text(encoding="utf-8").splitlines() if path.exists() else []:
        entry = json.loads(line)
        check = asked.get(entry["name"])
        if check and check.question == entry["question"] and check.good == entry["good"]:
            key = entry["version"], entry["stage"], entry["name"]
            kept.pop(key, None)
            kept[key] = entry
    return list(kept.values())


def start(path):
    """Write an example, but never over an existing file."""
    with open(path, "x", encoding="utf-8") as file:
        file.write(TEMPLATE.read_text(encoding="utf-8"))


def parse(text, checks):
    """Read one reader's answers as {name: (True for yes, what they wrote after it)}."""
    found = {}
    for check in checks:
        name = re.escape(check.name)
        answer = re.search(
            rf"^\W*{name}\W*:\W*(yes|no)\b\W*(.*)$", text, re.MULTILINE | re.IGNORECASE
        )
        if answer:
            found[check.name] = answer[1].lower() == "yes", answer[2].strip()
    return found


def failed(entry):
    """Half of the readers are enough: a fault that two of four see is repaired."""
    return entry["bad"] >= SHARE * entry["of"]


def standing(check, stage, answers, known):
    """What a question has proved at one stage: its standing, and the versions behind it."""
    right, wolf, missed, caught, spared = [], [], [], 0, 0
    for entry in answers:
        truth = known.get((check.name, entry["version"]))
        if (entry["name"], entry["stage"]) != (check.name, stage) or truth is None:
            continue
        label = f"{'fault' if truth else 'fine'} in {entry['version']}"
        if failed(entry) == truth:
            right.append(label)
            caught, spared = caught + truth, spared + (not truth)
        else:
            (missed if truth else wolf).append(label)
    if wolf or missed:
        return (NOISY if len(wolf) >= len(missed) else BLIND), wolf + missed
    return (TRUSTED if caught and spared else NEW), right


def ask(path, folder, version, stage="cut", count=4, model="sonnet", leaks=()):
    """Ask readers every question this stage can answer, keep the answers, and judge the version."""
    path, checks = Path(path), load(path)
    known, before = load_known(path, checks), load_answers(path, checks)
    now = [check for check in checks if ORDER.index(check.stage) <= ORDER.index(stage)]
    if not now:
        raise ValueError(f"No question in {path.name} can be answered at the stage {stage!r}.")
    prompt = review.prompt_for("rubric", stage)
    prompt += "\n".join(f"{check.name}: {check.question}" for check in now) + "\n"
    results = review.ask(folder, "rubric", count, model, leaks, stage, prompt)
    readers = [parse(result.text, now) for result in results if not result.problem]
    thrown = [result.problem for result in results if result.problem]
    lines, wrong, fresh = [], False, []
    for check in now:
        said = [reader[check.name] for reader in readers if check.name in reader]
        if 2 * len(said) <= count:
            lines.append(f"NO ANSWER  {check.name}: only {len(said)} of {count} readers")
            wrong = True
            continue
        bad = [text for yes, text in said if yes != (check.good == "yes")]
        entry = {"version": version, "stage": stage, **check._asdict()}
        entry.update(stage=stage, bad=len(bad), of=len(said), where=bad)
        fresh.append(entry)
        state = standing(check, stage, before, known)[0]
        stops = failed(entry) and state == TRUSTED
        wrong = wrong or stops
        word = "WRONG" if stops else "LOOK" if failed(entry) else "fine"
        lines.append(f"{word:9}  {check.name}: {len(bad)} of {len(said)} against it ({state})")
        lines += [f"             {text}" for text in bad if failed(entry)]
    with open(path.with_suffix(".jsonl"), "a", encoding="utf-8") as file:
        file.writelines(json.dumps(entry, ensure_ascii=False) + "\n" for entry in fresh)
    lines += [f"One reader was left out: {problem}" for problem in thrown]
    return "\n".join(lines), wrong


def learn(path, files, version, model="sonnet", leaks=()):
    """Turn what open readers wrote into truths about a version, and into new questions.

    Nothing is written to the files. A truth gives a question its power, so somebody looks first.
    What nobody mentioned is only offered as a remark: silence is a weak proof that it is fine.
    """
    checks, files = load(path), [Path(file) for file in files]
    if len(files) < 3:
        raise ValueError("Three readers are the least that can agree: name more answers.")
    known, need = load_known(path, checks), NAMED * len(files)
    faults = [f"{c.name} (bad: {'no' if c.good == 'yes' else 'yes'}): {c.question}" for c in checks]
    text = ["\nThe known faults:", *faults]
    for number, file in enumerate(files, 1):
        text += [f"\nViewer {number}:", file.read_text(encoding="utf-8").strip()]
    result = review.answer("learn", "\n".join(text), model, leaks)
    if result.problem:
        raise ValueError(f"The answers could not be compared: {result.problem}.")
    lines = [f"For {Path(path).with_suffix('.known.txt').name}, after a look at the film:"]
    for check in checks:
        found = re.search(rf"^\W*{re.escape(check.name)}\W*:(.*)$", result.text, re.MULTILINE)
        if not found:
            lines.append(f"# {check.name} | {version} | no answer")
            continue
        named = _viewers(found[1], len(files))
        truth = "fault" if named >= need else "fine" if not named else ""
        clash = known.get((check.name, version)) not in (None, truth == "fault") and truth
        line = f"{check.name} | {version} | {truth or 'open'}"
        line = line if truth == "fault" else "# " + line
        lines.append(line + "   <- the file says otherwise" * bool(clash))
        lines[-1] = f"{lines[-1]:45} {named} of {len(files)}"
    lines.append(f"\nFor {Path(path).name}, faults it does not cover:")
    for row in re.findall(r"^\W*NEW\s*\|(.*)$", result.text, re.MULTILINE):
        cells = [cell.strip() for cell in row.split("|")]
        if len(cells) == 4 and _viewers(cells[0], len(files)) >= need:
            name = re.sub(r"[^a-z0-9-]", "", cells[1].lower())
            lines += [f"{name} | board | no | {cells[2]}", f"    # {cells[3]}"]
    return "\n".join(lines + ["none"] * lines[-1].endswith("cover:"))


def _viewers(text, count):
    """How many different viewers a list like `1, 3` names."""
    return len({int(n) for n in re.findall(r"\d+", text)} & set(range(1, count + 1)))


def report(path):
    """What every question has proved, and how early the real faults were found."""
    checks = load(path)
    known, answers = load_known(path, checks), load_answers(path, checks)
    lines = []
    for check in checks:
        for stage in ORDER[ORDER.index(check.stage) :]:
            mine = [e for e in answers if (e["name"], e["stage"]) == (check.name, stage)]
            if not mine and stage != check.stage:
                continue
            state, versions = standing(check, stage, answers, known)
            what = "wrong about" if state in (NOISY, BLIND) else "right about"
            proof = f", {what} {', '.join(versions)}" if versions else ""
            lines.append(f"{state:10}  {check.name} ({stage}): asked {len(mine)} times{proof}")
    early, late, never = [], [], []
    for (name, version), fault in known.items():
        if not fault:
            continue
        check = next(check for check in checks if check.name == name)
        stages = [
            ORDER.index(entry["stage"])
            for entry in answers
            if (entry["name"], entry["version"]) == (name, version) and failed(entry)
        ]
        first = ORDER.index(check.stage)
        group = never if not stages else early if min(stages) == first else late
        group.append(f"{name} in {version}")
    lines.append(f"\nReal faults: {len(early) + len(late) + len(never)}")
    for text, group in (
        ("found at the earliest stage", early),
        ("found later than possible", late),
        ("not found by its question", never),
    ):
        lines.append(f"  {len(group)} {text}" + (f": {', '.join(group)}" if group else ""))
    return "\n".join(lines)
