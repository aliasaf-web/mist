#!/usr/bin/python3
"""Early Mist Wayland shell with live system-service status and controls."""

from __future__ import annotations

import ctypes
import ctypes.util
import sys
import threading
from datetime import datetime
from pathlib import Path

try:
    library = ctypes.util.find_library("gtk4-layer-shell")
    if library:
        # Load before GTK so the Wayland layer-shell hooks are active.
        ctypes.CDLL(library)

    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Gtk4LayerShell", "1.0")
    from gi.repository import Gdk, Gio, GLib, Gtk, Gtk4LayerShell as LayerShell
except (ImportError, ValueError, OSError) as exc:
    print(
        "Mist Shell needs GTK 4, GTK4 Layer Shell, and their Python bindings. "
        "See docs/ARCHITECTURE.md.",
        file=sys.stderr,
    )
    raise SystemExit(1) from exc

from mist_shell.services import AudioStatus, BatteryStatus, ServiceUnavailable, SystemServices


class MistShell(Gtk.Application):
    def __init__(self) -> None:
        super().__init__(application_id="org.mist.DesktopShell")
        self.panel: Gtk.ApplicationWindow | None = None
        self.quick_panel: Gtk.ApplicationWindow | None = None
        self.clock_label: Gtk.Label | None = None
        self.status_labels: dict[str, Gtk.Label] = {}
        self.action_buttons: dict[str, Gtk.Button] = {}
        self.error_label: Gtk.Label | None = None
        self.apps_popover: Gtk.Popover | None = None
        self.apps_search: Gtk.SearchEntry | None = None
        self.app_rows: dict[Gtk.ListBoxRow, Gio.AppInfo] = {}
        self.services = SystemServices()
        self._snapshot: dict[str, object | None] = {}
        self._refreshing = False
        self._action_running = False

    def do_activate(self) -> None:
        if self.panel is not None:
            self.panel.present()
            return

        self._load_styles()
        self._build_quick_panel()
        self._build_panel()
        self._update_clock()
        GLib.timeout_add_seconds(20, self._update_clock)
        GLib.timeout_add_seconds(5, self._refresh_status)
        self._refresh_status()
        self.panel.present()

    def _load_styles(self) -> None:
        provider = Gtk.CssProvider()
        stylesheet = Path(__file__).with_name("style.css")
        provider.load_from_path(str(stylesheet))
        display = Gdk.Display.get_default()
        if display is not None:
            Gtk.StyleContext.add_provider_for_display(
                display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )

    def _build_panel(self) -> None:
        self.panel = Gtk.ApplicationWindow(application=self)
        self.panel.set_title("Mist desktop panel")
        self.panel.set_default_size(900, 54)
        self.panel.add_css_class("panel-window")

        LayerShell.init_for_window(self.panel)
        LayerShell.set_namespace(self.panel, "mist-panel")
        LayerShell.set_layer(self.panel, LayerShell.Layer.TOP)
        LayerShell.set_anchor(self.panel, LayerShell.Edge.TOP, True)
        LayerShell.set_anchor(self.panel, LayerShell.Edge.LEFT, True)
        LayerShell.set_anchor(self.panel, LayerShell.Edge.RIGHT, True)
        LayerShell.auto_exclusive_zone_enable(self.panel)

        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        bar.set_margin_start(20)
        bar.set_margin_end(20)
        bar.set_margin_top(8)
        bar.set_margin_bottom(8)
        bar.add_css_class("panel")

        brand = Gtk.Label(label="mist")
        brand.add_css_class("brand")
        bar.append(brand)

        apps_button = Gtk.MenuButton(label="Apps")
        apps_button.set_tooltip_text("Search and open installed apps")
        apps_button.add_css_class("quiet-button")
        self._build_apps_popover(apps_button)
        bar.append(apps_button)

        divider = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
        divider.add_css_class("panel-divider")
        bar.append(divider)

        workspace = Gtk.Label(label="Workspace 1")
        workspace.add_css_class("workspace-chip")
        bar.append(workspace)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        bar.append(spacer)

        self.clock_label = Gtk.Label(label="")
        self.clock_label.add_css_class("clock")
        bar.append(self.clock_label)

        quick_button = Gtk.Button(label="Controls")
        quick_button.set_tooltip_text("Open system controls")
        quick_button.add_css_class("control-button")
        quick_button.connect("clicked", self._toggle_quick_panel)
        bar.append(quick_button)

        self.panel.set_child(bar)

    def _build_apps_popover(self, button: Gtk.MenuButton) -> None:
        popover = Gtk.Popover()
        popover.set_has_arrow(False)
        popover.add_css_class("apps-popover")

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        content.set_margin_top(16)
        content.set_margin_bottom(14)
        content.set_margin_start(16)
        content.set_margin_end(16)

        search = Gtk.SearchEntry()
        search.set_placeholder_text("Search installed apps")
        search.connect("search-changed", self._filter_apps)
        self.apps_search = search
        content.append(search)

        list_box = Gtk.ListBox()
        list_box.set_selection_mode(Gtk.SelectionMode.NONE)
        list_box.connect("row-activated", self._launch_app)
        list_box.add_css_class("app-list")

        scroller = Gtk.ScrolledWindow()
        scroller.set_min_content_width(360)
        scroller.set_min_content_height(320)
        scroller.set_child(list_box)
        content.append(scroller)

        found_apps = [app for app in Gio.AppInfo.get_all() if app.should_show()]
        found_apps.sort(key=lambda app: app.get_display_name().casefold())
        for app in found_apps:
            row = Gtk.ListBoxRow()
            row.set_activatable(True)
            row.set_selectable(False)
            row.add_css_class("app-row")
            label = Gtk.Label(label=app.get_display_name())
            label.set_xalign(0)
            row.set_child(label)
            list_box.append(row)
            self.app_rows[row] = app

        if not found_apps:
            empty = Gtk.Label(label="No apps are installed.")
            empty.add_css_class("muted")
            content.append(empty)

        popover.set_child(content)
        button.set_popover(popover)
        self.apps_popover = popover

    def _filter_apps(self, _entry: Gtk.SearchEntry) -> None:
        query = self.apps_search.get_text().strip().casefold() if self.apps_search else ""
        for row, app in self.app_rows.items():
            row.set_visible(not query or query in app.get_display_name().casefold())

    def _launch_app(self, _list_box: Gtk.ListBox, row: Gtk.ListBoxRow) -> None:
        app = self.app_rows.get(row)
        if app is None:
            return
        try:
            app.launch([], None)
            if self.apps_popover is not None:
                self.apps_popover.popdown()
        except GLib.Error as exc:
            if self.error_label is not None:
                self.error_label.set_text(f"Could not open app: {exc.message}")

    def _build_quick_panel(self) -> None:
        self.quick_panel = Gtk.ApplicationWindow(application=self)
        self.quick_panel.set_title("Mist system controls")
        self.quick_panel.set_default_size(380, 430)
        self.quick_panel.add_css_class("quick-window")

        LayerShell.init_for_window(self.quick_panel)
        LayerShell.set_namespace(self.quick_panel, "mist-quick-controls")
        LayerShell.set_layer(self.quick_panel, LayerShell.Layer.TOP)
        LayerShell.set_anchor(self.quick_panel, LayerShell.Edge.TOP, True)
        LayerShell.set_anchor(self.quick_panel, LayerShell.Edge.RIGHT, True)
        LayerShell.set_margin(self.quick_panel, LayerShell.Edge.TOP, 64)
        LayerShell.set_margin(self.quick_panel, LayerShell.Edge.RIGHT, 16)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        content.set_margin_top(22)
        content.set_margin_bottom(22)
        content.set_margin_start(22)
        content.set_margin_end(22)
        content.add_css_class("quick-card")

        title = Gtk.Label(label="System controls")
        title.set_xalign(0)
        title.add_css_class("quick-title")
        content.append(title)

        subtitle = Gtk.Label(label="Only the essentials.")
        subtitle.set_xalign(0)
        subtitle.add_css_class("muted")
        content.append(subtitle)

        self._append_control_row(content, "Network", "wifi", "Wi-Fi")
        self._append_control_row(content, "Bluetooth", "bluetooth", "Bluetooth")
        self._append_control_row(content, "Battery", "battery", None)
        self._append_audio_row(content)
        self._append_session_controls(content)

        self.error_label = Gtk.Label(label="")
        self.error_label.set_wrap(True)
        self.error_label.set_xalign(0)
        self.error_label.add_css_class("error-note")
        content.append(self.error_label)

        close_button = Gtk.Button(label="Close")
        close_button.add_css_class("quiet-button")
        close_button.connect("clicked", lambda _button: self.quick_panel.set_visible(False))
        content.append(close_button)

        self.quick_panel.set_child(content)
        self.quick_panel.set_visible(False)

    def _append_control_row(
        self,
        parent: Gtk.Box,
        title: str,
        key: str,
        button_title: str | None,
    ) -> None:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row.add_css_class("status-row")

        label = Gtk.Label(label=title)
        label.set_xalign(0)
        label.set_hexpand(True)
        label.add_css_class("status-name")
        row.append(label)

        state = Gtk.Label(label="Checking…")
        state.set_xalign(1)
        state.add_css_class("muted")
        self.status_labels[key] = state
        row.append(state)

        if button_title is not None:
            button = Gtk.Button(label="…")
            button.add_css_class("small-button")
            button.connect("clicked", self._toggle_radio, key)
            self.action_buttons[key] = button
            row.append(button)

        parent.append(row)

    def _append_audio_row(self, parent: Gtk.Box) -> None:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row.add_css_class("status-row")

        label = Gtk.Label(label="Sound")
        label.set_xalign(0)
        label.set_hexpand(True)
        label.add_css_class("status-name")
        row.append(label)

        state = Gtk.Label(label="Checking…")
        state.set_xalign(1)
        state.add_css_class("muted")
        self.status_labels["audio"] = state
        row.append(state)

        for title, amount in (("−", -5), ("+", 5)):
            button = Gtk.Button(label=title)
            button.set_tooltip_text("Change volume by five percent")
            button.add_css_class("small-button")
            button.connect("clicked", self._adjust_volume, amount)
            row.append(button)

        mute_button = Gtk.Button(label="Mute")
        mute_button.add_css_class("small-button")
        mute_button.connect("clicked", self._toggle_mute)
        self.action_buttons["audio"] = mute_button
        row.append(mute_button)
        parent.append(row)

    def _append_session_controls(self, parent: Gtk.Box) -> None:
        grid = Gtk.Grid()
        grid.set_column_spacing(8)
        grid.set_row_spacing(8)

        actions = [
            ("Lock", "lock"),
            ("Suspend", "suspend"),
            ("Log out", "logout"),
            ("Restart", "reboot"),
            ("Shut down", "poweroff"),
        ]
        for index, (title, action) in enumerate(actions):
            button = Gtk.Button(label=title)
            button.add_css_class("quiet-button")
            button.connect("clicked", self._request_session_action, action)
            grid.attach(button, index % 2, index // 2, 1, 1)
        parent.append(grid)

    def _request_session_action(self, _button: Gtk.Button, action: str) -> None:
        if action == "lock":
            self._run_action(lambda: self.services.session_action(action))
            return

        dialog = Gtk.Dialog(
            title="Confirm action",
            transient_for=self.quick_panel,
            modal=True,
        )
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Continue", Gtk.ResponseType.ACCEPT)
        label = Gtk.Label(label=f"Do you want to {action.replace('poweroff', 'shut down').replace('reboot', 'restart')} this computer?")
        label.set_margin_top(18)
        label.set_margin_bottom(18)
        label.set_margin_start(20)
        label.set_margin_end(20)
        dialog.get_content_area().append(label)
        dialog.connect("response", self._confirm_session_action, action)
        dialog.present()

    def _confirm_session_action(self, dialog: Gtk.Dialog, response: int, action: str) -> None:
        dialog.destroy()
        if response == Gtk.ResponseType.ACCEPT:
            self._run_action(lambda: self.services.session_action(action))

    def _toggle_quick_panel(self, _button: Gtk.Button) -> None:
        if self.quick_panel is None:
            return
        self.quick_panel.set_visible(not self.quick_panel.get_visible())
        if self.quick_panel.get_visible():
            self.quick_panel.present()

    def _toggle_radio(self, _button: Gtk.Button, key: str) -> None:
        value = self._snapshot.get(key)
        if not isinstance(value, bool):
            return
        setter = self.services.set_wifi_enabled if key == "wifi" else self.services.set_bluetooth_enabled
        self._run_action(lambda: setter(not value))

    def _adjust_volume(self, _button: Gtk.Button, amount: int) -> None:
        self._run_action(lambda: self.services.adjust_volume(amount))

    def _toggle_mute(self, _button: Gtk.Button) -> None:
        self._run_action(self.services.toggle_mute)

    def _refresh_status(self) -> bool:
        if self._refreshing:
            return True
        self._refreshing = True
        threading.Thread(target=self._collect_status, daemon=True, name="mist-status").start()
        return True

    def _collect_status(self) -> None:
        snapshot: dict[str, object | None] = {}
        readers = {
            "wifi": self.services.wifi_enabled,
            "bluetooth": self.services.bluetooth_enabled,
            "battery": self.services.battery_status,
            "audio": self.services.audio_status,
        }
        for key, reader in readers.items():
            try:
                snapshot[key] = reader()
            except (ServiceUnavailable, GLib.Error, OSError) as exc:
                snapshot[key] = None
                snapshot[f"{key}_error"] = str(exc)
        GLib.idle_add(self._apply_status, snapshot)

    def _apply_status(self, snapshot: dict[str, object | None]) -> bool:
        self._snapshot = snapshot
        self._refreshing = False

        wifi = snapshot.get("wifi")
        self._set_status("wifi", "On" if wifi is True else "Off" if wifi is False else "Unavailable")
        self._set_button("wifi", "Turn off" if wifi is True else "Turn on", isinstance(wifi, bool))

        bluetooth = snapshot.get("bluetooth")
        self._set_status(
            "bluetooth",
            "On" if bluetooth is True else "Off" if bluetooth is False else "Unavailable",
        )
        self._set_button(
            "bluetooth", "Turn off" if bluetooth is True else "Turn on", isinstance(bluetooth, bool)
        )

        battery = snapshot.get("battery")
        if isinstance(battery, BatteryStatus):
            self._set_status("battery", f"{battery.percent}% · {battery.state}")
        elif snapshot.get("battery_error"):
            self._set_status("battery", "Unavailable")
        else:
            self._set_status("battery", "No battery")

        audio = snapshot.get("audio")
        if isinstance(audio, AudioStatus):
            self._set_status("audio", f"{'Muted · ' if audio.muted else ''}{audio.percent}%")
            self._set_button("audio", "Unmute" if audio.muted else "Mute", True)
        else:
            self._set_status("audio", "Unavailable")
            self._set_button("audio", "Mute", False)

        if self.error_label is not None and self.error_label.get_text().startswith("Could not"):
            self.error_label.set_text("")
        return False

    def _set_status(self, key: str, value: str) -> None:
        label = self.status_labels.get(key)
        if label is not None:
            label.set_text(value)

    def _set_button(self, key: str, title: str, enabled: bool) -> None:
        button = self.action_buttons.get(key)
        if button is not None:
            button.set_label(title)
            button.set_sensitive(enabled and not self._action_running)

    def _run_action(self, operation) -> None:
        if self._action_running:
            return
        self._action_running = True
        for button in self.action_buttons.values():
            button.set_sensitive(False)

        def worker() -> None:
            error = ""
            try:
                operation()
            except (ServiceUnavailable, GLib.Error, OSError, ValueError) as exc:
                error = str(exc)
            GLib.idle_add(self._action_finished, error)

        threading.Thread(target=worker, daemon=True, name="mist-action").start()

    def _action_finished(self, error: str) -> bool:
        self._action_running = False
        if error and self.error_label is not None:
            self.error_label.set_text(f"Could not change setting: {error}")
        self._refresh_status()
        return False

    def _update_clock(self) -> bool:
        if self.clock_label is not None:
            self.clock_label.set_text(datetime.now().astimezone().strftime("%a  %d %b   %H:%M"))
        return True


def main() -> int:
    app = MistShell()
    return app.run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
