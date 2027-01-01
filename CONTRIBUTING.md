# Contributing

Thank you for looking. This page says how to set up and what a change comes with.

## Setting up

```bash
git clone https://github.com/nseidm1/videotools.git
cd videotools
pip install -e .
python -m unittest
```

The tests need ffmpeg. They make their own clips, so there is no test data to download. They do not start Claude Code.

## Repository layout

| Path                  | What it holds                                                      |
| --------------------- | ------------------------------------------------------------------ |
| `videotools/`         | The Python package: one module per command, and `cli.py` over them |
| `videotools/prompts/` | The questions the reviewers are asked, and the example story       |
| `macos/`              | Swift helpers and the script that builds them                      |
| `docs/`               | How to review a video, and what we learned about human timing      |
| `tests/`              | Checks with faults put in at a known second                        |

## What a change comes with

1. **A test that fails without it.** For a detector, put the fault into a clip at a known place and let the test look for it.
   Add the opposite too: a clean clip in which it must find nothing.
2. **`python -m unittest` and `npx prettier@3.10.1 --check .` passing.** Prettier formats the Markdown, JSON and YAML files.
   For Python, `uvx ruff@0.17.8 check .` looks for slips and `uvx ruff@0.17.8 format .` formats it. GitHub runs all of these.
3. **No new dependency** where NumPy, ffmpeg or the standard library will do.
4. **Tools only.** No films, prototypes, stories, sounds or pictures of a production. Keep them in a repository of their own
   and call `videotools` from there. `tests/test_repository.py` fails when it finds some.

Commit messages have a short title that says what is different, then a blank line, then why.
