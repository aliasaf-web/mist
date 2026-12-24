"""Safe per-user XKB layout, option, and keyboard model configuration for labwc."""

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


@dataclass(frozen=True)
class KeyboardOption:
    code: str
    name: str


@dataclass(frozen=True)
class KeyboardModel:
    code: str
    name: str


_LAYOUT_LINE = re.compile(r"^\s*([a-zA-Z0-9_+-]+)\s+(.+?)\s*$")
_VARIANT_LINE = re.compile(r"^\s*([a-zA-Z0-9_+-]+)\s+([a-zA-Z0-9_+-]+):\s+(.+?)\s*$")
_OPTION_LINE = re.compile(r"^\s*([a-zA-Z0-9_+-]+:[a-zA-Z0-9_+-]+)\s+(.+?)\s*$")
_ASSIGNMENT = re.compile(
    r"^\s*(XKB_DEFAULT_LAYOUT|XKB_DEFAULT_VARIANT|XKB_DEFAULT_OPTIONS|XKB_DEFAULT_MODEL)\s*="
)
_RULES_FILE = Path("/usr/share/X11/xkb/rules/evdev.lst")


def available_models(rules_file: Path = _RULES_FILE) -> list[KeyboardModel]:
    """Parse installed XKB keyboard models."""
    models: list[KeyboardModel] = []
    section = ""
    try:
        lines = rules_file.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as exc:
        raise KeyboardLayoutError(f"Could not read installed keyboard models: {exc}") from exc

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("!"):
            section = stripped[1:].strip()
            continue
        if section == "model":
            match = _LAYOUT_LINE.match(line)
            if match:
                models.append(KeyboardModel(match.group(1), match.group(2)))
    if not models:
        raise KeyboardLayoutError("No keyboard models were found in xkeyboard-config")
    return models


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


def available_options(rules_file: Path = _RULES_FILE) -> list[KeyboardOption]:
    """Parse installed XKB options, ignoring group headings in the rules list."""
    options: list[KeyboardOption] = []
    section = ""
    try:
        lines = rules_file.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as exc:
        raise KeyboardLayoutError(f"Could not read installed keyboard options: {exc}") from exc

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("!"):
            section = stripped[1:].strip()
            continue
        if not stripped or section != "option":
            continue
        match = _OPTION_LINE.match(line)
        if match:
            code, name = match.groups()
            options.append(KeyboardOption(code, name))
    return options


def _config_home(config_home: Path | None = None) -> Path:
    if config_home is not None:
        return Path(config_home)
    configured = os.environ.get("XDG_CONFIG_HOME")
    return Path(configured) if configured else Path.home() / ".config"


def current_layouts(config_home: Path | None = None) -> list[KeyboardLayout]:
    """Return all configured layout/variant groups, defaulting to US."""
    environment_file = _config_home(config_home) / "labwc" / "environment"
    try:
        lines = environment_file.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return [KeyboardLayout("us", "us")]
    except (OSError, UnicodeError) as exc:
        raise KeyboardLayoutError(f"Could not read labwc environment settings: {exc}") from exc

    values = {"XKB_DEFAULT_LAYOUT": "us", "XKB_DEFAULT_VARIANT": ""}
    for line in lines:
        match = _ASSIGNMENT.match(line)
        if match and match.group(1) in values:
            values[match.group(1)] = line.split("=", 1)[1].strip()
    codes = values["XKB_DEFAULT_LAYOUT"].split(",")
    variants = values["XKB_DEFAULT_VARIANT"].split(",")
    layouts = [
        KeyboardLayout(
            code.strip(),
            code.strip(),
            variants[index].strip() if index < len(variants) else "",
        )
        for index, code in enumerate(codes)
        if code.strip()
    ]
    return layouts or [KeyboardLayout("us", "us")]


def current_layout(config_home: Path | None = None) -> tuple[str, str]:
    """Return the first configured layout/variant for single-layout callers."""
    layout = current_layouts(config_home)[0]
    return layout.code, layout.variant


def current_keyboard_model(config_home: Path | None = None) -> str:
    """Return the configured XKB keyboard model, defaulting to the common PC model."""
    environment_file = _config_home(config_home) / "labwc" / "environment"
    try:
        lines = environment_file.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return "pc105"
    except (OSError, UnicodeError) as exc:
        raise KeyboardLayoutError(f"Could not read labwc environment settings: {exc}") from exc

    value = "pc105"
    for line in lines:
        match = _ASSIGNMENT.match(line)
        if match and match.group(1) == "XKB_DEFAULT_MODEL":
            value = line.split("=", 1)[1].strip()
    return value.split(",", 1)[0]


