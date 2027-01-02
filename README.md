<h1 align="center">videotools</h1>

<p align="center">
  Find a video's faults without playing it: silences, drags, flashes, jumping light, and a story with a hole in it.
</p>

<p align="center">
  <a href="#install">Install</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#commands">Commands</a> ·
  <a href="#before-you-film-the-story">Story</a> ·
  <a href="#choose-the-best-take">Takes</a> ·
  <a href="#check-a-cut">Cut</a> ·
  <a href="#from-one-cut-to-the-next">Next cut</a> ·
  <a href="#smooth-cuts-between-four-windows">Smooth cuts</a> ·
  <a href="#before-it-goes-out">Before it goes out</a> ·
  <a href="#blind-reviews">Blind reviews</a> ·
  <a href="#macos-helpers">macOS helpers</a>
</p>

A script or a set of stills can look right while the finished video feels wrong. A reaction comes two seconds late, a line
hangs in silence, a joke lands on a frame where nobody can see it. These faults live in the timing, and most automatic checks
never look at it.

`videotools` puts the timing on paper. It lays a video out as sheets, with the second, the loudness and the spoken words under
every frame, so that a person or a language model can read the rhythm. Around that are a few small tools for the faults a
machine can find by itself, from the table of the story to the finished file.

![A timeline sheet: a grid of frames, each with a loudness bar, its second and the words spoken there](assets/timeline.jpg)

_A test clip with a clock in the picture. The gap in the yellow bars is a silence from 1.0 to 2.5 seconds._

## Install

