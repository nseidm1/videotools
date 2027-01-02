# Reviewing a video on paper

## Reading a sheet

`videotools timeline` takes four frames a second by default. Read a sheet like a page, left to right and top to bottom, and
look for four things:

1. **Cause and reaction.** Find the frame in which something happens and count the frames until somebody reacts. At four frames
   a second, every frame is a quarter of a second.
2. **Rows that look the same.** Five frames alike are more than a second in which nothing changes.
3. **Gray bars around words.** A line with silence before and after it sounds read out, not said.
4. **The frame that carries the joke.** Is everything it needs visible, or does something cover it?

`silences.txt` helps with the third. In the film that led to this tool, 29.5 of 46.8 seconds were silent, in 14 long pauses.
Seen as stills, every shot had looked fine.

A silence is not a fault by itself. A held breath before a punch line is silent on purpose. The list tells you where to look.

## Testing a reviewer before you rely on it

An automatic reviewer always finds something to say, which makes it look better than it is. Before you let one decide anything:

1. Take a video whose faults a person has already named.
2. Write down which of them the reviewer has to find, and how often, **before** the first run. Do not change it afterwards.
3. Run several reviewers that know nothing of those faults.
4. Compare.

We did this with one short film and three reviewers for each question. The person who watched it had named three faults:

| Fault the person named             | Found by reviewers |
| ---------------------------------- | ------------------ |
| A scream comes late and drags      | 1 of 3             |
| Lines are delivered awkwardly      | 2 of 3, weakly     |
| A dark doorway looks like a closet | 0 of 3             |

So they did not pass, and they do not get to approve a film. They were still worth asking: all three who were asked about the
meaning wrote that the film never shows why its main character acts as it does. The person had not noticed, because the person
knew the story.

This is one film and a handful of reviewers. Take it as a reason to run your own test, not as a benchmark.

## Where viewers would leave: the `hold` question

`--kind hold` asks for a number from 0 to 10 for every five seconds, the seconds people would go back to, and the second they
would leave. `review.parse_hold` turns an answer into numbers.

We tested it against the curve of most replayed parts that video sites show. Films, pass mark and chance test were written
down before the first answer. Two reviewers saw each of 20 short story films from one to three minutes, as one frame every one
or two seconds with the spoken words, without title or sound.

| Compared with the real curve, less the usual curve of other films | Result      | Needed | Random shifts that do as well |
| ----------------------------------------------------------------- | ----------- | ------ | ----------------------------- |
| Rank correlation of the numbers, mean of 20 films                 | +0.28       | +0.20  | fewer than 1 in 1,000         |
| The same without the last fifth, where credits and adverts are    | +0.23       | none   | fewer than 1 in 1,000         |
| Place of the three seconds to go back to, 50 is chance            | 62nd of 100 | none   | fewer than 1 in 1,000         |

Read it for what it is. The link is real but modest: in 4 of the 20 films it pointed the wrong way. It compares stretches
inside one film and says nothing about whether one film is better than another. Replayed is also not the same as watched to the
end. Use it to choose which stretch to work on first, and ask the same question again after the change.

## How early can readers see a fault?

We had a finished film whose early versions had cost most of their work after filming. So we asked afterwards: would readers
have seen the same faults sooner? Eight fresh readers each saw the script on bare cards, a board with one picture for each
shot, and a cut of still pictures with voices. Their answers were compared with those of readers of the filmed version. Eight
marks were written down first, and seven were needed.

| What they saw             | Marks met | Rank correlation of the pull of each stretch with the filmed cut |
| ------------------------- | --------- | ---------------------------------------------------------------- |
| Script on cards           | 4 of 8    | 0.65                                                             |
| One picture for a shot    | 5 of 8    | 0.91                                                             |
| Still pictures with sound | 7 of 8    | 0.88                                                             |

So a cut of stills can stand in for a filmed one, and it is the place to decide whether to film at all. The board failed as a
full replacement, but all its readers named the three faults that later cost four rounds of work. Look at a board first, then at
the stills, and film last. This is one film.

## A rubric that learns

Then we turned nine known faults into yes-or-no questions and asked 40 fresh readers about five versions whose faults were
known, on full sheets and on boards. Four of the questions could prove themselves, and we wanted three to do so. **Only two
did**, on the sheets and on the boards alike:

- Two were right every time: 4 of 4 readers against the faulty versions, 0 of 4 against the good ones.
- One seemed to raise a false alarm. It was right, and our own note of what was wrong with that version was not.
- One was blind: it asked readers to count how often something comes back, and they did not.

Two lessons are built into `videotools rubric`. A question that sounds right can be useless, so it has to earn its power. And
board and sheets agreed on 43 of 45 answers, so most such questions can be asked before anything is filmed.

`--learn` sorts what open readers wrote into the same list. Compared with our sorting by hand it decided 27 of 29 cases and
agreed in 24, above the mark we had set. It was right whenever it said "fault". All three mistakes were a "fine" that only meant
that nobody had mentioned it. That is why it offers "fine" as a remark and "fault" as a line.

## Turns of fortune

Research on long films, novels and pitches found that stories with more and bigger reversals tend to do better. So
`--kind fortune` asks readers how things stand for the main figure, from -10 to 10, each time it changes, and
`videotools measure` computes the turns. Two checks with a known answer were written down before they ran:

- **Passed: the same cut again.** Four other readers of the same cut gave a line that correlates 0.998 with the first one, and the
  swing for each minute differed by less than half a point. The mark was 0.90 and 3 points.
- **Failed: the only good news removed.** We took the one hopeful scene out of the middle of a storyboard. The turns should have
  become fewer and the swing clearly smaller. There were 6 turns before and after, and the swing fell from 42.9 to 40.1 points,
  which is inside the range of the readers.

So the line is steady, but it misses a change that matters. Use it to find a stretch in which nothing changes, not to choose
between two cuts.

Then we asked whether the turns say anything about viewers, on 44 published short videos: 22 pairs of a hit and a weaker video
of the same channel. The marks were written down first and the test ran once.

- **Passed: readers agree.** Two readers of one film correlate 0.89 on average. The mark was 0.70.
- **Failed: hits turn more.** The hit had more swing in 10 of 22 pairs. The mark was 65 %, and a coin gives half.
- **Failed: turns are watched again.** On 30 new films the link between a change of fortune and the replay curve was 0.15. That is
  more than chance, but under the mark of 0.20.

So do not add a reversal because this number is low.

## Keeping a reviewer blind

Our first run of that test looked much better: three of three for the scream. It was worthless. The reviewers had been started
from a working session, and that session had passed the person's opinion on to them without being asked. One of them gave it
away by quoting it.

That is why `videotools review` starts every reviewer as a separate process in an empty folder, checks that it opened every
sheet, and searches everything it was given for the words you pass with `--leak`.
