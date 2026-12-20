"""Tests for system-service launch helpers without D-Bus or a display."""

from __future__ import annotations

import importlib
import sys
import types
import unittest
from unittest.mock import patch


class _GLibError(Exception):
    pass


class SystemUtilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        gi = types.ModuleType("gi")
        gi.require_version = lambda *_args: None
        repository = types.ModuleType("gi.repository")
        repository.Gio = types.SimpleNamespace()
        repository.GLib = types.SimpleNamespace(Error=_GLibError)
        gi.repository = repository
        cls._original_gi = sys.modules.get("gi")
        cls._original_repository = sys.modules.get("gi.repository")
        sys.modules["gi"] = gi
        sys.modules["gi.repository"] = repository
        sys.path.insert(0, "src")
        sys.modules.pop("mist_shell.services", None)
        cls.services_module = importlib.import_module("mist_shell.services")

    @classmethod
    def tearDownClass(cls):
        sys.modules.pop("mist_shell.services", None)
        if cls._original_gi is None:
            sys.modules.pop("gi", None)
        else:
            sys.modules["gi"] = cls._original_gi
        if cls._original_repository is None:
            sys.modules.pop("gi.repository", None)
        else:
            sys.modules["gi.repository"] = cls._original_repository
        try:
            sys.path.remove("src")
        except ValueError:
            pass

    def test_launches_only_fixed_settings_program_without_a_shell(self):
        launchers = {
            "bluetooth": ("blueman-manager", "/usr/bin/blueman-manager"),
            "display": ("wdisplays", "/usr/bin/wdisplays"),
            "audio": ("pavucontrol", "/usr/bin/pavucontrol"),
        }
        for utility, (command, binary) in launchers.items():
            with self.subTest(utility=utility):
                with (
                    patch.object(self.services_module.shutil, "which", return_value=binary),
                    patch.object(self.services_module.subprocess, "Popen") as popen,
                ):
                    self.services_module.SystemServices.open_utility(utility)
                arguments, keywords = popen.call_args
                self.assertEqual(arguments[0], [binary])
                self.assertFalse(keywords.get("shell", False))
                self.assertTrue(keywords["start_new_session"])

    def test_missing_blueman_reports_clear_error(self):
        with patch.object(self.services_module.shutil, "which", return_value=None):
            with self.assertRaisesRegex(
                self.services_module.ServiceUnavailable, "Bluetooth device manager is not installed"
            ):
                self.services_module.SystemServices.open_utility("bluetooth")

    def test_unknown_utility_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Unknown settings utility"):
            self.services_module.SystemServices.open_utility("arbitrary command")

    def test_brightness_status_parses_brightnessctl_machine_output(self):
        with patch.object(
            self.services_module.SystemServices,
            "_run_brightnessctl",
            return_value="intel_backlight,backlight,500,50%,1000",
        ) as run:
            status = self.services_module.SystemServices().brightness_status()
        run.assert_called_once_with("-m", "-c", "backlight")
        self.assertEqual(status.percent, 50)
        self.assertEqual(status.device, "intel_backlight")

    def test_brightness_set_is_bounded_and_selects_backlight(self):
        with patch.object(self.services_module.SystemServices, "_run_brightnessctl") as run:
            self.services_module.SystemServices().set_brightness(72)
            run.assert_called_once_with("-c", "backlight", "set", "72%")
            with self.assertRaises(ValueError):
                self.services_module.SystemServices().set_brightness(0)


if __name__ == "__main__":
    unittest.main()
