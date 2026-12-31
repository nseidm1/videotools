"""Three made-up voices: the reference, one that is close to it and one that is not."""

import tempfile
import unittest
from pathlib import Path

from videotools import cli, ffmpeg, voices


def make_voice(path, pitch, highpass):
    # Short pulses have every overtone, like a voice. The filters are the throat.
    pulses = f"aevalsrc='0.5*lt(mod(t,1/{pitch}),0.0008)*lt(mod(t,1),0.7)':d=2:s=16000"
    chain = f"lowpass=1500,highpass={highpass}"
    ffmpeg.run("ffmpeg", "-y", "-f", "lavfi", "-i", pulses, "-af", chain, path)
    return path


class Voices(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._folder = tempfile.TemporaryDirectory()
        cls.folder = Path(cls._folder.name)
        cls.reference = make_voice(cls.folder / "reference.wav", 120, 40)
        cls.near = make_voice(cls.folder / "near.wav", 125, 40)
        cls.far = make_voice(cls.folder / "far.wav", 220, 1200)

    @classmethod
    def tearDownClass(cls):
        cls._folder.cleanup()

    def test_measures_the_pitch(self):
        self.assertAlmostEqual(voices.measure(self.reference).pitch, 120, delta=3)
        self.assertAlmostEqual(voices.measure(self.far).pitch, 220, delta=5)

    def test_a_voice_is_like_itself(self):
        voice = voices.measure(self.reference)
        self.assertEqual(voices.distance(voice, voice), 0)

    def test_the_closest_take_comes_first(self):
        lines = voices.report(self.reference, [self.far, self.near]).splitlines()
        self.assertTrue(lines[1].endswith("near.wav"))
        self.assertTrue(lines[2].endswith("far.wav"))

    def test_a_silent_take_is_an_error(self):
        silent = self.folder / "silent.wav"
        source = ["-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono"]
        ffmpeg.run("ffmpeg", "-y", *source, "-t", 1, silent)
        self.assertEqual(cli.main(["voices", str(self.reference), str(silent)]), 2)
        self.assertEqual(cli.main(["voices", str(self.reference), str(self.near)]), 0)


if __name__ == "__main__":
    unittest.main()
