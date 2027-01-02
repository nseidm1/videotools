"""The command line: one subcommand per tool."""

import argparse
import sys
from pathlib import Path

from videotools import (
    __version__,
    align,
    blend,
    board,
    changes,
    cut,
    delivery,
    extend,
    glitches,
    joins,
    lips,
    measure,
    moves,
    noises,
    notes,
    review,
    rooms,
    rounds,
    rubric,
    sheet,
    shots,
    shrink,
    silence,
    soften,
    story,
    takes,
    talk,
    timeline,
    trim,
    voices,
)
from videotools.ffmpeg import MediaError

QUIET = "silence is below this, in dB (-40)"


def _timeline(args):
    words = timeline.load_words(args.words) if args.words else ()
    for path in timeline.write(args.video, args.folder, args.fps, words=words, quiet=args.quiet):
        print(path)
    return 0


def _silence(args):
    print(silence.report(args.video, args.quiet, args.shortest))
    return 0


def _glitches(args):
    text, found = glitches.report(args.video, args.freeze)
    print(text)
    return 1 if found else 0


def _sheet(args):
    moments = sheet.seconds(args.at) if args.at else None
    chosen = {"count": args.count, "at": moments, "numbers": args.frames, "box": args.crop}
    rows = sheet.write(args.sheet, args.files, columns=args.columns, width=args.width, **chosen)
    print("\n".join([args.sheet, *rows]))
    return 0


def _shrink(args):
    size = shrink.write(args.video, args.output, args.size, args.height)
    print(f"{args.output}: {size:.1f} MiB")
    return 0 if size <= args.size else 1


def _extend(args):
    joints = extend.join(args.takes, args.output, args.overlap, args.soft)
    text, found = extend.report(joints, args.most)
    print(text)
    return 1 if found else 0


def _moves(args):
    keep = moves.Kept(args.keep) if args.keep else None
    made = moves.write(args.video, args.edit, args.output, keep)
    for move in made:
        print(f"{move.cut:6}  {move.kind:6}{2 * move.half:3} frames")
    print(f"{args.output}: {len(made)} moves" + (f", {keep.used} drawn before" if keep else ""))
    return 0


def _joins(args):
    text, found = joins.report(args.video, args.edit)
    print(text)
    return 1 if found else 0


def _changes(args):
    old, new = (args.old, args.old_edit), (args.new, args.new_edit)
    found, fps = changes.write(old, new, args.output)
    print(changes.describe(found, fps, shots.load(args.new_edit)))
    print(args.output if found else "No film was written.")
    return 0


def _notes(args):
    notes.write(args.video, args.page, args.edit)
    print(f"{args.page}: open it in a browser")
    return 0


def _review(args):
    who = (args.count, args.model, args.leak, args.stage)
    answers = review.ask(args.folder, args.kind, *who)
    if args.save:
        review.save(answers, args.save, args.kind)
    return _answers(answers)


def _board(args):
    made, sheets = board.write(args.table, args.folder)
    print("\n".join(map(str, sheets)))
    print(f"{len(made)} shots, {made[-1].start + made[-1].seconds:.1f} s")
    return 0


def _measure(args):
    old = measure.measure(*_version(args.old)) if args.old else None
    print(measure.describe(measure.measure(args.edit, args.video, args.fortune), old))
    return 0


def _trim(args):
    who = (args.count, args.model, args.leak, args.stage)
    verdicts, found = trim.ask(args.edit, args.scenes, args.folder, *who)
    print(trim.describe(verdicts, filter(None, (trim.missing(one.text) for one in found))))
    for number, one in enumerate(found, 1):
        if one.problem:
            print(f"reader {number} does not count: {one.problem}")
    if args.save:
        review.save(found, args.save, "trim")
        trim.save(verdicts, Path(args.save) / "trim.json")
    return 0


def _round(args):
    done = rounds.Round(args.folder, args.version).run(args.step or rounds.USUAL)
    return 0 if done else 1


def _version(parts):
    """The edit, and then the film and the folder of answers in any order."""
    if len(parts) > 3:
        raise ValueError("--old takes an edit, and then a film or a folder of answers.")
    folder = next((part for part in parts[1:] if Path(part).is_dir()), None)
    return parts[0], next((part for part in parts[1:] if part != folder), None), folder


def _rubric(args):
    if args.new:
        rubric.start(args.rubric)
        print(args.rubric)
        return 0
    if (args.ask or args.learn) and not args.version:
        raise ValueError("Say which version this is: --version cut-3")
    if args.learn:
        who = (args.version, args.model, args.leak)
        text, wrong = rubric.learn(args.rubric, args.learn, *who), False
    elif args.ask:
        who = (args.count, args.model, args.leak)
        text, wrong = rubric.ask(args.rubric, args.ask, args.version, args.stage, *who)
    else:
        text, wrong = rubric.report(args.rubric), False
    print(text)
    return 1 if wrong else 0


