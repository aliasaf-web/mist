# Minimal Debian Desktop — Feature and Test Checklist

**Purpose:** Track every feature we agree the desktop needs, and test it on the target PC or laptop. This is a planning and testing document, not desktop code.

**Rule:** Do not mark an item complete because it is planned or because it works on a different computer. Mark it complete only after it has been tested on the target hardware. Add hardware-specific items before testing.

**Current-information rule:** Before choosing components or building anything, check current Debian documentation and the official documentation for each component. Confirm package names, supported hardware, installation steps, and known limits for the Debian release being installed. Do not rely on memory alone. Record the source links and the date checked below. Recheck them if the Debian release, hardware, or chosen components change.

## Research log

| Topic or decision | Official source and link | Debian release / version checked | Date checked | Notes |
|---|---|---|---|---|
| Debian release and installation guidance | [Debian Releases](https://www.debian.org/releases/); [Debian 13 release info](https://www.debian.org/releases/stable/) | Debian 13.8, trixie | 2026-12-20 | Debian's official releases page reports 13.8 as current stable. Recheck on install day. |
| Wayland compositor and session | [labwc upstream](https://github.com/labwc/labwc); [Debian labwc package](https://packages.debian.org/trixie/labwc); [Debian Wayland notes](https://wiki.debian.org/Wayland) | labwc 0.8.3-1 in trixie | 2026-12-20 | labwc is a compositor/window manager, not a full desktop; shell components must be supplied separately. |
| Active-workspace indicator | [labwc workspace implementation](https://github.com/labwc/labwc/blob/master/src/workspaces.c); [ext-workspace protocol](https://wayland.app/protocols/ext-workspace-v1) | labwc 0.8.3-1 in trixie; shell uses GTK4/PyGObject | 2026-12-20 | labwc exports `ext_workspace_manager_v1`, but Mist has no generated client protocol bindings or Wayland-client integration. A safe implementation needs a maintained client integration, not compositor-specific polling; defer the indicator rather than introduce an ad hoc native dependency into the Python prototype. |
| Login screen and session startup | [Debian greetd package](https://packages.debian.org/trixie/greetd); [greetd config manual](https://manpages.debian.org/trixie/greetd/greetd.5.en.html); [gtkgreet manual](https://manpages.debian.org/trixie/gtkgreet/gtkgreet.1.en.html); [labwc manual](https://manpages.debian.org/trixie/labwc/labwc.1.en.html); [PAM environment module manual](https://manpages.debian.org/trixie/libpam-modules/pam_env.conf.5.en.html) | greetd 0.10.3-4, gtkgreet 0.8-1, labwc 0.8.3-1 in trixie | 2026-12-20 | gtkgreet needs a compositor, which must end after login; labwc `--session` does that. A dedicated greetd PAM service sets Wayland session type before the standard greetd session stack. Mist uses Debian's `_greetd` account. Validate the exact PAM account/files and `loginctl show-session` result on a clean Trixie test machine before general use. |
| Shell panel technology | [Debian GTK4 layer-shell package](https://packages.debian.org/trixie/gtk4-layer-shell-examples) | GTK4 layer-shell 1.0.4-1 in trixie | 2026-12-20 | Package description says it supports GTK4 panels, notifications, and wallpaper clients; Python use is via GObject introspection. |
| Display settings | [Debian wdisplays package](https://packages.debian.org/trixie/x11/wdisplays); [labwc integration notes](https://labwc.github.io/integration.html) | wdisplays in trixie; labwc 0.8.3-1 | 2026-12-20 | Mist launches wdisplays for output layout. It relies on the wlr-output-management protocol; verify this works with the installed labwc build and actual GPU. |
| Brightness | [Debian brightnessctl package](https://packages.debian.org/trixie/brightnessctl); [brightness-udev package](https://packages.debian.org/trixie/brightness-udev); [brightnessctl upstream](https://github.com/Hummer12007/brightnessctl) | brightnessctl 0.5.1-3.1 in trixie | 2026-12-20 | Mist selects only the `backlight` class and limits user changes to 5–100%. The installer adds the user to `video` for Debian's udev rules; the change requires a new login. External monitors and devices without a backlight remain unsupported. |
| WPA3 personal | [NetworkManager wireless security settings](https://www.networkmanager.dev/docs/api/latest/settings-802-11-wireless-security.html); [libnm wireless security API](https://networkmanager.dev/docs/libnm/latest/NMSettingWirelessSecurity.html) | NetworkManager API docs checked | 2026-12-20 | SAE-only profiles use `key-mgmt=sae` and require PMF; transition APs advertising PSK and SAE use PSK for compatibility. Verify with real APs/adapters. |
| Wi-Fi enterprise authentication | [NetworkManager 802.1x settings](https://networkmanager.dev/docs/api/latest/settings-802-1x.html); [NMSetting8021x API](https://networkmanager.dev/docs/libnm/latest/NMSetting8021x.html) | NetworkManager API docs checked | 2026-12-20 | Mist offers PEAP/MSCHAPv2, TTLS/PAP or MSCHAPv2, and EAP-TLS with CA/client certificates and a private key; certificate fields have a native file chooser, while GTK portal behavior and actual RADIUS configurations/credential formats still need testing. |
| Saved Wi-Fi profiles | [libnm NMRemoteConnection API](https://networkmanager.dev/docs/libnm/latest/NMRemoteConnection.html) | Async deletion API checked | 2026-12-20 | Mist lists only profile name/SSID and removes a profile via `delete_async`; it never reads or displays saved secrets. Verify profile deletion and reconnect behavior with a live NetworkManager instance. |
| Wi-Fi and Ethernet | [Debian NetworkManager notes](https://wiki.debian.org/NetworkManager); [NetworkManager D-Bus API](https://networkmanager.dev/docs/api/latest/); [libnm client API](https://networkmanager.dev/docs/libnm/latest/NMClient.html); [libnm Wi-Fi device API](https://networkmanager.dev/docs/libnm/latest/NMDeviceWifi.html) | Debian trixie package set; upstream API docs checked | 2026-12-20 | NetworkManager provides D-Bus APIs; the shell uses libnm for Wi-Fi scans and activation. Scan-request completion precedes AP-cache updates, so the UI waits briefly before listing results. Test all signatures and behavior on Debian hardware. |
| Bluetooth | [BlueZ D-Bus API](https://github.com/bluez/bluez/tree/master/doc); [BlueZ Agent API](https://bluez.readthedocs.io/en/latest/agent-api/); [Debian Blueman package](https://packages.debian.org/trixie/blueman) | Debian trixie BlueZ and Blueman 2.4.4-1 | 2026-12-20 | Mist's Devices button delegates pairing and device management to Blueman; the Mist shell only controls the adapter radio. The manager launch and target hardware still need testing. |
| Battery and power | [UPower reference manual](https://upower.freedesktop.org/docs/UPower.html); [Power Profiles daemon docs](https://upower.pages.freedesktop.org/power-profiles-daemon/) | Current upstream docs checked | 2026-12-20 | Check actual support on each device; battery and power features vary by hardware. |
| Audio | [Debian WirePlumber package](https://packages.debian.org/trixie/wireplumber); [WirePlumber wpctl manual](https://pipewire.pages.freedesktop.org/wireplumber/man/wpctl.html); [Debian pavucontrol package](https://packages.debian.org/trixie/sound/pavucontrol) | WirePlumber 0.5.8-2 in trixie; pavucontrol in trixie | 2026-12-20 | Volume and mute use `wpctl`; Mist launches pavucontrol for device selection. Verify output/input switching and hot-plug on target hardware. |
| Notifications | [Freedesktop Desktop Notifications Specification](https://specifications.freedesktop.org/notification/latest-single/); [Debian Mako package](https://packages.debian.org/trixie/mako-notifier); [mako(5)](https://manpages.debian.org/trixie/mako-notifier/mako.5.en.html); [makoctl(1)](https://manpages.debian.org/trixie/mako-notifier/makoctl.1.en.html) | Debian trixie Mako 1.10 series | 2026-12-20 | Mist uses Mako's `do-not-disturb` mode, caps history at 100 items, and renders `makoctl history` output as plain text for compatibility with Mako 1.10. |
| Keyboard layouts and models | [labwc configuration manual](https://labwc.github.io/labwc-config.5.html); [labwc getting started](https://labwc.github.io/getting-started.html); [Debian xkb-data package](https://packages.debian.org/trixie/xkb-data) | labwc 0.8.3; xkb-data 2.42-1 in trixie | 2026-12-20 | Labwc reads XKB environment settings and reloads them on `--reconfigure`. Mist reads installed evdev layout/variant, option, and model lists, supports multiple layout/variant groups plus XKB group-switch options, and preserves other lines in the user's labwc environment file. The model selector saves its validated choice as `XKB_DEFAULT_MODEL`; it defaults to `pc105` unless the user selects another installed model. |
| Touchpad configuration | [labwc configuration manual](https://labwc.github.io/labwc-config.5.html) | labwc 0.8.3-1 in trixie | 2026-12-20 | The libinput touchpad category supports tap, natural scrolling, and disable-while-typing controls. Mist stores only explicit user overrides in the existing rc.xml and keeps hardware defaults for unset choices. Verify each setting against actual touchpad capabilities. |
| Screen reader | [Debian Orca package](https://packages.debian.org/trixie/orca); [Orca manual](https://manpages.debian.org/trixie/orca/orca.1.en.html) | Debian trixie Orca package and manual checked | 2026-12-20 | Mist includes an on-demand Orca launcher and `Super+Alt+S` shortcut; it deliberately does not auto-start speech. Test AT-SPI, speech, focus announcements, keyboard operation, and the greeter on the intended session. Orca is not a magnifier. |
| Graphics, firmware, and target hardware |  |  |  | Must be filled in after the actual computer models are known. |
| Security updates and recovery |  |  |  | Interactive APT update flow, read-only source-presence diagnostic, and recovery docs exist; verify current Debian security guidance, repository signatures/freshness, and the target update policy before sign-off. |

## Status key

- `[ ]` Not checked
- `[x]` Tested and working
- `[!]` Does not work or needs a decision
- `[N/A]` Not present on this device; record why

## Implementation progress (not hardware sign-off)

These entries show code progress only. They do not replace the tested checkboxes below.

| Feature | Code state | Tested on target PC/laptop |
|---|---|---|
| Wayland panel and clock | Implemented with persistent 12/24-hour format selection; graphical runtime test pending | Not tested |
| Search and launch installed apps | Implemented with app icons/descriptions, refresh-on-open, Super+Space shortcut with search focus, matching across display/name, generic name, description, executable, desktop categories, and keywords, empty/no-results states, and fallback/skip behavior for malformed desktop-entry metadata; search logic unit-tested; graphical runtime test pending | Not tested |
| Wi-Fi radio and connection state | Radio control uses NetworkManager D-Bus; quick panel shows current state and escaped active SSID via libnm; libnm client retries after unavailable startup/service errors | Not tested with live NetworkManager or hardware |
| Ethernet status | Quick panel lists wired interfaces and reports connected, connecting, unplugged, or not connected states via libnm | Not tested with live NetworkManager or hardware |
| Wi-Fi scan and connection | Basic libnm scan/list, visible open/WPA2/WPA3-personal and PEAP/TTLS/EAP-TLS enterprise activation, manual hidden-network joining, and listing/forgetting saved profiles; enterprise profiles require a CA certificate. Tests mock callbacks/profile construction; real libnm remains untested | Not tested; no GTK/libnm runtime or target device in this environment |
| Bluetooth controls | Radio toggle aggregates and updates all BlueZ adapters; Devices button opens Blueman for scan/pair/connect | Not tested; external manager and target hardware unverified |
| Battery reading and low warning | Battery status from UPower with non-finite readings rejected safely; one urgent session notification at or below 15% while discharging, re-armed after charging or recovery above 20% | Policy unit-tested; notification delivery and real battery transitions not tested |
| Brightness | Quick-panel slider uses brightnessctl with the `backlight` class; installer adds user to `video` for Debian's udev rules | Not tested; hardware permissions/control availability are unknown |
| Sound controls | Output volume and microphone input sliders (0–150%), mute controls, and live device status through `wpctl`; Sound button opens pavucontrol for device selection | Not tested; output/input devices unverified |
| Notifications and idle lock | Mako history viewer (100-item cap), Do Not Disturb toggle, session launcher, and idle lock present | Unit coverage for fixed makoctl commands/config; session integration not exercised |
| Workspaces and window controls | Installer adds four labwc workspaces and Super+1–4 / Super+Shift+1–4 shortcuts only when no user rc.xml exists; quick controls show the default shortcut list; no active-workspace indicator (client protocol integration deferred; see research log) | Not tested; labwc behavior unverified |
| Standard media/brightness and lock keys | Default labwc config maps XF86 volume, mute, mic-mute, and brightness keys, plus `Super+L` to lock; brightness helper clamps 5–100% | Not tested; key names and hardware response vary by device |
| Login/session configuration | Installer records rollback state; `mist-uninstall` restores saved greetd/PAM settings and the prior default target without purging shared packages; session stdout/stderr are captured in a private per-user state log, and Mist shell gets one bounded retry after an unexpected exit | Not tested on Debian; recovery/uninstall flow not exercised |
| System updates | Quick controls show an asynchronous cached APT status with a local-only Recheck action and offer a confirmed terminal flow for `sudo apt update && sudo apt upgrade`; `mist-doctor` reports the same simulated upgrade count and flags missing or over-seven-day-old indexes; no automatic installation, index refresh, or APT source changes | Not tested with authorized sudo or live Debian repositories; confirm the target security repository policy |
| Compatibility diagnostics | `mist-doctor` reports distro/session status, missing installed Mist launchers, optional desktop helpers, whether `sudo` is present and an APT security source appears configured, cached upgradeable packages with a stale-index warning, and kernel-visible network, battery, Bluetooth, backlight, audio, input, and DRM devices; JSON supported | Hardware checks tested against synthetic sysfs; APT simulation mocked; not a compatibility guarantee |
| Accessibility — text size, contrast, keyboard focus, and screen reader | Quick controls persist larger text/high contrast for Mist's shell and dialogs; Orca can be launched from controls or `Super+Alt+S`; keyboard focus is visible, app search receives focus on open, and Enter launches the first matching app | Search selection and preference logic tested; Orca, GTK rendering, and complete keyboard-only flow not tested |
| Display/input settings | Displays button opens wdisplays; keyboard controls list xkb-data layouts/variants, options, and models; touchpad controls offer device-default/on/off overrides for tap, natural scrolling, and disable-while-typing in labwc's libinput config | Logic and packaging unit-tested; live layout/model switching, touchpad capability, and external keyboard behavior not tested |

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
