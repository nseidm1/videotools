"""A made-up picture that came back shifted, stretched, and with something new in it."""

import tempfile
import unittest
from pathlib import Path

import numpy as np

from videotools import align, cli, ffmpeg

HIGH, WIDE = 540, 960


def draw():
    """Soft spots of many sizes, so that every part looks different."""
    random = np.random.default_rng(3)
    y, x = np.mgrid[0:HIGH, 0:WIDE].astype(float)
    picture = np.full((HIGH, WIDE, 3), 120.0)
    for _ in range(260):
        u, v, size = random.uniform(0, WIDE), random.uniform(0, HIGH), random.uniform(5, 30)
        spot = np.exp(-((((x - u) ** 2 + (y - v) ** 2) / size**2) ** 2))
        picture += spot[..., None] * random.uniform(-70, 70, 3)
    return picture.clip(0, 255).astype(np.uint8)


class Align(unittest.TestCase):
    # One column for x, one for y: 6.4 to the left, 3.7 down, and 0.6 % larger.
    MATRIX = np.array([[-6.4, 3.7], [0.006, 0.0], [0.0, 0.006]])

    @classmethod
    def setUpClass(cls):
        cls.old = draw()
        # Drawing "without" the opposite shift puts the shift in.
        cls.new = align.move(cls.old, -cls.MATRIX)
        cls.new[180:360, 400:560] = (200, 40, 40)  # what was changed on purpose

    def test_measures_shift_and_stretch_and_ignores_the_change(self):
        matrix, agree = align.fit(align.measure(self.old, self.new))
        np.testing.assert_allclose(matrix[0], self.MATRIX[0], atol=0.25)
        np.testing.assert_allclose(matrix[1:], self.MATRIX[1:], atol=0.0006)
        self.assertGreater(agree.sum(), 20)
        self.assertFalse(agree[2 * align.COLUMNS + 3])  # the middle field

    def test_lays_it_in_place(self):
        matrix, _ = align.fit(align.measure(self.old, self.new))
        done = align.move(self.new, matrix)
        apart = np.abs(done.astype(int) - self.old).mean(2)
        self.assertLess(apart[20:160, 20:-20].mean(), 1.5)
        self.assertGreater(np.abs(self.new.astype(int) - self.old)[20:160, 20:-20].mean(), 5)

    def test_refuses_another_picture(self):
        other = np.random.default_rng(1).integers(0, 255, self.old.shape).astype(np.uint8)
        with self.assertRaises(ValueError):
            align.fit(align.measure(self.old, other))

    def test_the_command(self):
        with tempfile.TemporaryDirectory() as folder:
            old, new, out = (str(Path(folder) / f"{n}.png") for n in ("old", "new", "out"))
            ffmpeg.write_image(old, self.old)
            ffmpeg.write_image(new, self.new)
            self.assertEqual(cli.main(["align", old, new, out]), 0)
            self.assertEqual(ffmpeg.video_info(out)[:2], (WIDE, HIGH))
            self.assertIn("now off by 0.", align.report(old, new, out))


if __name__ == "__main__":
    unittest.main()