def current_options(config_home: Path | None = None) -> list[str]:
    """Return configured XKB options, preserving their order."""
    environment_file = _config_home(config_home) / "labwc" / "environment"
    try:
        lines = environment_file.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []
    except (OSError, UnicodeError) as exc:
        raise KeyboardLayoutError(f"Could not read labwc environment settings: {exc}") from exc
    values = [
        line.split("=", 1)[1].strip()
        for line in lines
        if _ASSIGNMENT.match(line)
        and line.split("=", 1)[0].strip() == "XKB_DEFAULT_OPTIONS"
    ]
    return [option for value in values[-1:] for option in value.split(",") if option]


def save_layouts(
    layouts: list[KeyboardLayout],
    config_home: Path | None = None,
    rules_file: Path = _RULES_FILE,
    options: list[str] | None = None,
    model: str | None = None,
) -> None:
    """Persist multiple installed layout/variant groups and optional XKB settings."""
    choices = available_layout_choices(rules_file)
    if (
        not isinstance(layouts, list)
        or not layouts
        or any(
            not isinstance(layout, KeyboardLayout)
            or not isinstance(layout.code, str)
            or not isinstance(layout.variant, str)
            for layout in layouts
        )
    ):
        raise ValueError("Choose at least one keyboard layout from the installed list")
    pairs = [(layout.code, layout.variant) for layout in layouts]
    if len(set(pairs)) != len(pairs) or any(
        not any(choice.code == code and choice.variant == variant for choice in choices)
        for code, variant in pairs
    ):
        raise ValueError("Choose distinct keyboard layouts and variants from the installed list")
    if options is not None:
        if not isinstance(options, list) or any(not isinstance(option, str) for option in options):
            raise ValueError("Choose keyboard options from the installed list")
        available = {option.code for option in available_options(rules_file)}
        if len(set(options)) != len(options) or any(option not in available for option in options):
            raise ValueError("Choose keyboard options from the installed list")
    if model is not None:
        if not isinstance(model, str) or model not in {choice.code for choice in available_models(rules_file)}:
            raise ValueError("Choose a keyboard model from the installed list")

    labwc_directory = _config_home(config_home) / "labwc"
    environment_file = labwc_directory / "environment"
    if labwc_directory.is_symlink():
        raise KeyboardLayoutError("Refusing to modify a symlinked labwc configuration directory")
    if environment_file.is_symlink():
        raise KeyboardLayoutError("Refusing to replace a symlinked labwc environment file")

    try:
        labwc_directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            original = environment_file.read_text(encoding="utf-8")
        except FileNotFoundError:
            original = ""
        layout_value = ",".join(layout.code for layout in layouts)
        variant_parts = [layout.variant for layout in layouts]
        assignments: dict[str, str | None] = {
            "XKB_DEFAULT_LAYOUT": layout_value,
            "XKB_DEFAULT_VARIANT": ",".join(variant_parts) if any(variant_parts) else "",
            "XKB_DEFAULT_OPTIONS": None if options is None else ",".join(options),
            "XKB_DEFAULT_MODEL": model,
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
            value = assignments[name]
            if value is None:
                updated.append(line)
            elif value:
                updated.append(f"{name}={value}")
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


def save_layout(
    layout: str,
    config_home: Path | None = None,
    rules_file: Path = _RULES_FILE,
    variant: str = "",
    options: list[str] | None = None,
    model: str | None = None,
) -> None:
    """Persist a single layout while retaining the established service API."""
    save_layouts(
        [KeyboardLayout(layout, layout, variant)],
        config_home,
        rules_file,
        options=options,
        model=model,
    )


def save_keyboard_options(
    options: list[str],
    config_home: Path | None = None,
    rules_file: Path = _RULES_FILE,
) -> None:
    """Save XKB options without collapsing configured layout groups or model."""
    save_layouts(current_layouts(config_home), config_home, rules_file, options=options)


def save_keyboard_model(
    model: str,
    config_home: Path | None = None,
    rules_file: Path = _RULES_FILE,
) -> None:
    """Save a known keyboard model without changing the user's layout or options."""
    if not isinstance(model, str) or model not in {choice.code for choice in available_models(rules_file)}:
        raise ValueError("Choose a keyboard model from the installed list")
    layouts = current_layouts(config_home)
    save_layouts(layouts, config_home, rules_file, model=model)