You need Python 3.9 or newer and [ffmpeg](https://ffmpeg.org) on your path. NumPy is the only Python dependency.

```bash
git clone https://github.com/nseidm1/videotools.git
cd videotools
pip install .
```

## Quick start

```bash
videotools silence film.mp4             # where is nothing heard?
videotools glitches film.mp4            # does a single wrong frame flash by, does the picture freeze?
videotools timeline film.mp4 sheets/    # lay the whole film out on paper
```

`silence` prints every long pause and a total:

```text
   1.00 to    2.50   1.50 s of silence
Quiet for 1.5 of 5.0 s, 1 long silences
```

## Commands

| Command                                    | What it does                                                                        |
| ------------------------------------------ | ----------------------------------------------------------------------------------- |
| `videotools timeline VIDEO FOLDER`         | Writes sheets with frame, second, loudness and words, plus a list of silences       |
| `videotools silence VIDEO`                 | Lists the stretches in which nothing is heard                                       |
| `videotools glitches VIDEO`                | Finds single wrong frames and frozen stretches; exits with 1 when it finds any      |
| `videotools sheet SHEET FILE ...`          | Puts moments of clips on one sheet, a row each, or pictures of any size and shape   |
| `videotools shrink VIDEO OUT --size`       | Fits a video under a size in MiB with a two-pass encode, for a chat or a phone      |
| `videotools review FOLDER`                 | Asks isolated reviewers what is wrong with the timing or what they do not follow    |
| `videotools story TABLE`                   | Checks a table of beats for missing reasons, set-ups and pay-offs                   |
| `videotools board TABLE FOLDER`            | Lays a story out as cards with second, length and words, before anything is filmed  |
| `videotools measure EDIT`                  | Puts numbers on rhythm, hidden cuts and turns of fortune, beside the version before |
| `videotools rubric RUBRIC`                 | Asks readers your own questions, and learns which of them can be trusted            |
| `videotools trim EDIT SCENES FOLDER`       | Lets new readers say, scene by scene, what a long first version can do without      |
| `videotools round FOLDER VERSION`          | Builds a version, checks it, lets readers see it, and compares it with the last     |
| `videotools cut VIDEO EDIT`                | Checks a finished cut for everything at once, with shot and second                  |
| `videotools talk EDIT LINES`               | Measures waits, pauses, speed and loudness of every spoken line                     |
| `videotools takes TEXT TAKE ...`           | Ranks takes of a line; one with a wrong word is out                                 |
| `videotools lips SHEET SOUND BOX CLIP ...` | Finds the take whose lips are on the voice                                          |
| `videotools blend BEFORE AFTER OUTPUT`     | Lets a shot grow out of the one before it, for a change of place or time            |
| `videotools soften CLIP BOX OUTPUT`        | Makes a mouth that opens too wide open less, and keeps the rest of the picture      |
| `videotools extend OUT TAKE ...`           | Joins takes that go on from each other into one long take, and measures every joint |
| `videotools moves VIDEO EDIT OUT`          | Turns the hard cuts of a film in four windows into smooth moves of a camera         |
| `videotools joins VIDEO EDIT`              | Finds cuts that look like a fault: a ghost, a hop, a false zoom                     |
| `videotools changes OLD EDIT NEW EDIT OUT` | Shows only what is different between two cuts, side by side                         |
| `videotools notes VIDEO PAGE`              | Writes a page on which a person marks what should change, right on the film         |
| `videotools voices REF TAKE ...`           | Sorts takes of a line by how close their voice is to a reference                    |
| `videotools align OLD NEW [OUT]`           | Lays a new version of a picture exactly over the old one                            |
| `videotools noises SOUND ...`              | Finds the event in a recorded noise, its peaks, and where to cut it                 |
| `videotools rooms VIDEO SHOTS`             | Finds shots in which the same place suddenly has another light                      |
| `videotools delivery VIDEO`                | Checks a finished file for flashes, black ends, gaps, clicks and clipped sound      |

`videotools COMMAND --help` lists the options. The commands that look for faults exit with 1 when they find any, and with 2 when
they could not run.

To show the spoken words, pass their times as JSON. The [macOS helper](#macos-helpers) `word-times` writes this format, and most
speech recognizers can be converted to it in a line or two:

```json
[
  { "start": 0.3, "word": "What" },
  { "start": 0.55, "word": "was" },
  { "start": 0.8, "word": "that?" }
]
```

```bash
videotools timeline film.mp4 sheets/ --words words.json
```

## Before you film: the story

The cheapest place to repair a scene is the page. `videotools story` reads a table with one beat per line. Each beat names the
earlier beats that make it happen, what the viewer has to know by then, and what the viewer learns:

```text
# id | who | say, do, sound, title | heat | words or act | because | needs | gives | marks
ask    | Ada | say   | 1 | Did you make this yourself?                    | label     |            |        |
lie    | Ben | say   | 1 | From scratch!                                  | ask       | bought     | lied   | push
finds  | Ada | do    | 3 | She turns the plate round and reads the label. | lie label | label lied | caught | reveal caught
```

```bash
videotools story story.txt --new             # write a short example to replace with your own
videotools story story.txt                   # what has no reason, no set-up, no pay-off?
videotools story story.txt --script          # the bare script, to try on somebody who does not know it
videotools story new.txt --old story.txt     # which beats lean on the ones you changed?
videotools story story.txt --read 3          # three fresh readers: why does each person say that now?
```

It finds what is missing: a beat that only comes after the one before, an outburst nobody provoked, a reveal without a sign
before it, a greeting from somebody who has been talking all along. It cannot tell whether a reason is good or a line is funny.

A running joke has rules of its own. Name it at the top of the table with `joke:`, and mark each beat with the person it
reaches, `joke:Ada`. It has to reach three people, everybody in the cast, and the most powerful one last.

The readers of `--read` are the isolated reviewers from [below](#blind-reviews), with only the bare script in front of them. A
line for which they find no reason needs one on the page.

### A board, before anything is drawn or filmed

`videotools board` lays the film out as cards: a picture if you have one, a text card if you do not, each with the second at
which it begins, its length and its words. A `?` guesses the length from the words.

```text
# seconds or ? | picture or - | words | what happens
2.5 | kitchen.jpg | | She waits at the table.
?   | -           | Did you make this yourself? | She turns the plate round.
```

```bash
videotools board board.txt board/
videotools review board/ --stage board --kind heart     # what would a stranger feel, and where are they cold?
```

## Choose the best take

`videotools takes "Did you make this?" take-*.wav` listens to every take, throws out those with a wrong or lost word, and puts
the liveliest one first. It hears with the [macOS helper](#macos-helpers) `word-times`, or with any program you name in
`VIDEOTOOLS_WORDS` that prints the JSON shown above for a sound file.

`videotools sheet takes.jpg take-*.mp4` shows every take in a row of its own, from its first frame to its last. That is where a
wrong hand or a face that melts is found. `--at 3-4x5` shows five moments between two seconds, `--frames 40-49` ten frames in
a row, and `--crop 0.4,0.2,0.6,0.4` only a part, such as the eyes. It also puts pictures side by side.

`videotools lips sheet.png voice.wav 0.4,0.5,0.6,0.7 take-*.mp4` compares a mouth with the voice. The four numbers are the
mouth's left, top, right and bottom in the first picture, as parts of it. The box follows the face from there, also when it
turns away or leans in. For each take it says how well the open mouth follows the vowels (above 0.6 is good), by how many
pictures it is late, and whether it moves before the first word or behind the last one. The sheet shows all takes under the
voice, picture by picture.

`videotools blend office.mp4 home.mp4 joined.mp4 --at 3.2 --frames 12` is for a change of place or time. The old shot goes on behind its cut, at second 3.2, while the new one appears, and the new one keeps its length. An edit list names such shots as `"blends": {"home": 12}`, and `videotools measure` counts them as made.

`videotools soften take.mp4 0.4,0.5,0.6,0.7 calmer.mp4` is for a take that is right except that its mouth opens too wide. It
lifts the lower lip in the pictures where the mouth is widest, lets the chin even that out, and leaves small movements and the
rest of the picture alone. `--most 0.5` allows about half of the widest opening. Look at the result: where a tongue fills the
mouth, less than that makes it bulge.

`videotools extend long.mp4 part-1.mp4 part-2.mp4` is for a shot that is longer than your video model can make at once. Let the
model start each part from the last 25 frames of the part before, with their movement and not only a still picture. The command
blends the parts inside those shared frames, picture and sound, and says how large the step at every joint is next to the usual
step between two frames. It exits with 1 when one is more than twice the usual (`--most`). Such a joint is best hidden behind a
cut to something else. Parts that do not share their frames are refused.

`videotools noises door.wav rain.wav` finds the event in a recording: its peaks, and a cut around it that keeps the end of the
sound. An even noise, such as rain, is used as a whole. With the macOS helper `sound-tags` it also says what the sound is
taken for, which shows whether a door will be heard as a door.

`videotools align old.png new.png placed.png` is for a picture that was drawn or painted again and came back a few pixels to
the side. It lays the new one exactly over the old one, and leaves out the parts whose content has changed. Cut or fade between
them and only the change is seen.

## Check a cut

`videotools cut film.mp4 edit.json` runs every check of a finished cut in one go and names shot and second. The edit list says
what is in the film, in order, and which sound lies where:

```json
{
  "shots": [
    ["question", 2.5, "ask.mp4"],
    ["answer", 1.75, "lie.mp4"]
  ],
  "sounds": [
    ["ada.wav", "question", 0.3, 0],
    ["ben.wav", "answer", 0.1, -2]
  ]
}
```

A shot is its name, its seconds and its source; four sources in a list are a picture of four windows. A source is a file, or
`{"clip": "ask.mp4", "from": 1.5}` to begin later in it. A take that speaks in one shot and fills a silent one is found by this:
the lips would move without a voice. A sound is a file, the
shot it belongs to, the seconds into that shot and its gain in dB, then if needed the second to begin at and the length. Two
more files beside it say what should be there:

- `talk.json`, who says what: `{"ada.wav": ["Ada", "Did you make this?", "say"]}`, with `soft` instead of `say` for a whisper
- `order.json`, what must be seen before what: `[["question", "answer"]]`

| Mark      | What it means                                                                                 |
| --------- | --------------------------------------------------------------------------------------------- |
| `WRONG`   | Breaks a fixed rule: a flash, clipped sound, an effect before its cause, a place turned round |
| `LOOK`    | A person decides: a long wait, a jump in the light, a frozen shot. It can be the joke         |
| `MISSING` | Could not be checked, and why                                                                 |

With `--old last.mp4 last.json`, whatever you accepted in the last cut is only counted, so that the list holds what is new. To
see the conversation alone, with numbers for each line, use `videotools talk edit.json talk.json`.

### Cuts that look like a fault

`videotools joins film.mp4 edit.json` finds three kinds of cuts that a viewer takes for a broken picture:

- a **ghost**: a fade while the figure stands differently before and after, so it is seen twice, half transparent
- a **hop**: the view stays, and a part of it jumps
- a **zoom**: nearly the same view, a little larger or smaller

It plans the moves described [below](#smooth-cuts-between-four-windows) without drawing them. `videotools cut` runs it too.

## From one cut to the next

`videotools notes film.mp4 notes.html --edit edit.json` writes a page to open in a browser. Stop the film, drag a box round the
place, type what should change. "Copy all notes" gives a line for each, with second, shot and box:

```text
  13.42  [answer]  box 0.42,0.31,0.58,0.66  the sleeve flickers
```

The box fits `videotools sheet --crop`, so the place can be looked at picture by picture at once. The page sends nothing
anywhere, and keeps the notes in the browser.

`videotools changes old.mp4 old.json new.mp4 new.json changes.mp4` writes a film of only what is different, old on the left, new
on the right, and lists the seconds. It goes by the names of the shots, so a shot that became longer does not make everything
behind it count as new. It compares the pictures; a changed sound alone is not found.

## Smooth cuts between four windows

`videotools moves film.mp4 edit.json smooth.mp4` is for a film that plays in a video call. It hangs the four windows on a wall:
the camera glides from one face to the next, pulls back to all four and goes into one again. A cut inside one window becomes a
short fade. The film keeps its length and its sound, so every word stays on its lips. Say in the edit list where each shot is:

```json
{
  "windows": { "question": 0, "answer": 3, "everybody": "all" },
  "moves": { "close-up": [0.2, 0, 0.8], "bang": "cut" }
}
```

The windows are 0 and 1 above, 2 and 3 below. A shot with four sources needs no entry. `moves` is for exceptions, by the shot
that comes in: `"cut"` leaves the cut hard, and three numbers push into the part of the last picture that the new one shows
(left, top and width, from 0 to 1). Run `videotools cut` on the film before the moves, because a move looks like a jump to it.

With `--keep FOLDER` the drawn moves are stored without loss. The next cut draws only those whose pictures have changed, and the
result is the same to the last bit. The folder can be emptied at any time.

## Before it goes out

`videotools delivery film.mp4` looks at the encoded file, the one a viewer gets. Its limit for flashes is that of
[WCAG 2.3.1](https://www.w3.org/WAI/WCAG22/Understanding/three-flashes-or-below-threshold.html), three in one second. It is a
first check, not a certified test for photosensitive epilepsy. With `--shots shots.json` it also names the shot a fault is in.

`videotools rooms film.mp4 shots.json` needs to know where the shots are. Give their lengths in the order of the film; `grid`
marks a picture of four windows:

```json
[
  { "name": "kitchen", "seconds": 2.5 },
  { "name": "garden", "seconds": 1.75 },
  { "name": "all four", "seconds": 3, "grid": true }
]
```

An edit list that keeps its shots as `{"shots": [["kitchen", 2.5, SOURCE], ...]}` works as well.

It finds by itself which shots show the same place, and measures only what stands still in them, so the people do not count. For
a shot that differs it prints the ffmpeg filter that repairs it, and `--sheet places.png` puts the shots of each place side by
side.

## Blind reviews

`videotools review` shows the sheets to several reviewers and collects what they find. It needs
[Claude Code](https://claude.com/claude-code), signed in, and uses your account.

```bash
videotools timeline film.mp4 sheets/
videotools review sheets/ --kind timing     # what drags, what would no real person do?
videotools review sheets/ --kind meaning    # what does a stranger not understand?
videotools review sheets/ --kind hold       # where would viewers leave, and what would they see again?
videotools review sheets/ --kind heart      # what does a stranger feel, and what is cheap or cold?
```

A reviewer who has heard your opinion repeats it. Each one here is therefore a separate process in an empty folder: no project
files, no settings, no memory of your conversation. To be sure, name words that only someone who knows your opinion would use,
and an answer from a reviewer who saw one of them is marked as not usable:

```bash
videotools review sheets/ --leak "too slow" --leak "the closet"
```

**Use the reviewers to find faults, not to approve a video.** In our own test they pointed at real problems nobody had
mentioned, and missed some that a person had seen at once. `hold` is the exception that passed a test against real viewers: it
shows which stretch of a film is its weakest, not whether the film is good. [docs/reviewing.md](docs/reviewing.md) has the numbers, and shows how
to test a reviewer before you rely on it.

### Cut long, then trim

A film that is cut short from the start leaves nothing to choose from. Make the long version first, name its scenes, and let
new readers decide what it can lose:

```text
# scenes.txt: FIRST SHOT | what happens | stays (only for a scene somebody has asked for)
door | She looks for the key everywhere
shoe | It is in her shoe | stays
home | She makes tea
```

```bash
videotools trim film.json scenes.txt sheets/ --save answers/
```

Each reader gives every scene a pull from 0 to 10 and one word: keep, trim or cut. A scene is `OUT` when half of them say cut,
and `SHORTER` when half say trim or cut. A reader who leaves a scene out does not count. Judge the shorter version with readers
who have not seen the long one.

### Questions that learn

An open question finds new faults. But it does not ask every reader about the old ones, so a fault can come back unseen.
`videotools rubric` turns each fault you have met into a question that outlives the film:

```bash
videotools rubric rubric.txt --new                                        # an example to replace with your own
videotools rubric rubric.txt --ask board/ --stage board --version draft-1 # ask before you film
videotools rubric rubric.txt --ask sheets/ --version cut-1                # and again on the cut
videotools rubric rubric.txt --learn answers/*.txt --version cut-1        # what did open readers name by themselves?
videotools rubric rubric.txt                                              # what is each question worth so far?
```

A question has no power because it sounds clever. Once you write down what was really wrong with a version, in
`rubric.known.txt`, the record shows which questions saw it. Only one that caught a real fault, left a good version alone and was
never wrong at that stage is `trusted`, prints `WRONG` and ends the command with 1. Every other one only says `LOOK`. Change its
wording, and it starts again. `--learn` offers the lines for both files; it does not write them, because you should look at the
film first. [docs/reviewing.md](docs/reviewing.md#a-rubric-that-learns) shows what our own questions were worth.

### A round in one command

`videotools round` runs all of this for one version of a film, and stops at the first fault, so that no reader sees a broken cut:

```bash
videotools round film/ 3 board   # judge film/board-3.txt before anything is filmed
videotools round film/ 3         # build film/cut-3.mp4, check it, let readers see it, compare it
videotools round film/ 3 check   # or only some of the steps: build, check, read
```

What the film needs stands in `film/round.json`. Every line may be left out:

```json
{
  "build": ["PYTHON film/edit.py CUT"],
  "rubric": "rubric.txt",
  "marks": { "stakes": 1, "unread": 0 },
  "let_go": { "advert": "the shop sign is the joke" },
  "before": 2,
  "leak": ["too slow"]
}
```

`build` holds the commands that make the film, with `CUT` for the file to write; they and the path of the rubric start from the
folder you are in. They leave the edit list in `film/film.json`. `marks` says how many readers may be against a question of the
rubric. **Write the marks down before the round**, or every result will look good enough. A version that misses one is not passed,
and the command ends with 1.

If `talk.json` lies beside the edit list, the words on the sheets carry the number of the voice that speaks them, `VOICE 2:`, and stand at the time the sound of their line is heard, even if the recognizer was early.
Readers cannot hear, and without it they ask who is speaking where every viewer knows.

Each round prints the answers of version and version before side by side, how strongly every shot holds the readers, and a table of
the last rounds. Everything is kept in `film/work/r3/`. After a board, `film/gate.json` says whether it passed, so that your own
programs can refuse to film anything before. A pass means that your marks were met, not that the film is good.

### Numbers for a cut

`videotools measure` turns a cut into numbers, and lays the version before beside it:

```bash
videotools review sheets/ --kind fortune --count 4 --model sonnet --save answers/   # how do things stand for the main figure?
videotools measure film.json --video cut.mp4 --fortune answers/ --old old.json old.mp4 old-answers/
```

It counts cuts a minute, the middle shot length, and whether short and long shots come in groups or by chance. It lists every cut
that neither a movement nor a running sound hides. From the readers' numbers it draws the fortune of the main figure shot by shot,
with its turns and its longest time without change. Where a number comes from readers, it has the range that other readers might
have given, and two versions only count as different when these ranges do not touch.

**These numbers describe a cut, they do not judge it.** The fortune line repeats well, but it did not notice when we took out the
only good news of a story. [docs/reviewing.md](docs/reviewing.md#turns-of-fortune) has both checks.

## macOS helpers

Four small Swift programs use what is built into macOS. Build them with `macos/build.sh`; you need Xcode or its command line
tools.

| Program                              | What it does                                                                         |
| ------------------------------------ | ------------------------------------------------------------------------------------ |
| `word-times FILE [LOCALE]`           | When each word is spoken, as JSON for `videotools timeline --words` (macOS 26)       |
| `face-track VIDEO [START] [SECONDS]` | Head rotation and the outlines of eyes, brows, nose and lips in every frame, as JSON |
| `sound-tags FILE [SECONDS]`          | What a recording sounds like: speech, laughter, a door, and so on                    |
| `cut-out PICTURE PREFIX`             | A mask for everything that stands out from the background of a picture               |

They run on the Mac itself. The first use of `word-times` in a language may make macOS download its speech model.

## More to read

- [Reviewing a video on paper](docs/reviewing.md): how to read a sheet, and how to test a reviewer
- [Human timing in generated video](docs/human-timing.md): what made our generated characters react like people
- [Contributing](CONTRIBUTING.md)

## Thanks

[OpenFilm](https://github.com/openfilm/openfilm) gave the idea to keep finished pieces under a fingerprint, to look only at what
has changed, and to collect notes on the picture itself. The code here is our own.

## License

[Apache-2.0](LICENSE)
