"""Small, atomic persistence for Mist's user preferences."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any


class PreferenceError(RuntimeError):
    """A preference could not be saved safely."""


def _config_directory(config_home: Path | None = None) -> Path:
    if config_home is not None:
        base = Path(config_home)
    else:
        configured = os.environ.get("XDG_CONFIG_HOME")
        base = Path(configured) if configured else Path.home() / ".config"
    return base / "mist"


def _read_preferences(config_home: Path | None = None) -> dict[str, Any]:
    try:
        preferences = json.loads((_config_directory(config_home) / "preferences.json").read_text("utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {}
    return preferences if isinstance(preferences, dict) else {}


def load_large_text(config_home: Path | None = None) -> bool:
    """Read the text-size preference; malformed or missing files use defaults."""
    value = _read_preferences(config_home).get("large_text")
    return value if isinstance(value, bool) else False


def load_high_contrast(config_home: Path | None = None) -> bool:
    """Read the high-contrast preference; malformed or missing files use defaults."""
    value = _read_preferences(config_home).get("high_contrast")
    return value if isinstance(value, bool) else False


def load_clock_24_hour(config_home: Path | None = None) -> bool:
    """Read the clock format preference; preserve Mist's 24-hour default."""
    value = _read_preferences(config_home).get("clock_24_hour")
    return value if isinstance(value, bool) else True


def _read_preferences_for_update(config_home: Path | None = None) -> dict[str, Any]:
    """Refuse to overwrite unreadable or malformed settings during an update."""
    path = _config_directory(config_home) / "preferences.json"
    if path.is_symlink():
        raise PreferenceError("Refusing to update a symlinked preferences file")
    if path.exists() and not path.is_file():
        raise PreferenceError("Existing preferences path is not a regular file; file was left unchanged")
    try:
        content = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeError) as exc:
        raise PreferenceError(f"Could not read existing preferences: {exc}") from exc
    try:
        preferences = json.loads(content)
    except json.JSONDecodeError as exc:
        raise PreferenceError("Existing preferences are malformed; file was left unchanged") from exc
    if not isinstance(preferences, dict):
        raise PreferenceError("Existing preferences are not an object; file was left unchanged")
    return preferences


def _save_boolean(name: str, enabled: bool, config_home: Path | None = None) -> None:
    if not isinstance(enabled, bool):
        raise ValueError(f"{name} must be a boolean")
    directory = _config_directory(config_home)
    temporary_path: str | None = None
    try:
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        preferences = _read_preferences_for_update(config_home)
        preferences[name] = enabled
        descriptor, temporary_path = tempfile.mkstemp(prefix=".preferences-", dir=directory)
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(preferences, stream)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_path, directory / "preferences.json")
        temporary_path = None
    except (OSError, TypeError, ValueError) as exc:
        raise PreferenceError(f"Could not save preference: {exc}") from exc
    finally:
        if temporary_path is not None:
            try:
                os.unlink(temporary_path)
            except OSError:
                pass


def save_large_text(enabled: bool, config_home: Path | None = None) -> None:
    """Atomically save the text-size setting with user-only file access."""
    _save_boolean("large_text", enabled, config_home)


def save_clock_24_hour(enabled: bool, config_home: Path | None = None) -> None:
    """Atomically save the clock format while preserving other preferences."""
    _save_boolean("clock_24_hour", enabled, config_home)


def save_high_contrast(enabled: bool, config_home: Path | None = None) -> None:
    """Atomically save the contrast setting while preserving other preferences."""
    _save_boolean("high_contrast", enabled, config_home)
