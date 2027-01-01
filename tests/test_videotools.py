"""Every tool is tested on a clip made on the spot, with a fault put in at a known second."""

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from videotools import cli, ffmpeg, font, glitches, review, shrink, silence, timeline


def make_clip(path, seconds=4, sound="0.3*sin(880*PI*t)*not(between(t,1,2.5))"):
    video = ["-f", "lavfi", "-i", f"testsrc2=s=320x180:r=24:d={seconds}"]
    audio = ["-f", "lavfi", "-i", f"aevalsrc='{sound}':d={seconds}"] if sound else []
    ffmpeg.run("ffmpeg", "-y", *video, *audio, "-pix_fmt", "yuv420p", path)
    return path


class Clips(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._folder = tempfile.TemporaryDirectory()
        cls.folder = Path(cls._folder.name)
        cls.clip = make_clip(cls.folder / "clip.mp4")

    @classmethod
    def tearDownClass(cls):
        cls._folder.cleanup()

    def test_finds_the_silence_that_was_put_in(self):
        found = silence.stretches(silence.loudness(self.clip))
        self.assertEqual(len(found), 1)
        self.assertAlmostEqual(found[0][0], 1.0, delta=0.11)
        self.assertAlmostEqual(found[0][1], 2.5, delta=0.11)

    def test_a_silence_up_to_the_end_counts(self):
        self.assertEqual(silence.stretches(np.array([0.0] * 20 + [-90.0] * 20)), [(1.0, 2.0)])

    def test_a_short_pause_does_not_count(self):
        self.assertEqual(silence.stretches(np.array([0.0] * 5 + [-90.0] * 10 + [0.0] * 5)), [])

    def test_a_video_without_sound_is_no_error(self):
        mute = make_clip(self.folder / "mute.mp4", 1, sound=None)
        self.assertIn("no sound", silence.report(mute))
        self.assertTrue(timeline.write(mute, self.folder / "mute"))

    def test_timeline_covers_the_whole_video(self):
        written = timeline.write(self.clip, self.folder / "sheets", fps=8, width=160)
        names = [path.name for path in written]
        self.assertEqual(names, ["sheet-01.jpg", "sheet-02.jpg", "silences.txt"])
        self.assertEqual(ffmpeg.video_info(written[0])[:2], (800, 5 * (90 + timeline.LABEL)))
        self.assertEqual(ffmpeg.video_info(written[1])[:2], (800, 2 * (90 + timeline.LABEL)))

    def test_a_frame_is_the_one_on_screen_at_its_second(self):
        every = ffmpeg.frames(self.clip, 160, 90, gray=True).astype(int)
        picked = ffmpeg.frames(self.clip, 160, 90, fps=4, gray=True).astype(int)
        for index, frame in enumerate(picked[:12]):
            nearest = np.abs(every - frame).mean((1, 2)).argmin()
            self.assertEqual(nearest, index * 6)

    def test_words_are_read_from_json(self):
        source = self.folder / "words.json"
        source.write_text(json.dumps([{"start": 0.5, "word": "hello"}]))
        self.assertEqual(timeline.load_words(source), [(0.5, "hello")])

    def test_shrink_stays_under_the_limit(self):
        noisy = self.folder / "noisy.mp4"
        source = "testsrc2=s=640x360:r=24:d=8,noise=alls=60:allf=t"
        ffmpeg.run("ffmpeg", "-y", "-f", "lavfi", "-i", source, "-crf", 10, noisy)
        self.assertGreater(noisy.stat().st_size, 2 * 2**20)
        self.assertLessEqual(shrink.write(noisy, self.folder / "small.mp4", 1), 1)

    def test_shrink_never_writes_over_its_source(self):
        with self.assertRaises(ValueError):
            shrink.write(self.clip, self.clip, 1)

    def test_the_command_line(self):
        self.assertEqual(cli.main(["silence", str(self.clip)]), 0)
        self.assertEqual(cli.main(["silence", str(self.folder / "missing.mp4")]), 2)

    def test_colors_are_read_exactly(self):
        path = self.clip.with_name("plain.mp4")
        plain = np.full((96, 128, 3), (184, 178, 185), np.uint8).tobytes()
        source = ["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "128x96", "-i", "-"]
        ffmpeg.run("ffmpeg", "-y", *source, "-crf", 4, "-pix_fmt", "yuv420p", path, stdin=plain)
        found = ffmpeg.frames(path, 128, 96).mean((0, 1, 2))
        self.assertLess(abs(found - (184, 178, 185)).max(), 1.6)


class Glitches(unittest.TestCase):
    def setUp(self):
        ramp = np.arange(40)[:, None, None] * 2
        self.frames = np.broadcast_to(ramp, (40, 8, 8)).astype(np.uint8).copy()

    def test_steady_movement_is_clean(self):
        self.assertEqual(glitches.find_flashes(self.frames), [])
        self.assertEqual(glitches.find_freezes(self.frames, 5), [])

    def test_finds_a_single_wrong_frame(self):
        self.frames[20] = 255
        self.assertEqual(glitches.find_flashes(self.frames), [20])

    def test_a_cut_is_not_a_flash(self):
        self.frames[20:] += 100
        self.assertEqual(glitches.find_flashes(self.frames), [])

    def test_finds_a_freeze(self):
        self.frames[10:21] = 20
        self.assertEqual(glitches.find_freezes(self.frames, 5), [(10, 20)])


class Reviews(unittest.TestCase):
    def transcript(self, *names, note="", answer="It drags."):
        parts = [{"type": "tool_use", "input": {"file_path": f"/x/{name}"}} for name in names]
        events = [{"type": "user", "message": {"content": note}}]
        events += [{"type": "assistant", "message": {"content": parts}}]
        events += [{"type": "result", "result": answer}]
        return review.read_transcript([json.dumps(event) for event in events] + ["not json"])

    def problem(self, transcript, leaks=("boring",)):
        return review.judge(*transcript, ["sheet-01.jpg"], leaks)

    def test_a_clean_review_is_usable(self):
        self.assertEqual(self.problem(self.transcript("sheet-01.jpg")), "")

    def test_a_leaked_opinion_is_caught(self):
        seen = self.transcript("sheet-01.jpg", note="The owner finds it Boring")
        self.assertIn("boring", self.problem(seen))

    def test_an_unopened_sheet_is_caught(self):
        self.assertIn("sheet-01.jpg", self.problem(self.transcript()))

    def test_no_answer_is_caught(self):
        self.assertIn("no answer", self.problem(self.transcript("sheet-01.jpg", answer="")))

    def test_a_hold_answer_becomes_numbers(self):
        answer = "**FIRST:** STAY\nPULL: 0-5=6, 5\u201310 = 3.5\n"
        answer += "- AGAIN: 7, 2.5, 9 (the fall at 4)\n"
        found = review.parse_hold(answer)
        self.assertEqual(found["pull"], [(0, 5, 6), (5, 10, 3.5)])
        self.assertEqual(found["again"], [7, 2.5, 9])

    def test_an_answer_without_numbers_gives_none(self):
        self.assertEqual(review.parse_hold("I liked it."), {"pull": [], "again": []})

    def test_all_questions_ship_with_the_package(self):
        for kind in review.KINDS:
            self.assertTrue((review.PROMPTS / f"{kind}.md").read_text(encoding="utf-8"))


class Font(unittest.TestCase):
    def test_every_character_has_a_glyph(self):
        self.assertEqual(len(font._GLYPHS), 95 * 5)

    def test_text_too_long_for_the_picture_is_cut(self):
        picture = np.zeros((20, 30, 3), np.uint8)
        font.draw(picture, "a long line \u00e9", 0, 0)
        self.assertTrue(picture.any())


if __name__ == "__main__":
    unittest.main()
