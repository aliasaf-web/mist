"""Read-only compatibility report for a Mist host or live Debian session."""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Mapping


@dataclass(frozen=True)
class Finding:
    category: str
    name: str
    status: str
    detail: str


APT_INDEX_MAX_AGE_SECONDS = 7 * 24 * 60 * 60


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def _os_release(root: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in _read_text(root / "etc/os-release").splitlines():
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key] = value.strip().strip('"').strip("'")
    return values


def _deb822_source_stanzas(content: str) -> list[dict[str, str]]:
    stanzas: list[dict[str, str]] = []
    fields: dict[str, str] = {}
    current_field = ""

    def add_stanza() -> None:
        if fields and fields.get("enabled", "yes").casefold() != "no":
            stanzas.append(fields.copy())
        fields.clear()

    for line in content.splitlines():
        if not line.strip():
            add_stanza()
            current_field = ""
            continue
        if line.lstrip().startswith("#"):
            continue
        if line[0].isspace() and current_field:
            fields[current_field] += " " + line.strip()
            continue
        key, separator, value = line.partition(":")
        if not separator:
            current_field = ""
            continue
        current_field = key.strip().casefold()
        fields[current_field] = value.strip()
    add_stanza()
    return stanzas


def _has_active_security_source(root: Path) -> bool:
    source_files = [root / "etc/apt/sources.list"]
    source_dir = root / "etc/apt/sources.list.d"
    try:
        source_files.extend(
            path for path in source_dir.iterdir()
            if path.suffix.casefold() in {".list", ".sources"}
        )
    except OSError:
        pass

    security_pattern = re.compile(r"(?:security\.debian\.org|debian-security|\S*-security(?:\s|$))", re.I)
    for path in source_files:
        content = _read_text(path)
        if path.suffix.casefold() == ".sources":
            candidates = [
                " ".join(stanza.get(field, "") for field in ("uris", "suites"))
                for stanza in _deb822_source_stanzas(content)
                if "deb" in stanza.get("types", "").casefold().split()
            ]
        else:
            candidates = []
            for line in content.splitlines():
                active_line = line.split("#", 1)[0].strip()
                if active_line.startswith("deb "):
                    candidates.append(active_line)
        if any(security_pattern.search(candidate) for candidate in candidates):
            return True
    return False


def _apt_index_timestamp(root: Path) -> float | None:
    """Return the oldest local APT Release index timestamp for conservative freshness."""
    timestamps: list[float] = []
    lists_directory = root / "var/lib/apt/lists"
    try:
        for item in lists_directory.iterdir():
            if item.is_file() and (item.name.endswith("InRelease") or item.name.endswith("Release")):
                try:
                    timestamps.append(item.stat().st_mtime)
                except OSError:
                    continue
    except OSError:
        pass
    return min(timestamps) if timestamps else None


def _package_update_finding(root: Path = Path("/"), now: float | None = None) -> Finding:
    """Report upgrades from cached APT indexes without refreshing or installing anything."""
    apt_get = shutil.which("apt-get", path="/usr/bin:/bin")
    if not apt_get:
        return Finding("software", "APT package updates", "INFO", "apt-get is not installed; update status was not checked.")

    index_timestamp = _apt_index_timestamp(root)
    if index_timestamp is None:
        return Finding(
            "software", "APT package updates", "WARN",
            "No local APT Release metadata was found; update status is unknown. Open System updates to refresh package indexes.",
        )

    current_time = time.time() if now is None else now
    age_seconds = current_time - index_timestamp
    stale = age_seconds < 0 or age_seconds > APT_INDEX_MAX_AGE_SECONDS
    if age_seconds < 0:
        age_note = "The oldest local APT Release metadata has a future timestamp."
    elif age_seconds < 24 * 60 * 60:
        age_note = "The oldest local APT Release metadata is less than one day old."
    else:
        age_note = f"The oldest local APT Release metadata is {int(age_seconds // (24 * 60 * 60))} days old."

    try:
        result = subprocess.run(
            [apt_get, "-s", "upgrade"],
            check=False,
            capture_output=True,
            text=True,
            timeout=20,
            env={**os.environ, "PATH": "/usr/bin:/bin", "LC_ALL": "C"},
        )
    except (OSError, subprocess.SubprocessError):
        return Finding(
            "software", "APT package updates", "WARN",
            f"Could not simulate an upgrade with the local package data. {age_note} Run System updates to refresh and inspect packages.",
        )

    if result.returncode != 0:
        return Finding(
            "software", "APT package updates", "WARN",
            f"APT could not simulate an upgrade with the local package data. {age_note} Run System updates to refresh and inspect packages.",
        )

    package_names = [
        match.group(1)
        for line in result.stdout.splitlines()
        if (match := re.match(r"^Inst\s+(\S+)", line))
    ]
    count = len(package_names)
    if count:
        sample = ", ".join(package_names[:5])
        if count > 5:
            sample += ", …"
        detail = f"{count} package upgrade(s) appear in a read-only simulation ({sample}). {age_note} Refresh and review updates before installing."
        return Finding("software", "APT package updates", "WARN", detail)
    if stale:
        return Finding(
            "software", "APT package updates", "WARN",
            f"No upgrades appear in a read-only simulation, but cached package metadata may be stale. {age_note} Open System updates to refresh it.",
        )
    return Finding(
        "software", "APT package updates", "PASS",
        f"No package upgrades appear in a read-only simulation using current cached metadata. {age_note}",
    )


