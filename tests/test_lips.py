"""A drawn mouth that opens with a made-up voice, too late, or goes on behind the last word."""

import tempfile
import unittest
from pathlib import Path

import numpy as np

from tests.test_talk import tone, write_sound
from videotools import cli, ffmpeg, lips

LENGTH = 48
OPEN = np.zeros(LENGTH)
for start, end in ((8, 13), (16, 19), (22, 30), (33, 37)):
    OPEN[start:end] = 1


def write_mouth(path, opened):
    """A face whose mouth is a dark box, as high as it is open."""
    frames = np.full((LENGTH, 96, 128, 3), 180, np.uint8)
    for frame, wide in zip(frames, opened):
        frame[40:42, 44:84] = 30  # closed lips
        frame[42 : 42 + int(30 * wide), 44:84] = 20
    source = ["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "128x96", "-r", 24, "-i", "-"]
    output = ["-crf", 10, "-pix_fmt", "yuv420p", path]
    ffmpeg.run("ffmpeg", "-y", *source, *output, stdin=frames.tobytes())


class Lips(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.sound = self.folder / "voice.wav"
        level = np.repeat(OPEN, lips.RATE // lips.FPS)
        write_sound(
            self.sound, tone(LENGTH / lips.FPS, rate=lips.RATE, pitch=300) * level, lips.RATE
        )
        on = self.folder / "on.mp4"
        late = self.folder / "late.mp4"
        runs_on = self.folder / "runs-on.mp4"
        write_mouth(on, OPEN)
        write_mouth(late, np.roll(OPEN, 3))
        write_mouth(runs_on, np.where(np.arange(LENGTH) > 38, 1, OPEN))
        self.clips = [late, runs_on, on]

    def measure(self, early=0):
        voice = lips.listen(self.sound, early)
        found = (lips.measure(clip, voice, (0.2, 0.3, 0.8, 0.9), 40) for clip in self.clips)
        return {Path(mouth.path).stem: mouth for mouth in found}

    def test_finds_the_take_that_fits(self):
        found = self.measure()
        self.assertEqual(
            max(found.values(), key=lambda mouth: mouth.score).path, str(self.clips[2])
        )
        self.assertGreater(found["on"].follows, 0.9)
        self.assertEqual((found["on"].late, found["late"].late), (0, 3))
        self.assertLess(found["on"].after, 0.1)
        self.assertGreater(found["runs-on"].after, 0.9)

    def test_the_voice_can_be_moved(self):
        self.assertEqual(self.measure(early=-3)["late"].late, 0)

    def test_the_command(self):
        sheet = self.folder / "sheet.png"
        command = ["lips", str(sheet), str(self.sound), "0.2,0.3,0.8,0.9", *map(str, self.clips)]
        self.assertEqual(cli.main(command), 0)
        self.assertEqual(ffmpeg.video_info(sheet)[0], lips.WIDTH * lips.ROW)
        with self.assertRaises(SystemExit):
            cli.main(["lips", str(sheet), str(self.sound), "1,2", str(self.clips[0])])


if __name__ == "__main__":
    unittest.main()
