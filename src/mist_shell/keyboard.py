"""Safe per-user keyboard layout configuration for labwc."""

from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path


class KeyboardLayoutError(RuntimeError):
    """The keyboard layout could not be read or saved safely."""


@dataclass(frozen=True)
class KeyboardLayout:
    code: str
    name: str


_LAYOUT_LINE = re.compile(r"^\s*([a-zA-Z0-9_+-]+)\s+(.+?)\s*$")
_ASSIGNMENT = re.compile(r"^\s*XKB_DEFAULT_LAYOUT\s*=")


def available_layouts(rules_file: Path = Path("/usr/share/X11/xkb/rules/evdev.lst")) -> list[KeyboardLayout]:
    """Parse layout names from xkeyboard-config's installed rules list."""
    layouts: list[KeyboardLayout] = []
    in_layouts = False
    try:
        for line in rules_file.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped == "! layout":
                in_layouts = True
                continue
            if stripped.startswith("!"):
                if in_layouts:
                    break
                continue
            if not in_layouts or not stripped:
                continue
            match = _LAYOUT_LINE.match(line)
            if match:
                layouts.append(KeyboardLayout(match.group(1), match.group(2)))
    except (OSError, UnicodeError) as exc:
        raise KeyboardLayoutError(f"Could not read installed keyboard layouts: {exc}") from exc
    if not layouts:
        raise KeyboardLayoutError("No keyboard layouts were found in xkeyboard-config")
    return layouts


def _config_home(config_home: Path | None = None) -> Path:
    if config_home is not None:
        return Path(config_home)
    configured = os.environ.get("XDG_CONFIG_HOME")
    return Path(configured) if configured else Path.home() / ".config"


def current_layout(config_home: Path | None = None) -> str:
    """Return the last explicitly configured layout, defaulting to US."""
    environment_file = _config_home(config_home) / "labwc" / "environment"
    try:
        lines = environment_file.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return "us"
    except (OSError, UnicodeError) as exc:
        raise KeyboardLayoutError(f"Could not read labwc environment settings: {exc}") from exc
    current = "us"
    for line in lines:
        if _ASSIGNMENT.match(line):
            current = line.split("=", 1)[1].strip()
    return current.split(",", 1)[0]


def save_layout(
    layout: str,
    config_home: Path | None = None,
    rules_file: Path = Path("/usr/share/X11/xkb/rules/evdev.lst"),
) -> None:
    """Persist one known layout while preserving other labwc environment entries."""
    layouts = available_layouts(rules_file)
    if not isinstance(layout, str) or layout not in {item.code for item in layouts}:
        raise ValueError("Choose a keyboard layout from the installed list")

    labwc_directory = _config_home(config_home) / "labwc"
    environment_file = labwc_directory / "environment"
    if environment_file.is_symlink():
        raise KeyboardLayoutError("Refusing to replace a symlinked labwc environment file")

    try:
        labwc_directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            original = environment_file.read_text(encoding="utf-8")
        except FileNotFoundError:
            original = ""
        lines = original.splitlines()
        matched = False
        updated: list[str] = []
        for line in lines:
            if _ASSIGNMENT.match(line):
                if not matched:
                    updated.append(f"XKB_DEFAULT_LAYOUT={layout}")
                    matched = True
            else:
                updated.append(line)
        if not matched:
            if updated and updated[-1].strip():
                updated.append("")
            updated.append(f"XKB_DEFAULT_LAYOUT={layout}")
        content = "\n".join(updated) + "\n"

        descriptor, temporary_path = tempfile.mkstemp(prefix=".mist-environment-", dir=labwc_directory)
        try:
            os.fchmod(descriptor, 0o600)
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary_path, environment_file)
        except Exception:
            try:
                os.close(descriptor)
            except OSError:
                pass
            try:
                os.unlink(temporary_path)
            except OSError:
                pass
            raise
    except (OSError, UnicodeError, TypeError, ValueError) as exc:
        if isinstance(exc, ValueError):
            raise
        raise KeyboardLayoutError(f"Could not save keyboard layout: {exc}") from exc