def _sysfs_names(path: Path) -> list[str]:
    try:
        return sorted(item.name for item in path.iterdir() if not item.name.startswith("."))
    except OSError:
        return []


def _hardware_findings(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    network_root = root / "sys/class/net"
    wifi: list[str] = []
    ethernet: list[str] = []
    for name in _sysfs_names(network_root):
        device = network_root / name
        if name == "lo" or (root / "sys/devices/virtual/net" / name).exists():
            continue
        if (device / "wireless").exists():
            wifi.append(name)
        else:
            ethernet.append(name)
    findings.append(Finding(
        "hardware", "Wi-Fi", "PRESENT" if wifi else "ABSENT",
        ", ".join(wifi) if wifi else "No Wi-Fi interface is currently exposed by the kernel.",
    ))
    findings.append(Finding(
        "hardware", "Ethernet", "PRESENT" if ethernet else "ABSENT",
        ", ".join(ethernet) if ethernet else "No physical Ethernet interface is currently exposed by the kernel.",
    ))

    batteries: list[str] = []
    power_root = root / "sys/class/power_supply"
    for name in _sysfs_names(power_root):
        if _read_text(power_root / name / "type").lower() == "battery":
            batteries.append(name)
    findings.append(Finding(
        "hardware", "Battery", "PRESENT" if batteries else "ABSENT",
        ", ".join(batteries) if batteries else "No battery is exposed; this is normal for many desktop PCs.",
    ))

    checks = (
        ("Bluetooth", root / "sys/class/bluetooth", "Bluetooth adapter"),
        ("Backlight", root / "sys/class/backlight", "Adjustable internal display backlight"),
        ("Audio", root / "dev/snd", "Sound device nodes"),
        ("Input devices", root / "sys/class/input", "Kernel input devices"),
    )
    for name, path, description in checks:
        entries = _sysfs_names(path)
        findings.append(Finding(
            "hardware", name, "PRESENT" if entries else "ABSENT",
            f"{len(entries)} detected" if entries else f"{description} not detected in this booted system.",
        ))

    drm_root = root / "sys/class/drm"
    connectors = [
        name for name in _sysfs_names(drm_root)
        if "-" in name and not name.startswith("render")
    ]
    gpu_cards = [name for name in _sysfs_names(drm_root) if name.startswith("card") and name[4:].isdigit()]
    findings.append(Finding(
        "hardware", "Graphics", "PRESENT" if gpu_cards else "ABSENT",
        f"DRM devices: {', '.join(gpu_cards)}; connectors: {', '.join(connectors) or 'none reported'}"
        if gpu_cards else "No DRM graphics card was exposed by the kernel.",
    ))
    return findings


def collect_report(
    root: Path = Path("/"),
    environ: Mapping[str, str] | None = None,
    machine: str | None = None,
) -> list[Finding]:
    """Collect low-risk host/session facts; never changes the machine."""
    env = os.environ if environ is None else environ
    facts = _os_release(root)
    findings: list[Finding] = []

    is_debian = facts.get("ID", "").lower() == "debian"
    codename = facts.get("VERSION_CODENAME", "unknown")
    distro_status = "PASS" if is_debian and codename == "trixie" else "WARN"
    findings.append(Finding(
        "platform", "Operating system", distro_status,
        f"{facts.get('PRETTY_NAME', facts.get('ID', 'Unknown OS'))}; Mist installer is currently limited to Debian trixie.",
    ))
    findings.append(Finding(
        "platform", "CPU architecture", "INFO",
        machine or platform.machine() or "Unknown",
    ))

    wayland_display = env.get("WAYLAND_DISPLAY", "")
    runtime_dir = env.get("XDG_RUNTIME_DIR", "")
    if wayland_display and runtime_dir:
        socket = Path(wayland_display) if os.path.isabs(wayland_display) else Path(runtime_dir) / wayland_display
        wayland_status = "PASS" if socket.exists() else "WARN"
        wayland_detail = f"WAYLAND_DISPLAY={wayland_display}; socket {'exists' if socket.exists() else 'not found'} at {socket}."
    elif wayland_display:
        wayland_status = "WARN"
        wayland_detail = "WAYLAND_DISPLAY is set, but XDG_RUNTIME_DIR is missing."
    else:
        wayland_status = "INFO"
        wayland_detail = "No active Wayland display; expected when checking from a text console or before launching a compositor."
    findings.append(Finding("session", "Wayland display", wayland_status, wayland_detail))
    findings.append(Finding(
        "session", "Session type", "PASS" if env.get("XDG_SESSION_TYPE") == "wayland" else "INFO",
        env.get("XDG_SESSION_TYPE", "not set"),
    ))

    mist_launchers = (
        "mist-shell", "mist-session", "mist-brightness", "mist-doctor", "mist-uninstall"
    )
    missing_launchers = [command for command in mist_launchers if shutil.which(command) is None]
    findings.append(Finding(
        "software", "Mist launchers", "PASS" if not missing_launchers else "WARN",
        "All Mist launchers are available." if not missing_launchers else
        "Missing installed Mist commands: " + ", ".join(missing_launchers) + ".",
    ))

    optional_commands = (
        "labwc", "greetd", "gtkgreet", "mako", "swayidle", "swaylock", "wpctl",
        "brightnessctl", "blueman-manager", "wdisplays", "pavucontrol", "orca", "foot",
    )
    missing_commands = [command for command in optional_commands if shutil.which(command) is None]
    findings.append(Finding(
        "software", "Desktop helper commands", "PASS" if not missing_commands else "INFO",
        "All checked commands are available." if not missing_commands else
        "Not present in this environment: " + ", ".join(missing_commands) + ". Some are optional or hardware-dependent.",
    ))

    sudo_available = shutil.which("sudo") is not None
    findings.append(Finding(
        "software", "System update authorization", "INFO" if sudo_available else "WARN",
        "sudo is present; verify that this user is authorized to use it."
        if sudo_available else
        "sudo is not installed; Mist's System updates control cannot run. Use an administrator-approved update method.",
    ))

    security_source = _has_active_security_source(root)
    findings.append(Finding(
        "software", "APT security repository", "INFO" if security_source else "WARN",
        "An active source appears to include a Debian security suite; verify its release, signature settings, and freshness."
        if security_source else
        "No active Debian security suite was detected in APT source files; verify the target system's security update configuration.",
    ))
    if root == Path("/"):
        findings.append(_package_update_finding(root))
    else:
        findings.append(Finding(
            "software", "APT package updates", "INFO",
            "Not checked because this report is examining an alternate filesystem root, not the running package state.",
        ))

    findings.extend(_hardware_findings(root))
    findings.append(Finding(
        "scope", "Validation limit", "INFO",
        "Presence checks do not verify drivers, permissions, pairing, suspend/resume, or real display/audio behavior. Test these interactively on every supported machine before sign-off.",
    ))
    return findings


def render_text(findings: list[Finding]) -> str:
    lines = ["Mist compatibility report (read-only)", "=" * 34]
    for finding in findings:
        lines.append(f"[{finding.status:7}] {finding.category}: {finding.name} — {finding.detail}")
    lines.append("")
    lines.append("This report is a diagnostic aid, not a guarantee of compatibility or a hardware test pass.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only Mist compatibility report")
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON")
    args = parser.parse_args(argv)
    findings = collect_report()
    if args.json:
        print(json.dumps([asdict(item) for item in findings], indent=2))
    else:
        print(render_text(findings))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
