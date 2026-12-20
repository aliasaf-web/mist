"""Small, atomic persistence for Mist's accessibility preferences."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path


class PreferenceError(RuntimeError):
    """A preference could not be saved safely."""


def _config_directory(config_home: Path | None = None) -> Path:
    if config_home is not None:
        base = Path(config_home)
    else:
        configured = os.environ.get("XDG_CONFIG_HOME")
        base = Path(configured) if configured else Path.home() / ".config"
    return base / "mist"


def load_large_text(config_home: Path | None = None) -> bool:
    """Read the text-size preference; malformed or missing files use defaults."""
    try:
        preferences = json.loads((_config_directory(config_home) / "preferences.json").read_text("utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return False
    value = preferences.get("large_text") if isinstance(preferences, dict) else None
    return value if isinstance(value, bool) else False


def save_large_text(enabled: bool, config_home: Path | None = None) -> None:
    """Atomically save the accessibility setting with user-only file access."""
    if not isinstance(enabled, bool):
        raise ValueError("large_text must be a boolean")
    directory = _config_directory(config_home)
    temporary_path: str | None = None
    try:
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        descriptor, temporary_path = tempfile.mkstemp(prefix=".preferences-", dir=directory)
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump({"large_text": enabled}, stream)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_path, directory / "preferences.json")
        temporary_path = None
    except (OSError, TypeError, ValueError) as exc:
        raise PreferenceError(f"Could not save accessibility preference: {exc}") from exc
    finally:
        if temporary_path is not None:
            try:
                os.unlink(temporary_path)
            except OSError:
                pass
