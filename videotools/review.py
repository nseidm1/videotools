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
KINDS = ("timing", "meaning", "hold", "heart", "fortune")
STAGES = {
    "words": "sheets of cards, nothing is drawn yet: one card for every moment, read left to "
    "right, top to bottom, says what will be seen. Under each are the second at which it begins, "
    "how long it lasts and the words spoken in it",
    "board": "sheets of a storyboard: one picture for every shot, read left to right, top to "
    "bottom. Under each are the second at which the shot begins, how long it lasts and the words "
    "spoken in it",
    "cut": "sheets: frames at a fixed interval, read left to right, top to bottom. Under each "
    "frame are the second and the words that begin there. VOICE 2: before words means that the "
    "second voice of the film speaks them; a voice keeps its number",
}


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
            command,
            input=prompt,
            capture_output=True,
            text=True,
            cwd=folder,
            timeout=900,
            check=False,
        )
    except FileNotFoundError:
        return "", "the claude command was not found"
    except subprocess.TimeoutExpired:
        return "", "it took longer than 15 minutes"
    failed = f"claude stopped with an error: {done.stderr.strip()[-200:]}"
    return done.stdout, failed if done.returncode else ""


def prompt_for(kind, stage="cut"):
    """The questions of one kind, with what the reviewer will see at this stage."""
    return (PROMPTS / f"{kind}.md").read_text(encoding="utf-8").replace("{sheets}", STAGES[stage])


def _ask(folder, files, prompt, model, leaks):
    names = ", ".join(files)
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


def answer(kind, text, model, leaks=()):
    """Let one reader who sees nothing else answer the questions of a kind about a text."""
    prompt = (PROMPTS / f"{kind}.md").read_text(encoding="utf-8") + f"\n{text}\n"
    with tempfile.TemporaryDirectory(prefix="review-") as empty:
        said, failed = _run(prompt, model, "--tools", "", folder=empty)
    return Review(said.strip(), failed or judge(said.strip(), prompt, (), (), leaks))


def read(script, count=3, model="haiku"):
    """Let `count` readers who know nothing about it read a bare script side by side."""
    with ThreadPoolExecutor(min(count, 6)) as pool:
        return list(pool.map(lambda _: answer("script", script, model), range(count)))


def ask(folder, kind="timing", count=3, model="haiku", leaks=(), stage="cut", prompt=""):
    """Run `count` reviewers side by side on the sheets in `folder`.

    `stage` says what the sheets show. `prompt` asks something else than the questions of a kind.
    """
    files = sorted(path.name for path in Path(folder).glob("sheet-*.jpg"))
    if not files:
        raise ValueError(f"No sheets in {folder}. Run `videotools timeline` or `board` first.")
    prompt = prompt or prompt_for(kind, stage)
    if kind == "timing" and (Path(folder) / "silences.txt").exists():
        files.append("silences.txt")
    with ThreadPoolExecutor(min(count, 6)) as pool:
        jobs = [pool.submit(_ask, folder, files, prompt, model, leaks) for _ in range(count)]
        return [job.result() for job in jobs]


def save(results, folder, kind):
    """Keep the usable answers as KIND-1.txt and so on, in place of older ones of this kind."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob(f"{kind}-*.txt"):
        old.unlink()
    for number, result in enumerate((one for one in results if not one.problem), 1):
        (folder / f"{kind}-{number}.txt").write_text(result.text + "\n", encoding="utf-8")
