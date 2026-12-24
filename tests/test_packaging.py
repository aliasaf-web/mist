"""Packaging sanity checks that do not modify the host system."""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
import tomllib
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class SessionPackagingTests(unittest.TestCase):
    def test_greetd_starts_layer_shell_greeter_and_stops_compositor(self):
        with (ROOT / "packaging/greetd/config.toml.example").open("rb") as config_file:
            config = tomllib.load(config_file)

        session = config["default_session"]
        self.assertEqual(config["general"]["service"], "mist-wayland")
        self.assertEqual(session["user"], "_greetd")
        self.assertEqual(
            session["command"],
            'labwc -S \'gtkgreet -l -c "labwc -S /usr/bin/mist-session"\'',
        )

    def test_wayland_entry_uses_labwc_session_lifecycle(self):
        desktop_entry = (ROOT / "packaging/wayland-sessions/mist.desktop").read_text()
        self.assertIn("Exec=labwc -S /usr/bin/mist-session", desktop_entry)

    def test_session_writes_private_log_and_rotates_oversized_previous_log(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            home = temp / "home"
            state_home = temp / "state"
            fake_bin = temp / "bin"
            (home / ".local").mkdir(parents=True)
            fake_bin.mkdir()
            fake_shell = fake_bin / "mist-shell"
            fake_shell.write_text("#!/bin/sh\nprintf 'shell diagnostic\n'\n")
            fake_shell.chmod(0o755)
            for helper in ("mako", "swayidle", "lxqt-policykit-agent"):
                helper_path = fake_bin / helper
                helper_path.write_text("#!/bin/sh\nexit 0\n")
                helper_path.chmod(0o755)

            log_dir = state_home / "mist"
            log_dir.mkdir(parents=True)
            old_log = log_dir / "session.log"
            old_log.write_bytes(b"x" * (1024 * 1024 + 1))
            env = {
                **os.environ,
                "HOME": str(home),
                "XDG_STATE_HOME": str(state_home),
                "PATH": f"{fake_bin}:/usr/bin:/bin",
            }
            result = subprocess.run(
                ["sh", str(ROOT / "bin/mist-session")],
                check=False,
                capture_output=True,
                text=True,
                env=env,
                timeout=10,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            rotated = log_dir / "session.log.1"
            self.assertEqual(rotated.stat().st_size, 1024 * 1024 + 1)
            self.assertEqual((log_dir / "session.log").stat().st_mode & 0o777, 0o600)
            self.assertEqual(log_dir.stat().st_mode & 0o777, 0o700)
            self.assertIn("Mist session started", (log_dir / "session.log").read_text())
            self.assertIn("shell diagnostic", (log_dir / "session.log").read_text())

    def test_session_restarts_mist_shell_once_after_unexpected_exit(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            home = temp / "home"
            fake_bin = temp / "bin"
            fake_bin.mkdir()
            count_file = temp / "shell-starts"
            fake_shell = fake_bin / "mist-shell"
            fake_shell.write_text(
                "#!/bin/sh\n"
                "count=0\n"
                "[ ! -f \"$MIST_TEST_COUNT_FILE\" ] || count=$(cat \"$MIST_TEST_COUNT_FILE\")\n"
                "count=$((count + 1))\n"
                "printf '%s\\n' \"$count\" > \"$MIST_TEST_COUNT_FILE\"\n"
                "printf 'shell attempt %s\\n' \"$count\"\n"
                "[ \"$count\" -gt 1 ] && exit 0\n"
                "exit 17\n"
            )
            fake_shell.chmod(0o755)
            for helper in ("mako", "swayidle", "lxqt-policykit-agent"):
                helper_path = fake_bin / helper
                helper_path.write_text("#!/bin/sh\nexit 0\n")
                helper_path.chmod(0o755)

            env = {
                **os.environ,
                "HOME": str(home),
                "XDG_STATE_HOME": str(temp / "state"),
                "MIST_TEST_COUNT_FILE": str(count_file),
                "PATH": f"{fake_bin}:/usr/bin:/bin",
            }
            result = subprocess.run(
                ["sh", str(ROOT / "bin/mist-session")],
                check=False,
                capture_output=True,
                text=True,
                env=env,
                timeout=10,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(count_file.read_text().strip(), "2")
            log = (temp / "state/mist/session.log").read_text()
            self.assertIn("restarting once after a short delay", log)
            self.assertIn("shell attempt 1", log)
            self.assertIn("shell attempt 2", log)

    def test_session_ends_after_the_single_shell_restart_also_fails(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            fake_bin = temp / "bin"
            fake_bin.mkdir()
            count_file = temp / "shell-starts"
            fake_shell = fake_bin / "mist-shell"
            fake_shell.write_text(
                "#!/bin/sh\n"
                "count=0\n"
                "[ ! -f \"$MIST_TEST_COUNT_FILE\" ] || count=$(cat \"$MIST_TEST_COUNT_FILE\")\n"
                "count=$((count + 1))\n"
                "printf '%s\\n' \"$count\" > \"$MIST_TEST_COUNT_FILE\"\n"
                "exit 23\n"
            )
            fake_shell.chmod(0o755)
            for helper in ("mako", "swayidle", "lxqt-policykit-agent"):
                helper_path = fake_bin / helper
                helper_path.write_text("#!/bin/sh\nexit 0\n")
                helper_path.chmod(0o755)

            env = {
                **os.environ,
                "HOME": str(temp / "home"),
                "XDG_STATE_HOME": str(temp / "state"),
                "MIST_TEST_COUNT_FILE": str(count_file),
                "PATH": f"{fake_bin}:/usr/bin:/bin",
            }
            result = subprocess.run(
                ["sh", str(ROOT / "bin/mist-session")],
                check=False,
                capture_output=True,
                text=True,
                env=env,
                timeout=10,
            )

            self.assertEqual(result.returncode, 23)
            self.assertEqual(count_file.read_text().strip(), "2")
            log = (temp / "state/mist/session.log").read_text()
            self.assertIn("restarting once after a short delay", log)
            self.assertIn("ending the session", log)

    def test_session_logs_missing_lock_notification_and_authorization_helpers(self):
        session = (ROOT / "bin/mist-session").read_text()
        self.assertIn("Warning: no PolicyKit agent", session)
        self.assertIn("Warning: Mako is not installed", session)
        self.assertIn("Warning: swayidle or swaylock is missing", session)
        self.assertIn("trap 'exit 143' TERM", session)
        self.assertIn("after its one restart", session)
        self.assertIn('exec >>"$SESSION_LOG" 2>&1', session)

    def test_labwc_workspace_config_has_four_desktops_and_shortcuts(self):
        root = ET.parse(ROOT / "packaging/labwc/rc.xml").getroot()
        self.assertEqual(root.find("desktops").get("number"), "4")
        keys = {node.get("key") for node in root.findall("./keyboard/keybind")}
        self.assertTrue({"W-1", "W-2", "W-3", "W-4", "W-S-1", "W-S-2", "W-S-3", "W-S-4", "W-space"} <= keys)
        self.assertIsNotNone(root.find("./keyboard/default"))
        commands = {node.get("key"): node.find("action").get("command") for node in root.findall("./keyboard/keybind") if node.find("action") is not None and node.find("action").get("name") == "Execute"}
        self.assertIn("wpctl set-volume", commands["XF86AudioRaiseVolume"])
        self.assertIn("wpctl set-mute", commands["XF86AudioMicMute"])
        self.assertEqual(commands["XF86MonBrightnessDown"], "mist-brightness down")
        self.assertEqual(commands["W-A-s"], "orca --replace")
        self.assertEqual(commands["W-space"], "mist-shell")
        self.assertEqual(commands["W-l"], "swaylock -f")

    def test_pam_sets_wayland_type_before_greetd_session_modules(self):
        pam_stack = (ROOT / "packaging/pam/mist-wayland").read_text().splitlines()
        pam_env_line = next(index for index, line in enumerate(pam_stack) if "pam_env.so" in line)
        greetd_session_line = next(
            index for index, line in enumerate(pam_stack) if line == "session include greetd"
        )
        self.assertLess(pam_env_line, greetd_session_line)
        self.assertIn(
            "XDG_SESSION_TYPE DEFAULT=wayland OVERRIDE=wayland",
            (ROOT / "packaging/pam/mist-wayland.pam_env.conf").read_text(),
        )

    def test_installer_and_uninstaller_are_executable_and_wired(self):
        installer = (ROOT / "install.sh").read_text()
        uninstaller = (ROOT / "uninstall.sh").read_text()
        self.assertTrue(os.access(ROOT / "install.sh", os.X_OK))
        self.assertTrue(os.access(ROOT / "uninstall.sh", os.X_OK))
        self.assertIn('"$REPO_ROOT/uninstall.sh" /usr/bin/mist-uninstall', installer)
        self.assertIn("STATE_DIR=/var/lib/mist", installer)
        self.assertIn("STATE_FILE=$STATE_DIR/install-state", installer)
        self.assertIn("prior_default_target", installer)
        self.assertIn("video_group_added", installer)
        self.assertIn('if [ ! -e "$POLICY_RC" ] && [ ! -L "$POLICY_RC" ]; then', installer)
        self.assertIn('if [ ! -L "$HOME_DIR/.config/mako" ]; then', installer)
        self.assertIn("Keeping symlinked Mako config directory", installer)
        self.assertIn(
            'if [ ! -e "$HOME_DIR/.config/mako/config" ] && [ ! -L "$HOME_DIR/.config/mako/config" ]; then',
            installer,
        )
        self.assertIn('if [ -e "$path" ] && [ ! -f "$path" ]; then', installer)
        self.assertIn("STATE_DIR=/var/lib/mist", uninstaller)
        self.assertIn("STATE_FILE=$STATE_DIR/install-state", uninstaller)
        self.assertIn("systemctl set-default", uninstaller)
        self.assertIn("Run interactively or pass --yes", uninstaller)
        self.assertIn("Debian packages were left installed", uninstaller)
        self.assertIn("Refusing to restore over a non-file system config", uninstaller)
        self.assertIn("Refusing to restore from a non-regular backup", uninstaller)
        self.assertNotIn("apt-get remove", uninstaller)
        for match in re.finditer(
            r'"\$REPO_ROOT/src/mist_shell/([^\"]+)"\s+(/usr/lib/mist/mist_shell/[^\s]+)',
            installer,
        ):
            with self.subTest(module=match.group(1)):
                self.assertIn(match.group(2), uninstaller)

    def test_compatibility_report_launcher_is_executable(self):
        self.assertTrue(os.access(ROOT / "bin/mist-doctor", os.X_OK))

    def test_uninstaller_help_is_safe_and_informative(self):
        result = subprocess.run(
            ["sh", str(ROOT / "uninstall.sh"), "--help"],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0)
        self.assertIn("Usage: sudo mist-uninstall [--yes]", result.stdout)
        self.assertIn("Debian packages remain installed", result.stdout)

    def test_brightness_hotkey_helper_is_executable_and_installed(self):
        self.assertTrue(os.access(ROOT / "bin/mist-brightness", os.X_OK))
        installer = (ROOT / "install.sh").read_text()
        self.assertIn('"$REPO_ROOT/bin/mist-brightness" /usr/bin/mist-brightness', installer)

    def test_keyboard_shortcuts_are_discoverable_in_quick_controls(self):
        shell = (ROOT / "src/mist_shell/main.py").read_text()
        self.assertIn('Gtk.Button(label="Keyboard shortcuts")', shell)
        for shortcut in ("Super+1–4", "Super+Shift+1–4", "Super+L", "Super+Alt+S"):
            self.assertIn(f'("{shortcut}"', shell)
        self.assertIn("personal labwc configuration may use different bindings", shell)

    def test_keyboard_accessibility_has_visible_focus_and_app_search_focus(self):
        stylesheet = (ROOT / "src/mist_shell/style.css").read_text()
        shell = (ROOT / "src/mist_shell/main.py").read_text()
        installer = (ROOT / "install.sh").read_text()
        self.assertIn("button:focus", stylesheet)
        self.assertIn("outline-color: #f4c95d", stylesheet)
        self.assertIn('popover.connect("notify::visible", self._apps_popover_visibility_changed)', shell)
        self.assertIn("self.apps_popover.popup()", shell)
        self.assertIn("self.apps_search.grab_focus()", shell)
        self.assertIn('search.connect("activate", self._launch_first_app_result)', shell)
        self.assertIn("first_matching_application(", shell)
        self.assertIn("matches_application(search_text, query)", shell)
        self.assertIn('self.apps_empty_label.set_text("No apps match your search.")', shell)
        self.assertIn("Gtk.Image.new_from_gicon(app_icon)", shell)
        self.assertIn('detail.add_css_class("app-description")', shell)
        self.assertIn("self._refresh_apps()", shell)
        self.assertIn("Gio.AppInfo.get_all()", shell)
        self.assertIn('search.set_placeholder_text("Search apps (Enter opens first match)")', shell)
        self.assertIn(".app-description", stylesheet)
        self.assertIn("self.apps_empty_label.set_visible(bool(query) and visible_count == 0)", shell)
        self.assertIn('"$REPO_ROOT/src/mist_shell/applications.py" /usr/lib/mist/mist_shell/applications.py', installer)

    def test_enterprise_wifi_includes_eap_tls_certificate_controls(self):
        shell = (ROOT / "src/mist_shell/main.py").read_text()
        network = (ROOT / "src/mist_shell/network.py").read_text()
        self.assertIn('"EAP-TLS (client certificate)"', shell)
        self.assertIn('"Client certificate file path"', shell)
        self.assertIn('"Private key file path"', shell)
        self.assertIn("Gtk.FileChooserNative.new(", shell)
        self.assertIn("chooser.set_local_only(True)", shell)
        self.assertIn('security_8021x.set_property("client-cert", client_certificate)', network)
        self.assertIn('security_8021x.set_property("private-key", private_key)', network)
        self.assertIn("eap_parameters(eap_mode.get_selected())", shell)

    def test_screen_reader_launcher_is_on_demand(self):
        shell = (ROOT / "src/mist_shell/main.py").read_text()
        services = (ROOT / "src/mist_shell/services.py").read_text()
        self.assertIn('Gtk.Button(label="Start screen reader")', shell)
        self.assertIn('"screen-reader": ("orca", "Screen reader")', services)
        self.assertIn("orca --replace", (ROOT / "packaging/labwc/rc.xml").read_text())

    def test_high_contrast_control_styles_shell_and_dialogs(self):
        shell = (ROOT / "src/mist_shell/main.py").read_text()
        stylesheet = (ROOT / "src/mist_shell/style.css").read_text()
        self.assertIn('Gtk.CheckButton(label="High contrast")', shell)
        self.assertIn("self._apply_window_accessibility(dialog)", shell)
        self.assertIn('(\"large-text\", self.large_text_enabled)', shell)
        self.assertIn(".high-contrast .quick-card", stylesheet)
        self.assertIn("load_high_contrast", shell)

    def test_clock_format_control_is_persisted_and_applied(self):
        shell = (ROOT / "src/mist_shell/main.py").read_text()
        self.assertIn('Gtk.CheckButton(label="24-hour clock")', shell)
        self.assertIn("self._update_clock()", shell)
        self.assertIn("load_clock_24_hour", shell)

    def test_keyboard_layout_and_options_controls_use_xkb_rules(self):
        shell = (ROOT / "src/mist_shell/main.py").read_text()
        self.assertIn('Gtk.Button(label="Keyboard layout")', shell)
        self.assertIn('Gtk.Button(label="Keyboard options")', shell)
        self.assertIn('Gtk.Button(label="Choose model")', shell)
        self.assertIn('Gtk.Button(label="Settings")', shell)
        self.assertIn("current_touchpad_settings()", shell)
        self.assertIn("self.services.set_touchpad_settings(settings)", shell)
        self.assertIn('"$REPO_ROOT/src/mist_shell/input_settings.py" /usr/lib/mist/mist_shell/input_settings.py', (ROOT / "install.sh").read_text())
        self.assertIn("available_models()", shell)
        self.assertIn("current_keyboard_model()", shell)
        self.assertIn("self.services.set_keyboard_model(model.code)", shell)
        self.assertIn("self.services.set_keyboard_layouts(layouts)", shell)
        self.assertIn("current_layouts()", shell)
        self.assertIn("available_options()", shell)
        self.assertIn("self.services.set_keyboard_options(options)", shell)
        self.assertIn('"$REPO_ROOT/src/mist_shell/keyboard.py" /usr/lib/mist/mist_shell/keyboard.py', (ROOT / "install.sh").read_text())

    def test_quick_panel_exposes_nonblocking_cached_update_status(self):
        shell = (ROOT / "src/mist_shell/main.py").read_text()
        self.assertIn('Gtk.Label(label="APT updates: checking…")', shell)
        self.assertIn('Gtk.Button(label="Recheck")', shell)
        self.assertIn("GLib.timeout_add_seconds(1800, self._refresh_update_status)", shell)
        self.assertIn("threading.Thread(target=check, daemon=True, name=\"mist-update-status\")", shell)
        self.assertIn("package_update_finding()", shell)
        self.assertIn('summary = "APT updates: review status"', shell)
        self.assertIn("self.update_status_label.set_tooltip_text(finding.detail)", shell)

    def test_system_updates_require_confirmation_and_use_interactive_apt(self):
        shell = (ROOT / "src/mist_shell/main.py").read_text()
        services = (ROOT / "src/mist_shell/services.py").read_text()
        maintenance = (ROOT / "docs/MAINTENANCE.md").read_text()
        self.assertIn('Gtk.Button(label="System updates")', shell)
        self.assertIn('dialog.add_button("Open terminal", Gtk.ResponseType.ACCEPT)', shell)
        self.assertIn('"sudo apt update && sudo apt upgrade; "', services)
        self.assertIn("You will need administrator authorization", shell)
        self.assertIn("Mist does not install updates automatically", maintenance)
        packages = (ROOT / "debian/mist-runtime-packages.txt").read_text()
        self.assertIn("\nfoot\n", packages)

    def test_forgetting_saved_wifi_requires_confirmation(self):
        shell = (ROOT / "src/mist_shell/main.py").read_text()
        self.assertIn('title="Forget saved network?"', shell)
        self.assertIn('dialog.add_button("Forget", Gtk.ResponseType.ACCEPT)', shell)
        self.assertIn('dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)', shell)
        self.assertIn("self._forget_wifi_response", shell)
        self.assertIn('"clicked", self._forget_wifi_clicked, network.uuid, network.ssid', shell)
        self.assertIn("f\"Forget {ssid}?", shell)
        self.assertIn("self.network_manager.forget_network_async(connection_uuid", shell)

    def test_wifi_panel_shows_connection_name_and_status(self):
        shell = (ROOT / "src/mist_shell/main.py").read_text()
        network = (ROOT / "src/mist_shell/network.py").read_text()
        self.assertIn("self.network_manager.wifi_connection_status", shell)
        self.assertIn("if self.network_manager is None:", shell)
        self.assertIn("self.network_manager = NetworkManagerController()", shell)
        self.assertIn("except (ServiceUnavailable, NetworkError", shell)
        self.assertIn("wifi_connection if isinstance(wifi_connection, str)", shell)
        self.assertIn('return f"Connected · {name}"', network)
        self.assertIn('return "Connecting" if connecting else "Not connected"', network)

    def test_output_volume_slider_is_bounded_and_reads_live_status(self):
        shell = (ROOT / "src/mist_shell/main.py").read_text()
        services = (ROOT / "src/mist_shell/services.py").read_text()
        self.assertIn("Gtk.Orientation.HORIZONTAL, 0.0, 150.0, 1.0", shell)
        self.assertIn("self.services.set_volume(percent)", shell)
        self.assertIn("self.services.audio_status", shell)
        self.assertIn("0 <= percent <= 150", services)
        self.assertIn('"@DEFAULT_AUDIO_SINK@"', services)

    def test_session_log_has_a_quick_control_viewer(self):
        shell = (ROOT / "src/mist_shell/main.py").read_text()
        services = (ROOT / "src/mist_shell/services.py").read_text()
        self.assertIn('Gtk.Button(label="View session log")', shell)
        self.assertIn("self.services.open_session_log()", shell)
        self.assertIn('"-n", "200", "--", log_path', services)
        self.assertIn("`$XDG_STATE_HOME/mist/session.log`", (ROOT / "docs/MAINTENANCE.md").read_text())

    def test_microphone_mute_is_visible_and_reads_real_default_source(self):
        shell = (ROOT / "src/mist_shell/main.py").read_text()
        services = (ROOT / "src/mist_shell/services.py").read_text()
        self.assertIn('Gtk.Label(label="Microphone")', shell)
        self.assertIn("self.services.microphone_status", shell)
        self.assertIn("self.services.toggle_microphone_mute", shell)
        self.assertIn('"@DEFAULT_AUDIO_SOURCE@"', services)
        self.assertIn("set-mute", services)
        self.assertIn("self.microphone_scale = Gtk.Scale.new_with_range(", shell)
        self.assertIn("self.services.set_microphone_volume(percent)", shell)
        self.assertIn("@DEFAULT_AUDIO_SOURCE@", services[services.index("def set_microphone_volume"):])

    def test_mako_config_enables_bounded_history_and_do_not_disturb_mode(self):
        config = (ROOT / "config/mako/config").read_text()
        self.assertIn("max-history=100", config)
        self.assertIn("[mode=do-not-disturb]\ninvisible=1", config)

    def test_runtime_dependencies_include_small_device_settings_tools(self):
        packages = (ROOT / "debian/mist-runtime-packages.txt").read_text().splitlines()
        packages = {line.strip() for line in packages if line.strip() and not line.lstrip().startswith("#")}
        self.assertTrue({"blueman", "wdisplays", "pavucontrol", "brightnessctl", "brightness-udev", "xkb-data", "orca"} <= packages)

    def test_installer_copies_network_module_and_uses_debian_greeter_account(self):
        installer = (ROOT / "install.sh").read_text()
        self.assertIn('"$REPO_ROOT/src/mist_shell/network.py" /usr/lib/mist/mist_shell/network.py', installer)
        self.assertIn('"$REPO_ROOT/src/mist_shell/doctor.py" /usr/lib/mist/mist_shell/doctor.py', installer)
        self.assertIn('"$REPO_ROOT/src/mist_shell/preferences.py" /usr/lib/mist/mist_shell/preferences.py', installer)
        self.assertIn('"$REPO_ROOT/src/mist_shell/power.py" /usr/lib/mist/mist_shell/power.py', installer)
        self.assertIn('"$REPO_ROOT/src/mist_shell/keyboard.py" /usr/lib/mist/mist_shell/keyboard.py', installer)
        self.assertIn('"$REPO_ROOT/bin/mist-doctor" /usr/bin/mist-doctor', installer)
        self.assertIn('"$REPO_ROOT/packaging/pam/mist-wayland" /etc/pam.d/mist-wayland', installer)
        self.assertIn("GREETER_USER=_greetd", installer)
        self.assertIn('usermod -a -G video "$TARGET_USER"', installer)
        self.assertIn("id -nG", installer)
        self.assertIn('getent group video >/dev/null', installer)
        self.assertIn("video group not found; backlight brightness may not be writable", installer)
        self.assertNotIn("useradd --system", installer)


if __name__ == "__main__":
    unittest.main()
