"""Safe per-user keyboard layout and variant configuration for labwc."""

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
    variant: str = ""


_LAYOUT_LINE = re.compile(r"^\s*([a-zA-Z0-9_+-]+)\s+(.+?)\s*$")
_VARIANT_LINE = re.compile(r"^\s*([a-zA-Z0-9_+-]+)\s+([a-zA-Z0-9_+-]+):\s+(.+?)\s*$")
_ASSIGNMENT = re.compile(r"^\s*(XKB_DEFAULT_LAYOUT|XKB_DEFAULT_VARIANT)\s*=")
_RULES_FILE = Path("/usr/share/X11/xkb/rules/evdev.lst")


def available_layout_choices(rules_file: Path = _RULES_FILE) -> list[KeyboardLayout]:
    """Parse installed base layouts and their supported variants."""
    layouts: list[KeyboardLayout] = []
    variants: list[KeyboardLayout] = []
    section = ""
    try:
        lines = rules_file.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as exc:
        raise KeyboardLayoutError(f"Could not read installed keyboard layouts: {exc}") from exc

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("!"):
            section = stripped[1:].strip()
            continue
        if not stripped:
            continue
        if section == "layout":
            match = _LAYOUT_LINE.match(line)
            if match:
                layouts.append(KeyboardLayout(match.group(1), match.group(2)))
        elif section == "variant":
            match = _VARIANT_LINE.match(line)
            if match:
                variant, layout, name = match.groups()
                variants.append(KeyboardLayout(layout, name, variant))

    if not layouts:
        raise KeyboardLayoutError("No keyboard layouts were found in xkeyboard-config")
    return layouts + variants


def available_layouts(rules_file: Path = _RULES_FILE) -> list[KeyboardLayout]:
    """Return just the base layout choices from xkeyboard-config."""
    return [choice for choice in available_layout_choices(rules_file) if not choice.variant]


def available_variants(layout: str, rules_file: Path = _RULES_FILE) -> list[KeyboardLayout]:
    """Return installed variants for one base layout."""
    return [
        choice
        for choice in available_layout_choices(rules_file)
        if choice.variant and choice.code == layout
    ]


def _config_home(config_home: Path | None = None) -> Path:
    if config_home is not None:
        return Path(config_home)
    configured = os.environ.get("XDG_CONFIG_HOME")
    return Path(configured) if configured else Path.home() / ".config"


def current_layout(config_home: Path | None = None) -> tuple[str, str]:
    """Return the configured layout and variant, defaulting to US with no variant."""
    environment_file = _config_home(config_home) / "labwc" / "environment"
    try:
        lines = environment_file.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return "us", ""
    except (OSError, UnicodeError) as exc:
        raise KeyboardLayoutError(f"Could not read labwc environment settings: {exc}") from exc

    values = {"XKB_DEFAULT_LAYOUT": "us", "XKB_DEFAULT_VARIANT": ""}
    for line in lines:
        match = _ASSIGNMENT.match(line)
        if match:
            values[match.group(1)] = line.split("=", 1)[1].strip()
    return (
        values["XKB_DEFAULT_LAYOUT"].split(",", 1)[0],
        values["XKB_DEFAULT_VARIANT"].split(",", 1)[0],
    )


def save_layout(
    layout: str,
    config_home: Path | None = None,
    rules_file: Path = _RULES_FILE,
    variant: str = "",
) -> None:
    """Persist one known layout/variant while preserving other labwc settings."""
    choices = available_layout_choices(rules_file)
    if not isinstance(layout, str) or not isinstance(variant, str):
        raise ValueError("Choose a keyboard layout from the installed list")
    if not any(choice.code == layout and choice.variant == variant for choice in choices):
        raise ValueError("Choose a keyboard layout and variant from the installed list")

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
        assignments = {
            "XKB_DEFAULT_LAYOUT": layout,
            "XKB_DEFAULT_VARIANT": variant,
        }
        seen: set[str] = set()
        updated: list[str] = []
        for line in original.splitlines():
            match = _ASSIGNMENT.match(line)
            if not match:
                updated.append(line)
                continue
            name = match.group(1)
            if name in seen:
                continue
            seen.add(name)
            if assignments[name]:
                updated.append(f"{name}={assignments[name]}")
        for name, value in assignments.items():
            if name not in seen and value:
                if updated and updated[-1].strip():
                    updated.append("")
                updated.append(f"{name}={value}")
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
