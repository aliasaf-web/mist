"""Tests for the persisted large-text accessibility preference."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from mist_shell.preferences import (
    PreferenceError,
    load_clock_24_hour,
    load_high_contrast,
    load_large_text,
    save_clock_24_hour,
    save_high_contrast,
    save_large_text,
)


class AccessibilityPreferenceTests(unittest.TestCase):
    def test_missing_or_invalid_preferences_use_default(self):
        with tempfile.TemporaryDirectory() as directory:
            config_home = Path(directory)
            self.assertFalse(load_large_text(config_home))
            self.assertTrue(load_clock_24_hour(config_home))
            app_dir = config_home / "mist"
            app_dir.mkdir()
            (app_dir / "preferences.json").write_text("{broken", encoding="utf-8")
            self.assertFalse(load_large_text(config_home))
            (app_dir / "preferences.json").write_text(
                json.dumps({"large_text": "yes"}), encoding="utf-8"
            )
            self.assertFalse(load_large_text(config_home))
            self.assertFalse(load_high_contrast(config_home))
            self.assertTrue(load_clock_24_hour(config_home))

    def test_text_preference_round_trips_and_is_private(self):
        with tempfile.TemporaryDirectory() as directory:
            config_home = Path(directory)
            save_large_text(True, config_home)
            preference_file = config_home / "mist/preferences.json"
            self.assertTrue(load_large_text(config_home))
            self.assertEqual(preference_file.stat().st_mode & 0o777, 0o600)
            save_large_text(False, config_home)
            self.assertFalse(load_large_text(config_home))
            self.assertEqual(list(preference_file.parent.glob(".preferences-*")), [])

    def test_clock_format_round_trips_without_overwriting_accessibility_preference(self):
        with tempfile.TemporaryDirectory() as directory:
            config_home = Path(directory)
            self.assertTrue(load_clock_24_hour(config_home))
            save_large_text(True, config_home)
            save_clock_24_hour(False, config_home)
            self.assertFalse(load_clock_24_hour(config_home))
            self.assertTrue(load_large_text(config_home))
            save_clock_24_hour(True, config_home)
            self.assertTrue(load_clock_24_hour(config_home))
            self.assertTrue(load_large_text(config_home))

    def test_high_contrast_round_trips_without_overwriting_other_preferences(self):
        with tempfile.TemporaryDirectory() as directory:
            config_home = Path(directory)
            save_large_text(True, config_home)
            save_clock_24_hour(False, config_home)
            save_high_contrast(True, config_home)
            self.assertTrue(load_large_text(config_home))
            self.assertFalse(load_clock_24_hour(config_home))
            self.assertTrue(load_high_contrast(config_home))
            save_high_contrast(False, config_home)
            self.assertFalse(load_high_contrast(config_home))
            self.assertTrue(load_large_text(config_home))

    def test_malformed_preferences_are_not_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            config_home = Path(directory)
            preference_file = config_home / "mist/preferences.json"
            preference_file.parent.mkdir()
            original = "{incomplete"
            preference_file.write_text(original, encoding="utf-8")
            with self.assertRaisesRegex(PreferenceError, "malformed"):
                save_large_text(True, config_home)
            self.assertEqual(preference_file.read_text(encoding="utf-8"), original)

    def test_preferences_symlink_is_refused_without_modifying_its_target(self):
        with tempfile.TemporaryDirectory() as directory:
            config_home = Path(directory)
            preference_file = config_home / "mist/preferences.json"
            preference_file.parent.mkdir()
            target = config_home / "other.json"
            target.write_text('{"clock_24_hour": false}\n', encoding="utf-8")
            preference_file.symlink_to(target)
            with self.assertRaisesRegex(PreferenceError, "symlinked"):
                save_large_text(True, config_home)
            self.assertEqual(target.read_text(encoding="utf-8"), '{"clock_24_hour": false}\n')

    def test_only_boolean_values_can_be_saved(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                save_large_text("true", Path(directory))
            with self.assertRaises(ValueError):
                save_clock_24_hour(1, Path(directory))
            with self.assertRaises(ValueError):
                save_high_contrast("yes", Path(directory))

    def test_save_failure_has_actionable_error(self):
        with tempfile.TemporaryDirectory() as directory:
            not_a_directory = Path(directory) / "file"
            not_a_directory.write_text("x", encoding="utf-8")
            with self.assertRaises(PreferenceError):
                save_large_text(True, not_a_directory)


if __name__ == "__main__":
    unittest.main()
