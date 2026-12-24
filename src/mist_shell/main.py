#!/usr/bin/python3
"""Early Mist Wayland shell with live system-service status and controls."""

from __future__ import annotations

import ctypes
import ctypes.util
import sys
from dataclasses import replace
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

from mist_shell.doctor import Finding, package_update_finding
from mist_shell.input_settings import InputSettingsError, TouchpadSettings, current_touchpad_settings
from mist_shell.applications import (
    application_description,
    application_display_name,
    application_search_text,
    first_matching_application,
    matches_application,
)
from mist_shell.keyboard import (
    KeyboardLayout,
    KeyboardLayoutError,
    KeyboardModel,
    KeyboardOption,
    available_layout_choices,
    available_models,
    available_options,
    current_keyboard_model,
    current_layouts,
    current_options,
)
from mist_shell.network import EthernetInterface, NetworkError, NetworkManagerController, WifiNetwork
from mist_shell.preferences import (
    PreferenceError,
    load_clock_24_hour,
    load_high_contrast,
    load_large_text,
    save_clock_24_hour,
    save_high_contrast,
    save_large_text,
)
from mist_shell.power import LowBatteryAlert
from mist_shell.services import (
    AudioStatus,
    BatteryStatus,
    BrightnessStatus,
    ServiceUnavailable,
    SystemServices,
)


