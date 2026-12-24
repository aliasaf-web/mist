"""Tests for system-service launch helpers without D-Bus or a display."""

from __future__ import annotations

import importlib
import sys
import types
import unittest
from unittest.mock import patch


class _GLibError(Exception):
    pass


class _FakeVariant:
    def __init__(self, *arguments):
        self.value = arguments[-1]

    def unpack(self):
        return self.value


class _FakeReply:
    def __init__(self, value):
        self.value = value

    def unpack(self):
        return (self.value,)


class _FakeObjectManager:
    def __init__(self, objects):
        self.objects = objects

    def call_sync(self, *_args):
        return _FakeReply(self.objects)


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
            "screen-reader": ("orca", "/usr/bin/orca"),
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

    def test_missing_screen_reader_reports_clear_error(self):
        with patch.object(self.services_module.shutil, "which", return_value=None):
            with self.assertRaisesRegex(
                self.services_module.ServiceUnavailable, "Screen reader is not installed"
            ):
                self.services_module.SystemServices.open_utility("screen-reader")

    def test_unknown_utility_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Unknown settings utility"):
            self.services_module.SystemServices.open_utility("arbitrary command")

    def test_keyboard_layout_saves_and_reconfigures_labwc_without_a_shell(self):
        with (
            patch.object(self.services_module.shutil, "which", return_value="/usr/bin/labwc"),
            patch.object(self.services_module, "save_layout") as save,
            patch.object(self.services_module.subprocess, "run") as run,
        ):
            self.services_module.SystemServices.set_keyboard_layout(
                "us", "dvorak", ["compose:ralt"]
            )
        save.assert_called_once_with("us", variant="dvorak", options=["compose:ralt"])
        args, kwargs = run.call_args
        self.assertEqual(args[0], ["/usr/bin/labwc", "--reconfigure"])
        self.assertTrue(kwargs["check"])
        self.assertEqual(kwargs["timeout"], 4)

    def test_multiple_keyboard_layouts_save_and_reconfigure_labwc(self):
        layouts = [
            self.services_module.KeyboardLayout("us", "English (US)"),
            self.services_module.KeyboardLayout("gb", "English (UK)", "nodeadkeys"),
        ]
        with (
            patch.object(self.services_module.shutil, "which", return_value="/usr/bin/labwc"),
            patch.object(self.services_module, "save_layouts") as save,
            patch.object(self.services_module.subprocess, "run") as run,
        ):
            self.services_module.SystemServices.set_keyboard_layouts(layouts)
        save.assert_called_once_with(layouts)
        self.assertEqual(run.call_args.args[0], ["/usr/bin/labwc", "--reconfigure"])
        self.assertTrue(run.call_args.kwargs["check"])

    def test_keyboard_options_save_and_reconfigure_labwc(self):
        with (
            patch.object(self.services_module.shutil, "which", return_value="/usr/bin/labwc"),
            patch.object(self.services_module, "save_keyboard_options") as save,
            patch.object(self.services_module.subprocess, "run") as run,
        ):
            self.services_module.SystemServices.set_keyboard_options(["grp:alt_shift_toggle"])
        save.assert_called_once_with(["grp:alt_shift_toggle"])
        self.assertEqual(run.call_args.args[0], ["/usr/bin/labwc", "--reconfigure"])
        self.assertTrue(run.call_args.kwargs["check"])

    def test_touchpad_settings_save_and_reconfigure_labwc_without_a_shell(self):
        settings = self.services_module.TouchpadSettings(tap=True, natural_scroll=False)
        with (
            patch.object(self.services_module.shutil, "which", return_value="/usr/bin/labwc"),
            patch.object(self.services_module, "save_touchpad_settings") as save,
            patch.object(self.services_module.subprocess, "run") as run,
        ):
            self.services_module.SystemServices.set_touchpad_settings(settings)
        save.assert_called_once_with(settings)
        self.assertEqual(run.call_args.args[0], ["/usr/bin/labwc", "--reconfigure"])
        self.assertTrue(run.call_args.kwargs["check"])

    def test_keyboard_model_saves_and_reconfigures_labwc_without_a_shell(self):
        with (
            patch.object(self.services_module.shutil, "which", return_value="/usr/bin/labwc"),
            patch.object(self.services_module, "save_keyboard_model") as save,
            patch.object(self.services_module.subprocess, "run") as run,
        ):
            self.services_module.SystemServices.set_keyboard_model("pc104")
        save.assert_called_once_with("pc104")
        self.assertEqual(run.call_args.args[0], ["/usr/bin/labwc", "--reconfigure"])
        self.assertTrue(run.call_args.kwargs["check"])

    def test_keyboard_layout_rejects_missing_labwc(self):
        with (
            patch.object(self.services_module.shutil, "which", return_value=None),
            patch.object(self.services_module, "save_layout") as save,
        ):
            with self.assertRaisesRegex(self.services_module.ServiceUnavailable, "labwc is not installed"):
                self.services_module.SystemServices.set_keyboard_layout("gb")
        save.assert_not_called()

    def test_notification_mode_reads_mako_modes(self):
        with patch.object(
            self.services_module.SystemServices, "_run_makoctl", return_value="default\ndo-not-disturb"
        ) as run:
            enabled = self.services_module.SystemServices().notifications_do_not_disturb()
        run.assert_called_once_with("mode")
        self.assertTrue(enabled)

    def test_notification_mode_toggle_uses_fixed_mode_and_option(self):
        with patch.object(self.services_module.SystemServices, "_run_makoctl") as run:
            services = self.services_module.SystemServices()
            services.set_notifications_do_not_disturb(True)
            run.assert_called_once_with("mode", "-a", "do-not-disturb")
            services.set_notifications_do_not_disturb(False)
            run.assert_called_with("mode", "-r", "do-not-disturb")
            with self.assertRaises(ValueError):
                services.set_notifications_do_not_disturb("yes")

    def test_notification_history_uses_mako_native_human_readable_output(self):
        with patch.object(
            self.services_module.SystemServices, "_run_makoctl", return_value="App name: Mail\nSummary: New message"
        ) as run:
            history = self.services_module.SystemServices.notification_history()
        run.assert_called_once_with("history")
        self.assertIn("New message", history)

    def test_notification_history_is_bounded(self):
        with patch.object(self.services_module.SystemServices, "_run_makoctl", return_value="x" * 70000):
            history = self.services_module.SystemServices.notification_history()
        self.assertEqual(len(history), 65536)

    def test_makoctl_is_invoked_with_fixed_arguments_and_timeout(self):
        completed = types.SimpleNamespace(stdout="default\n")
        with (
            patch.object(self.services_module.shutil, "which", return_value="/usr/bin/makoctl"),
            patch.object(self.services_module.subprocess, "run", return_value=completed) as run,
        ):
            output = self.services_module.SystemServices._run_makoctl("mode", "-a", "do-not-disturb")
        self.assertEqual(output, "default")
        args, kwargs = run.call_args
        self.assertEqual(args[0], ["/usr/bin/makoctl", "mode", "-a", "do-not-disturb"])
        self.assertTrue(kwargs["check"])
        self.assertTrue(kwargs["capture_output"])
        self.assertEqual(kwargs["timeout"], 3)

    def test_missing_makoctl_reports_clear_error(self):
        with patch.object(self.services_module.shutil, "which", return_value=None):
            with self.assertRaisesRegex(
                self.services_module.ServiceUnavailable, "makoctl command is not installed"
            ):
                self.services_module.SystemServices._run_makoctl("history")

    def test_bluetooth_radio_state_aggregates_multiple_adapters(self):
        objects = {
            "/org/bluez/hci0": {"org.bluez.Adapter1": {"Powered": _FakeVariant(False)}},
            "/org/bluez/hci1": {"org.bluez.Adapter1": {"Powered": _FakeVariant(True)}},
            "/org/bluez/hci2": {"org.bluez.Adapter1": {}},
        }
        services = self.services_module.SystemServices()
        with (
            patch.object(self.services_module.GLib, "Variant", _FakeVariant, create=True),
            patch.object(self.services_module.Gio, "DBusCallFlags", types.SimpleNamespace(NONE=0), create=True),
            patch.object(services, "_proxy", return_value=_FakeObjectManager(objects)),
        ):
            self.assertTrue(services.bluetooth_enabled())
        self.assertEqual(services._bluetooth_adapter_paths, ["/org/bluez/hci0", "/org/bluez/hci1"])

    def test_bluetooth_toggle_applies_to_all_adapters(self):
        objects = {
            "/org/bluez/hci0": {"org.bluez.Adapter1": {"Powered": _FakeVariant(True)}},
            "/org/bluez/hci1": {"org.bluez.Adapter1": {"Powered": _FakeVariant(False)}},
        }
        services = self.services_module.SystemServices()
        with (
            patch.object(self.services_module.GLib, "Variant", _FakeVariant, create=True),
            patch.object(self.services_module.Gio, "DBusCallFlags", types.SimpleNamespace(NONE=0), create=True),
            patch.object(services, "_proxy", return_value=_FakeObjectManager(objects)),
            patch.object(services, "_set_property") as set_property,
        ):
            services.set_bluetooth_enabled(False)
        paths = [call.args[1] for call in set_property.call_args_list]
        self.assertEqual(paths, ["/org/bluez/hci0", "/org/bluez/hci1"])
        self.assertTrue(all(call.args[-1].unpack() is False for call in set_property.call_args_list))

    def test_session_log_viewer_opens_only_the_current_users_private_log(self):
        commands = {"foot": "/usr/bin/foot", "tail": "/usr/bin/tail"}
        with (
            patch.object(
                self.services_module.shutil, "which", side_effect=lambda name, path=None: commands.get(name)
            ),
            patch.object(self.services_module.os.path, "isfile", return_value=True),
            patch.object(self.services_module.os.path, "islink", return_value=False),
            patch.dict(self.services_module.os.environ, {"XDG_STATE_HOME": "/tmp/mist-state"}),
            patch.object(self.services_module.subprocess, "Popen") as popen,
        ):
            self.services_module.SystemServices.open_session_log()
        args, kwargs = popen.call_args
        self.assertEqual(
            args[0],
            ["/usr/bin/foot", "-e", "/usr/bin/tail", "-n", "200", "--", "/tmp/mist-state/mist/session.log"],
        )
        self.assertFalse(kwargs.get("shell", False))
        self.assertTrue(kwargs["start_new_session"])

    def test_session_log_viewer_reports_missing_log(self):
        with (
            patch.object(self.services_module.shutil, "which", return_value="/usr/bin/tool"),
            patch.object(self.services_module.os.path, "isfile", return_value=False),
            patch.object(self.services_module.os.path, "islink", return_value=False),
            patch.object(self.services_module.subprocess, "Popen") as popen,
        ):
            with self.assertRaisesRegex(self.services_module.ServiceUnavailable, "No regular Mist session log"):
                self.services_module.SystemServices.open_session_log()
        popen.assert_not_called()

    def test_session_log_viewer_rejects_symlinked_log(self):
        with (
            patch.object(self.services_module.shutil, "which", return_value="/usr/bin/tool"),
            patch.object(self.services_module.os.path, "islink", return_value=True),
            patch.object(self.services_module.subprocess, "Popen") as popen,
        ):
            with self.assertRaisesRegex(self.services_module.ServiceUnavailable, "No regular Mist session log"):
                self.services_module.SystemServices.open_session_log()
        popen.assert_not_called()

    def test_system_updates_open_an_explicit_interactive_terminal_flow(self):
        def find_command(command, path=None):
            return {"foot": "/usr/bin/foot", "sudo": "/usr/bin/sudo"}.get(command)

        with (
            patch.object(self.services_module.shutil, "which", side_effect=find_command) as which,
            patch.object(self.services_module.subprocess, "Popen") as popen,
        ):
            self.services_module.SystemServices.open_updates_terminal()
        self.assertEqual(which.call_args_list[0].args, ("foot",))
        self.assertEqual(which.call_args_list[1].args, ("sudo",))
        args, kwargs = popen.call_args
        self.assertEqual(args[0][:4], ["/usr/bin/foot", "-e", "sh", "-c"])
        script = args[0][4]
        self.assertIn("sudo apt update && sudo apt upgrade", script)
        self.assertIn("Press Enter to close this terminal", script)
        self.assertFalse(kwargs.get("shell", False))
        self.assertTrue(kwargs["start_new_session"])

    def test_system_updates_report_missing_terminal(self):
        with patch.object(self.services_module.shutil, "which", return_value=None):
            with self.assertRaisesRegex(
                self.services_module.ServiceUnavailable, "foot terminal is not installed"
            ):
                self.services_module.SystemServices.open_updates_terminal()

    def test_system_updates_report_missing_sudo_without_opening_terminal(self):
        def find_command(command, path=None):
            return "/usr/bin/foot" if command == "foot" else None

        with (
            patch.object(self.services_module.shutil, "which", side_effect=find_command),
            patch.object(self.services_module.subprocess, "Popen") as popen,
        ):
            with self.assertRaisesRegex(
                self.services_module.ServiceUnavailable, "sudo is not installed"
            ):
                self.services_module.SystemServices.open_updates_terminal()
        popen.assert_not_called()

    def test_volume_setter_is_bounded_and_caps_amplification(self):
        with patch.object(self.services_module.SystemServices, "_run_wpctl") as run:
            self.services_module.SystemServices().set_volume(123)
        run.assert_called_once_with(
            "set-volume", "--limit", "1.5", "@DEFAULT_AUDIO_SINK@", "123%"
        )
        for value in (-1, 151, True, 1.5):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "between 0 and 150"):
                    self.services_module.SystemServices().set_volume(value)

    def test_microphone_volume_setter_targets_source_and_shares_safe_bounds(self):
        with patch.object(self.services_module.SystemServices, "_run_wpctl") as run:
            self.services_module.SystemServices().set_microphone_volume(80)
        run.assert_called_once_with(
            "set-volume", "--limit", "1.5", "@DEFAULT_AUDIO_SOURCE@", "80%"
        )
        with self.assertRaisesRegex(ValueError, "between 0 and 150"):
            self.services_module.SystemServices().set_microphone_volume(151)

    def test_audio_status_clamps_volume_and_reports_malformed_overflow(self):
        with patch.object(
            self.services_module.SystemServices,
            "_run_wpctl",
            return_value="Volume: 9.0 [MUTED]",
        ):
            status = self.services_module.SystemServices().audio_status()
        self.assertEqual(status.percent, 150)
        self.assertTrue(status.muted)

        malformed = "Volume: " + "9" * 1000
        with patch.object(
            self.services_module.SystemServices,
            "_run_wpctl",
            return_value=malformed,
        ):
            with self.assertRaisesRegex(
                self.services_module.ServiceUnavailable, "invalid volume"
            ):
                self.services_module.SystemServices().audio_status()

    def test_microphone_status_reads_default_source(self):
        with patch.object(
            self.services_module.SystemServices,
            "_run_wpctl",
            return_value="Volume: 0.35 [MUTED]",
        ) as run:
            status = self.services_module.SystemServices().microphone_status()
        run.assert_called_once_with("get-volume", "@DEFAULT_AUDIO_SOURCE@")
        self.assertEqual(status.percent, 35)
        self.assertTrue(status.muted)

    def test_microphone_mute_targets_default_source(self):
        with patch.object(self.services_module.SystemServices, "_run_wpctl") as run:
            self.services_module.SystemServices().toggle_microphone_mute()
        run.assert_called_once_with("set-mute", "@DEFAULT_AUDIO_SOURCE@", "toggle")

    def test_battery_status_rejects_non_finite_percentages_cleanly(self):
        for percentage in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(percentage=percentage):
                def read_property(_name, _path, _interface, property_name):
                    return {
                        "IsPresent": True,
                        "Percentage": percentage,
                        "State": 2,
                    }[property_name]

                with patch.object(
                    self.services_module.SystemServices,
                    "_property",
                    side_effect=read_property,
                ):
                    with self.assertRaisesRegex(
                        self.services_module.ServiceUnavailable, "Battery status could not be read"
                    ):
                        self.services_module.SystemServices().battery_status()

    def test_battery_status_clamps_finite_percentage_and_maps_state(self):
        def read_property(_name, _path, _interface, property_name):
            return {"IsPresent": True, "Percentage": 103.0, "State": 2}[property_name]

        with patch.object(
            self.services_module.SystemServices,
            "_property",
            side_effect=read_property,
        ):
            status = self.services_module.SystemServices().battery_status()
        self.assertEqual(status.percent, 100)
        self.assertEqual(status.state, "Discharging")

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
            for invalid in (0, 101, True, 50.5, "75"):
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    self.services_module.SystemServices().set_brightness(invalid)


if __name__ == "__main__":
    unittest.main()
