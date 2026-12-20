"""Tests for labwc keyboard layout parsing and user configuration."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from mist_shell.keyboard import (
    KeyboardLayoutError,
    available_layouts,
    current_layout,
    save_layout,
)


RULES = """! model
  pc105 Generic 105-key PC

! layout
  us             English (US)
  gb             English (UK)
  fr             French

! variant
  dvorak         Dvorak
"""


class KeyboardLayoutTests(unittest.TestCase):
    def test_reads_layout_codes_and_labels_from_xkb_rules(self):
        with tempfile.TemporaryDirectory() as directory:
            rules = Path(directory) / "evdev.lst"
            rules.write_text(RULES, encoding="utf-8")
            self.assertEqual(
                [(layout.code, layout.name) for layout in available_layouts(rules)],
                [("us", "English (US)"), ("gb", "English (UK)"), ("fr", "French")],
            )

    def test_current_layout_defaults_to_us_and_reads_existing_value(self):
        with tempfile.TemporaryDirectory() as directory:
            config_home = Path(directory)
            self.assertEqual(current_layout(config_home), "us")
            environment = config_home / "labwc/environment"
            environment.parent.mkdir()
            environment.write_text("XKB_DEFAULT_LAYOUT=gb,us\n", encoding="utf-8")
            self.assertEqual(current_layout(config_home), "gb")

    def test_saves_selected_layout_preserving_other_environment_and_private_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            config_home = Path(directory)
            rules = config_home / "evdev.lst"
            rules.write_text(RULES, encoding="utf-8")
            environment = config_home / "labwc/environment"
            environment.parent.mkdir()
            environment.write_text(
                "# Keep the user's cursor setting\nXCURSOR_SIZE=24\nXKB_DEFAULT_LAYOUT=us\nLANG=C.UTF-8\n",
                encoding="utf-8",
            )
            save_layout("gb", config_home, rules)
            text = environment.read_text(encoding="utf-8")
            self.assertIn("XCURSOR_SIZE=24", text)
            self.assertIn("LANG=C.UTF-8", text)
            self.assertIn("XKB_DEFAULT_LAYOUT=gb", text)
            self.assertEqual(text.count("XKB_DEFAULT_LAYOUT="), 1)
            self.assertEqual(environment.stat().st_mode & 0o777, 0o600)
            self.assertEqual(current_layout(config_home), "gb")

    def test_rejects_unknown_or_injected_layout_value(self):
        with tempfile.TemporaryDirectory() as directory:
            config_home = Path(directory)
            rules = config_home / "evdev.lst"
            rules.write_text(RULES, encoding="utf-8")
            for layout in ("xx", "gb\nSHELL=/bin/sh"):
                with self.subTest(layout=layout), self.assertRaises(ValueError):
                    save_layout(layout, config_home, rules)

    def test_refuses_to_replace_symlinked_environment_file(self):
        with tempfile.TemporaryDirectory() as directory:
            config_home = Path(directory)
            rules = config_home / "evdev.lst"
            rules.write_text(RULES, encoding="utf-8")
            labwc = config_home / "labwc"
            labwc.mkdir()
            target = config_home / "custom-environment"
            target.write_text("XKB_DEFAULT_LAYOUT=us\n", encoding="utf-8")
            (labwc / "environment").symlink_to(target)
            with self.assertRaisesRegex(KeyboardLayoutError, "symlinked"):
                save_layout("gb", config_home, rules)
            self.assertEqual(target.read_text(encoding="utf-8"), "XKB_DEFAULT_LAYOUT=us\n")

    def test_unreadable_or_empty_layout_list_is_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            empty_rules = Path(directory) / "empty.lst"
            empty_rules.write_text("! model\n", encoding="utf-8")
            with self.assertRaisesRegex(KeyboardLayoutError, "No keyboard layouts"):
                available_layouts(empty_rules)


if __name__ == "__main__":
    unittest.main()
