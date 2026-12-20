# Mist desktop architecture

**Status:** Initial implementation plan, checked against current Debian documentation on 2026-12-20.

## Goal

Build a small, original desktop shell for Debian. Do not install or reskin a complete desktop environment. Do not bundle normal user apps. Keep hardware control in the correct system services and make Mist the small interface that users see.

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

1. **Shell foundation — started:** GTK4 panel, clock, and quick-controls panel exist. The project has not yet been run on a real Wayland session.
2. **Basic service controls — implemented, hardware test pending:** Wi-Fi and Bluetooth radio switches use system D-Bus APIs; battery state uses UPower; sound status and volume use WirePlumber's `wpctl` tool.
3. **Network use — not complete:** show nearby Wi-Fi networks, join secured and open networks, handle hidden networks, forget saved networks, and report connection errors. Secrets must never be placed in command-line arguments or logs.
4. **Bluetooth use — not complete:** scan, pair, confirm passkeys, connect, disconnect, and forget devices through BlueZ's supported agent and device APIs.
5. **Desktop session — not complete:** installable Wayland session, safe login screen, lock screen, logout, power actions, idle behavior, and recovery route.
6. **Desktop features — not complete:** app launcher, window/workspace controls, display management, touchpad/keyboard settings, notification daemon, accessibility, file chooser/portal behavior, and removable devices.
7. **Packaging and verification — not complete:** minimal package set, install/uninstall instructions, tests, and hardware tests against the actual PC and laptop.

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
- [Debian gtkgreet package](https://packages.debian.org/trixie/gtkgreet)
- [greetd usage guide](https://man.sr.ht/~kennylevinsen/greetd/)
- [NetworkManager D-Bus API](https://networkmanager.dev/docs/api/latest/)
- [BlueZ D-Bus documentation](https://github.com/bluez/bluez/tree/master/doc)
- [UPower reference manual](https://upower.freedesktop.org/docs/UPower.html)
