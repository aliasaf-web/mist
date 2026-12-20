# Mist

Mist is an early project for a small, custom Wayland desktop shell for Debian. It aims to provide a clean interface with only system features, not a bundle of everyday apps.

## Current state

The first implementation is an **early shell, not a finished desktop**. It draws a Wayland panel and quick-controls panel. It reads battery and sound status, changes volume and mute, and turns Wi-Fi and Bluetooth radios on or off through Debian system services. It does not yet connect to new Wi-Fi networks, pair Bluetooth devices, provide a login screen, lock screen, notification service, app launcher, or device-specific display and input settings. Those features must be implemented and tested before Mist can be called fully working.

The project targets Debian stable and checks the current official documentation before choosing components. On 2026-12-20, Debian's release page reports Debian 13.8 (`trixie`) as current stable. Check again when installing.

## Project files

- `DESKTOP_FEATURE_CHECKLIST.md` — hardware feature and test checklist, with a research log.
- `docs/ARCHITECTURE.md` — current technical direction, progress, and known limits.
- `src/mist_shell/` — GTK4 Wayland shell and system-service adapters.
- `bin/mist-shell` — development launcher.
- `bin/mist-session` — session startup for Mist, notifications, and idle locking.
- `packaging/` — Wayland session entry and an untested greetd configuration example.
- `debian/mist-runtime-packages.txt` — current minimal runtime package list.

## Prototype requirements

The prototype needs Debian packages for Python's GObject bindings, GTK 4, GTK4 Layer Shell introspection, and the GTK4 Layer Shell runtime. A real desktop session also needs a Wayland compositor that supports layer shell, such as labwc. See `docs/ARCHITECTURE.md` for the sources checked and current version notes.

Run the prototype from the repository root inside a compatible Wayland session:

```sh
./bin/mist-shell
```

This does not install or configure a login manager, compositor, or system services.
