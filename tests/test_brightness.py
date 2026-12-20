"""Tests for hardware-key brightness changes and lower/upper bounds."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class BrightnessKeyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.bin_dir = Path(self.temp.name) / "bin"
        self.bin_dir.mkdir()
        self.log = Path(self.temp.name) / "calls.log"
        fake = self.bin_dir / "brightnessctl"
        fake.write_text(
            "#!/bin/sh\n"
            "if [ \"$1\" = -m ]; then\n"
            "  printf '%s\\n' \"${MIST_TEST_STATUS:-intel_backlight,backlight,5,5%,100}\"\n"
            "else\n"
            "  printf '%s\\n' \"$*\" >> \"$MIST_TEST_LOG\"\n"
            "fi\n"
        )
        fake.chmod(0o755)

    def tearDown(self):
        self.temp.cleanup()

    def run_action(self, direction: str, status: str):
        env = {
            **os.environ,
            "PATH": f"{self.bin_dir}:/usr/bin:/bin",
            "MIST_TEST_STATUS": status,
            "MIST_TEST_LOG": str(self.log),
        }
        return subprocess.run(
            [str(ROOT / "bin/mist-brightness"), direction],
            env=env,
            check=False,
            capture_output=True,
            text=True,
        )

    def test_decrease_never_sets_below_five_percent(self):
        result = self.run_action("down", "panel,backlight,5,5%,100")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(self.log.read_text().strip(), "-c backlight set 5%")

    def test_increase_never_sets_above_one_hundred_percent(self):
        result = self.run_action("up", "panel,backlight,100,100%,100")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(self.log.read_text().strip(), "-c backlight set 100%")

    def test_invalid_direction_is_rejected(self):
        result = self.run_action("sideways", "panel,backlight,50,50%,100")
        self.assertEqual(result.returncode, 2)
        self.assertIn("Usage", result.stderr)


if __name__ == "__main__":
    unittest.main()
