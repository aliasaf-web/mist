"""Small, fail-safe adapters for Debian system services used by Mist."""

from __future__ import annotations

import math
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from typing import Any

from mist_shell.input_settings import InputSettingsError, TouchpadSettings, save_touchpad_settings
from mist_shell.keyboard import (
    KeyboardLayout,
    KeyboardLayoutError,
    save_keyboard_model,
    save_keyboard_options,
    save_layout,
    save_layouts,
)

import gi

gi.require_version("Gio", "2.0")
gi.require_version("GLib", "2.0")
from gi.repository import Gio, GLib


class ServiceUnavailable(RuntimeError):
    """Raised when a system service or helper is not available."""


@dataclass(frozen=True)
class BatteryStatus:
    percent: int
    state: str


@dataclass(frozen=True)
class AudioStatus:
    percent: int
    muted: bool


@dataclass(frozen=True)
class BrightnessStatus:
    percent: int
    device: str


class SystemServices:
    """Read and control basic system state through supported system APIs."""

    _DBUS_TIMEOUT_MS = 1800

    def _proxy(self, name: str, path: str, interface: str) -> Gio.DBusProxy:
        try:
            return Gio.DBusProxy.new_for_bus_sync(
                Gio.BusType.SYSTEM,
                Gio.DBusProxyFlags.NONE,
                None,
                name,
                path,
                interface,
                None,
            )
        except GLib.Error as exc:
            raise ServiceUnavailable(str(exc)) from exc

    def _property(self, name: str, path: str, interface: str, property_name: str) -> Any:
        proxy = self._proxy(name, path, interface)
        value = proxy.get_cached_property(property_name)
        if value is None:
            raise ServiceUnavailable(f"{property_name} is not available")
        return value.unpack()

    def _set_property(
        self,
        name: str,
        path: str,
        interface: str,
        property_name: str,
        value: GLib.Variant,
    ) -> None:
        proxy = self._proxy(name, path, "org.freedesktop.DBus.Properties")
        try:
            proxy.call_sync(
                "Set",
                GLib.Variant("(ssv)", (interface, property_name, value)),
                Gio.DBusCallFlags.NONE,
                self._DBUS_TIMEOUT_MS,
                None,
            )
        except GLib.Error as exc:
            raise ServiceUnavailable(str(exc)) from exc

    def wifi_enabled(self) -> bool:
        manager = "org.freedesktop.NetworkManager"
        manager_path = "/org/freedesktop/NetworkManager"
        device_paths = self._property(
            manager, manager_path, "org.freedesktop.NetworkManager", "Devices"
        )
        has_wifi = False
        for device_path in device_paths:
            device_type = self._property(
                manager, device_path, "org.freedesktop.NetworkManager.Device", "DeviceType"
            )
            # NM_DEVICE_TYPE_WIFI is 2 in NetworkManager's public D-Bus API.
            if int(device_type) == 2:
                has_wifi = True
                break
        if not has_wifi:
            raise ServiceUnavailable("No Wi-Fi adapter is available")
        return bool(
            self._property(
                manager,
                manager_path,
                "org.freedesktop.NetworkManager",
                "WirelessEnabled",
            )
        )

    def set_wifi_enabled(self, enabled: bool) -> None:
        self.wifi_enabled()  # Check that a Wi-Fi device exists first.
        self._set_property(
            "org.freedesktop.NetworkManager",
            "/org/freedesktop/NetworkManager",
            "org.freedesktop.NetworkManager",
            "WirelessEnabled",
            GLib.Variant("b", enabled),
        )

    def bluetooth_enabled(self) -> bool:
        manager = self._proxy("org.bluez", "/", "org.freedesktop.DBus.ObjectManager")
        try:
            objects = manager.call_sync(
                "GetManagedObjects",
                None,
                Gio.DBusCallFlags.NONE,
                self._DBUS_TIMEOUT_MS,
                None,
            ).unpack()[0]
        except GLib.Error as exc:
            raise ServiceUnavailable(str(exc)) from exc

        adapter_paths: list[str] = []
        powered_states: list[bool] = []
        for object_path, interfaces in objects.items():
            adapter = interfaces.get("org.bluez.Adapter1")
            if adapter is None:
                continue
            powered = adapter.get("Powered")
            if powered is None:
                continue
            adapter_paths.append(object_path)
            powered_states.append(
                bool(powered.unpack() if isinstance(powered, GLib.Variant) else powered)
            )
        if not adapter_paths:
            raise ServiceUnavailable("No Bluetooth adapter is available")
        self._bluetooth_adapter_paths = adapter_paths
        return any(powered_states)

    def set_bluetooth_enabled(self, enabled: bool) -> None:
        self.bluetooth_enabled()  # Refresh and validate every adapter path.
        for adapter_path in self._bluetooth_adapter_paths:
            self._set_property(
                "org.bluez",
                adapter_path,
                "org.bluez.Adapter1",
                "Powered",
                GLib.Variant("b", enabled),
            )

    @staticmethod
    def set_keyboard_layout(
        layout: str, variant: str = "", options: list[str] | None = None
    ) -> None:
        binary = shutil.which("labwc")
        if not binary:
            raise ServiceUnavailable("labwc is not installed")
        try:
            save_layout(layout, variant=variant, options=options)
        except (KeyboardLayoutError, ValueError) as exc:
            raise ServiceUnavailable(str(exc)) from exc
        SystemServices._reconfigure_labwc(binary)

    @staticmethod
    def set_keyboard_layouts(layouts: list[KeyboardLayout]) -> None:
        binary = shutil.which("labwc")
        if not binary:
            raise ServiceUnavailable("labwc is not installed")
        try:
            save_layouts(layouts)
        except (KeyboardLayoutError, ValueError) as exc:
            raise ServiceUnavailable(str(exc)) from exc
        SystemServices._reconfigure_labwc(binary)

    @staticmethod
    def set_keyboard_options(options: list[str]) -> None:
        binary = shutil.which("labwc")
        if not binary:
            raise ServiceUnavailable("labwc is not installed")
        try:
            save_keyboard_options(options)
        except (KeyboardLayoutError, ValueError) as exc:
            raise ServiceUnavailable(str(exc)) from exc
        SystemServices._reconfigure_labwc(binary)

    @staticmethod
    def set_keyboard_model(model: str) -> None:
        binary = shutil.which("labwc")
        if not binary:
            raise ServiceUnavailable("labwc is not installed")
        try:
            save_keyboard_model(model)
        except (KeyboardLayoutError, ValueError) as exc:
            raise ServiceUnavailable(str(exc)) from exc
        SystemServices._reconfigure_labwc(binary)

    @staticmethod
    def set_touchpad_settings(settings: TouchpadSettings) -> None:
        binary = shutil.which("labwc")
        if not binary:
            raise ServiceUnavailable("labwc is not installed")
        try:
            save_touchpad_settings(settings)
        except (InputSettingsError, ValueError) as exc:
            raise ServiceUnavailable(str(exc)) from exc
        SystemServices._reconfigure_labwc(binary)

    @staticmethod
    def _reconfigure_labwc(binary: str) -> None:
        try:
            subprocess.run(
                [binary, "--reconfigure"],
                check=True,
                capture_output=True,
                text=True,
                timeout=4,
                env={**os.environ, "PATH": "/usr/bin:/bin", "LC_ALL": "C"},
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise ServiceUnavailable(
                "Input settings were saved, but labwc could not reload them. "
                "Log out and back in to apply the change."
            ) from exc

    def notifications_do_not_disturb(self) -> bool:
        modes = self._run_makoctl("mode")
        return "do-not-disturb" in modes.split()

    def set_notifications_do_not_disturb(self, enabled: bool) -> None:
        if not isinstance(enabled, bool):
            raise ValueError("Notification mode must be enabled or disabled")
        operation = "-a" if enabled else "-r"
        self._run_makoctl("mode", operation, "do-not-disturb")

    @staticmethod
    def notification_history() -> str:
        return SystemServices._run_makoctl("history")[:65536]

    @staticmethod
    def _run_makoctl(*arguments: str) -> str:
        binary = shutil.which("makoctl")
        if not binary:
            raise ServiceUnavailable("Mako's makoctl command is not installed")
        try:
            result = subprocess.run(
                [binary, *arguments],
                check=True,
                capture_output=True,
                text=True,
                timeout=3,
                env={**os.environ, "PATH": "/usr/bin:/bin", "LC_ALL": "C"},
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise ServiceUnavailable(str(exc)) from exc
        return result.stdout.strip()

    @staticmethod
    def open_utility(name: str) -> None:
        """Open one of Mist's fixed, packaged hardware-settings utilities."""
        commands = {
            "bluetooth": ("blueman-manager", "Bluetooth device manager"),
            "display": ("wdisplays", "Display settings"),
            "audio": ("pavucontrol", "Audio settings"),
            "screen-reader": ("orca", "Screen reader"),
        }
        if name not in commands:
            raise ValueError("Unknown settings utility")
        command, title = commands[name]
        binary = shutil.which(command)
        if not binary:
            raise ServiceUnavailable(f"{title} is not installed")
        try:
            subprocess.Popen(
                [binary],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                env={**os.environ, "PATH": "/usr/bin:/bin"},
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise ServiceUnavailable(str(exc)) from exc

    @staticmethod
    def open_session_log() -> None:
        """Open the current user's private Mist session log read-only."""
        foot = shutil.which("foot", path="/usr/bin:/bin")
        tail = shutil.which("tail", path="/usr/bin:/bin")
        if not foot or not tail:
            raise ServiceUnavailable("The terminal or log viewer is not installed")
        state_home = os.environ.get("XDG_STATE_HOME", "")
        if not state_home or not os.path.isabs(state_home):
            state_home = os.path.join(os.path.expanduser("~"), ".local", "state")
        log_path = os.path.join(state_home, "mist", "session.log")
        if os.path.islink(log_path) or not os.path.isfile(log_path):
            raise ServiceUnavailable("No regular Mist session log exists yet")
        try:
            subprocess.Popen(
                [foot, "-e", tail, "-n", "200", "--", log_path],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                env={**os.environ, "PATH": "/usr/bin:/bin"},
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise ServiceUnavailable(str(exc)) from exc

    @staticmethod
    def open_updates_terminal() -> None:
        """Open an interactive Debian update flow; apt still asks before upgrading."""
        binary = shutil.which("foot", path="/usr/bin:/bin")
        if not binary:
            raise ServiceUnavailable("The foot terminal is not installed")
        if not shutil.which("sudo", path="/usr/bin:/bin"):
            raise ServiceUnavailable(
                "sudo is not installed; use an administrator-approved update method instead"
            )
        script = (
            "sudo apt update && sudo apt upgrade; "
            "result=$?; "
            "printf '\\nUpdate command finished with status %s.\\n' \"$result\"; "
            "printf 'Press Enter to close this terminal...'; "
            "IFS= read -r _ || true; "
            "exit \"$result\""
        )
        try:
            subprocess.Popen(
                [binary, "-e", "sh", "-c", script],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                env={**os.environ, "PATH": "/usr/bin:/bin"},
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise ServiceUnavailable(str(exc)) from exc

    def battery_status(self) -> BatteryStatus | None:
        path = "/org/freedesktop/UPower/devices/DisplayDevice"
        try:
            present = bool(
                self._property("org.freedesktop.UPower", path, "org.freedesktop.UPower.Device", "IsPresent")
            )
            if not present:
                return None
            percentage = float(
                self._property("org.freedesktop.UPower", path, "org.freedesktop.UPower.Device", "Percentage")
            )
            state_value = int(
                self._property("org.freedesktop.UPower", path, "org.freedesktop.UPower.Device", "State")
            )
            if not math.isfinite(percentage):
                raise ValueError("Battery percentage is not finite")
        except (TypeError, ValueError) as exc:
            raise ServiceUnavailable("Battery status could not be read") from exc

        # UPower DeviceState values are part of its public D-Bus API.
        state = {
            1: "Charging",
            2: "Discharging",
            3: "Empty",
            4: "Full",
            5: "Pending charge",
            6: "Pending discharge",
        }.get(state_value, "Unknown")
        return BatteryStatus(percent=max(0, min(100, round(percentage))), state=state)

    def brightness_status(self) -> BrightnessStatus:
        output = self._run_brightnessctl("-m", "-c", "backlight")
        fields = output.split(",")
        if len(fields) < 5:
            raise ServiceUnavailable("Display brightness is not available")
        try:
            percent = int(fields[3].strip().rstrip("%"))
        except ValueError as exc:
            raise ServiceUnavailable("Display brightness could not be read") from exc
        if not 0 <= percent <= 100:
            raise ServiceUnavailable("Display brightness returned an invalid value")
        return BrightnessStatus(percent=percent, device=fields[0].strip())

    def set_brightness(self, percent: int) -> None:
        if isinstance(percent, bool) or not isinstance(percent, int) or not 5 <= percent <= 100:
            raise ValueError("Brightness must be an integer between 5 and 100 percent")
        self._run_brightnessctl("-c", "backlight", "set", f"{percent}%")

    @staticmethod
    def _run_brightnessctl(*arguments: str) -> str:
        binary = shutil.which("brightnessctl")
        if not binary:
            raise ServiceUnavailable("brightnessctl is not installed")
        try:
            result = subprocess.run(
                [binary, *arguments],
                check=True,
                capture_output=True,
                text=True,
                timeout=3,
                env={**os.environ, "PATH": "/usr/bin:/bin", "LC_ALL": "C"},
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise ServiceUnavailable(str(exc)) from exc
        return result.stdout.strip()

    def audio_status(self) -> AudioStatus:
        return self._audio_status_for("@DEFAULT_AUDIO_SINK@", "Default audio output")

    def microphone_status(self) -> AudioStatus:
        return self._audio_status_for("@DEFAULT_AUDIO_SOURCE@", "Default microphone input")

    def _audio_status_for(self, target: str, description: str) -> AudioStatus:
        output = self._run_wpctl("get-volume", target)
        match = re.search(r"Volume:\s*([0-9]+(?:\.[0-9]+)?)", output)
        if not match:
            raise ServiceUnavailable(f"{description} is not available")
        volume = float(match.group(1))
        if not math.isfinite(volume):
            raise ServiceUnavailable(f"{description} returned an invalid volume")
        percent = round(max(0.0, min(1.5, volume)) * 100)
        return AudioStatus(percent=percent, muted="[MUTED]" in output)

    def set_volume(self, percent: int) -> None:
        self._set_target_volume("@DEFAULT_AUDIO_SINK@", percent)

    def set_microphone_volume(self, percent: int) -> None:
        self._set_target_volume("@DEFAULT_AUDIO_SOURCE@", percent)

    def _set_target_volume(self, target: str, percent: int) -> None:
        if isinstance(percent, bool) or not isinstance(percent, int) or not 0 <= percent <= 150:
            raise ValueError("Volume must be between 0 and 150 percent")
        self._run_wpctl("set-volume", "--limit", "1.5", target, f"{percent}%")

    def toggle_mute(self) -> None:
        self._run_wpctl("set-mute", "@DEFAULT_AUDIO_SINK@", "toggle")

    def toggle_microphone_mute(self) -> None:
        self._run_wpctl("set-mute", "@DEFAULT_AUDIO_SOURCE@", "toggle")

    @staticmethod
    def session_action(action: str) -> None:
        if action == "lock":
            command = "swaylock"
            arguments = ["-f"]
            wait = False
        elif action == "logout":
            command = "labwc"
            arguments = ["--exit"]
            wait = False
        elif action in {"suspend", "reboot", "poweroff"}:
            command = "systemctl"
            arguments = [action]
            wait = True
        else:
            raise ValueError("Unknown session action")

        binary = shutil.which(command)
        if not binary:
            raise ServiceUnavailable(f"Required command is not installed: {command}")
        try:
            if wait:
                subprocess.run(
                    [binary, *arguments], check=True, timeout=12, env={**os.environ, "PATH": "/usr/bin:/bin"}
                )
            else:
                subprocess.Popen(
                    [binary, *arguments],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                    env={**os.environ, "PATH": "/usr/bin:/bin"},
                )
        except (OSError, subprocess.SubprocessError) as exc:
            raise ServiceUnavailable(str(exc)) from exc

    @staticmethod
    def _run_wpctl(*arguments: str) -> str:
        binary = shutil.which("wpctl")
        if not binary:
            raise ServiceUnavailable("WirePlumber's wpctl tool is not installed")
        try:
            result = subprocess.run(
                [binary, *arguments],
                check=True,
                capture_output=True,
                text=True,
                timeout=2,
                env={**os.environ, "PATH": "/usr/bin:/bin", "LC_ALL": "C"},
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise ServiceUnavailable(str(exc)) from exc
        return result.stdout.strip()
