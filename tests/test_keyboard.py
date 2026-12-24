"""Tests for labwc XKB layout, option, and keyboard-model configuration."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from mist_shell.keyboard import (
    KeyboardLayout,
    KeyboardLayoutError,
    available_layout_choices,
    available_layouts,
    available_models,
    available_options,
    available_variants,
    current_keyboard_model,
    current_layout,
    current_layouts,
    current_options,
    save_keyboard_model,
    save_keyboard_options,
    save_layout,
    save_layouts,
)


RULES = """! model
  pc105 Generic 105-key PC
  pc104 Generic 104-key PC

! layout
  us             English (US)
  gb             English (UK)
  fr             French

! variant
  dvorak         us: English (US, Dvorak)
  nodeadkeys     gb: English (UK, eliminate dead keys)

! option
  grp:alt_shift_toggle  Alt+Shift switches keyboard layout
  compose:ralt          Right Alt is a compose key
"""


class KeyboardLayoutTests(unittest.TestCase):
    def test_reads_keyboard_models_from_xkb_rules(self):
        with tempfile.TemporaryDirectory() as directory:
            rules = Path(directory) / "evdev.lst"
            rules.write_text(RULES, encoding="utf-8")
            self.assertEqual(
                [(model.code, model.name) for model in available_models(rules)],
                [("pc105", "Generic 105-key PC"), ("pc104", "Generic 104-key PC")],
            )

    def test_reads_layout_codes_and_labels_from_xkb_rules(self):
        with tempfile.TemporaryDirectory() as directory:
            rules = Path(directory) / "evdev.lst"
            rules.write_text(RULES, encoding="utf-8")
            self.assertEqual(
                [(layout.code, layout.name) for layout in available_layouts(rules)],
                [("us", "English (US)"), ("gb", "English (UK)"), ("fr", "French")],
            )

    def test_lists_layout_variants_with_their_base_layout_codes(self):
        with tempfile.TemporaryDirectory() as directory:
            rules = Path(directory) / "evdev.lst"
            rules.write_text(RULES, encoding="utf-8")
            variants = available_variants("us", rules)
            self.assertEqual([(item.code, item.variant, item.name) for item in variants], [
                ("us", "dvorak", "English (US, Dvorak)")
            ])
            choices = available_layout_choices(rules)
            self.assertEqual(len(choices), len(available_layouts(rules)) + 2)

    def test_reads_installed_keyboard_options(self):
        with tempfile.TemporaryDirectory() as directory:
            rules = Path(directory) / "evdev.lst"
            rules.write_text(RULES, encoding="utf-8")
            self.assertEqual(
                [(option.code, option.name) for option in available_options(rules)],
                [
                    ("grp:alt_shift_toggle", "Alt+Shift switches keyboard layout"),
                    ("compose:ralt", "Right Alt is a compose key"),
                ],
            )

    def test_current_layout_defaults_to_us_and_reads_existing_value(self):
        with tempfile.TemporaryDirectory() as directory:
            config_home = Path(directory)
            self.assertEqual(current_layout(config_home), ("us", ""))
            self.assertEqual(current_keyboard_model(config_home), "pc105")
            environment = config_home / "labwc/environment"
            environment.parent.mkdir()
            environment.write_text(
                "XKB_DEFAULT_LAYOUT=gb\nXKB_DEFAULT_VARIANT=nodeadkeys\n"
                "XKB_DEFAULT_OPTIONS=grp:alt_shift_toggle\nXKB_DEFAULT_MODEL=pc104\n",
                encoding="utf-8",
            )
            self.assertEqual(current_layout(config_home), ("gb", "nodeadkeys"))
            self.assertEqual(current_keyboard_model(config_home), "pc104")
            self.assertEqual(current_options(config_home), ["grp:alt_shift_toggle"])

    def test_saves_selected_layout_preserving_other_environment_and_private_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            config_home = Path(directory)
            rules = config_home / "evdev.lst"
            rules.write_text(RULES, encoding="utf-8")
            environment = config_home / "labwc/environment"
            environment.parent.mkdir()
            environment.write_text(
                "# Keep the user's cursor setting\nXCURSOR_SIZE=24\nXKB_DEFAULT_LAYOUT=us\n"
                "XKB_DEFAULT_OPTIONS=grp:alt_shift_toggle\nLANG=C.UTF-8\n",
                encoding="utf-8",
            )
            save_layout("gb", config_home, rules)
            text = environment.read_text(encoding="utf-8")
            self.assertIn("XCURSOR_SIZE=24", text)
            self.assertIn("LANG=C.UTF-8", text)
            self.assertIn("XKB_DEFAULT_LAYOUT=gb", text)
            self.assertIn("XKB_DEFAULT_OPTIONS=grp:alt_shift_toggle", text)
            self.assertEqual(text.count("XKB_DEFAULT_LAYOUT="), 1)
            self.assertEqual(environment.stat().st_mode & 0o777, 0o600)
            self.assertEqual(current_layout(config_home), ("gb", ""))

    def test_saves_keyboard_model_without_changing_layout_variant_or_options(self):
        with tempfile.TemporaryDirectory() as directory:
            config_home = Path(directory)
            rules = config_home / "evdev.lst"
            rules.write_text(RULES, encoding="utf-8")
            environment = config_home / "labwc/environment"
            environment.parent.mkdir()
            environment.write_text(
                "XKB_DEFAULT_LAYOUT=gb\nXKB_DEFAULT_VARIANT=nodeadkeys\n"
                "XKB_DEFAULT_OPTIONS=grp:alt_shift_toggle\nLANG=C.UTF-8\n",
                encoding="utf-8",
            )
            save_keyboard_model("pc104", config_home, rules)

            text = environment.read_text(encoding="utf-8")
            self.assertIn("XKB_DEFAULT_LAYOUT=gb", text)
            self.assertIn("XKB_DEFAULT_VARIANT=nodeadkeys", text)
            self.assertIn("XKB_DEFAULT_OPTIONS=grp:alt_shift_toggle", text)
            self.assertIn("XKB_DEFAULT_MODEL=pc104", text)
            self.assertEqual(current_keyboard_model(config_home), "pc104")
            self.assertEqual(current_layout(config_home), ("gb", "nodeadkeys"))
            self.assertEqual(current_options(config_home), ["grp:alt_shift_toggle"])

    def test_reads_multiple_configured_layout_groups_and_variants(self):
        with tempfile.TemporaryDirectory() as directory:
            config_home = Path(directory)
            environment = config_home / "labwc/environment"
            environment.parent.mkdir()
            environment.write_text(
                "XKB_DEFAULT_LAYOUT=us,gb\nXKB_DEFAULT_VARIANT=dvorak,nodeadkeys\n",
                encoding="utf-8",
            )
            self.assertEqual(
                [(layout.code, layout.variant) for layout in current_layouts(config_home)],
                [("us", "dvorak"), ("gb", "nodeadkeys")],
            )
            self.assertEqual(current_layout(config_home), ("us", "dvorak"))

    def test_saves_multiple_layouts_with_an_empty_variant_slot(self):
        with tempfile.TemporaryDirectory() as directory:
            config_home = Path(directory)
            rules = config_home / "evdev.lst"
            rules.write_text(RULES, encoding="utf-8")
            save_layouts(
                [
                    KeyboardLayout("us", "English (US)"),
                    KeyboardLayout("gb", "English (UK)", "nodeadkeys"),
                ],
                config_home,
                rules,
            )
            environment = config_home / "labwc/environment"
            text = environment.read_text(encoding="utf-8")
            self.assertIn("XKB_DEFAULT_LAYOUT=us,gb", text)
            self.assertIn("XKB_DEFAULT_VARIANT=,nodeadkeys", text)
            self.assertEqual(
                [(layout.code, layout.variant) for layout in current_layouts(config_home)],
                [("us", ""), ("gb", "nodeadkeys")],
            )

    def test_saving_options_and_model_preserves_multiple_layouts(self):
        with tempfile.TemporaryDirectory() as directory:
            config_home = Path(directory)
            rules = config_home / "evdev.lst"
            rules.write_text(RULES, encoding="utf-8")
            environment = config_home / "labwc/environment"
            environment.parent.mkdir()
            environment.write_text(
                "XKB_DEFAULT_LAYOUT=us,gb\nXKB_DEFAULT_VARIANT=,nodeadkeys\n"
                "XKB_DEFAULT_MODEL=pc105\nLANG=C.UTF-8\n",
                encoding="utf-8",
            )
            save_keyboard_options(["grp:alt_shift_toggle"], config_home, rules)
            save_keyboard_model("pc104", config_home, rules)
            text = environment.read_text(encoding="utf-8")
            self.assertIn("XKB_DEFAULT_LAYOUT=us,gb", text)
            self.assertIn("XKB_DEFAULT_VARIANT=,nodeadkeys", text)
            self.assertIn("XKB_DEFAULT_OPTIONS=grp:alt_shift_toggle", text)
            self.assertIn("XKB_DEFAULT_MODEL=pc104", text)

    def test_rejects_empty_duplicate_or_unknown_multiple_layouts(self):
        with tempfile.TemporaryDirectory() as directory:
            config_home = Path(directory)
            rules = config_home / "evdev.lst"
            rules.write_text(RULES, encoding="utf-8")
            for layouts in (
                [],
                [KeyboardLayout("us", "US"), KeyboardLayout("us", "US")],
                [KeyboardLayout("unknown", "Unknown")],
            ):
                with self.subTest(layouts=layouts), self.assertRaises(ValueError):
                    save_layouts(layouts, config_home, rules)

    def test_saves_and_clears_a_variant_explicitly(self):
        with tempfile.TemporaryDirectory() as directory:
            config_home = Path(directory)
            rules = config_home / "evdev.lst"
            rules.write_text(RULES, encoding="utf-8")
            save_layout("us", config_home, rules, variant="dvorak")
            environment = config_home / "labwc/environment"
            self.assertIn("XKB_DEFAULT_LAYOUT=us", environment.read_text(encoding="utf-8"))
            self.assertIn("XKB_DEFAULT_VARIANT=dvorak", environment.read_text(encoding="utf-8"))
            self.assertEqual(current_layout(config_home), ("us", "dvorak"))
            save_layout("gb", config_home, rules)
            updated = environment.read_text(encoding="utf-8")
            self.assertIn("XKB_DEFAULT_LAYOUT=gb", updated)
            self.assertNotIn("XKB_DEFAULT_VARIANT=", updated)
            self.assertEqual(current_layout(config_home), ("gb", ""))

    def test_saves_and_clears_keyboard_options(self):
        with tempfile.TemporaryDirectory() as directory:
            config_home = Path(directory)
            rules = config_home / "evdev.lst"
            rules.write_text(RULES, encoding="utf-8")
            save_layout(
                "us",
                config_home,
                rules,
                options=["grp:alt_shift_toggle", "compose:ralt"],
            )
            environment = config_home / "labwc/environment"
            self.assertEqual(
                current_options(config_home), ["grp:alt_shift_toggle", "compose:ralt"]
            )
            self.assertIn(
                "XKB_DEFAULT_OPTIONS=grp:alt_shift_toggle,compose:ralt",
                environment.read_text(encoding="utf-8"),
            )
            save_layout("gb", config_home, rules, options=[])
            self.assertEqual(current_options(config_home), [])
            self.assertNotIn("XKB_DEFAULT_OPTIONS=", environment.read_text(encoding="utf-8"))

    def test_rejects_unknown_or_injected_layout_value(self):
        with tempfile.TemporaryDirectory() as directory:
            config_home = Path(directory)
            rules = config_home / "evdev.lst"
            rules.write_text(RULES, encoding="utf-8")
            for layout in ("xx", "gb\nSHELL=/bin/sh"):
                with self.subTest(layout=layout), self.assertRaises(ValueError):
                    save_layout(layout, config_home, rules)
            with self.assertRaises(ValueError):
                save_layout("us", config_home, rules, variant="unknown")
            with self.assertRaises(ValueError):
                save_layout("us", config_home, rules, options=["unknown:injected"])
            with self.assertRaises(ValueError):
                save_layout("us", config_home, rules, options=["compose:ralt", "compose:ralt"])
            with self.assertRaises(ValueError):
                save_layout("us", config_home, rules, model="pc104\nSHELL=/bin/sh")
            with self.assertRaises(ValueError):
                save_keyboard_model("unknown", config_home, rules)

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

    def test_refuses_to_write_through_symlinked_labwc_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            config_home = Path(directory)
            rules = config_home / "evdev.lst"
            rules.write_text(RULES, encoding="utf-8")
            real_directory = config_home / "linked-labwc"
            real_directory.mkdir()
            environment = real_directory / "environment"
            environment.write_text("XKB_DEFAULT_LAYOUT=us\n", encoding="utf-8")
            (config_home / "labwc").symlink_to(real_directory, target_is_directory=True)

            with self.assertRaisesRegex(KeyboardLayoutError, "symlinked labwc configuration directory"):
                save_layout("gb", config_home, rules)
            self.assertEqual(environment.read_text(encoding="utf-8"), "XKB_DEFAULT_LAYOUT=us\n")

    def test_unreadable_or_empty_layout_list_is_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            empty_rules = Path(directory) / "empty.lst"
            empty_rules.write_text("! model\n", encoding="utf-8")
            with self.assertRaisesRegex(KeyboardLayoutError, "No keyboard layouts"):
                available_layouts(empty_rules)


if __name__ == "__main__":
    unittest.main()
