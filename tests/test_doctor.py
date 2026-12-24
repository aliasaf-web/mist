"""Compatibility-report tests using a temporary fake sysfs tree."""

from __future__ import annotations

import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from mist_shell import doctor


class CompatibilityReportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "etc").mkdir()
        (self.root / "etc/os-release").write_text(
            'ID=debian\nVERSION_CODENAME=trixie\nPRETTY_NAME="Debian GNU/Linux 13"\n'
        )

    def tearDown(self):
        self.temp.cleanup()

    def make(self, relative: str, content: str | None = None):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if content is None:
            path.mkdir(exist_ok=True)
        else:
            path.write_text(content)
        return path

    def test_report_recognizes_debian_and_live_session_facts(self):
        runtime = self.make("run/user/1000")
        (runtime / "wayland-0").touch()
        with patch.object(doctor.shutil, "which", return_value="/usr/bin/found"):
            findings = doctor.collect_report(
                root=self.root,
                environ={
                    "WAYLAND_DISPLAY": "wayland-0",
                    "XDG_RUNTIME_DIR": str(runtime),
                    "XDG_SESSION_TYPE": "wayland",
                },
                machine="x86_64",
            )
        keyed = {(item.category, item.name): item for item in findings}
        self.assertEqual(keyed[("platform", "Operating system")].status, "PASS")
        self.assertEqual(keyed[("platform", "CPU architecture")].detail, "x86_64")
        self.assertEqual(keyed[("session", "Wayland display")].status, "PASS")
        self.assertEqual(keyed[("session", "Session type")].status, "PASS")
        self.assertEqual(keyed[("software", "Mist launchers")].status, "PASS")
        self.assertEqual(keyed[("software", "System update authorization")].status, "INFO")
        self.assertIn("verify that this user is authorized", keyed[("software", "System update authorization")].detail)
        self.assertEqual(keyed[("software", "APT security repository")].status, "WARN")
        self.assertEqual(keyed[("software", "APT package updates")].status, "INFO")
        self.assertIn("alternate filesystem root", keyed[("software", "APT package updates")].detail)

    def test_report_detects_present_and_absent_optional_hardware(self):
        wifi = self.make("sys/class/net/wlp1s0/wireless")
        del wifi
        self.make("sys/class/net/enp2s0")
        self.make("sys/devices/virtual/net/lo")
        self.make("sys/class/power_supply/BAT0/type", "Battery")
        self.make("sys/class/bluetooth/hci0")
        self.make("dev/snd/card0")
        self.make("sys/class/input/event0")
        self.make("sys/class/drm/card0")
        self.make("sys/class/drm/card0-eDP-1")

        with patch.object(doctor.shutil, "which", return_value=None):
            findings = doctor.collect_report(root=self.root, environ={})
        keyed = {(item.category, item.name): item for item in findings}
        self.assertEqual(keyed[("hardware", "Wi-Fi")].status, "PRESENT")
        self.assertEqual(keyed[("hardware", "Ethernet")].status, "PRESENT")
        self.assertEqual(keyed[("hardware", "Battery")].status, "PRESENT")
        self.assertEqual(keyed[("hardware", "Bluetooth")].status, "PRESENT")
        self.assertEqual(keyed[("hardware", "Backlight")].status, "ABSENT")
        self.assertEqual(keyed[("hardware", "Graphics")].status, "PRESENT")
        self.assertEqual(keyed[("software", "Mist launchers")].status, "WARN")
        self.assertIn("mist-shell", keyed[("software", "Mist launchers")].detail)
        self.assertEqual(keyed[("software", "Desktop helper commands")].status, "INFO")
        self.assertIn("orca", keyed[("software", "Desktop helper commands")].detail)
        self.assertIn("foot", keyed[("software", "Desktop helper commands")].detail)
        self.assertEqual(keyed[("software", "System update authorization")].status, "WARN")
        self.assertIn("sudo is not installed", keyed[("software", "System update authorization")].detail)

    def test_report_detects_active_apt_security_suites_but_not_disabled_or_commented_sources(self):
        self.make(
            "etc/apt/sources.list.d/debian.sources",
            """Types: deb
URIs: https://deb.debian.org/debian-security
Suites: trixie-security
Components: main

Types: deb
URIs: https://security.debian.org/debian-security
Suites: trixie-security
Enabled: no
""",
        )
        self.make(
            "etc/apt/sources.list.d/old.list",
            "# deb https://security.debian.org/debian-security trixie-security main\n",
        )

        with patch.object(doctor.shutil, "which", return_value=None):
            findings = doctor.collect_report(root=self.root, environ={})
        security = next(item for item in findings if item.name == "APT security repository")
        self.assertEqual(security.status, "INFO")
        self.assertIn("appears to include", security.detail)

    def test_report_detects_active_legacy_binary_security_source(self):
        self.make(
            "etc/apt/sources.list",
            "deb https://mirror.example/debian trixie-security main\n",
        )
        with patch.object(doctor.shutil, "which", return_value=None):
            findings = doctor.collect_report(root=self.root, environ={})
        security = next(item for item in findings if item.name == "APT security repository")
        self.assertEqual(security.status, "INFO")

    def test_read_only_apt_simulation_reports_upgradeable_packages_from_fresh_indexes(self):
        now = 1_700_000_000.0
        release_index = self.make("var/lib/apt/lists/deb.example_dists_trixie_InRelease", "signed metadata")
        os.utime(release_index, (now - 60, now - 60))
        simulated = types.SimpleNamespace(
            returncode=0,
            stdout="Inst browser [1.0] (1.1 stable)\nInst kernel [6.1] (6.2 stable)\n",
            stderr="",
        )
        with (
            patch.object(doctor.shutil, "which", return_value="/usr/bin/apt-get"),
            patch.object(doctor.subprocess, "run", return_value=simulated) as run,
        ):
            finding = doctor._package_update_finding(self.root, now=now)

        self.assertEqual(finding.status, "WARN")
        self.assertIn("2 package upgrade(s)", finding.detail)
        self.assertIn("browser, kernel", finding.detail)
        self.assertIn("read-only simulation", finding.detail)
        self.assertEqual(run.call_args.args[0], ["/usr/bin/apt-get", "-s", "upgrade"])
        self.assertEqual(run.call_args.kwargs["timeout"], 20)
        self.assertEqual(run.call_args.kwargs["env"]["LC_ALL"], "C")

    def test_fresh_apt_indexes_with_no_simulated_upgrades_report_clear_status(self):
        now = 1_700_000_000.0
        release_index = self.make("var/lib/apt/lists/deb.example_dists_trixie_InRelease", "signed metadata")
        os.utime(release_index, (now - 60, now - 60))
        simulated = types.SimpleNamespace(returncode=0, stdout="0 upgraded, 0 newly installed.\n", stderr="")
        with (
            patch.object(doctor.shutil, "which", return_value="/usr/bin/apt-get"),
            patch.object(doctor.subprocess, "run", return_value=simulated),
        ):
            finding = doctor._package_update_finding(self.root, now=now)

        self.assertEqual(finding.status, "PASS")
        self.assertIn("No package upgrades appear", finding.detail)
        self.assertIn("less than one day old", finding.detail)

    def test_stale_apt_indexes_cannot_report_no_upgrades_as_a_clear_status(self):
        now = 1_700_000_000.0
        release_index = self.make("var/lib/apt/lists/deb.example_dists_trixie_InRelease", "signed metadata")
        old_timestamp = now - 10 * 24 * 60 * 60
        os.utime(release_index, (old_timestamp, old_timestamp))
        simulated = types.SimpleNamespace(returncode=0, stdout="0 upgraded, 0 newly installed.\n", stderr="")
        with (
            patch.object(doctor.shutil, "which", return_value="/usr/bin/apt-get"),
            patch.object(doctor.subprocess, "run", return_value=simulated),
        ):
            finding = doctor._package_update_finding(self.root, now=now)

        self.assertEqual(finding.status, "WARN")
        self.assertIn("metadata may be stale", finding.detail)
        self.assertIn("10 days old", finding.detail)

    def test_missing_apt_indexes_produce_unknown_update_status_without_running_apt(self):
        with (
            patch.object(doctor.shutil, "which", return_value="/usr/bin/apt-get"),
            patch.object(doctor.subprocess, "run") as run,
        ):
            finding = doctor._package_update_finding(self.root, now=1_700_000_000.0)

        self.assertEqual(finding.status, "WARN")
        self.assertIn("update status is unknown", finding.detail)
        run.assert_not_called()

    def test_report_does_not_treat_source_only_entry_as_binary_updates(self):
        self.make(
            "etc/apt/sources.list",
            "deb-src https://security.debian.org/debian-security trixie-security main\n",
        )
        with patch.object(doctor.shutil, "which", return_value=None):
            findings = doctor.collect_report(root=self.root, environ={})
        security = next(item for item in findings if item.name == "APT security repository")
        self.assertEqual(security.status, "WARN")

    def test_report_warns_when_only_disabled_security_sources_exist(self):
        self.make(
            "etc/apt/sources.list.d/debian.sources",
            """Types: deb
URIs: https://security.debian.org/debian-security
Suites: trixie-security
Enabled: no
""",
        )
        with patch.object(doctor.shutil, "which", return_value=None):
            findings = doctor.collect_report(root=self.root, environ={})
        security = next(item for item in findings if item.name == "APT security repository")
        self.assertEqual(security.status, "WARN")

    def test_report_marks_non_debian_release_as_warning_not_failure(self):
        (self.root / "etc/os-release").write_text('ID=ubuntu\nVERSION_CODENAME=noble\n')
        with patch.object(doctor.shutil, "which", return_value=None):
            findings = doctor.collect_report(root=self.root, environ={})
        distro = next(item for item in findings if item.name == "Operating system")
        self.assertEqual(distro.status, "WARN")
        self.assertIn("limited to Debian trixie", distro.detail)

    def test_text_report_never_claims_compatibility(self):
        with patch.object(doctor.shutil, "which", return_value=None):
            output = doctor.render_text(doctor.collect_report(root=self.root, environ={}))
        self.assertIn("read-only", output)
        self.assertIn("not a guarantee of compatibility", output)


if __name__ == "__main__":
    unittest.main()
