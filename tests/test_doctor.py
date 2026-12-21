"""Compatibility-report tests using a temporary fake sysfs tree."""

from __future__ import annotations

import sys
import tempfile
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
