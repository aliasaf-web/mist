# Mist desktop architecture

**Status:** Initial implementation plan, checked against current Debian documentation on 2026-12-20.

## Goal and compatibility contract

Build a small, original desktop shell for Debian. Do not install or reskin a complete desktop environment. Do not bundle normal user apps. Keep hardware control in the correct system services and make Mist the small interface that users see.

The compatibility goal is broad support for computers that Debian 13 can boot with a functioning Wayland graphics stack. Core login and shell behavior must not assume a laptop-only feature: missing battery, Bluetooth, backlight, or audio hardware should be reported as unavailable rather than crashing. Device-specific controls can only be marked working after interaction tests on representative hardware; no software can promise support for every PC, GPU, firmware, or peripheral. `bin/mist-doctor` provides a read-only inventory to help identify capabilities on a live system, not a compatibility guarantee.

## Current platform facts

- Debian's official release page reports Debian 13.8 (`trixie`) as current stable on 2026-12-20. Check again on the actual install date.
- Debian packages `labwc` as a Wayland window-stacking compositor. It is deliberately not a complete desktop; panels and other shell parts are separate.
- Debian packages GTK4 Layer Shell. Its stated purpose includes panels, notifications, and wallpaper clients. It works only with Wayland compositors that support the layer-shell protocol. labwc is the candidate compositor, but this must be tested on the target devices.
- Debian packages `greetd` and `gtkgreet`. `gtkgreet` is a GTK login interface that runs under a Wayland compositor. Mist has an example greetd config, but it must be tested from a text console before enabling the login service.
- NetworkManager exposes a D-Bus API for network state and control. Use it rather than changing network devices directly.
- BlueZ exposes Bluetooth device management over D-Bus. UPower exposes battery and power information over D-Bus.

## Initial technical direction

- **Window compositor:** labwc from Debian stable. Use it only for window placement and Wayland protocol support; do not use its appearance as the finished desktop design.
- **Custom interface:** GTK4 with GTK4 Layer Shell for the panel and system controls. Use Debian's Python GObject bindings for an early prototype; avoid pip-installed system packages.
- **Login:** greetd with a supported Wayland greeter/session setup. Do not implement password authentication inside Mist.
- **Hardware services:** Debian system services such as NetworkManager, BlueZ, UPower, and the audio stack. Mist must call supported APIs and show errors clearly; it must not replace kernel drivers or system daemons.
- **No default app suite:** include only the shell and the small utilities required to start and maintain the system. Add user apps only by explicit agreement.

## Build order and status

