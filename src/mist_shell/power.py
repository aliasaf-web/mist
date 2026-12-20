"""Pure policy helpers for power-related user feedback."""


class LowBatteryAlert:
    """Emit once while discharging below 15%, then re-arm above 20% or on charge."""

    def __init__(self) -> None:
        self._notified = False

    def should_notify(self, percent: int, state: str) -> bool:
        if state != "Discharging" or percent > 20:
            self._notified = False
            return False
        if percent <= 15 and not self._notified:
            self._notified = True
            return True
        return False
