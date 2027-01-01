"""Asks isolated reviewers what is wrong with a video's timing or story.

Each reviewer is a separate Claude Code process in an empty temporary folder that holds nothing but
the sheets. It loads no settings, no project files and no memory, so it cannot know what anybody
else thought of the video. Everything it was given is then searched for words that would give an
opinion away.
"""

import json
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

PROMPTS = Path(__file__).parent / "prompts"
KINDS = ("timing", "meaning", "hold")


@dataclass
class Review:
    """What one reviewer answered. `problem` says why the answer must not be used."""

    text: str
    problem: str = ""


def read_transcript(lines):
    """Split a stream-json transcript into the answer, everything seen, and the files opened."""
    answer, seen, opened = "", [], set()
    for line in lines:
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        if event.get("type") == "result":
            answer = event.get("result") or ""
        message = event.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        for part in [content] if isinstance(content, str) else content or []:
            if isinstance(part, str):
                seen.append(part)
                continue
            if part.get("type") == "tool_use":
                opened.add(Path(str(part.get("input", {}).get("file_path", ""))).name)
            seen += [part[key] for key in ("text", "thinking") if isinstance(part.get(key), str)]
            inner = part.get("content")
            for piece in [{"text": inner}] if isinstance(inner, str) else inner or []:
                seen.append(piece.get("text", "") if isinstance(piece, dict) else "")
    return answer, "\n".join(seen), opened


def judge(answer, seen, opened, files, leaks):
    """Say why a review must not be used, or return an empty string."""
    for word in leaks:
        if re.search(re.escape(word), f"{seen}\n{answer}", re.IGNORECASE):
            return f"it was given the word {word!r}"
    missed = [name for name in files if name not in opened]
    if missed:
        return f"it did not open {', '.join(missed)}"
    return "" if answer else "it gave no answer"


def parse_hold(text):
    """Read a `hold` answer: the pull of every stretch as (start, end, 0 to 10) and the seconds."""
    line = {}
    for name, rest in re.findall(r"^\W*([A-Z]{4,})\W*:\W*?(.*)$", text, re.MULTILINE):
        line.setdefault(name, rest)
    number = r"(\d+(?:\.\d+)?)"
    stretches = re.findall(rf"{number}\s*[-\u2013]\s*{number}\s*=\s*{number}", line.get("PULL", ""))
    again = re.split(r"[(;]", line.get("AGAIN", ""))[0]
    return {
        "pull": [tuple(float(part) for part in stretch) for stretch in stretches],
        "again": [float(second) for second in re.findall(number, again)][:3],
    }


def _run(prompt, model, *options, folder):
    """Start one Claude Code process that knows nothing but its folder."""
    command = ["claude", "-p", "--model", model, "--setting-sources", "", "--strict-mcp-config"]
    command += ["--no-session-persistence"]
    command += ["--system-prompt", "You are an attentive, plain-spoken viewer.", *options]
    try:
        done = subprocess.run(
            command, input=prompt, capture_output=True, text=True, cwd=folder, timeout=900
        )
    except FileNotFoundError:
        return "", "the claude command was not found"
    except subprocess.TimeoutExpired:
        return "", "it took longer than 15 minutes"
    failed = f"claude stopped with an error: {done.stderr.strip()[-200:]}"
    return done.stdout, failed if done.returncode else ""


def _ask(folder, files, kind, model, leaks):
    names = ", ".join(files)
    prompt = (PROMPTS / f"{kind}.md").read_text(encoding="utf-8")
    prompt += f"\nThe files are in your working folder: {names}. Open every one before you answer."
    options = ["--tools", "Read", "--allowedTools", "Read"]
    options += ["--output-format", "stream-json", "--verbose"]
    with tempfile.TemporaryDirectory(prefix="review-") as empty:
        for name in files:
            shutil.copy(Path(folder) / name, empty)
        output, failed = _run(prompt, model, *options, folder=empty)
    answer, seen, opened = read_transcript(output.splitlines())
    if failed:
        return Review(answer, failed)
    return Review(answer, judge(answer, seen, opened, files, leaks))


def _read(script, model):
    prompt = (PROMPTS / "script.md").read_text(encoding="utf-8") + f"\n{script}\n"
    with tempfile.TemporaryDirectory(prefix="review-") as empty:
        answer, failed = _run(prompt, model, "--tools", "", folder=empty)
    return Review(answer.strip(), failed or ("" if answer.strip() else "it gave no answer"))


def read(script, count=3, model="haiku"):
    """Let `count` readers who know nothing about it read a bare script side by side."""
    with ThreadPoolExecutor(min(count, 6)) as pool:
        return list(pool.map(lambda _: _read(script, model), range(count)))


def ask(folder, kind="timing", count=3, model="haiku", leaks=()):
    """Run `count` reviewers side by side on the sheets in `folder`."""
    files = sorted(path.name for path in Path(folder).glob("sheet-*.jpg"))
    if not files:
        raise ValueError(f"There are no sheets in {folder}. Run `videotools timeline` first.")
    if kind == "timing" and (Path(folder) / "silences.txt").exists():
        files.append("silences.txt")
    with ThreadPoolExecutor(min(count, 6)) as pool:
        jobs = [pool.submit(_ask, folder, files, kind, model, leaks) for _ in range(count)]
        return [job.result() for job in jobs]