1. **Shell foundation — started:** GTK4 panel, clock with persisted 12/24-hour format selection, and quick-controls panel exist. The project has not yet been run on a real Wayland session.
2. **Basic service controls — implemented, hardware test pending:** Wi-Fi and Bluetooth radio switches use system D-Bus APIs; wired interface state and Wi-Fi profiles use libnm; battery state uses UPower, with a rate-limited low-charge notification; output and microphone mute/status plus input/output volume sliders capped at 150% use WirePlumber's `wpctl` tool.
3. **Network use — partly implemented:** scan and show visible Wi-Fi networks; connect to open, WPA/WPA2 personal, and WPA3-SAE personal networks through libnm; manually join hidden versions of those networks. WPA3 transition APs use the PSK profile when available. The quick panel reports connection state and the escaped active SSID; it retries libnm initialization after a transient startup/service failure; the UI can reconnect to a matching saved profile without re-entering its secret, and list/forget saved profiles without displaying secrets. PEAP/MSCHAPv2, TTLS/PAP or MSCHAPv2, and EAP-TLS enterprise modes are supported with mandatory CA-certificate validation; other enterprise methods, WEP, and target-device testing remain. Unit tests cover list classification, mocked scan callback/signature, WPA2/WPA3, PEAP and EAP-TLS enterprise profile construction, saved-profile reuse/deletion, and hidden network profiles; the actual libnm flow has not run here.
4. **Bluetooth use — partly delegated:** the shell controls the radio through BlueZ and opens Debian's Blueman utility for scan/pair/connect/remove operations. Mist does not implement its own BlueZ pairing agent or device list; test the utility integration and pairing on target hardware.
5. **Desktop session — started:** installer, Wayland session entry, greetd example, lock, logout, and power actions exist. The session launcher retries Mist once after an unexpected nonzero shell exit, then stops rather than entering a crash loop. Test login and recovery on a clean Debian machine before general use.
6. **Desktop features — partly delegated:** app launcher (Super+Space opens it with search focus; it searches application names, descriptions, executable names, desktop categories, and keywords while isolating malformed desktop-entry metadata), compositor/workspaces, notification daemon, Do Not Disturb mode, bounded notification history viewer, brightness slider, and basic controls exist. Installer membership in Debian's `video` group supports brightness-udev permissions after relogin. The default labwc config maps standard XF86 volume/mute/mic-mute and brightness keys; brightness hotkeys use a helper clamped to 5–100%. Mist launches wdisplays and pavucontrol for display and audio settings and can choose one or more XKB layout/variant groups, keyboard model, and options by updating the user's labwc environment and requesting reconfiguration; multiple groups can be switched using an installed XKB group-switch option. Touchpad controls write only explicitly selected tap, natural-scroll, and disable-while-typing values into the existing labwc XML configuration; unset values retain device defaults. It does not show the active workspace, provide magnification or removable-device management, or configure and verify general desktop portal behavior; enterprise Wi-Fi certificate fields do use a native GTK file chooser. Labwc exports the `ext_workspace_manager_v1` protocol, but the GTK4/PyGObject shell currently has no generated client bindings or Wayland-client integration; avoid compositor-specific polling and revisit the indicator with a maintained client integration. Mist provides persisted larger-text and high-contrast toggles for its shell, an on-demand Orca launcher, visible keyboard-focus outlines, and automatic focus in app search, but not a complete accessibility suite or a tested keyboard-only flow.
7. **Packaging and verification — started:** a Debian 13 installer with tracked rollback state, an uninstaller that restores saved system settings while retaining packages, an interactive APT update terminal (with administrator authorization and package confirmation), a read-only `apt-get -s upgrade` status probe using cached package lists (stale or missing indexes are reported as uncertain) shown asynchronously in the quick panel and `mist-doctor`, with a local-only recheck control, a runtime package list, private session diagnostics log, recovery guide, and broad unit tests exist. Automatic update policy, current security-repository research, installer integration, and target-hardware tests remain.

Do not call Mist complete until every applicable item in `DESKTOP_FEATURE_CHECKLIST.md` has passed on the target hardware. The current sandbox has no GTK Python bindings and no target hardware, so it cannot validate the graphical session or device controls.

## Important limits

- A shell cannot guarantee support for every laptop or PC. Graphics, Wi-Fi, Bluetooth, audio, sleep, fingerprint readers, and special keys depend on the device, kernel, firmware, and Debian packages.
- The first prototype is not a finished desktop and must not be used as the only login or recovery path.
- Never display fake hardware status. Until a real service is connected, show that the control is not available yet.
- Re-check package names, supported versions, security guidance, and upstream APIs before each later implementation stage and record the checked date in the feature checklist.

## Sources checked

- [Debian releases](https://www.debian.org/releases/)
- [Debian 13 stable release information](https://www.debian.org/releases/stable/)
- [Debian labwc package](https://packages.debian.org/trixie/labwc)
- [labwc upstream project](https://github.com/labwc/labwc)
- [Debian Wayland notes](https://wiki.debian.org/Wayland)
- [Debian GTK4 Layer Shell package](https://packages.debian.org/trixie/gtk4-layer-shell-examples)
- [GTK4 Layer Shell upstream documentation](https://wmww.github.io/gtk4-layer-shell/gtk4-layer-shell-GTK4-Layer-Shell.html)
- [Debian greetd package](https://packages.debian.org/trixie/greetd)
- [Debian greetd configuration manual](https://manpages.debian.org/trixie/greetd/greetd.5.en.html)
- [Debian gtkgreet package](https://packages.debian.org/trixie/gtkgreet)
- [Debian gtkgreet manual](https://manpages.debian.org/trixie/gtkgreet/gtkgreet.1.en.html)
- [Debian labwc manual](https://manpages.debian.org/trixie/labwc/labwc.1.en.html)
- [Debian PAM environment manual](https://manpages.debian.org/trixie/libpam-modules/pam_env.conf.5.en.html)
- [greetd usage guide](https://man.sr.ht/~kennylevinsen/greetd/)
- [NetworkManager D-Bus API](https://networkmanager.dev/docs/api/latest/)
- [BlueZ D-Bus documentation](https://github.com/bluez/bluez/tree/master/doc)
- [UPower reference manual](https://upower.freedesktop.org/docs/UPower.html)
