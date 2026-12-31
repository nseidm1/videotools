"""The last check of a file: every fault is put in at a known place, and a clean file passes."""

import tempfile
import unittest
from pathlib import Path

import numpy as np

from videotools import cli, delivery, ffmpeg

FPS = 24
COUNT = 96


class Picture(unittest.TestCase):
    def setUp(self):
        noise = np.random.default_rng(1).integers(-4, 5, (COUNT, 108, 192, 3))
        self.frames = (110 + noise).astype(np.uint8)
        self.times = np.arange(COUNT) / FPS

    def faults(self):
        return " ".join(delivery.check_picture(self.frames, self.times).faults)

    def test_a_clean_picture_passes(self):
        self.assertEqual(self.faults(), "")

    def test_finds_six_flashes_in_a_second(self):
        for i in range(24, 48, 4):
            self.frames[i : i + 2] = 240
        self.assertIn("6.0 flashes in the second from 1.00 s", self.faults())

    def test_one_flash_is_allowed(self):
        self.frames[24:30] = 240
        self.assertEqual(self.faults(), "")

    def test_flashes_in_a_small_area_are_allowed(self):
        self.frames[24:48:4, :40, :60] = 240
        self.assertEqual(self.faults(), "")

    def test_a_shaken_camera_in_steady_light_is_no_flash(self):
        stripes = np.where(np.arange(192) // 24 % 2, 170, 60)[None, :, None]
        still = np.broadcast_to(stripes, (108, 192, 3))
        shaken = [np.roll(still, int(9 * np.sin(i * 1.6)), 1) for i in range(COUNT)]
        self.frames = np.stack(shaken).astype(np.uint8)
        self.assertEqual(self.faults(), "")

    def test_finds_black_ends(self):
        self.frames[0] = self.frames[-1] = 0
        self.assertIn("the first frame is black", self.faults())
        self.assertIn("the last frame is black", self.faults())

    def test_finds_a_gap_between_frames(self):
        self.times[40:] += 0.1
        self.assertIn("1 gaps between frames, the first at 1.625 s", self.faults())


class Sound(unittest.TestCase):
    def setUp(self):
        seconds = np.arange(delivery.RATE * 4) / delivery.RATE
        noise = np.random.default_rng(1).normal(0, 0.02, (len(seconds), 2))
        self.samples = noise + 0.1 * np.sin(seconds * 2 * np.pi * 220)[:, None]

    def faults(self, length=4.0):
        return " ".join(delivery.check_sound(self.samples, length).faults)

    def test_a_clean_sound_passes(self):
        self.assertEqual(self.faults(), "")

    def test_finds_a_click(self):
        self.samples[90000] += 0.6
        self.assertRegex(self.faults(), r"clicks at 1\.8[678] s")

    def test_finds_clipping(self):
        self.samples[500:510] = 1
        self.assertIn("20 clipped samples", self.faults())

    def test_finds_an_offset(self):
        self.samples += 0.02
        self.assertIn("off the middle", self.faults())

    def test_finds_a_sound_that_ends_early(self):
        self.assertIn("1.00 s shorter", self.faults(length=5.0))

    def test_dead_silence_is_a_note(self):
        self.samples[delivery.RATE : 2 * delivery.RATE] = 0
        notes = delivery.check_sound(self.samples, 4.0).notes
        self.assertIn("dead silence for 1.0 s at 1.0 s", notes)

    def test_a_file_without_sound_is_no_fault(self):
        self.assertEqual(delivery.check_sound(np.zeros((0, 2)), 4.0).faults, [])


class Command(unittest.TestCase):
    def test_tells_a_clean_file_from_a_flashing_one(self):
        gray = "color=gray:s=320x180:r=24:d=3"
        flash = f"{gray},eq=brightness='if(lt(mod(n,4),2),0.4,-0.3)':eval=frame"
        with tempfile.TemporaryDirectory() as folder:
            for name, source, code in (("clean", gray, 0), ("flashing", flash, 1)):
                path = Path(folder) / f"{name}.mp4"
                inputs = ["-f", "lavfi", "-i", source, "-f", "lavfi", "-i", "sine=440:d=3"]
                ffmpeg.run("ffmpeg", "-y", *inputs, "-pix_fmt", "yuv420p", path)
                with self.subTest(name):
                    self.assertEqual(cli.main(["delivery", str(path)]), code)


if __name__ == "__main__":
    unittest.main()
