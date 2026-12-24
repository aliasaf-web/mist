"""Safe per-user touchpad settings for labwc's libinput configuration."""

from __future__ import annotations

import os
import stat
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path


class InputSettingsError(RuntimeError):
    """Touchpad settings could not be read or saved safely."""


@dataclass(frozen=True)
class TouchpadSettings:
    tap: bool | None = None
    natural_scroll: bool | None = None
    disable_while_typing: bool | None = None


_TAGS = {
    "tap": "tap",
    "natural_scroll": "naturalScroll",
    "disable_while_typing": "disableWhileTyping",
}


def _config_home(config_home: Path | None = None) -> Path:
    if config_home is not None:
        return Path(config_home)
    configured = os.environ.get("XDG_CONFIG_HOME")
    return Path(configured) if configured else Path.home() / ".config"


def _environment_file(config_home: Path | None = None) -> Path:
    return _config_home(config_home) / "labwc" / "rc.xml"


def _parse_tree(path: Path) -> tuple[ET.ElementTree, list[str], list[str]]:
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True, insert_pis=True))
    try:
        content = path.read_bytes()
        root = ET.fromstring(content, parser=parser)
        pull = ET.XMLPullParser(events=("start", "end", "comment", "pi"))
        pull.feed(content)
        pull.close()
        before_root: list[str] = []
        after_root: list[str] = []
        depth = 0
        seen_root = False
        root_ended = False
        for event, node in pull.read_events():
            if event == "start":
                seen_root = True
                depth += 1
            elif event == "end":
                depth -= 1
                root_ended = seen_root and depth == 0
            elif event in {"comment", "pi"}:
                serialized = ET.tostring(node, encoding="unicode")
                if not seen_root:
                    before_root.append(serialized)
                elif root_ended:
                    after_root.append(serialized)
        return ET.ElementTree(root), before_root, after_root
    except (OSError, ET.ParseError) as exc:
        raise InputSettingsError(f"Could not read labwc configuration: {exc}") from exc


def _serialize_tree(
    tree: ET.ElementTree,
    before_root: list[str],
    after_root: list[str],
) -> bytes:
    serialized = ET.tostring(tree.getroot(), encoding="utf-8", xml_declaration=True)
    declaration, body = serialized.split(b"\n", 1)
    prefix = "\n".join(before_root).encode("utf-8")
    suffix = "\n".join(after_root).encode("utf-8")
    content = declaration + b"\n"
    if prefix:
        content += prefix + b"\n"
    content += body.rstrip() + b"\n"
    if suffix:
        content += suffix + b"\n"
    return content


def _touchpad_profile(root: ET.Element) -> ET.Element | None:
    libinput_sections = root.findall("libinput")
    if len(libinput_sections) > 1:
        raise InputSettingsError("Labwc configuration has multiple libinput sections")
    if not libinput_sections:
        return None
    profiles = libinput_sections[0].findall("device[@category='touchpad']")
    if len(profiles) > 1:
        raise InputSettingsError("Labwc configuration has multiple touchpad profiles")
    return profiles[0] if profiles else None


def current_touchpad_settings(config_home: Path | None = None) -> TouchpadSettings:
    """Read explicit touchpad values; ``None`` means leave hardware defaults in force."""
    path = _environment_file(config_home)
    if path.is_symlink():
        raise InputSettingsError("Refusing to read a symlinked labwc rc.xml")
    if not path.exists():
        return TouchpadSettings()
    tree, _before_root, _after_root = _parse_tree(path)
    root = tree.getroot()
    profile = _touchpad_profile(root)
    if profile is None:
        return TouchpadSettings()

    values: dict[str, bool | None] = {}
    for field, tag in _TAGS.items():
        nodes = profile.findall(tag)
        if len(nodes) > 1:
            raise InputSettingsError(f"Labwc touchpad profile has multiple {tag} settings")
        if not nodes:
            values[field] = None
            continue
        value = (nodes[0].text or "").strip().casefold()
        if value not in {"yes", "no"}:
            raise InputSettingsError(f"Labwc touchpad setting {tag} must be yes or no")
        values[field] = value == "yes"
    return TouchpadSettings(**values)


def save_touchpad_settings(
    settings: TouchpadSettings,
    config_home: Path | None = None,
) -> None:
    """Atomically merge only Mist's three supported touchpad settings into rc.xml."""
    if not isinstance(settings, TouchpadSettings) or any(
        value is not None and not isinstance(value, bool)
        for value in (settings.tap, settings.natural_scroll, settings.disable_while_typing)
    ):
        raise ValueError("Choose touchpad settings from the available controls")

    path = _environment_file(config_home)
    directory = path.parent
    if directory.is_symlink() or path.is_symlink():
        raise InputSettingsError("Refusing to modify a symlinked labwc configuration path")

    explicit_values = any(value is not None for value in (settings.tap, settings.natural_scroll, settings.disable_while_typing))
    existed = path.exists()
    if not existed and not explicit_values:
        return

    if existed:
        tree, before_root, after_root = _parse_tree(path)
        mode = stat.S_IMODE(path.stat().st_mode)
    else:
        tree = ET.ElementTree(ET.Element("labwc_config"))
        before_root, after_root = [], []
        mode = 0o600
    root = tree.getroot()
    libinput_sections = root.findall("libinput")
    if len(libinput_sections) > 1:
        raise InputSettingsError("Labwc configuration has multiple libinput sections")
    libinput = libinput_sections[0] if libinput_sections else None
    profiles = libinput.findall("device[@category='touchpad']") if libinput is not None else []
    if len(profiles) > 1:
        raise InputSettingsError("Labwc configuration has multiple touchpad profiles")
    profile = profiles[0] if profiles else None
    if profile is None and explicit_values:
        if libinput is None:
            libinput = ET.SubElement(root, "libinput")
        profile = ET.SubElement(libinput, "device", {"category": "touchpad"})

    if profile is None:
        return

    desired = {
        "tap": settings.tap,
        "naturalScroll": settings.natural_scroll,
        "disableWhileTyping": settings.disable_while_typing,
    }
    changed = False
    for tag, value in desired.items():
        nodes = profile.findall(tag)
        if value is None:
            for node in nodes:
                profile.remove(node)
                changed = True
            continue
        text = "yes" if value else "no"
        if len(nodes) == 1 and (nodes[0].text or "").strip().casefold() == text:
            continue
        for node in nodes:
            profile.remove(node)
        ET.SubElement(profile, tag).text = text
        changed = True

    if not changed:
        return
    try:
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        ET.indent(tree, space="  ")
        content = _serialize_tree(tree, before_root, after_root)
        descriptor, temporary_path = tempfile.mkstemp(prefix=".mist-rc-", dir=directory)
        try:
            os.fchmod(descriptor, mode)
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary_path, path)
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
    except (OSError, UnicodeError, ET.ParseError) as exc:
        raise InputSettingsError(f"Could not save labwc touchpad settings: {exc}") from exc
