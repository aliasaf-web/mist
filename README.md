# Mist

Mist is an early project for a small, custom Wayland desktop shell for Debian. It aims to provide a clean interface with only system features, not a bundle of everyday apps.

## Current state

Mist has an early Wayland shell, a GitHub install script, and session setup. The shell reads battery, brightness, output, and microphone status; changes display brightness, output volume with a 0–150% slider, output mute, and microphone input level/mute, and the default labwc configuration maps standard brightness/media keys, turns Wi-Fi and Bluetooth radios on or off through Debian system services, shows wired Ethernet link status and the active Wi-Fi network, scans for visible Wi-Fi networks, requests open, WPA/WPA2, WPA3 personal, and selected WPA-Enterprise connections, manages saved Wi-Fi profiles, and launches installed apps with their icons and descriptions, refreshes the list whenever it opens, and searches names, descriptions, executables, desktop categories, and keywords. Settings buttons open Debian's Blueman, wdisplays, and pavucontrol utilities for Bluetooth pairing, display layout, and audio-device selection; separate Input controls select one or more XKB keyboard layout/variant groups, keyboard model, and supported options for labwc (including layout-group switching), plus opt-in tap, natural-scroll, and disable-while-typing settings for libinput touchpads. The quick controls include persistent larger-text, high-contrast, and 12/24-hour clock options, an on-demand Orca screen-reader launcher (`Super+Alt+S`), a Do Not Disturb toggle, and a notification history viewer backed by Mako. Mako retains up to 100 history entries. The shell also sends a low-battery warning at 15% while discharging and avoids repeating it until charging or recovery above 20%. Larger text and high contrast apply to Mist's shell and dialogs. Neither changes other applications. Keyboard focus has a high-visibility outline, `Super+Space` opens the Apps launcher with focus in search, pressing Enter opens the first matching app, and `Super+L` locks the session. Quick controls include a discoverable list of Mist's default keyboard shortcuts and an asynchronous cached APT update summary with a safe Recheck action. The install script targets Debian 13 `trixie` and configures greetd for the Mist session.

Mist is **not yet a finished, fully tested desktop**. The Wi-Fi flow is early and has not been run against libnm or hardware here; less-common 802.1X methods, WEP networks, native Bluetooth controls, live touchpad behavior, and target-PC/laptop tests remain. Hidden Wi-Fi SSIDs can be entered manually for open, WPA/WPA2 personal, WPA3 personal, or PEAP/TTLS/EAP-TLS enterprise networks; enterprise setup requires the network's CA certificate, and EAP-TLS also needs a client certificate and private key. Bluetooth pairing, display layout, audio-device selection, and brightness controls use system utilities or hardware interfaces and are still untested here. The installer and greeter configuration need a test on a clean Debian 13 machine before they can be called safe for general use.

The project targets Debian stable and checks the current official documentation before choosing components. On 2026-12-20, Debian's release page reports Debian 13.8 (`trixie`) as current stable. Check again when installing.

## Project files

- `DESKTOP_FEATURE_CHECKLIST.md` — hardware feature and test checklist, with a research log.
- `docs/ARCHITECTURE.md` — current technical direction, progress, and known limits.
- `docs/INSTALL.md`, `docs/MAINTENANCE.md`, `install.sh`, and `uninstall.sh` — Debian 13 install, interactive package updates, recovery, and reversible uninstall; packages are intentionally retained during uninstall.
- `src/mist_shell/` — GTK4 Wayland shell and system-service adapters.
- `bin/mist-shell` — development launcher.
- `bin/mist-doctor` — read-only host, session, and hardware capability report; it does not prove a device works.
- `bin/mist-session` — session startup for Mist, notifications, idle locking, and a private per-user troubleshooting log.
- `packaging/` — Wayland session entry, labwc workspace shortcuts, greetd example, and PAM session environment.
- `debian/mist-runtime-packages.txt` — current minimal runtime package list.
- `tests/` — standard-library unit and packaging checks; no live system-service or hardware tests yet.

## Install

On a clean Debian 13 system, clone this repo and run the installer as root, giving it your normal user's name:

```sh
git clone https://github.com/aliasaf-web/mist.git
cd mist
sudo ./install.sh YOUR_USER_NAME
```

Then restart to enter the Mist login screen. Read `docs/INSTALL.md` first for what the installer changes and how to recover if the graphical login fails.

Before any system installation, run the read-only compatibility report from a Debian live session or the current system:

```sh
./bin/mist-doctor
./bin/mist-doctor --json
```

It reports kernel-visible hardware, missing helper commands, whether an active APT security source appears configured, and a read-only simulation of upgradeable packages from the local APT cache. The update estimate warns if cached Release metadata is missing or older than seven days; it never refreshes package indexes or installs updates. An `ABSENT` optional device is not a failure for machines that do not have that device; a `PRESENT` result is not proof that its driver or controls work. Mist's goal is broad Debian 13 compatibility with graceful fallback for hardware-specific features, not a guarantee for every computer ever made.

For development, run the unit tests with Python's standard library:

```sh
python3 -m unittest discover -s tests -v
```

The network tests stub GI and do not exercise NetworkManager or a real Wi-Fi adapter. To run the shell, use an existing compatible Wayland session with the required Debian packages installed:

```sh
./bin/mist-shell
```

The installer changes system packages and login startup. It only supports Debian 13 `trixie` for now.
