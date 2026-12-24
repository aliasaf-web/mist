"""Tests for safe labwc touchpad configuration merging."""

from __future__ import annotations

import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from mist_shell.input_settings import (
    InputSettingsError,
    TouchpadSettings,
    current_touchpad_settings,
    save_touchpad_settings,
)


class TouchpadSettingsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.config_home = Path(self.temp.name)
        self.config_dir = self.config_home / "labwc"
        self.rc_file = self.config_dir / "rc.xml"

    def tearDown(self):
        self.temp.cleanup()

    def test_missing_config_uses_hardware_defaults_without_creating_a_file(self):
        self.assertEqual(current_touchpad_settings(self.config_home), TouchpadSettings())
        save_touchpad_settings(TouchpadSettings(), self.config_home)
        self.assertFalse(self.rc_file.exists())

    def test_writes_supported_overrides_to_a_new_labwc_config(self):
        settings = TouchpadSettings(tap=True, natural_scroll=False, disable_while_typing=True)
        save_touchpad_settings(settings, self.config_home)

        root = ET.parse(self.rc_file).getroot()
        profile = root.find("./libinput/device[@category='touchpad']")
        self.assertIsNotNone(profile)
        self.assertEqual(profile.findtext("tap"), "yes")
        self.assertEqual(profile.findtext("naturalScroll"), "no")
        self.assertEqual(profile.findtext("disableWhileTyping"), "yes")
        self.assertEqual(self.rc_file.stat().st_mode & 0o777, 0o600)
        self.assertEqual(current_touchpad_settings(self.config_home), settings)

    def test_merges_touchpad_values_without_dropping_existing_config_or_comments(self):
        self.config_dir.mkdir()
        self.rc_file.write_text(
            "<?xml version='1.0'?>\n"
            "<!-- keep prolog comment -->\n<?mist keep-user-pi?>\n"
            "<labwc_config>\n"
            "  <!-- keep this user note -->\n"
            "  <keyboard><numlock>on</numlock></keyboard>\n"
            "  <libinput><device category='non-touch'><naturalScroll>yes</naturalScroll></device></libinput>\n"
            "</labwc_config>\n<!-- keep trailing comment -->\n",
            encoding="utf-8",
        )
        self.rc_file.chmod(0o640)

        save_touchpad_settings(TouchpadSettings(tap=False), self.config_home)
        tree = ET.parse(self.rc_file, parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True)))
        root = tree.getroot()
        self.assertEqual(root.findtext("./keyboard/numlock"), "on")
        self.assertIsNotNone(root.find("./libinput/device[@category='non-touch']/naturalScroll"))
        self.assertEqual(root.findtext("./libinput/device[@category='touchpad']/tap"), "no")
        updated_xml = self.rc_file.read_text(encoding="utf-8")
        self.assertIn("keep this user note", updated_xml)
        self.assertIn("keep prolog comment", updated_xml)
        self.assertIn("<?mist keep-user-pi?>", updated_xml)
        self.assertIn("keep trailing comment", updated_xml)
        self.assertEqual(self.rc_file.stat().st_mode & 0o777, 0o640)

    def test_default_choices_remove_only_mist_supported_touchpad_values(self):
        save_touchpad_settings(TouchpadSettings(tap=True, natural_scroll=False), self.config_home)
        save_touchpad_settings(TouchpadSettings(), self.config_home)
        profile = ET.parse(self.rc_file).getroot().find("./libinput/device[@category='touchpad']")
        self.assertIsNotNone(profile)
        self.assertEqual(list(profile), [])
        self.assertEqual(current_touchpad_settings(self.config_home), TouchpadSettings())

    def test_rejects_invalid_xml_without_changing_the_file(self):
        self.config_dir.mkdir()
        self.rc_file.write_text("<labwc_config><libinput>", encoding="utf-8")
        original = self.rc_file.read_bytes()
        with self.assertRaisesRegex(InputSettingsError, "Could not read labwc configuration"):
            save_touchpad_settings(TouchpadSettings(tap=True), self.config_home)
        self.assertEqual(self.rc_file.read_bytes(), original)

    def test_refuses_to_read_or_replace_symlinked_rc_file(self):
        self.config_dir.mkdir()
        target = self.config_home / "elsewhere.xml"
        target.write_text("<labwc_config />", encoding="utf-8")
        self.rc_file.symlink_to(target)
        with self.assertRaisesRegex(InputSettingsError, "symlinked"):
            current_touchpad_settings(self.config_home)
        with self.assertRaisesRegex(InputSettingsError, "symlinked"):
            save_touchpad_settings(TouchpadSettings(tap=True), self.config_home)
        self.assertEqual(target.read_text(encoding="utf-8"), "<labwc_config />")

    def test_rejects_ambiguous_duplicate_touchpad_profiles(self):
        self.config_dir.mkdir()
        self.rc_file.write_text(
            "<labwc_config><libinput><device category='touchpad'/><device category='touchpad'/></libinput></labwc_config>",
            encoding="utf-8",
        )
        with self.assertRaisesRegex(InputSettingsError, "multiple touchpad profiles"):
            current_touchpad_settings(self.config_home)
        with self.assertRaisesRegex(InputSettingsError, "multiple touchpad profiles"):
            save_touchpad_settings(TouchpadSettings(tap=True), self.config_home)

    def test_rejects_non_boolean_values(self):
        with self.assertRaises(ValueError):
            save_touchpad_settings(TouchpadSettings(tap=1), self.config_home)


if __name__ == "__main__":
    unittest.main()
