"""A made-up knock that fades, and an even noise."""

import tempfile
import unittest
from pathlib import Path

import numpy as np

from tests.test_talk import write_sound
from videotools import cli, noises

RATE = noises.RATE


class Noises(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.knock, self.rain, self.nothing = (
            Path(folder.name) / f"{name}.wav" for name in ("knock", "rain", "nothing")
        )
        random = np.random.default_rng(1)
        time = np.arange(4 * RATE) / RATE
        fades = np.where(time < 1.5, 0, np.exp(-6 * (time - 1.5)))
        write_sound(self.knock, (0.5 * fades + 0.0005) * random.uniform(-1, 1, len(time)), RATE)
        write_sound(self.rain, 0.2 * random.uniform(-1, 1, len(time)), RATE)
        write_sound(self.nothing, np.zeros(len(time)), RATE)

    def test_cuts_around_the_event_and_keeps_its_end(self):
        noise = noises.measure(self.knock)
        self.assertAlmostEqual(noise.cut[0], 1.48, delta=0.04)
        # At six e-folds a second it is 26 dB down half a second later.
        self.assertAlmostEqual(noise.cut[1], 2.05, delta=0.15)
        self.assertAlmostEqual(noise.peaks[0], 1.51, delta=0.04)

    def test_an_even_noise_is_used_as_a_whole(self):
        self.assertIsNone(noises.measure(self.rain).cut)

    def test_the_command(self):
        self.assertEqual(cli.main(["noises", str(self.knock), str(self.rain)]), 0)
        self.assertEqual(cli.main(["noises", str(self.nothing)]), 2)
        self.assertIn("cut 1.4", noises.describe(self.knock))


if __name__ == "__main__":
    unittest.main()