def _answers(results):
    for number, result in enumerate(results, 1):
        state = f"NOT USABLE, {result.problem}" if result.problem else "usable"
        print(f"## Reviewer {number} ({state})\n\n{result.text}\n")
    return 1 if all(result.problem for result in results) else 0


def _delivery(args):
    listed = shots.load(args.shots) if args.shots else shots.Shots([])
    text, faults = delivery.report(args.video, listed.at)
    print(text)
    return 1 if faults else 0


def _rooms(args):
    text, found = rooms.report(args.video, shots.load(args.shots), args.sheet)
    print(text)
    return 1 if found else 0


def _talk(args):
    print(talk.report(args.edit, args.lines))
    return 0


def _takes(args):
    text, right = takes.report(args.text, args.takes)
    print(text)
    return 0 if right else 1


def _lips(args):
    print(lips.report(args.sheet, args.sound, args.box, args.clips, args.early))
    return 0


def _soften(args):
    before, after = soften.soften(args.clip, args.box, args.output, args.most)
    print(f"the widest opening: {before:.0f} pixels before, {after:.0f} now  {args.output}")
    return 0


def _blend(args):
    print(blend.blend(args.before, args.after, args.output, args.at, args.frames))
    return 0


def _cut(args):
    text, wrong = cut.report(args.video, args.edit, args.lines, args.order, args.old)
    print(text)
    return 1 if wrong else 0


def _align(args):
    print(align.report(args.old, args.new, args.output))
    return 0


def _noises(args):
    print("\n".join(map(noises.describe, args.sounds)))
    return 0


def _voices(args):
    print(voices.report(args.reference, args.takes))
    return 0


def _story(args):
    if args.new:
        story.start(args.table)
        print(args.table)
        return 0
    if args.script or args.read:
        with open(args.table, encoding="utf-8") as file:
            script = story.script(story.parse(file.read(), args.table)[1])
        if args.read:
            return _answers(review.read(script, args.read, args.model))
        print(script)
        return 0
    text, wrong = story.report(args.table, args.old)
    print(text)
    return 1 if wrong else 0


def _positive(kind):
    def parse(text):
        value = kind(text)
        if value <= 0:
            raise argparse.ArgumentTypeError("must be greater than 0")
        return value

    return parse


def _box(text):
    try:
        left, top, right, bottom = map(float, text.split(","))
    except ValueError:
        raise argparse.ArgumentTypeError("must be left,top,right,bottom from 0 to 1") from None
    return left, top, right, bottom


def _span(text):
    try:
        first, last = map(int, text.split("-"))
    except ValueError:
        raise argparse.ArgumentTypeError("must be first-last, like 40-49") from None
    return first, last


