"""Tests for bounded low-battery notification policy."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from mist_shell.power import LowBatteryAlert


class LowBatteryAlertTests(unittest.TestCase):
    def test_warns_once_at_or_below_fifteen_percent_while_discharging(self):
        alert = LowBatteryAlert()
        self.assertFalse(alert.should_notify(16, "Discharging"))
        self.assertTrue(alert.should_notify(15, "Discharging"))
        self.assertFalse(alert.should_notify(14, "Discharging"))
        self.assertFalse(alert.should_notify(14, "Discharging"))

    def test_charging_or_recovery_above_twenty_percent_rearms_alert(self):
        alert = LowBatteryAlert()
        self.assertTrue(alert.should_notify(12, "Discharging"))
        self.assertFalse(alert.should_notify(12, "Charging"))
        self.assertTrue(alert.should_notify(12, "Discharging"))
        self.assertFalse(alert.should_notify(12, "Full"))
        self.assertTrue(alert.should_notify(12, "Discharging"))
        self.assertFalse(alert.should_notify(21, "Discharging"))
        self.assertTrue(alert.should_notify(15, "Discharging"))

    def test_threshold_comparison_ignores_unrelated_power_states(self):
        alert = LowBatteryAlert()
        self.assertFalse(alert.should_notify(5, "Charging"))
        self.assertFalse(alert.should_notify(5, "Unknown"))
        self.assertTrue(alert.should_notify(5, "Discharging"))


if __name__ == "__main__":
    unittest.main()