class MistShell(Gtk.Application):
    def __init__(self) -> None:
        super().__init__(application_id="org.mist.DesktopShell")
        self.panel: Gtk.ApplicationWindow | None = None
        self.quick_panel: Gtk.ApplicationWindow | None = None
        self.clock_label: Gtk.Label | None = None
        self.status_labels: dict[str, Gtk.Label] = {}
        self.action_buttons: dict[str, Gtk.Button] = {}
        self.error_label: Gtk.Label | None = None
        self.brightness_label: Gtk.Label | None = None
        self.brightness_scale: Gtk.Scale | None = None
        self.brightness_handler_id: int | None = None
        self.brightness_timer_id = 0
        self.audio_scale: Gtk.Scale | None = None
        self.audio_handler_id: int | None = None
        self.audio_timer_id = 0
        self.microphone_scale: Gtk.Scale | None = None
        self.microphone_handler_id: int | None = None
        self.microphone_timer_id = 0
        self.large_text_enabled = load_large_text()
        self.clock_24_hour = load_clock_24_hour()
        self.high_contrast_enabled = load_high_contrast()
        self.low_battery_alert = LowBatteryAlert()
        self.large_text_toggle: Gtk.CheckButton | None = None
        self.large_text_handler_id: int | None = None
        self.clock_24_hour_toggle: Gtk.CheckButton | None = None
        self.clock_24_hour_handler_id: int | None = None
        self.high_contrast_toggle: Gtk.CheckButton | None = None
        self.high_contrast_handler_id: int | None = None
        self.dnd_toggle: Gtk.CheckButton | None = None
        self.dnd_handler_id: int | None = None
        self.notification_history_dialog: Gtk.Dialog | None = None
        self.notification_history_view: Gtk.TextView | None = None
        self.keyboard_dialog: Gtk.Dialog | None = None
        self.keyboard_search: Gtk.SearchEntry | None = None
        self.keyboard_list: Gtk.ListBox | None = None
        self.keyboard_layout_rows: dict[Gtk.ListBoxRow, KeyboardLayout] = {}
        self.keyboard_layout_toggles: dict[Gtk.ListBoxRow, Gtk.CheckButton] = {}
        self.keyboard_options_dialog: Gtk.Dialog | None = None
        self.keyboard_options_search: Gtk.SearchEntry | None = None
        self.keyboard_options_rows: dict[Gtk.ListBoxRow, tuple[KeyboardOption, Gtk.CheckButton]] = {}
        self.keyboard_model_dialog: Gtk.Dialog | None = None
        self.keyboard_model_search: Gtk.SearchEntry | None = None
        self.keyboard_model_list: Gtk.ListBox | None = None
        self.keyboard_model_rows: dict[Gtk.ListBoxRow, KeyboardModel] = {}
        self.touchpad_dialog: Gtk.Dialog | None = None
        self.touchpad_dropdowns: dict[str, Gtk.DropDown] = {}
        self.wifi_dialog: Gtk.Dialog | None = None
        self.saved_wifi_dialog: Gtk.Dialog | None = None
        self.saved_wifi_list: Gtk.ListBox | None = None
        self.saved_wifi_message: Gtk.Label | None = None
        self.wifi_list: Gtk.ListBox | None = None
        self.wifi_message: Gtk.Label | None = None
        self.network_manager: NetworkManagerController | None = None
        self.apps_popover: Gtk.Popover | None = None
        self.apps_search: Gtk.SearchEntry | None = None
        self.apps_list: Gtk.ListBox | None = None
        self.apps_empty_label: Gtk.Label | None = None
        self.app_rows: dict[Gtk.ListBoxRow, Gio.AppInfo] = {}
        self.app_search_index: dict[Gtk.ListBoxRow, str] = {}
        self.update_status_label: Gtk.Label | None = None
        self._update_check_running = False
        self.services = SystemServices()
        self._snapshot: dict[str, object | None] = {}
        self._refreshing = False
        self._action_running = False

    def do_activate(self) -> None:
        if self.panel is not None:
            self.panel.present()
            if self.apps_popover is not None:
                self.apps_popover.popup()
            return

        self._load_styles()
        self._build_quick_panel()
        self._build_panel()
        self._apply_large_text()
        self._apply_high_contrast()
        self._update_clock()
        GLib.timeout_add_seconds(20, self._update_clock)
        GLib.timeout_add_seconds(5, self._refresh_status)
        self._refresh_status()
        GLib.timeout_add_seconds(1800, self._refresh_update_status)
        self._refresh_update_status()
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

    def _large_text_toggled(self, toggle: Gtk.CheckButton) -> None:
        enabled = toggle.get_active()
        try:
            save_large_text(enabled)
        except PreferenceError as exc:
            self._restore_toggle(toggle, self.large_text_handler_id, self.large_text_enabled)
            if self.error_label is not None:
                self.error_label.set_text(str(exc))
            return
        self.large_text_enabled = enabled
        self._apply_large_text()

    def _clock_24_hour_toggled(self, toggle: Gtk.CheckButton) -> None:
        enabled = toggle.get_active()
        try:
            save_clock_24_hour(enabled)
        except PreferenceError as exc:
            self._restore_toggle(toggle, self.clock_24_hour_handler_id, self.clock_24_hour)
            if self.error_label is not None:
                self.error_label.set_text(str(exc))
            return
        self.clock_24_hour = enabled
        self._update_clock()

    @staticmethod
    def _restore_toggle(toggle: Gtk.CheckButton, handler_id: int | None, previous_value: bool) -> None:
        if handler_id is not None:
            toggle.handler_block(handler_id)
        toggle.set_active(previous_value)
        if handler_id is not None:
            toggle.handler_unblock(handler_id)

    def _apply_large_text(self) -> None:
        for window in (self.panel, self.quick_panel):
            if window is None:
                continue
            if self.large_text_enabled:
                window.add_css_class("large-text")
            else:
                window.remove_css_class("large-text")
        if self.panel is not None:
            self.panel.set_default_size(900, 72 if self.large_text_enabled else 54)

    def _high_contrast_toggled(self, toggle: Gtk.CheckButton) -> None:
        enabled = toggle.get_active()
        try:
            save_high_contrast(enabled)
        except PreferenceError as exc:
            self._restore_toggle(toggle, self.high_contrast_handler_id, self.high_contrast_enabled)
            if self.error_label is not None:
                self.error_label.set_text(str(exc))
            return
        self.high_contrast_enabled = enabled
        self._apply_high_contrast()

    def _apply_window_accessibility(self, window: Gtk.Window) -> None:
        for class_name, enabled in (
            ("large-text", self.large_text_enabled),
            ("high-contrast", self.high_contrast_enabled),
        ):
            if enabled:
                window.add_css_class(class_name)
            else:
                window.remove_css_class(class_name)

    def _apply_high_contrast(self) -> None:
        for window in (self.panel, self.quick_panel):
            if window is not None:
                self._apply_window_accessibility(window)

    def _dnd_toggled(self, toggle: Gtk.CheckButton) -> None:
        enabled = toggle.get_active()
        self._run_action(lambda: self.services.set_notifications_do_not_disturb(enabled))

    def _open_notification_history(self, _button: Gtk.Button) -> None:
        if self.notification_history_dialog is not None:
            self.notification_history_dialog.present()
            return
        dialog = Gtk.Dialog(title="Notification history", transient_for=self.quick_panel, modal=True)
        self._apply_window_accessibility(dialog)
        dialog.set_default_size(520, 420)
        content = dialog.get_content_area()
        content.set_margin_top(14)
        content.set_margin_bottom(14)
        content.set_margin_start(14)
        content.set_margin_end(14)
        view = Gtk.TextView()
        view.set_editable(False)
        view.set_cursor_visible(False)
        view.set_monospace(True)
        view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        view.get_buffer().set_text("Loading notification history…")
        self.notification_history_view = view
        scroller = Gtk.ScrolledWindow()
        scroller.set_vexpand(True)
        scroller.set_child(view)
        content.append(scroller)
        dialog.add_button("Close", Gtk.ResponseType.CLOSE)
        dialog.connect("response", lambda current, _response: current.close())
        dialog.connect("close-request", self._notification_history_closed)
        self.notification_history_dialog = dialog
        dialog.present()

        def load_history() -> None:
            try:
                text = self.services.notification_history()
                error = ""
            except ServiceUnavailable as exc:
                text = ""
                error = str(exc)
            GLib.idle_add(self._notification_history_loaded, dialog, text, error)

        threading.Thread(target=load_history, daemon=True, name="mist-notification-history").start()

    def _notification_history_loaded(self, dialog: Gtk.Dialog, text: str, error: str) -> bool:
        if self.notification_history_dialog is not dialog or self.notification_history_view is None:
            return GLib.SOURCE_REMOVE
        if error:
            content = f"Could not load notification history: {error}"
        else:
            content = text or "No notifications in history."
        self.notification_history_view.get_buffer().set_text(content)
        return GLib.SOURCE_REMOVE

    def _notification_history_closed(self, _dialog: Gtk.Dialog) -> bool:
        self.notification_history_dialog = None
        self.notification_history_view = None
        return False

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
        search.set_placeholder_text("Search apps (Enter opens first match)")
        search.connect("search-changed", self._filter_apps)
        search.connect("activate", self._launch_first_app_result)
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

        self.apps_list = list_box
        self.apps_empty_label = Gtk.Label(label="")
        self.apps_empty_label.add_css_class("muted")
        self.apps_empty_label.set_visible(False)
        content.append(self.apps_empty_label)
        self._refresh_apps()

        popover.set_child(content)
        button.set_popover(popover)
        popover.connect("notify::visible", self._apps_popover_visibility_changed)
        self.apps_popover = popover

    def _refresh_apps(self) -> None:
        if self.apps_list is None:
            return
        child = self.apps_list.get_first_child()
        while child is not None:
            following = child.get_next_sibling()
            self.apps_list.remove(child)
            child = following
        self.app_rows.clear()
        self.app_search_index.clear()

        found_apps = []
        for app in Gio.AppInfo.get_all():
            try:
                if app.should_show():
                    found_apps.append(app)
            except Exception:
                # A malformed desktop entry should not prevent other apps from appearing.
                continue
        found_apps.sort(key=lambda app: application_display_name(app).casefold())
        for app in found_apps:
            row = Gtk.ListBoxRow()
            row.set_activatable(True)
            row.set_selectable(False)
            row.add_css_class("app-row")
            row_content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            try:
                app_icon = app.get_icon()
            except Exception:
                app_icon = None
            if app_icon is not None:
                icon = Gtk.Image.new_from_gicon(app_icon)
                icon.set_pixel_size(28)
                row_content.append(icon)
            details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            label = Gtk.Label(label=application_display_name(app))
            label.set_xalign(0)
            label.set_hexpand(True)
            details.append(label)
            description = application_description(app)
            if description:
                detail = Gtk.Label(label=description)
                detail.set_xalign(0)
                detail.set_wrap(True)
                detail.set_hexpand(True)
                detail.add_css_class("app-description")
                details.append(detail)
            row_content.append(details)
            row.set_child(row_content)
            self.apps_list.append(row)
            self.app_rows[row] = app
            self.app_search_index[row] = application_search_text(app)

        if self.apps_search is not None:
            self._filter_apps(self.apps_search)

    def _apps_popover_visibility_changed(self, popover: Gtk.Popover, _property) -> None:
        if popover.get_visible():
            self._refresh_apps()
            GLib.idle_add(self._focus_app_search)

    def _focus_app_search(self) -> bool:
        if self.apps_popover is not None and self.apps_popover.get_visible() and self.apps_search is not None:
            self.apps_search.grab_focus()
        return GLib.SOURCE_REMOVE

    def _filter_apps(self, _entry: Gtk.SearchEntry) -> None:
        query = self.apps_search.get_text().strip() if self.apps_search else ""
        visible_count = 0
        for row, search_text in self.app_search_index.items():
            visible = matches_application(search_text, query)
            row.set_visible(visible)
            visible_count += int(visible)
        if self.apps_empty_label is not None:
            if not self.app_search_index:
                self.apps_empty_label.set_text("No apps are installed.")
                self.apps_empty_label.set_visible(True)
            else:
                self.apps_empty_label.set_text("No apps match your search.")
                self.apps_empty_label.set_visible(bool(query) and visible_count == 0)

    def _launch_first_app_result(self, _entry: Gtk.SearchEntry) -> None:
        if self.apps_search is None or self.apps_list is None:
            return
        rows = list(self.app_search_index)
        index = first_matching_application(
            [self.app_search_index[row] for row in rows], self.apps_search.get_text()
        )
        if index is not None:
            self._launch_app(self.apps_list, rows[index])

    def _launch_app(self, _list_box: Gtk.ListBox, row: Gtk.ListBoxRow) -> None:
        app = self.app_rows.get(row)
        if app is None:
            return
        try:
            app.launch([], None)
            if self.apps_popover is not None:
                self.apps_popover.popdown()
        except Exception as exc:
            if self.error_label is not None:
                message = getattr(exc, "message", str(exc))
                self.error_label.set_text(f"Could not open app: {message}")

    def _open_shortcut_help(self, _button: Gtk.Button) -> None:
        dialog = Gtk.Dialog(
            title="Keyboard shortcuts",
            transient_for=self.quick_panel,
            modal=True,
        )
        self._apply_window_accessibility(dialog)
        dialog.set_default_size(500, 500)
        content = dialog.get_content_area()
        content.set_spacing(10)
        content.set_margin_top(18)
        content.set_margin_bottom(18)
        content.set_margin_start(18)
        content.set_margin_end(18)

        note = Gtk.Label(
            label="These are Mist's default labwc shortcuts. A personal labwc configuration may use different bindings."
        )
        note.set_wrap(True)
        note.set_xalign(0)
        note.add_css_class("muted")
        content.append(note)

        shortcuts = (
            ("Super+Space", "Open the Apps launcher"),
            ("Super+1–4", "Switch to workspace 1–4"),
            ("Super+Shift+1–4", "Move the focused window to workspace 1–4"),
            ("Super+L", "Lock the session"),
            ("Super+Alt+S", "Start Orca screen reader"),
            ("Volume up/down", "Change output volume"),
            ("Volume mute", "Toggle output mute"),
            ("Microphone mute", "Toggle microphone mute"),
            ("Brightness up/down", "Change display brightness"),
        )
        for shortcut, description in shortcuts:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            key_label = Gtk.Label(label=shortcut)
            key_label.set_xalign(0)
            key_label.set_size_request(150, -1)
            key_label.add_css_class("status-name")
            row.append(key_label)
            detail = Gtk.Label(label=description)
            detail.set_xalign(0)
            detail.set_wrap(True)
            detail.set_hexpand(True)
            row.append(detail)
            content.append(row)

        dialog.add_button("Close", Gtk.ResponseType.CLOSE)
        dialog.connect("response", lambda current, _response: current.close())
        dialog.present()

    def _build_quick_panel(self) -> None:
        self.quick_panel = Gtk.ApplicationWindow(application=self)
        self.quick_panel.set_title("Mist system controls")
        self.quick_panel.set_default_size(400, 460)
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

        shortcuts_button = Gtk.Button(label="Keyboard shortcuts")
        shortcuts_button.add_css_class("quiet-button")
        shortcuts_button.connect("clicked", self._open_shortcut_help)
        content.append(shortcuts_button)

        self.large_text_toggle = Gtk.CheckButton(label="Larger text")
        self.large_text_toggle.set_tooltip_text("Increase text size across Mist")
        self.large_text_toggle.set_active(self.large_text_enabled)
        self.large_text_handler_id = self.large_text_toggle.connect("toggled", self._large_text_toggled)
        content.append(self.large_text_toggle)

        self.clock_24_hour_toggle = Gtk.CheckButton(label="24-hour clock")
        self.clock_24_hour_toggle.set_tooltip_text("Show the panel clock in 24-hour format")
        self.clock_24_hour_toggle.set_active(self.clock_24_hour)
        self.clock_24_hour_handler_id = self.clock_24_hour_toggle.connect(
            "toggled", self._clock_24_hour_toggled
        )
        content.append(self.clock_24_hour_toggle)

        self.high_contrast_toggle = Gtk.CheckButton(label="High contrast")
        self.high_contrast_toggle.set_tooltip_text("Use stronger contrast for Mist's shell controls")
        self.high_contrast_toggle.set_active(self.high_contrast_enabled)
        self.high_contrast_handler_id = self.high_contrast_toggle.connect(
            "toggled", self._high_contrast_toggled
        )
        content.append(self.high_contrast_toggle)

        self.dnd_toggle = Gtk.CheckButton(label="Do not disturb")
        self.dnd_toggle.set_tooltip_text("Hide incoming notifications until turned off")
        self.dnd_handler_id = self.dnd_toggle.connect("toggled", self._dnd_toggled)
        content.append(self.dnd_toggle)
        history_button = Gtk.Button(label="Notification history")
        history_button.add_css_class("quiet-button")
        history_button.connect("clicked", self._open_notification_history)
        content.append(history_button)

        self._append_control_row(content, "Network", "wifi", "Wi-Fi")
        self._append_control_row(content, "Ethernet", "ethernet", None)
        self._append_control_row(content, "Bluetooth", "bluetooth", "Bluetooth")
        self._append_control_row(content, "Battery", "battery", None)
        self._append_brightness_control(content)
        self._append_audio_row(content)
        self._append_microphone_row(content)
        self._append_utility_buttons(content)
        self._append_accessibility_tools(content)
        self._append_input_tools(content)
        self._append_maintenance_tools(content)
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

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_hexpand(True)
        scroller.set_vexpand(True)
        scroller.set_child(content)
        self.quick_panel.set_child(scroller)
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
            if key == "wifi":
                networks_button = Gtk.Button(label="Networks")
                networks_button.add_css_class("small-button")
                networks_button.connect("clicked", self._open_wifi_dialog)
                row.append(networks_button)
            elif key == "bluetooth":
                devices_button = Gtk.Button(label="Devices")
                devices_button.add_css_class("small-button")
                devices_button.connect("clicked", self._open_utility, "bluetooth")
                row.append(devices_button)

        parent.append(row)

    def _append_brightness_control(self, parent: Gtk.Box) -> None:
        section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        section.add_css_class("status-row")

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        title = Gtk.Label(label="Display brightness")
        title.set_xalign(0)
        title.set_hexpand(True)
        title.add_css_class("status-name")
        row.append(title)

        self.brightness_label = Gtk.Label(label="Checking…")
        self.brightness_label.set_xalign(1)
        self.brightness_label.add_css_class("muted")
        row.append(self.brightness_label)
        section.append(row)

        self.brightness_scale = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, 5.0, 100.0, 1.0
        )
        self.brightness_scale.set_draw_value(False)
        self.brightness_scale.set_sensitive(False)
        self.brightness_scale.set_tooltip_text("Set screen brightness")
        self.brightness_handler_id = self.brightness_scale.connect(
            "value-changed", self._brightness_changed
        )
        section.append(self.brightness_scale)
        parent.append(section)

    def _brightness_changed(self, scale: Gtk.Scale) -> None:
        if self.brightness_label is None:
            return
        percent = round(scale.get_value())
        self.brightness_label.set_text(f"Setting {percent}%…")
        if self.brightness_timer_id:
            GLib.source_remove(self.brightness_timer_id)
        self.brightness_timer_id = GLib.timeout_add(180, self._apply_brightness, percent)

    def _apply_brightness(self, percent: int) -> bool:
        self.brightness_timer_id = 0
        self._run_action(lambda: self.services.set_brightness(percent))
        return GLib.SOURCE_REMOVE

    def _append_utility_buttons(self, parent: Gtk.Box) -> None:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        label = Gtk.Label(label="Settings")
        label.set_xalign(0)
        label.set_hexpand(True)
        label.add_css_class("status-name")
        row.append(label)

        for title, utility in (("Displays", "display"), ("Sound", "audio")):
            button = Gtk.Button(label=title)
            button.add_css_class("small-button")
            button.connect("clicked", self._open_utility, utility)
            row.append(button)
        parent.append(row)

    def _append_accessibility_tools(self, parent: Gtk.Box) -> None:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        label = Gtk.Label(label="Accessibility")
        label.set_xalign(0)
        label.set_hexpand(True)
        label.add_css_class("status-name")
        row.append(label)
        screen_reader = Gtk.Button(label="Start screen reader")
        screen_reader.set_tooltip_text("Launch Orca (Super+Alt+S)")
        screen_reader.add_css_class("small-button")
        screen_reader.connect("clicked", self._open_utility, "screen-reader")
        row.append(screen_reader)
        parent.append(row)

    def _append_input_tools(self, parent: Gtk.Box) -> None:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        label = Gtk.Label(label="Input")
        label.set_xalign(0)
        label.set_hexpand(True)
        label.add_css_class("status-name")
        row.append(label)
        layout_button = Gtk.Button(label="Keyboard layout")
        layout_button.set_tooltip_text("Choose the keyboard layout for this session")
        layout_button.add_css_class("small-button")
        layout_button.connect("clicked", self._open_keyboard_layout_dialog)
        row.append(layout_button)
        options_button = Gtk.Button(label="Keyboard options")
        options_button.set_tooltip_text("Choose layout switching, compose, and other XKB options")
        options_button.add_css_class("small-button")
        options_button.connect("clicked", self._open_keyboard_options_dialog)
        row.append(options_button)
        parent.append(row)

        model_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        model_label = Gtk.Label(label="Keyboard model")
        model_label.set_xalign(0)
        model_label.set_hexpand(True)
        model_label.add_css_class("status-name")
        model_row.append(model_label)
        model_button = Gtk.Button(label="Choose model")
        model_button.set_tooltip_text("Select a model from installed XKB rules")
        model_button.add_css_class("small-button")
        model_button.connect("clicked", self._open_keyboard_model_dialog)
        model_row.append(model_button)
        parent.append(model_row)

        touchpad_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        touchpad_label = Gtk.Label(label="Touchpad")
        touchpad_label.set_xalign(0)
        touchpad_label.set_hexpand(True)
        touchpad_label.add_css_class("status-name")
        touchpad_row.append(touchpad_label)
        touchpad_button = Gtk.Button(label="Settings")
        touchpad_button.set_tooltip_text("Configure tap, scrolling, and disable-while-typing where supported")
        touchpad_button.add_css_class("small-button")
        touchpad_button.connect("clicked", self._open_touchpad_settings)
        touchpad_row.append(touchpad_button)
        parent.append(touchpad_row)

    def _open_touchpad_settings(self, _button: Gtk.Button) -> None:
        if self.touchpad_dialog is not None:
            self.touchpad_dialog.present()
            return
        try:
            current = current_touchpad_settings()
        except InputSettingsError as exc:
            if self.error_label is not None:
                self.error_label.set_text(str(exc))
            return

        dialog = Gtk.Dialog(title="Touchpad settings", transient_for=self.quick_panel, modal=True)
        self._apply_window_accessibility(dialog)
        dialog.set_default_size(420, 300)
        content = dialog.get_content_area()
        content.set_spacing(12)
        content.set_margin_top(18)
        content.set_margin_bottom(18)
        content.set_margin_start(18)
        content.set_margin_end(18)
        note = Gtk.Label(
            label="Choose device defaults or override tap-to-click, natural scrolling, and disable-while-typing. Unsupported hardware may ignore an option."
        )
        note.set_wrap(True)
        note.set_xalign(0)
        note.add_css_class("muted")
        content.append(note)

        self.touchpad_dropdowns = {}
        values = {
            "tap": ("Tap to click", current.tap),
            "natural_scroll": ("Natural scrolling", current.natural_scroll),
            "disable_while_typing": ("Disable while typing", current.disable_while_typing),
        }
        for key, (title, value) in values.items():
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            label = Gtk.Label(label=title)
            label.set_xalign(0)
            label.set_hexpand(True)
            row.append(label)
            dropdown = Gtk.DropDown.new_from_strings(["Use device default", "On", "Off"])
            dropdown.set_selected(0 if value is None else 1 if value else 2)
            row.append(dropdown)
            content.append(row)
            self.touchpad_dropdowns[key] = dropdown

        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Apply", Gtk.ResponseType.ACCEPT)
        dialog.connect("response", self._touchpad_settings_response)
        dialog.connect("close-request", self._touchpad_dialog_closed)
        self.touchpad_dialog = dialog
        dialog.present()

    def _touchpad_settings_response(self, dialog: Gtk.Dialog, response: int) -> None:
        selected = {0: None, 1: True, 2: False}
        settings = TouchpadSettings(
            tap=selected.get(self.touchpad_dropdowns["tap"].get_selected()),
            natural_scroll=selected.get(self.touchpad_dropdowns["natural_scroll"].get_selected()),
            disable_while_typing=selected.get(self.touchpad_dropdowns["disable_while_typing"].get_selected()),
        )
        dialog.close()
        if response != Gtk.ResponseType.ACCEPT:
            return
        self._run_action(
            lambda: self.services.set_touchpad_settings(settings),
            success_message="Touchpad settings saved.",
        )

    def _touchpad_dialog_closed(self, _dialog: Gtk.Dialog) -> bool:
        self.touchpad_dialog = None
        self.touchpad_dropdowns = {}
        return False

    def _append_maintenance_tools(self, parent: Gtk.Box) -> None:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        label = Gtk.Label(label="Maintenance")
        label.set_xalign(0)
        label.set_hexpand(True)
        label.add_css_class("status-name")
        row.append(label)
        updates_button = Gtk.Button(label="System updates")
        updates_button.set_tooltip_text("Review and install updates from configured Debian repositories")
        updates_button.add_css_class("small-button")
        updates_button.connect("clicked", self._confirm_system_updates)
        row.append(updates_button)
        log_button = Gtk.Button(label="View session log")
        log_button.set_tooltip_text("Open recent private Mist startup and service messages")
        log_button.add_css_class("small-button")
        log_button.connect("clicked", self._open_session_log)
        row.append(log_button)
        parent.append(row)

        status_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.update_status_label = Gtk.Label(label="APT updates: checking…")
        self.update_status_label.set_xalign(0)
        self.update_status_label.set_hexpand(True)
        self.update_status_label.set_tooltip_text(
            "Reads cached package indexes only. Rechecking does not contact repositories or install updates."
        )
        self.update_status_label.add_css_class("muted")
        status_row.append(self.update_status_label)
        recheck_button = Gtk.Button(label="Recheck")
        recheck_button.set_tooltip_text("Re-evaluate packages from local APT indexes; does not refresh them")
        recheck_button.add_css_class("small-button")
        recheck_button.connect("clicked", self._refresh_update_status)
        status_row.append(recheck_button)
        parent.append(status_row)

    def _refresh_update_status(self, *_args) -> bool:
        if self._update_check_running:
            return True
        self._update_check_running = True
        if self.update_status_label is not None:
            self.update_status_label.set_text("APT updates: checking…")

        def check() -> None:
            try:
                finding = package_update_finding()
            except Exception as exc:
                finding = Finding("software", "APT package updates", "WARN", f"Could not check cached update status: {exc}")
            GLib.idle_add(self._apply_update_status, finding)

        threading.Thread(target=check, daemon=True, name="mist-update-status").start()
        return True

    def _apply_update_status(self, finding: Finding) -> bool:
        self._update_check_running = False
        if self.update_status_label is not None:
            if finding.status == "PASS":
                summary = "APT updates: none listed"
            elif finding.status == "WARN":
                summary = "APT updates: review status"
            else:
                summary = "APT updates: unavailable"
            self.update_status_label.set_text(summary)
            self.update_status_label.set_tooltip_text(finding.detail)
        return GLib.SOURCE_REMOVE

    def _confirm_system_updates(self, _button: Gtk.Button) -> None:
        dialog = Gtk.Dialog(
            title="System updates",
            transient_for=self.quick_panel,
            modal=True,
        )
        self._apply_window_accessibility(dialog)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Open terminal", Gtk.ResponseType.ACCEPT)
        label = Gtk.Label(
            label=(
                "Mist will open a terminal to check for updates using Debian's package manager. "
                "You will need administrator authorization and can review the proposed changes "
                "before confirming the upgrade."
            )
        )
        label.set_wrap(True)
        label.set_margin_top(18)
        label.set_margin_bottom(18)
        label.set_margin_start(20)
        label.set_margin_end(20)
        dialog.get_content_area().append(label)
        dialog.connect("response", self._system_updates_response)
        dialog.present()

    def _system_updates_response(self, dialog: Gtk.Dialog, response: int) -> None:
        dialog.destroy()
        if response != Gtk.ResponseType.ACCEPT:
            return
        try:
            self.services.open_updates_terminal()
        except (ServiceUnavailable, OSError) as exc:
            if self.error_label is not None:
                self.error_label.set_text(f"Could not open system updates: {exc}")

    def _open_session_log(self, _button: Gtk.Button) -> None:
        try:
            self.services.open_session_log()
        except (ServiceUnavailable, OSError) as exc:
            if self.error_label is not None:
                self.error_label.set_text(f"Could not open session log: {exc}")

    def _open_keyboard_layout_dialog(self, _button: Gtk.Button) -> None:
        if self.keyboard_dialog is not None:
            self.keyboard_dialog.present()
            return
        try:
            layouts = available_layout_choices()
            selected_layouts = {(layout.code, layout.variant) for layout in current_layouts()}
        except KeyboardLayoutError as exc:
            if self.error_label is not None:
                self.error_label.set_text(str(exc))
            return

        dialog = Gtk.Dialog(title="Keyboard layout", transient_for=self.quick_panel, modal=True)
        self._apply_window_accessibility(dialog)
        dialog.set_default_size(440, 460)
        content = dialog.get_content_area()
        content.set_spacing(10)
        content.set_margin_top(16)
        content.set_margin_bottom(16)
        content.set_margin_start(16)
        content.set_margin_end(16)
        note = Gtk.Label(
            label=(
                "Select one or more layouts or variants. Choose a group-switch option in "
                "Keyboard options to switch between them."
            )
        )
        note.set_wrap(True)
        note.set_xalign(0)
        note.add_css_class("muted")
        content.append(note)

        search = Gtk.SearchEntry()
        search.set_placeholder_text("Search layouts")
        content.append(search)
        layout_list = Gtk.ListBox()
        layout_list.set_selection_mode(Gtk.SelectionMode.NONE)
        self.keyboard_layout_rows = {}
        self.keyboard_layout_toggles = {}
        for layout in layouts:
            row = Gtk.ListBoxRow()
            row.set_activatable(False)
            row.set_selectable(False)
            variant_suffix = f", {layout.variant}" if layout.variant else ""
            toggle = Gtk.CheckButton(label=f"{layout.name} ({layout.code}{variant_suffix})")
            toggle.set_active((layout.code, layout.variant) in selected_layouts)
            toggle.set_margin_top(4)
            toggle.set_margin_bottom(4)
            toggle.set_margin_start(8)
            toggle.set_margin_end(8)
            row.set_child(toggle)
            layout_list.append(row)
            self.keyboard_layout_rows[row] = layout
            self.keyboard_layout_toggles[row] = toggle
        search.connect("search-changed", self._filter_keyboard_layouts)
        self.keyboard_search = search
        self.keyboard_list = layout_list
        scroller = Gtk.ScrolledWindow()
        scroller.set_vexpand(True)
        scroller.set_child(layout_list)
        content.append(scroller)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Apply", Gtk.ResponseType.ACCEPT)
        dialog.connect("response", self._keyboard_layout_response)
        dialog.connect("close-request", self._keyboard_layout_closed)
        self.keyboard_dialog = dialog
        dialog.present()
        GLib.idle_add(self._focus_keyboard_search)

    def _filter_keyboard_layouts(self, _entry: Gtk.SearchEntry) -> None:
        query = self.keyboard_search.get_text().strip().casefold() if self.keyboard_search else ""
        for row, layout in self.keyboard_layout_rows.items():
            row.set_visible(
                not query
                or query in layout.code.casefold()
                or query in layout.variant.casefold()
                or query in layout.name.casefold()
            )

    def _focus_keyboard_search(self) -> bool:
        if self.keyboard_dialog is not None and self.keyboard_search is not None:
            self.keyboard_search.grab_focus()
        return GLib.SOURCE_REMOVE

    def _keyboard_layout_response(self, dialog: Gtk.Dialog, response: int) -> None:
        layouts = [
            layout
            for row, layout in self.keyboard_layout_rows.items()
            if self.keyboard_layout_toggles[row].get_active()
        ]
        dialog.close()
        if response != Gtk.ResponseType.ACCEPT:
            return
        if not layouts:
            if self.error_label is not None:
                self.error_label.set_text("Select at least one keyboard layout.")
            return
        self._run_action(
            lambda: self.services.set_keyboard_layouts(layouts),
            success_message=f"{len(layouts)} keyboard layout(s) saved.",
        )

    def _keyboard_layout_closed(self, _dialog: Gtk.Dialog) -> bool:
        self.keyboard_dialog = None
        self.keyboard_search = None
        self.keyboard_list = None
        self.keyboard_layout_rows = {}
        self.keyboard_layout_toggles = {}
        return False

    def _open_keyboard_model_dialog(self, _button: Gtk.Button) -> None:
        if self.keyboard_model_dialog is not None:
            self.keyboard_model_dialog.present()
            return
        try:
            models = available_models()
            selected_model = current_keyboard_model()
        except KeyboardLayoutError as exc:
            if self.error_label is not None:
                self.error_label.set_text(str(exc))
            return

        dialog = Gtk.Dialog(title="Keyboard model", transient_for=self.quick_panel, modal=True)
        self._apply_window_accessibility(dialog)
        dialog.set_default_size(440, 420)
        content = dialog.get_content_area()
        content.set_spacing(10)
        content.set_margin_top(16)
        content.set_margin_bottom(16)
        content.set_margin_start(16)
        content.set_margin_end(16)
        note = Gtk.Label(
            label="Choose a model from installed XKB rules. If unsure, keep the current selection."
        )
        note.set_wrap(True)
        note.set_xalign(0)
        note.add_css_class("muted")
        content.append(note)

        search = Gtk.SearchEntry()
        search.set_placeholder_text("Search keyboard models")
        content.append(search)
        model_list = Gtk.ListBox()
        model_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.keyboard_model_rows = {}
        selected_row: Gtk.ListBoxRow | None = None
        for model in models:
            row = Gtk.ListBoxRow()
            row.set_activatable(True)
            row.set_selectable(True)
            label = Gtk.Label(label=f"{model.name} ({model.code})")
            label.set_xalign(0)
            label.set_margin_top(6)
            label.set_margin_bottom(6)
            label.set_margin_start(8)
            label.set_margin_end(8)
            row.set_child(label)
            model_list.append(row)
            self.keyboard_model_rows[row] = model
            if model.code == selected_model:
                selected_row = row
        if selected_row is not None:
            model_list.select_row(selected_row)
        search.connect("search-changed", self._filter_keyboard_models)
        self.keyboard_model_search = search
        self.keyboard_model_list = model_list
        scroller = Gtk.ScrolledWindow()
        scroller.set_vexpand(True)
        scroller.set_child(model_list)
        content.append(scroller)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Apply", Gtk.ResponseType.ACCEPT)
        dialog.connect("response", self._keyboard_model_response)
        dialog.connect("close-request", self._keyboard_model_closed)
        self.keyboard_model_dialog = dialog
        dialog.present()
        GLib.idle_add(self._focus_keyboard_model_search)

    def _filter_keyboard_models(self, _entry: Gtk.SearchEntry) -> None:
        query = self.keyboard_model_search.get_text().strip().casefold() if self.keyboard_model_search else ""
        for row, model in self.keyboard_model_rows.items():
            row.set_visible(
                not query or query in model.code.casefold() or query in model.name.casefold()
            )

    def _focus_keyboard_model_search(self) -> bool:
        if self.keyboard_model_dialog is not None and self.keyboard_model_search is not None:
            self.keyboard_model_search.grab_focus()
        return GLib.SOURCE_REMOVE

    def _keyboard_model_response(self, dialog: Gtk.Dialog, response: int) -> None:
        selected = self.keyboard_model_list.get_selected_row() if self.keyboard_model_list is not None else None
        model = self.keyboard_model_rows.get(selected) if selected is not None else None
        dialog.close()
        if response != Gtk.ResponseType.ACCEPT:
            return
        if model is None:
            if self.error_label is not None:
                self.error_label.set_text("Select a keyboard model first.")
            return
        self._run_action(
            lambda: self.services.set_keyboard_model(model.code),
            success_message=f"Keyboard model set to {model.name}.",
        )

    def _keyboard_model_closed(self, _dialog: Gtk.Dialog) -> bool:
        self.keyboard_model_dialog = None
        self.keyboard_model_search = None
        self.keyboard_model_list = None
        self.keyboard_model_rows = {}
        return False

    def _open_keyboard_options_dialog(self, _button: Gtk.Button) -> None:
        if self.keyboard_options_dialog is not None:
            self.keyboard_options_dialog.present()
            return
        try:
            options = available_options()
            selected_options = set(current_options())
            configured_layouts = current_layouts()
        except KeyboardLayoutError as exc:
            if self.error_label is not None:
                self.error_label.set_text(str(exc))
            return

        dialog = Gtk.Dialog(title="Keyboard options", transient_for=self.quick_panel, modal=True)
        self._apply_window_accessibility(dialog)
        dialog.set_default_size(460, 480)
        content = dialog.get_content_area()
        content.set_spacing(10)
        content.set_margin_top(16)
        content.set_margin_bottom(16)
        content.set_margin_start(16)
        content.set_margin_end(16)
        note = Gtk.Label(
            label="Select one or more options. Available choices depend on installed XKB data."
        )
        note.set_wrap(True)
        note.set_xalign(0)
        note.add_css_class("muted")
        content.append(note)
        if len(configured_layouts) > 1:
            switch_note = Gtk.Label(
                label=(
                    "Multiple layouts are configured. Select a group-switch option below "
                    "to change between them."
                )
            )
            switch_note.set_wrap(True)
            switch_note.set_xalign(0)
            switch_note.add_css_class("muted")
            content.append(switch_note)

        search = Gtk.SearchEntry()
        search.set_placeholder_text("Search keyboard options")
        content.append(search)
        option_list = Gtk.ListBox()
        option_list.set_selection_mode(Gtk.SelectionMode.NONE)
        self.keyboard_options_rows = {}
        for option in options:
            row = Gtk.ListBoxRow()
            row.set_selectable(False)
            toggle = Gtk.CheckButton(label=f"{option.name} ({option.code})")
            toggle.set_active(option.code in selected_options)
            row.set_child(toggle)
            option_list.append(row)
            self.keyboard_options_rows[row] = (option, toggle)
        search.connect("search-changed", self._filter_keyboard_options)
        self.keyboard_options_search = search
        scroller = Gtk.ScrolledWindow()
        scroller.set_vexpand(True)
        scroller.set_child(option_list)
        content.append(scroller)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Apply", Gtk.ResponseType.ACCEPT)
        dialog.connect("response", self._keyboard_options_response)
        dialog.connect("close-request", self._keyboard_options_closed)
        self.keyboard_options_dialog = dialog
        dialog.present()
        GLib.idle_add(self._focus_keyboard_options_search)

    def _filter_keyboard_options(self, _entry: Gtk.SearchEntry) -> None:
        query = (
            self.keyboard_options_search.get_text().strip().casefold()
            if self.keyboard_options_search
            else ""
        )
        for row, (option, _toggle) in self.keyboard_options_rows.items():
            row.set_visible(
                not query or query in option.code.casefold() or query in option.name.casefold()
            )

    def _focus_keyboard_options_search(self) -> bool:
        if self.keyboard_options_dialog is not None and self.keyboard_options_search is not None:
            self.keyboard_options_search.grab_focus()
        return GLib.SOURCE_REMOVE

    def _keyboard_options_response(self, dialog: Gtk.Dialog, response: int) -> None:
        options = [
            option.code
            for option, toggle in self.keyboard_options_rows.values()
            if toggle.get_active()
        ]
        dialog.close()
        if response != Gtk.ResponseType.ACCEPT:
            return
        self._run_action(
            lambda: self.services.set_keyboard_options(options),
            success_message="Keyboard options saved.",
        )

    def _keyboard_options_closed(self, _dialog: Gtk.Dialog) -> bool:
        self.keyboard_options_dialog = None
        self.keyboard_options_search = None
        self.keyboard_options_rows = {}
        return False

    def _open_utility(self, _button: Gtk.Button, utility: str) -> None:
        try:
            self.services.open_utility(utility)
        except (ServiceUnavailable, GLib.Error, OSError) as exc:
            if self.error_label is not None:
                self.error_label.set_text(f"Could not open settings: {exc}")

    def _open_wifi_dialog(self, _button: Gtk.Button) -> None:
        if self.wifi_dialog is not None:
            self.wifi_dialog.present()
            return

        dialog = Gtk.Dialog(title="Wi-Fi networks", transient_for=self.quick_panel, modal=True)
        self._apply_window_accessibility(dialog)
        dialog.set_default_size(440, 480)
        content = dialog.get_content_area()
        content.set_spacing(12)
        content.set_margin_top(18)
        content.set_margin_bottom(12)
        content.set_margin_start(18)
        content.set_margin_end(18)

        intro = Gtk.Label(label="Choose a network. Mist supports open, personal, and selected enterprise Wi-Fi modes.")
        intro.set_wrap(True)
        intro.set_xalign(0)
        intro.add_css_class("muted")
        content.append(intro)

        hidden_button = Gtk.Button(label="Join a hidden network")
        hidden_button.add_css_class("quiet-button")
        hidden_button.connect("clicked", self._join_hidden_wifi)
        content.append(hidden_button)

        saved_button = Gtk.Button(label="Saved networks")
        saved_button.add_css_class("quiet-button")
        saved_button.connect("clicked", self._open_saved_wifi)
        content.append(saved_button)

        self.wifi_message = Gtk.Label(label="")
        self.wifi_message.set_xalign(0)
        self.wifi_message.set_wrap(True)
        self.wifi_message.add_css_class("muted")
        content.append(self.wifi_message)

        self.wifi_list = Gtk.ListBox()
        self.wifi_list.set_selection_mode(Gtk.SelectionMode.NONE)
        self.wifi_list.add_css_class("app-list")
        scroller = Gtk.ScrolledWindow()
        scroller.set_vexpand(True)
        scroller.set_child(self.wifi_list)
        content.append(scroller)

        scan_button = Gtk.Button(label="Scan again")
        scan_button.add_css_class("quiet-button")
        scan_button.connect("clicked", self._scan_wifi)
        content.append(scan_button)

        dialog.add_button("Close", Gtk.ResponseType.CLOSE)
        dialog.connect("response", self._wifi_dialog_response)
        dialog.connect("close-request", self._wifi_dialog_closed)
        self.wifi_dialog = dialog
        dialog.present()
        self._scan_wifi(scan_button)

    def _wifi_dialog_response(self, dialog: Gtk.Dialog, _response: int) -> None:
        dialog.close()

    def _wifi_dialog_closed(self, _dialog: Gtk.Dialog) -> bool:
        self.wifi_dialog = None
        self.wifi_list = None
        self.wifi_message = None
        return False

    def _open_saved_wifi(self, _button: Gtk.Button) -> None:
        if self.saved_wifi_dialog is not None:
            self.saved_wifi_dialog.present()
            return
        dialog = Gtk.Dialog(title="Saved Wi-Fi networks", transient_for=self.wifi_dialog, modal=True)
        self._apply_window_accessibility(dialog)
        dialog.set_default_size(400, 360)
        content = dialog.get_content_area()
        content.set_spacing(10)
        content.set_margin_top(16)
        content.set_margin_bottom(12)
        content.set_margin_start(16)
        content.set_margin_end(16)

        self.saved_wifi_message = Gtk.Label(label="")
        self.saved_wifi_message.set_xalign(0)
        self.saved_wifi_message.set_wrap(True)
        self.saved_wifi_message.add_css_class("muted")
        content.append(self.saved_wifi_message)

        self.saved_wifi_list = Gtk.ListBox()
        self.saved_wifi_list.set_selection_mode(Gtk.SelectionMode.NONE)
        self.saved_wifi_list.add_css_class("app-list")
        scroller = Gtk.ScrolledWindow()
        scroller.set_vexpand(True)
        scroller.set_child(self.saved_wifi_list)
        content.append(scroller)
        dialog.add_button("Close", Gtk.ResponseType.CLOSE)
        dialog.connect("response", lambda current, _response: current.close())
        dialog.connect("close-request", self._saved_wifi_dialog_closed)
        self.saved_wifi_dialog = dialog
        dialog.present()
        self._refresh_saved_wifi()

    def _saved_wifi_dialog_closed(self, _dialog: Gtk.Dialog) -> bool:
        self.saved_wifi_dialog = None
        self.saved_wifi_list = None
        self.saved_wifi_message = None
        return False

    def _refresh_saved_wifi(self) -> None:
        if self.saved_wifi_list is None or self.saved_wifi_message is None:
            return
        child = self.saved_wifi_list.get_first_child()
        while child is not None:
            next_child = child.get_next_sibling()
            self.saved_wifi_list.remove(child)
            child = next_child
        if self.network_manager is None:
            self.saved_wifi_message.set_text("NetworkManager is not available.")
            return
        try:
            networks = self.network_manager.list_saved_networks()
        except (GLib.Error, NetworkError, RuntimeError, TypeError, ValueError) as exc:
            self.saved_wifi_message.set_text(f"Could not read saved networks: {exc}")
            return
        if not networks:
            self.saved_wifi_message.set_text("No saved Wi-Fi networks.")
            return
        self.saved_wifi_message.set_text("Stored credentials are not shown here.")
        for network in networks:
            row = Gtk.ListBoxRow()
            row.set_selectable(False)
            line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            label = Gtk.Label(label=network.ssid)
            label.set_xalign(0)
            label.set_hexpand(True)
            line.append(label)
            forget_button = Gtk.Button(label="Forget")
            forget_button.add_css_class("small-button")
            forget_button.set_tooltip_text(f"Remove saved profile: {network.connection_id}")
            forget_button.connect("clicked", self._forget_wifi_clicked, network.uuid)
            line.append(forget_button)
            row.set_child(line)
            self.saved_wifi_list.append(row)

    def _forget_wifi_clicked(self, _button: Gtk.Button, connection_uuid: str) -> None:
        dialog = Gtk.Dialog(
            title="Forget saved network?",
            transient_for=self.saved_wifi_dialog,
            modal=True,
        )
        self._apply_window_accessibility(dialog)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Forget", Gtk.ResponseType.ACCEPT)
        label = Gtk.Label(
            label="Remove this saved Wi-Fi profile? You will need to reconnect to use this network again."
        )
        label.set_wrap(True)
        label.set_margin_top(18)
        label.set_margin_bottom(18)
        label.set_margin_start(20)
        label.set_margin_end(20)
        dialog.get_content_area().append(label)
        dialog.connect("response", self._forget_wifi_response, connection_uuid)
        dialog.present()

    def _forget_wifi_response(
        self, dialog: Gtk.Dialog, response: int, connection_uuid: str
    ) -> None:
        dialog.destroy()
        if response != Gtk.ResponseType.ACCEPT:
            return
        if self.network_manager is None or self.saved_wifi_message is None:
            return
        self.saved_wifi_message.set_text("Removing saved network…")
        try:
            self.network_manager.forget_network_async(connection_uuid, self._forget_wifi_finished)
        except (GLib.Error, NetworkError, RuntimeError, TypeError, ValueError) as exc:
            self.saved_wifi_message.set_text(f"Could not forget network: {exc}")

    def _forget_wifi_finished(self, error: str | None) -> None:
        if error:
            if self.saved_wifi_message is not None:
                self.saved_wifi_message.set_text(f"Could not forget network: {error}")
            return
        self._refresh_saved_wifi()

    def _join_hidden_wifi(self, _button: Gtk.Button) -> None:
        if self.network_manager is None:
            if self.wifi_message is not None:
                self.wifi_message.set_text("NetworkManager is not available.")
            return

        dialog = Gtk.Dialog(title="Join a hidden Wi-Fi network", transient_for=self.wifi_dialog, modal=True)
        self._apply_window_accessibility(dialog)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Connect", Gtk.ResponseType.ACCEPT)
        content = dialog.get_content_area()
        content.set_spacing(12)
        content.set_margin_top(20)
        content.set_margin_bottom(16)
        content.set_margin_start(20)
        content.set_margin_end(20)

        ssid_entry = Gtk.Entry()
        ssid_entry.set_placeholder_text("Network name (SSID)")
        ssid_entry.set_max_length(32)
        content.append(ssid_entry)

        security_mode = Gtk.DropDown.new_from_strings([
            "Open network",
            "WPA / WPA2 Personal",
            "WPA3 Personal (SAE)",
            "Enterprise (802.1X)",
        ])
        security_mode.set_tooltip_text("Choose the security used by the hidden network")
        content.append(security_mode)
        password_entry = Gtk.PasswordEntry()
        password_entry.set_placeholder_text("Wi-Fi password")
        password_entry.set_sensitive(False)
        content.append(password_entry)
        (
            enterprise_fields,
            identity_entry,
            eap_mode,
            ca_certificate_entry,
            client_certificate_entry,
            private_key_entry,
            tls_fields,
        ) = self._build_enterprise_fields(content, dialog)
        enterprise_fields.set_visible(False)

        def update_security_fields(dropdown: Gtk.DropDown, _pspec=None) -> None:
            selected = dropdown.get_selected()
            password_entry.set_sensitive(selected != 0)
            enterprise_fields.set_visible(selected == 3)
            password_entry.set_placeholder_text(
                "Private-key passphrase (if required)"
                if eap_mode.get_selected() == 3
                else "Enterprise password"
            )

        def update_eap_fields(dropdown: Gtk.DropDown, _pspec=None) -> None:
            is_tls = dropdown.get_selected() == 3
            tls_fields.set_visible(is_tls)
            password_entry.set_placeholder_text(
                "Private-key passphrase (if required)" if is_tls else "Enterprise password"
            )

        security_mode.connect("notify::selected", update_security_fields)
        eap_mode.connect("notify::selected", update_eap_fields)
        dialog.connect(
            "response",
            self._hidden_wifi_response,
            ssid_entry,
            security_mode,
            password_entry,
            identity_entry,
            eap_mode,
            ca_certificate_entry,
            client_certificate_entry,
            private_key_entry,
        )
        dialog.present()
        ssid_entry.grab_focus()

    def _build_enterprise_fields(
        self, parent: Gtk.Box, dialog: Gtk.Dialog
    ) -> tuple[Gtk.Box, Gtk.Entry, Gtk.DropDown, Gtk.Entry, Gtk.Entry, Gtk.Entry, Gtk.Box]:
        fields = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        identity = Gtk.Entry()
        identity.set_placeholder_text("Enterprise username / identity")
        fields.append(identity)
        eap_mode = Gtk.DropDown.new_from_strings([
            "PEAP with MSCHAPv2",
            "TTLS with PAP",
            "TTLS with MSCHAPv2",
            "EAP-TLS (client certificate)",
        ])
        fields.append(eap_mode)

        ca_certificate = self._certificate_picker(
            "CA certificate file path", "Choose the network certificate authority", dialog
        )
        fields.append(ca_certificate[0])

        tls_fields = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        client_certificate = self._certificate_picker(
            "Client certificate file path", "Choose the client certificate", dialog
        )
        private_key = self._certificate_picker(
            "Private key file path", "Choose the private key", dialog
        )
        tls_fields.append(client_certificate[0])
        tls_fields.append(private_key[0])
        tls_fields.set_visible(False)
        fields.append(tls_fields)
        eap_mode.connect(
            "notify::selected",
            lambda dropdown, _pspec: tls_fields.set_visible(dropdown.get_selected() == 3),
        )
        parent.append(fields)
        return (
            fields,
            identity,
            eap_mode,
            ca_certificate[1],
            client_certificate[1],
            private_key[1],
            tls_fields,
        )

    def _certificate_picker(
        self, placeholder: str, title: str, dialog: Gtk.Dialog
    ) -> tuple[Gtk.Box, Gtk.Entry]:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        entry = Gtk.Entry()
        entry.set_hexpand(True)
        entry.set_placeholder_text(placeholder)
        row.append(entry)
        browse = Gtk.Button(label="Browse…")
        browse.add_css_class("small-button")
        browse.connect("clicked", self._browse_certificate, dialog, entry, title)
        row.append(browse)
        return row, entry

    def _browse_certificate(
        self, _button: Gtk.Button, parent: Gtk.Dialog, entry: Gtk.Entry, title: str
    ) -> None:
        chooser = Gtk.FileChooserNative.new(
            title,
            parent,
            Gtk.FileChooserAction.OPEN,
            "Choose",
            "Cancel",
        )
        chooser.set_local_only(True)
        chooser.connect("response", self._certificate_selected, entry)
        chooser.show()

    def _certificate_selected(
        self, chooser: Gtk.FileChooserNative, response: int, entry: Gtk.Entry
    ) -> None:
        if response == Gtk.ResponseType.ACCEPT:
            file = chooser.get_file()
            if file is not None and file.get_path():
                entry.set_text(file.get_path())
        chooser.hide()

    def _hidden_wifi_response(
        self,
        dialog: Gtk.Dialog,
        response: int,
        ssid_entry: Gtk.Entry,
        security_mode: Gtk.DropDown,
        password_entry: Gtk.PasswordEntry,
        identity_entry: Gtk.Entry,
        eap_mode: Gtk.DropDown,
        ca_certificate_entry: Gtk.Entry,
        client_certificate_entry: Gtk.Entry,
        private_key_entry: Gtk.Entry,
    ) -> None:
        ssid = ssid_entry.get_text()
        password = password_entry.get_text()
        security_index = security_mode.get_selected()
        security_type = {0: "open", 1: "wpa-psk", 2: "sae", 3: "wpa-eap"}.get(security_index)
        if security_type is None:
            dialog.close()
            return
        is_secured = security_type != "open"
        eap_choices = [
            ("peap", "mschapv2"),
            ("ttls", "pap"),
            ("ttls", "mschapv2"),
            ("tls", ""),
        ]
        selected_eap = min(eap_mode.get_selected(), len(eap_choices) - 1)
        eap_method, phase2_auth = eap_choices[selected_eap]
        identity = identity_entry.get_text()
        ca_path = ca_certificate_entry.get_text()
        client_certificate_path = client_certificate_entry.get_text()
        private_key_path = private_key_entry.get_text()
        dialog.close()
        if response != Gtk.ResponseType.ACCEPT or self.network_manager is None:
            return
        try:
            network = WifiNetwork(
                ssid=ssid,
                signal=0,
                secure=is_secured,
                supported=True,
                active=False,
                access_point_path="",
                device_path=self.network_manager.first_wifi_device_path(),
                security_type=security_type,
                eap_method=eap_method,
                phase2_auth=phase2_auth,
            )
        except (NetworkError, GLib.Error) as exc:
            if self.wifi_message is not None:
                self.wifi_message.set_text(f"Could not connect: {exc}")
            return
        self._connect_wifi(
            network,
            password,
            identity,
            ca_path,
            client_certificate_path,
            private_key_path,
        )

    def _scan_wifi(self, _button: Gtk.Button) -> None:
        if self.wifi_message is None:
            return
        if self.network_manager is None:
            self.wifi_message.set_text("NetworkManager is not available.")
            return
        self.wifi_message.set_text("Scanning for networks…")
        try:
            self.network_manager.scan_async(self._wifi_scan_finished)
        except (GLib.Error, NetworkError, RuntimeError, TypeError, ValueError) as exc:
            self.wifi_message.set_text(f"Could not scan: {exc}")

    def _wifi_scan_finished(self, networks: list[WifiNetwork] | None, error: str | None) -> None:
        if self.wifi_list is None or self.wifi_message is None:
            return
        child = self.wifi_list.get_first_child()
        while child is not None:
            next_child = child.get_next_sibling()
            self.wifi_list.remove(child)
            child = next_child

        if error:
            self.wifi_message.set_text(f"Could not scan: {error}")
            return
        if not networks:
            self.wifi_message.set_text("No networks found. Check that Wi-Fi is turned on.")
            return

        self.wifi_message.set_text("Select a network to connect.")
        security_labels = {
            "wpa-psk": "WPA/WPA2 personal",
            "sae": "WPA3 personal",
            "wpa-eap": "Enterprise Wi-Fi",
        }
        for network in networks:
            row = Gtk.ListBoxRow()
            row.set_selectable(False)
            row.add_css_class("app-row")
            line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            security = (
                "Unsupported security"
                if not network.supported
                else security_labels.get(network.security_type, "Secured")
                if network.secure
                else "Open"
            )
            title = Gtk.Label(label=f"{network.ssid}  ·  {network.signal}%  ·  {security}")
            title.set_xalign(0)
            title.set_hexpand(True)
            line.append(title)

            has_saved_profile = False
            if network.supported and self.network_manager is not None:
                try:
                    has_saved_profile = self.network_manager.has_saved_profile(network)
                except (GLib.Error, NetworkError, RuntimeError, TypeError, ValueError):
                    has_saved_profile = False
            button = Gtk.Button(
                label="Connected"
                if network.active
                else "Reconnect"
                if has_saved_profile
                else "Connect"
                if network.supported
                else "Unsupported"
            )
            button.add_css_class("small-button")
            button.set_sensitive(not network.active and network.supported)
            button.connect("clicked", self._wifi_connect_clicked, network)
            line.append(button)
            row.set_child(line)
            self.wifi_list.append(row)

    def _wifi_connect_clicked(self, _button: Gtk.Button, network: WifiNetwork) -> None:
        if not network.secure:
            self._connect_wifi(network, "")
            return
        if self.network_manager is not None:
            try:
                if self.network_manager.has_saved_profile(network):
                    self._connect_wifi(network, "")
                    return
            except (GLib.Error, NetworkError, RuntimeError, TypeError, ValueError):
                pass

        dialog = Gtk.Dialog(title="Connect to Wi-Fi", transient_for=self.wifi_dialog, modal=True)
        self._apply_window_accessibility(dialog)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Connect", Gtk.ResponseType.ACCEPT)
        content = dialog.get_content_area()
        content.set_spacing(12)
        content.set_margin_top(20)
        content.set_margin_bottom(16)
        content.set_margin_start(20)
        content.set_margin_end(20)
        if network.security_type == "wpa-eap":
            label = Gtk.Label(
                label=f"Enter your enterprise credentials for {network.ssid}. "
                "A trusted CA certificate is required to validate the network server."
            )
        else:
            label = Gtk.Label(label=f"Enter the password for {network.ssid}.")
        label.set_xalign(0)
        label.set_wrap(True)
        content.append(label)
        entry = Gtk.PasswordEntry()
        entry.set_placeholder_text("Wi-Fi password")
        content.append(entry)
        identity_entry = None
        eap_mode = None
        ca_certificate_entry = None
        client_certificate_entry = None
        private_key_entry = None
        if network.security_type == "wpa-eap":
            (
                _fields,
                identity_entry,
                eap_mode,
                ca_certificate_entry,
                client_certificate_entry,
                private_key_entry,
                tls_fields,
            ) = self._build_enterprise_fields(content, dialog)

            def update_password_hint(dropdown: Gtk.DropDown, _pspec=None) -> None:
                is_tls = dropdown.get_selected() == 3
                entry.set_placeholder_text(
                    "Private-key passphrase (if required)" if is_tls else "Enterprise password"
                )
                tls_fields.set_visible(is_tls)

            eap_mode.connect("notify::selected", update_password_hint)
        dialog.connect(
            "response",
            self._wifi_password_response,
            network,
            entry,
            identity_entry,
            eap_mode,
            ca_certificate_entry,
            client_certificate_entry,
            private_key_entry,
        )
        dialog.present()
        (identity_entry or entry).grab_focus()

    def _wifi_password_response(
        self,
        dialog: Gtk.Dialog,
        response: int,
        network: WifiNetwork,
        entry: Gtk.PasswordEntry,
        identity_entry: Gtk.Entry | None,
        eap_mode: Gtk.DropDown | None,
        ca_certificate_entry: Gtk.Entry | None,
        client_certificate_entry: Gtk.Entry | None,
        private_key_entry: Gtk.Entry | None,
    ) -> None:
        password = entry.get_text()
        identity = identity_entry.get_text() if identity_entry is not None else ""
        ca_path = ca_certificate_entry.get_text() if ca_certificate_entry is not None else ""
        client_certificate_path = (
            client_certificate_entry.get_text() if client_certificate_entry is not None else ""
        )
        private_key_path = private_key_entry.get_text() if private_key_entry is not None else ""
        if network.security_type == "wpa-eap" and eap_mode is not None:
            eap_choices = [
                ("peap", "mschapv2"),
                ("ttls", "pap"),
                ("ttls", "mschapv2"),
                ("tls", ""),
            ]
            selected_eap = min(eap_mode.get_selected(), len(eap_choices) - 1)
            network = replace(
                network,
                eap_method=eap_choices[selected_eap][0],
                phase2_auth=eap_choices[selected_eap][1],
            )
        dialog.close()
        if response == Gtk.ResponseType.ACCEPT:
            self._connect_wifi(
                network,
                password,
                identity,
                ca_path,
                client_certificate_path,
                private_key_path,
            )

    def _connect_wifi(
        self,
        network: WifiNetwork,
        password: str,
        identity: str = "",
        ca_path: str = "",
        client_certificate_path: str = "",
        private_key_path: str = "",
    ) -> None:
        if self.network_manager is None or self.wifi_message is None:
            return
        self.wifi_message.set_text(f"Connecting to {network.ssid}…")
        try:
            self.network_manager.connect_async(
                network,
                password,
                self._wifi_connection_finished,
                identity,
                ca_path,
                client_certificate_path,
                private_key_path,
            )
        except (GLib.Error, NetworkError, RuntimeError, TypeError, ValueError) as exc:
            self.wifi_message.set_text(f"Could not connect: {exc}")

    def _wifi_connection_finished(self, error: str | None) -> None:
        if self.wifi_message is not None:
            self.wifi_message.set_text(
                f"Could not connect: {error}" if error else "Connection requested. Checking status…"
            )
        if error and self.error_label is not None:
            self.error_label.set_text(f"Could not connect to Wi-Fi: {error}")
        self._refresh_status()
        if self.wifi_dialog is not None:
            GLib.timeout_add_seconds(3, self._scan_wifi_after_connect)

    def _scan_wifi_after_connect(self) -> bool:
        if self.wifi_dialog is not None:
            self._scan_wifi(None)
        return GLib.SOURCE_REMOVE

    def _append_audio_row(self, parent: Gtk.Box) -> None:
        section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        section.add_css_class("status-row")

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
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

        mute_button = Gtk.Button(label="Mute")
        mute_button.add_css_class("small-button")
        mute_button.connect("clicked", self._toggle_mute)
        self.action_buttons["audio"] = mute_button
        row.append(mute_button)
        section.append(row)

        self.audio_scale = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, 0.0, 150.0, 1.0
        )
        self.audio_scale.set_draw_value(False)
        self.audio_scale.set_sensitive(False)
        self.audio_scale.set_tooltip_text("Set output volume from 0 to 150 percent")
        self.audio_handler_id = self.audio_scale.connect("value-changed", self._audio_changed)
        section.append(self.audio_scale)
        parent.append(section)

    def _audio_changed(self, scale: Gtk.Scale) -> None:
        percent = round(scale.get_value())
        audio_label = self.status_labels.get("audio")
        if audio_label is not None:
            audio_label.set_text(f"Setting {percent}%…")
        if self.audio_timer_id:
            GLib.source_remove(self.audio_timer_id)
        self.audio_timer_id = GLib.timeout_add(180, self._apply_audio_volume, percent)

    def _apply_audio_volume(self, percent: int) -> bool:
        self.audio_timer_id = 0
        self._run_action(lambda: self.services.set_volume(percent))
        return GLib.SOURCE_REMOVE

    def _append_microphone_row(self, parent: Gtk.Box) -> None:
        section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        section.add_css_class("status-row")

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        label = Gtk.Label(label="Microphone")
        label.set_xalign(0)
        label.set_hexpand(True)
        label.add_css_class("status-name")
        row.append(label)

        state = Gtk.Label(label="Checking…")
        state.set_xalign(1)
        state.add_css_class("muted")
        self.status_labels["microphone"] = state
        row.append(state)

        mute_button = Gtk.Button(label="Mute")
        mute_button.set_tooltip_text("Mute or unmute the default microphone")
        mute_button.add_css_class("small-button")
        mute_button.connect("clicked", self._toggle_microphone_mute)
        self.action_buttons["microphone"] = mute_button
        row.append(mute_button)
        section.append(row)

        self.microphone_scale = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, 0.0, 150.0, 1.0
        )
        self.microphone_scale.set_draw_value(False)
        self.microphone_scale.set_sensitive(False)
        self.microphone_scale.set_tooltip_text("Set default microphone input level")
        self.microphone_handler_id = self.microphone_scale.connect(
            "value-changed", self._microphone_changed
        )
        section.append(self.microphone_scale)
        parent.append(section)

    def _microphone_changed(self, scale: Gtk.Scale) -> None:
        percent = round(scale.get_value())
        microphone_label = self.status_labels.get("microphone")
        if microphone_label is not None:
            microphone_label.set_text(f"Setting {percent}%…")
        if self.microphone_timer_id:
            GLib.source_remove(self.microphone_timer_id)
        self.microphone_timer_id = GLib.timeout_add(
            180, self._apply_microphone_volume, percent
        )

    def _apply_microphone_volume(self, percent: int) -> bool:
        self.microphone_timer_id = 0
        self._run_action(lambda: self.services.set_microphone_volume(percent))
        return GLib.SOURCE_REMOVE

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
        self._apply_window_accessibility(dialog)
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

    def _toggle_mute(self, _button: Gtk.Button) -> None:
        self._run_action(self.services.toggle_mute)

    def _toggle_microphone_mute(self, _button: Gtk.Button) -> None:
        self._run_action(self.services.toggle_microphone_mute)

    def _refresh_status(self) -> bool:
        if self._refreshing:
            return True
        self._refreshing = True
        threading.Thread(target=self._collect_status, daemon=True, name="mist-status").start()
        return True

    def _collect_status(self) -> None:
        if self.network_manager is None:
            try:
                self.network_manager = NetworkManagerController()
            except (NetworkError, GLib.Error):
                pass

        snapshot: dict[str, object | None] = {}
        readers = {
            "wifi": self.services.wifi_enabled,
            "bluetooth": self.services.bluetooth_enabled,
            "battery": self.services.battery_status,
            "brightness": self.services.brightness_status,
            "audio": self.services.audio_status,
            "microphone": self.services.microphone_status,
            "notifications": self.services.notifications_do_not_disturb,
        }
        if self.network_manager is not None:
            readers["ethernet"] = self.network_manager.ethernet_status
            readers["wifi_connection"] = self.network_manager.wifi_connection_status
        for key, reader in readers.items():
            try:
                snapshot[key] = reader()
            except (ServiceUnavailable, NetworkError, GLib.Error, OSError, TypeError, ValueError) as exc:
                snapshot[key] = None
                snapshot[f"{key}_error"] = str(exc)
                if key in {"ethernet", "wifi_connection"} and isinstance(
                    exc, (NetworkError, GLib.Error)
                ):
                    self.network_manager = None
        GLib.idle_add(self._apply_status, snapshot)

    def _apply_status(self, snapshot: dict[str, object | None]) -> bool:
        self._snapshot = snapshot
        self._refreshing = False

        wifi = snapshot.get("wifi")
        wifi_connection = snapshot.get("wifi_connection")
        if wifi is True:
            wifi_status = wifi_connection if isinstance(wifi_connection, str) else "On"
        elif wifi is False:
            wifi_status = "Off"
        else:
            wifi_status = "Unavailable"
        self._set_status("wifi", wifi_status)
        self._set_button("wifi", "Turn off" if wifi is True else "Turn on", isinstance(wifi, bool))

        dnd_enabled = snapshot.get("notifications")
        if self.dnd_toggle is not None:
            if self.dnd_handler_id is not None:
                self.dnd_toggle.handler_block(self.dnd_handler_id)
            self.dnd_toggle.set_active(dnd_enabled is True)
            if self.dnd_handler_id is not None:
                self.dnd_toggle.handler_unblock(self.dnd_handler_id)
            self.dnd_toggle.set_sensitive(isinstance(dnd_enabled, bool) and not self._action_running)

        ethernet = snapshot.get("ethernet")
        if isinstance(ethernet, list):
            summary = " · ".join(f"{item.name}: {item.state}" for item in ethernet)
            self._set_status("ethernet", summary or "No adapter")
        elif snapshot.get("ethernet_error"):
            self._set_status("ethernet", "Unavailable")
        else:
            self._set_status("ethernet", "Unavailable")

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
            if self.low_battery_alert.should_notify(battery.percent, battery.state):
                notification = Gio.Notification.new("Battery low")
                notification.set_body(f"Battery is at {battery.percent}%. Connect a charger soon.")
                notification.set_priority(Gio.NotificationPriority.URGENT)
                self.send_notification("mist-low-battery", notification)
        elif snapshot.get("battery_error"):
            self._set_status("battery", "Unavailable")
        else:
            self._set_status("battery", "No battery")

        brightness = snapshot.get("brightness")
        if isinstance(brightness, BrightnessStatus):
            if self.brightness_label is not None:
                self.brightness_label.set_text(f"{brightness.percent}%")
            if self.brightness_scale is not None:
                if self.brightness_handler_id is not None:
                    self.brightness_scale.handler_block(self.brightness_handler_id)
                self.brightness_scale.set_value(float(brightness.percent))
                if self.brightness_handler_id is not None:
                    self.brightness_scale.handler_unblock(self.brightness_handler_id)
                self.brightness_scale.set_sensitive(not self._action_running)
        else:
            if self.brightness_label is not None:
                self.brightness_label.set_text("Unavailable")
            if self.brightness_scale is not None:
                self.brightness_scale.set_sensitive(False)

        audio = snapshot.get("audio")
        if isinstance(audio, AudioStatus):
            self._set_status("audio", f"{'Muted · ' if audio.muted else ''}{audio.percent}%")
            self._set_button("audio", "Unmute" if audio.muted else "Mute", True)
            if self.audio_scale is not None:
                if self.audio_handler_id is not None:
                    self.audio_scale.handler_block(self.audio_handler_id)
                self.audio_scale.set_value(float(audio.percent))
                if self.audio_handler_id is not None:
                    self.audio_scale.handler_unblock(self.audio_handler_id)
                self.audio_scale.set_sensitive(not self._action_running)
        else:
            self._set_status("audio", "Unavailable")
            self._set_button("audio", "Mute", False)
            if self.audio_scale is not None:
                self.audio_scale.set_sensitive(False)

        microphone = snapshot.get("microphone")
        if isinstance(microphone, AudioStatus):
            self._set_status(
                "microphone", f"{'Muted · ' if microphone.muted else ''}{microphone.percent}%"
            )
            self._set_button("microphone", "Unmute" if microphone.muted else "Mute", True)
            if self.microphone_scale is not None:
                if self.microphone_handler_id is not None:
                    self.microphone_scale.handler_block(self.microphone_handler_id)
                self.microphone_scale.set_value(float(microphone.percent))
                if self.microphone_handler_id is not None:
                    self.microphone_scale.handler_unblock(self.microphone_handler_id)
                self.microphone_scale.set_sensitive(not self._action_running)
        else:
            self._set_status("microphone", "Unavailable")
            self._set_button("microphone", "Mute", False)
            if self.microphone_scale is not None:
                self.microphone_scale.set_sensitive(False)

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

    def _run_action(self, operation, success_message: str = "") -> None:
        if self._action_running:
            return
        self._action_running = True
        for button in self.action_buttons.values():
            button.set_sensitive(False)
        if self.dnd_toggle is not None:
            self.dnd_toggle.set_sensitive(False)
        if self.brightness_scale is not None:
            self.brightness_scale.set_sensitive(False)
        if self.audio_scale is not None:
            self.audio_scale.set_sensitive(False)
        if self.microphone_scale is not None:
            self.microphone_scale.set_sensitive(False)

        def worker() -> None:
            error = ""
            try:
                operation()
            except (ServiceUnavailable, GLib.Error, OSError, ValueError) as exc:
                error = str(exc)
            GLib.idle_add(self._action_finished, error, success_message)

        threading.Thread(target=worker, daemon=True, name="mist-action").start()

    def _action_finished(self, error: str, success_message: str = "") -> bool:
        self._action_running = False
        if self.error_label is not None:
            if error:
                self.error_label.set_text(f"Could not change setting: {error}")
            elif success_message:
                self.error_label.set_text(success_message)
        self._refresh_status()
        return False

    def _update_clock(self) -> bool:
        if self.clock_label is not None:
            clock_format = "%a  %d %b   %H:%M" if self.clock_24_hour else "%a  %d %b   %I:%M %p"
            self.clock_label.set_text(datetime.now().astimezone().strftime(clock_format))
        return True


def main() -> int:
    app = MistShell()
    return app.run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