def parser():
    """Build the argument parser."""
    top = argparse.ArgumentParser(prog="videotools", description="Review a video and its story.")
    top.add_argument("--version", action="version", version=__version__)
    commands = top.add_subparsers(dest="command", required=True, metavar="command")

    def add(name, run, text, **more):
        command = commands.add_parser(name, help=text, description=text, **more)
        command.set_defaults(run=run)
        return command

    one = add("timeline", _timeline, "write sheets with frames, seconds, loudness and words")
    one.add_argument("video")
    one.add_argument("folder")
    one.add_argument("--fps", type=_positive(float), default=4.0, help="frames per second (4)")
    one.add_argument("--words", help='JSON list of {"start": seconds, "word": text}')
    one.add_argument("--quiet", type=float, default=-40.0, help=QUIET)

    one = add("silence", _silence, "list the stretches in which nothing is heard")
    one.add_argument("video")
    one.add_argument("--quiet", type=float, default=-40.0, help=QUIET)
    one.add_argument("--shortest", type=_positive(float), default=0.7, help="in seconds (0.7)")

    one = add("glitches", _glitches, "find single wrong frames and frozen stretches")
    one.add_argument("video")
    one.add_argument("--freeze", type=_positive(float), default=0.5, help="in seconds (0.5)")

    text = "put moments of clips, or pictures, on one sheet"
    one = add("sheet", _sheet, text, aliases=["compare"])
    one.add_argument("sheet", help="the .jpg or .png to write")
    one.add_argument("files", nargs="+", help="clips, a row each, or pictures")
    which = one.add_mutually_exclusive_group()
    which.add_argument(
        "--count", type=_positive(int), default=8, help="frames spread over each clip (8)"
    )
    which.add_argument("--at", help="these seconds instead: 1.5,3-4x5 (x5 = five, spread)")
    which.add_argument("--frames", type=_span, help="these frames instead, by number: 40-49")
    one.add_argument("--crop", type=_box, help="only this part: left,top,right,bottom, 0 to 1")
    one.add_argument("--columns", type=_positive(int), help="pictures in a row (up to 10)")
    one.add_argument("--width", type=_positive(int), default=320, help="of a picture (320)")

    one = add("align", _align, "lay a new version of a picture exactly over the old one")
    one.add_argument("old")
    one.add_argument("new")
    one.add_argument("output", nargs="?", help="the picture to write; without it only measure")

    one = add("noises", _noises, "find the event in recorded noises, and where to cut them")
    one.add_argument("sounds", nargs="+")

    one = add("shrink", _shrink, "fit a video under a file size")
    one.add_argument("video")
    one.add_argument("output")
    one.add_argument("--size", type=_positive(float), required=True, help="in MiB")
    one.add_argument("--height", type=_positive(int), help="scale to this height")

    one = add("moves", _moves, "turn the cuts between four windows into moves of a camera")
    one.add_argument("video")
    one.add_argument("edit", help='the edit list, with "windows": {"shot": 0 to 3}')
    one.add_argument("output")
    one.add_argument("--keep", metavar="FOLDER", help="reuse the moves of the last cut from here")

    one = add("joins", _joins, "find cuts that look like a fault: a ghost, a hop, a false zoom")
    one.add_argument("video", help="the film with hard cuts, before `videotools moves`")
    one.add_argument("edit", help='the edit list, with "windows" when there will be moves')

    one = add("changes", _changes, "show only what is different between two cuts, side by side")
    one.add_argument("old")
    one.add_argument("old_edit", help="the edit list or the shots of the old film")
    one.add_argument("new")
    one.add_argument("new_edit", help="the same of the new film")
    one.add_argument("output", help="the film to write, old on the left, new on the right")

    one = add("notes", _notes, "write a page to mark on the film what should change")
    one.add_argument("video")
    one.add_argument("page", help="the .html to write")
    one.add_argument("--edit", help="the edit list or the shots, to name the shot of a note")

    one = add("review", _review, "ask isolated reviewers about the sheets (needs Claude Code)")
    one.add_argument("folder", help="a folder written by `videotools timeline` or `board`")
    one.add_argument("--stage", choices=review.STAGES, default="cut", help="what it shows (cut)")
    one.add_argument("--kind", choices=review.KINDS, default="timing")
    one.add_argument("--count", type=_positive(int), default=3, help="number of reviewers (3)")
    one.add_argument("--model", default="haiku")
    one.add_argument("--leak", action="append", default=[], help="a word no reviewer may have seen")
    one.add_argument("--save", metavar="FOLDER", help="keep the usable answers as KIND-1.txt ...")

    one = add("board", _board, "lay a story out as sheets before anything is filmed")
    one.add_argument("table", help="a line `seconds or ? | picture or - | words | act` per shot")
    one.add_argument("folder", help="where the sheets go")

    one = add("measure", _measure, "put numbers on rhythm, cuts and turns of fortune")
    one.add_argument("edit", help="the edit list or the shots, or a board")
    one.add_argument("--video", help="the film, to measure what hides its cuts")
    one.add_argument("--fortune", metavar="FOLDER", help="answers fortune-*.txt of the readers")
    one.add_argument("--old", nargs="+", metavar="PART", help="edit, film, folder of before")

    one = add("rubric", _rubric, "ask readers your own questions, and learn which ones to trust")
    one.add_argument("rubric", help="the questions; the answers are kept beside them")
    how = one.add_mutually_exclusive_group()
    how.add_argument("--new", action="store_true", help="write an example to start from")
    how.add_argument("--ask", metavar="SHEETS", help="ask about a folder of sheets")
    how.add_argument(
        "--learn", metavar="ANSWER", nargs="+", help="find truths and questions in open answers"
    )
    one.add_argument("--version", help="the name of what the sheets show, like cut-3")
    one.add_argument("--stage", choices=review.STAGES, default="cut", help="what they show (cut)")
    one.add_argument("--count", type=_positive(int), default=4, help="number of readers (4)")
    one.add_argument("--model", default="sonnet", help="the model of the readers (sonnet)")
    one.add_argument("--leak", action="append", default=[], help="a word no reader may have seen")

    one = add("round", _round, "build a version, check it, let readers see it, compare it")
    one.add_argument("folder", help="the folder of the film, with its round.json")
    one.add_argument("version", type=_positive(int), help="the number of the cut or the board")
    one.add_argument("step", nargs="*", help="board, build, check, read (the last three)")

    one = add("trim", _trim, "let readers say, scene by scene, what a long version can lose")
    one.add_argument("edit", help="the edit list or the shots")
    one.add_argument("scenes", help="a line `first shot | what happens [| stays]` per scene")
    one.add_argument("folder", help="a folder written by `videotools timeline` or `board`")
    one.add_argument("--stage", choices=review.STAGES, default="cut", help="what it shows (cut)")
    one.add_argument("--count", type=_positive(int), default=8, help="number of readers (8)")
    one.add_argument("--model", default="sonnet", help="the model of the readers (sonnet)")
    one.add_argument("--leak", action="append", default=[], help="a word no reader may have seen")
    one.add_argument("--save", metavar="FOLDER", help="keep the answers and trim.json there")

    one = add("delivery", _delivery, "check a finished file before it goes out")
    one.add_argument("video")
    one.add_argument("--shots", help="the shots, to name the one a fault is in")

    one = add("rooms", _rooms, "find shots in which the same place has another light")
    one.add_argument("video")
    one.add_argument("shots", help='JSON list of {"name": text, "seconds": number}')
    one.add_argument("--sheet", help="also write the views of each place side by side")

    one = add("cut", _cut, "check a finished cut for everything at once, with shot and second")
    one.add_argument("video")
    one.add_argument("edit", help='JSON with "shots" and "sounds", see the README')
    one.add_argument("--lines", help="who says what in which sound (talk.json beside the edit)")
    one.add_argument("--order", help="causes and effects (order.json beside the edit)")
    one.add_argument(
        "--old", nargs=2, metavar=("VIDEO", "EDIT"), help="only count what this cut also has"
    )

    one = add("talk", _talk, "measure waits, pauses, speed and loudness of the spoken lines")
    one.add_argument("edit", help='JSON with "shots" and "sounds", see the README')
    one.add_argument("lines", help='JSON {"file.wav": [who, words, "say" or "soft"]}')

    one = add("lips", _lips, "find the take whose lips are on the voice")
    one.add_argument("sheet", help="the .jpg or .png to write")
    one.add_argument("sound", help="the voice, starting with the first frame of the clips")
    one.add_argument("box", type=_box, help="the mouth as left,top,right,bottom from 0 to 1")
    one.add_argument("clips", nargs="+")
    one.add_argument("--early", type=int, default=0, help="move the voice earlier, in pictures")

    one = add("extend", _extend, "join takes that go on from each other into one long take")
    one.add_argument("output", help="the .mp4 to write")
    one.add_argument("takes", nargs="+", help="each starts with the last frames of the one before")
    one.add_argument("--overlap", type=_positive(int), default=25, help="shared frames (25)")
    one.add_argument("--soft", type=_positive(int), default=12, help="frames of the blend (12)")
    one.add_argument(
        "--most", type=_positive(float), default=2, help="a jump is more than this (2)"
    )

    one = add("soften", _soften, "make a mouth that opens too wide open less")
    one.add_argument("clip")
    one.add_argument("box", type=_box, help="the mouth as left,top,right,bottom from 0 to 1")
    one.add_argument("output", help="the .mp4 to write, with the same sound")
    one.add_argument("--most", type=float, default=0.5, help="of the widest opening now (0.5)")

    one = add("blend", _blend, "let a shot grow out of the one before it")
    one.add_argument("before", help="the shot before")
    one.add_argument("after", help="the shot that grows out of it")
    one.add_argument("output", help="the .mp4 to write, as long as the second shot")
    one.add_argument("--at", type=float, help="second where the first one was cut (its end)")
    one.add_argument("--frames", type=int, default=12, help="how many pictures it takes (12)")

    text = "rank takes of a line; those with a wrong word are out"
    one = add("takes", _takes, text)
    one.description = f"{text}. It needs macos/word-times or a program in VIDEOTOOLS_WORDS."
    one.add_argument("text", help="the words that should be heard")
    one.add_argument("takes", nargs="+")

    one = add("voices", _voices, "sort takes by how close their voice is to a reference")
    one.add_argument("reference")
    one.add_argument("takes", nargs="+")

    one = add("story", _story, "check a table of beats for missing reasons")
    one.add_argument("table")
    how = one.add_mutually_exclusive_group()
    how.add_argument("--new", action="store_true", help="write an example table to fill in")
    how.add_argument("--script", action="store_true", help="print the bare script")
    how.add_argument("--read", type=_positive(int), metavar="N", help="ask N fresh readers")
    how.add_argument("--old", help="an earlier table, to see which beats a change touches")
    one.add_argument("--model", default="haiku", help="the model of the readers (haiku)")
    return top


def main(argv=None):
    """Run the command line and return its exit code."""
    args = parser().parse_args(argv)
    try:
        return args.run(args)
    except (MediaError, ValueError, OSError) as problem:
        print(f"videotools: {problem}", file=sys.stderr)
        return 2
