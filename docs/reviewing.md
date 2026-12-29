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

## Keeping a reviewer blind

Our first run of that test looked much better: three of three for the scream. It was worthless. The reviewers had been started
from a working session, and that session had passed the person's opinion on to them without being asked. One of them gave it
away by quoting it.

That is why `videotools review` starts every reviewer as a separate process in an empty folder, checks that it opened every
sheet, and searches everything it was given for the words you pass with `--leak`.
