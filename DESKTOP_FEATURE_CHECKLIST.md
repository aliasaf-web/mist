# Minimal Debian Desktop — Feature and Test Checklist

**Purpose:** Track every feature we agree the desktop needs, and test it on the target PC or laptop. This is a planning and testing document, not desktop code.

**Rule:** Do not mark an item complete because it is planned or because it works on a different computer. Mark it complete only after it has been tested on the target hardware. Add hardware-specific items before testing.

**Current-information rule:** Before choosing components or building anything, check current Debian documentation and the official documentation for each component. Confirm package names, supported hardware, installation steps, and known limits for the Debian release being installed. Do not rely on memory alone. Record the source links and the date checked below. Recheck them if the Debian release, hardware, or chosen components change.

## Research log

| Topic or decision | Official source and link | Debian release / version checked | Date checked | Notes |
|---|---|---|---|---|
| Debian release and installation guidance | [Debian Releases](https://www.debian.org/releases/); [Debian 13 release info](https://www.debian.org/releases/stable/) | Debian 13.8, trixie | 2026-12-20 | Debian's official releases page reports 13.8 as current stable. Recheck on install day. |
| Wayland compositor and session | [labwc upstream](https://github.com/labwc/labwc); [Debian labwc package](https://packages.debian.org/trixie/labwc); [Debian Wayland notes](https://wiki.debian.org/Wayland) | labwc 0.8.3-1 in trixie | 2026-12-20 | labwc is a compositor/window manager, not a full desktop; shell components must be supplied separately. |
| Login screen and session startup | [Debian greetd package](https://packages.debian.org/trixie/greetd); [Debian gtkgreet package](https://packages.debian.org/trixie/gtkgreet) | greetd 0.10.3-4 and gtkgreet 0.8-1 in trixie | 2026-12-20 | gtkgreet needs a Wayland compositor; a test config exists but must be tested from a TTY before enabling greetd. |
| Shell panel technology | [Debian GTK4 layer-shell package](https://packages.debian.org/trixie/gtk4-layer-shell-examples) | GTK4 layer-shell 1.0.4-1 in trixie | 2026-12-20 | Package description says it supports GTK4 panels, notifications, and wallpaper clients; Python use is via GObject introspection. |
| Wi-Fi and Ethernet | [Debian NetworkManager notes](https://wiki.debian.org/NetworkManager); [NetworkManager D-Bus API](https://networkmanager.dev/docs/api/latest/) | Debian trixie package set; upstream API docs checked | 2026-12-20 | NetworkManager provides a D-Bus API; GUI frontend is separate. Use the system service, not direct device configuration. |
| Bluetooth | [BlueZ D-Bus API](https://github.com/bluez/bluez/tree/master/doc); [BlueZ bluetoothctl docs](https://github.com/bluez/bluez/blob/master/doc/bluetoothctl.rst) | Debian trixie BlueZ package; current upstream docs checked | 2026-12-20 | Pairing requires an agent and user confirmation; radio toggle alone is not full Bluetooth support. |
| Battery and power | [UPower reference manual](https://upower.freedesktop.org/docs/UPower.html); [Power Profiles daemon docs](https://upower.pages.freedesktop.org/power-profiles-daemon/) | Current upstream docs checked | 2026-12-20 | Check actual support on each device; battery and power features vary by hardware. |
| Audio | [Debian WirePlumber package](https://packages.debian.org/trixie/wireplumber); [WirePlumber wpctl manual](https://pipewire.pages.freedesktop.org/wireplumber/man/wpctl.html) | WirePlumber 0.5.8-2 in trixie; upstream manual 0.5.19 | 2026-12-20 | Volume and mute use `wpctl`; verify output/input switching and hot-plug on target hardware. |
| Notifications | [Freedesktop Desktop Notifications Specification](https://specifications.freedesktop.org/notification/latest-single/); [Debian labwc package](https://packages.debian.org/trixie/labwc) | Current specification and Debian package notes checked | 2026-12-20 | Mako is a small notification daemon suggested by Debian's labwc package; test notification actions and persistence. |
| Graphics, firmware, and target hardware |  |  |  | Must be filled in after the actual computer models are known. |
| Security updates and recovery |  |  |  | Research before implementation and installation. |

## Status key

- `[ ]` Not checked
- `[x]` Tested and working
- `[!]` Does not work or needs a decision
- `[N/A]` Not present on this device; record why

## Implementation progress (not hardware sign-off)

These entries show code progress only. They do not replace the tested checkboxes below.

| Feature | Code state | Tested on target PC/laptop |
|---|---|---|
| Wayland panel and clock | Implemented; graphical runtime test pending | Not tested |
| Search and launch installed apps | Implemented; graphical runtime test pending | Not tested |
| Wi-Fi radio on/off | Implemented through NetworkManager D-Bus | Not tested; joining networks is not implemented yet |
| Bluetooth radio on/off | Implemented through BlueZ D-Bus | Not tested; scan/pair/connect is not implemented yet |
| Battery reading | Implemented through UPower | Not tested |
| Volume and mute | Implemented through WirePlumber `wpctl` | Not tested; device/input selection is not implemented yet |
| Notifications and idle lock | Session launcher/config started | Not tested; install/session wiring remains |
| Login, display/input settings, hardware validation | Not implemented | Not tested |

## 1. Target hardware record

Fill this in before choosing or testing desktop components.

- Computer make and model: ______________________________
- PC, laptop, or both: ______________________________
- Processor and graphics: ______________________________
- Wi-Fi and Bluetooth hardware: ______________________________
- Touchscreen, stylus, or other input hardware: ______________________________
- Screens, dock, and display connections: ______________________________
- Audio hardware: ______________________________
- Other built-in hardware: ______________________________
- Debian version and kernel: ______________________________
- Firmware features or restrictions (UEFI, Secure Boot, etc.): ______________________________

## 2. Install, boot, and sign-in

- [ ] Debian installs and boots reliably from a cold start.
- [ ] The graphical login screen appears at the right screen size.
- [ ] User can sign in with a password.
- [ ] Wrong passwords are rejected without exposing private information.
- [ ] User can lock and unlock the screen.
- [ ] User can log out, restart, and shut down.
- [ ] System asks for permission before sensitive system changes.
- [ ] Screen locks after the agreed idle time.
- [ ] Recovery is possible if the desktop session fails to start.

## 3. Desktop and windows

- [ ] Desktop starts without unrelated bundled apps or unwanted shortcuts.
- [ ] User can open, focus, move, resize, minimize, maximize, and close windows.
- [ ] User can switch between open windows using mouse and keyboard.
- [ ] Workspaces can be used, changed, and understood.
- [ ] Keyboard shortcuts are discoverable and do not conflict with essential system keys.
- [ ] A basic app launcher is available, if included in the agreed design.
- [ ] Menus, panels, and system controls remain readable at the target display scale.
- [ ] Desktop remains usable when an app freezes or closes unexpectedly.

## 4. Keyboard, mouse, touchpad, and other input

- [ ] Built-in keyboard works, including the correct keyboard layout and language.
- [ ] External USB and Bluetooth keyboards work.
- [ ] Function keys work where fitted: brightness, volume, mute, keyboard light, and airplane mode.
- [ ] Mouse movement, left/right click, wheel, and extra buttons work where fitted.
- [ ] Touchpad movement, left/right click, and two-finger scrolling work.
- [ ] Touchpad tap-to-click works according to the agreed setting.
- [ ] Touchpad palm rejection works while typing.
- [ ] Touchpad gestures work where supported and can be turned off if unwanted.
- [ ] Touchpad can be disabled when an external mouse is connected, if desired.
- [ ] Touchscreen input works where fitted, including correct screen rotation.
- [ ] Stylus or pen input works where fitted.
- [ ] On-screen keyboard is available if needed for accessibility or touch use.

## 5. Screens and graphics

- [ ] Built-in and external screens show the correct resolution and refresh rate.
- [ ] Text and controls have readable size at normal and changed scaling.
- [ ] Multiple screens can be arranged and set as primary or secondary.
- [ ] Closing and reopening a laptop lid does not leave screens in a broken state.
- [ ] Connecting and disconnecting a monitor or dock works without logging out.
- [ ] Screen rotation works where supported.
- [ ] Brightness controls work for built-in screens; external screen controls are checked if required.
- [ ] Graphics acceleration works and video does not show tearing or visual corruption.
- [ ] Screen blanking and wake-up work correctly.
- [ ] Night light or similar color adjustment is included only if wanted and supported.

## 6. Network and wireless

- [ ] Wired Ethernet connects and shows its status.
- [ ] Wi-Fi can be turned on and off.
- [ ] Available Wi-Fi networks are shown clearly.
- [ ] User can connect to and forget a password-protected network.
- [ ] Wi-Fi reconnects after reboot and after waking from sleep.
- [ ] Airplane mode works where the hardware provides it.
- [ ] Captive-portal networks (for example, hotel or guest Wi-Fi) can be used.
- [ ] VPN support is included if needed; otherwise its status is recorded as not required.
- [ ] Network changes do not expose saved passwords to other users.

## 7. Bluetooth and connected devices

- [ ] Bluetooth can be turned on and off.
- [ ] User can pair, connect, disconnect, and remove a Bluetooth device.
- [ ] Bluetooth keyboard, mouse, headset, and other required devices reconnect after sleep or reboot.
- [ ] Device status is clear when pairing fails or a device disconnects.
- [ ] USB devices are detected when plugged in and removed safely.
- [ ] USB storage can be opened and safely ejected.
- [ ] SD or memory-card readers work where fitted.
- [ ] Camera, phone, dock, and other required devices work; list device-specific tests below.
- [ ] Printer or scanner support is tested if required.

## 8. Sound, microphone, and camera

- [ ] Built-in speakers play sound at a clear level.
- [ ] Headphone and headset jacks work where fitted.
- [ ] USB and Bluetooth sound devices can be selected and disconnected.
- [ ] Microphone input works and the correct input device can be selected.
- [ ] Volume, mute, and microphone mute controls work, including keyboard keys where fitted.
- [ ] Sound device changes are reflected in the desktop controls.
- [ ] Webcam works where fitted and its privacy switch or shutter is respected.
- [ ] Camera and microphone are not active without an app using them; any activity indication is clear.

## 9. Laptop power and thermal behavior

- [ ] Battery level, charging state, and power source are shown accurately.
- [ ] Low-battery warning appears in time to act.
- [ ] Screen brightness keys work and brightness survives sleep and reboot as expected.
- [ ] Power-saving behavior is sensible on battery and on AC power.
- [ ] Closing the lid follows the agreed behavior.
- [ ] Suspend and resume work repeatedly, including Wi-Fi, Bluetooth, sound, and screens after wake.
- [ ] Hibernate works if supported and enabled; otherwise record why it is unavailable.
- [ ] Critical battery behavior is safe and does not lose user data.
- [ ] Fans and thermal controls behave normally under light and heavy use.
- [ ] Desktop PCs can suspend, resume, and shut down correctly where those features are used.

## 10. Notifications and system controls

- [ ] Notifications appear for important system events and can be dismissed.
- [ ] Notification history is available if included in the agreed design.
- [ ] Do Not Disturb or quiet mode works if included.
- [ ] Wi-Fi, Bluetooth, sound, brightness, battery, and power controls are easy to find.
- [ ] Controls show their real state and do not claim a change succeeded when it failed.
- [ ] Time, date, time zone, and clock format are correct.
- [ ] Language, keyboard layout, and regional formats can be set.

## 11. Security, privacy, and accessibility

- [ ] Screen lock protects the session after manual lock and idle timeout.
- [ ] Another user cannot access the locked session without signing in.
- [ ] Privileged actions require clear authorization.
- [ ] User files and saved network credentials have appropriate permissions.
- [ ] Accessibility settings support larger text and keyboard-only navigation.
- [ ] High contrast, screen reader, magnification, and other needed tools are tested.
- [ ] Accessibility features can be reached at login if required.
- [ ] Privacy indicators or controls are clear for camera and microphone use.

## 12. Updates, reliability, and maintenance

- [ ] Debian security updates can be installed safely.
- [ ] User can tell when updates need attention.
- [ ] Updates do not silently add unwanted desktop apps.
- [ ] Desktop and hardware services start after reboot without manual repair.
- [ ] System logs can be checked when a device or feature fails.
- [ ] Important settings survive reboot and updates.
- [ ] A usable fallback or recovery path is documented.
- [ ] No required feature depends on an undocumented manual command.

## 13. Features to decide separately

Do not add these automatically. Decide whether each is needed for the target computers.

- [ ] File manager and removable-drive browsing
- [ ] Screenshot and screen recording tools
- [ ] Clipboard history
- [ ] VPN controls
- [ ] Printer and scanner setup
- [ ] Fingerprint reader or smart-card sign-in
- [ ] Mobile broadband, SIM, or eSIM support
- [ ] NFC, GPS, or other special hardware
- [ ] Accessibility features beyond the baseline above

## 14. Hardware-specific additions

Add one line for every feature or device found during the hardware record. Do not assume that a feature is covered just because a similar item above is checked.

- [ ] Device or feature: ____________________ Test: ____________________ Result: __________
- [ ] Device or feature: ____________________ Test: ____________________ Result: __________
- [ ] Device or feature: ____________________ Test: ____________________ Result: __________
- [ ] Device or feature: ____________________ Test: ____________________ Result: __________
- [ ] Device or feature: ____________________ Test: ____________________ Result: __________

## 15. Final sign-off

- [ ] Every applicable item is tested on the target PC.
- [ ] Every applicable item is tested on the target laptop.
- [ ] Every `[!]` item has a fix or an accepted limitation recorded.
- [ ] Every `[N/A]` item has a reason recorded.
- [ ] No unwanted apps or desktop features were added without agreement.
- [ ] Final test date and hardware used are recorded: ______________________________
