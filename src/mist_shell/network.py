"""NetworkManager-backed Wi-Fi discovery and connection flow."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Callable

import gi

gi.require_version("NM", "1.0")
gi.require_version("GLib", "2.0")
from gi.repository import GLib, NM


class NetworkError(RuntimeError):
    """A Wi-Fi operation could not be completed."""


@dataclass(frozen=True)
class WifiNetwork:
    ssid: str
    signal: int
    secure: bool
    supported: bool
    active: bool
    access_point_path: str
    device_path: str
    security_type: str = "wpa-psk"


@dataclass(frozen=True)
class SavedWifiConnection:
    uuid: str
    connection_id: str
    ssid: str


@dataclass(frozen=True)
class EthernetInterface:
    name: str
    state: str


class NetworkManagerController:
    """Connect to Wi-Fi using libnm and its supported asynchronous API."""

    def __init__(self) -> None:
        try:
            self.client = NM.Client.new(None)
        except GLib.Error as exc:
            raise NetworkError(str(exc)) from exc

    def _wifi_devices(self):
        return [device for device in self.client.get_devices() if int(device.get_device_type()) == 2]

    def first_wifi_device_path(self) -> str:
        devices = self._wifi_devices()
        if not devices:
            raise NetworkError("No Wi-Fi adapter is available")
        return devices[0].get_path()

    def ethernet_status(self) -> list[EthernetInterface]:
        interfaces: list[EthernetInterface] = []
        for device in self.client.get_devices() or []:
            if int(device.get_device_type()) != 1:  # NM_DEVICE_TYPE_ETHERNET
                continue
            name = device.get_iface() or "Ethernet"
            state_value = int(device.get_state())
            if state_value == 100:  # NM_DEVICE_STATE_ACTIVATED
                state = "Connected"
            elif state_value in {40, 50, 60, 70, 80, 90}:
                state = "Connecting"
            else:
                get_carrier = getattr(device, "get_carrier", None)
                state = "Cable unplugged" if get_carrier is not None and not get_carrier() else "Not connected"
            interfaces.append(EthernetInterface(name=name, state=state))
        return interfaces

    def list_networks(self) -> list[WifiNetwork]:
        devices = self._wifi_devices()
        if not devices:
            raise NetworkError("No Wi-Fi adapter is available")

        strongest: dict[str, WifiNetwork] = {}
        for device in devices:
            active_ap = device.get_active_access_point()
            active_path = active_ap.get_path() if active_ap is not None else None
            for ap in device.get_access_points() or []:
                ssid_bytes = ap.get_ssid()
                if ssid_bytes is None:
                    continue
                raw_ssid = ssid_bytes.get_data()
                if not raw_ssid:
                    continue
                ssid = bytes(raw_ssid).decode("utf-8", errors="replace")
                if not ssid:
                    continue
                flags = int(ap.get_flags())
                wpa_flags = int(ap.get_wpa_flags())
                rsn_flags = int(ap.get_rsn_flags())
                ap_flags = getattr(NM, "80211ApFlags")
                security_flags = getattr(NM, "80211ApSecurityFlags")
                privacy = bool(flags & int(ap_flags.PRIVACY))
                secure = bool(privacy or wpa_flags or rsn_flags)
                combined_security = wpa_flags | rsn_flags
                supports_psk = bool(combined_security & int(security_flags.KEY_MGMT_PSK))
                sae_flag = int(getattr(security_flags, "KEY_MGMT_SAE", 0))
                supports_sae = bool(sae_flag and combined_security & sae_flag)
                # WPA2/WPA3 transition networks accept PSK and should use that
                # profile for maximum compatibility. SAE-only APs need PMF.
                security_type = "wpa-psk" if supports_psk else "sae" if supports_sae else "unsupported"
                network = WifiNetwork(
                    ssid=ssid,
                    signal=int(ap.get_strength()),
                    secure=secure,
                    supported=(not secure or supports_psk or supports_sae),
                    active=ap.get_path() == active_path,
                    access_point_path=ap.get_path(),
                    device_path=device.get_path(),
                    security_type=security_type,
                )
                previous = strongest.get(ssid)
                score = (network.active, network.supported, network.signal)
                previous_score = (
                    (previous.active, previous.supported, previous.signal) if previous is not None else None
                )
                if previous_score is None or score > previous_score:
                    strongest[ssid] = network
        return sorted(strongest.values(), key=lambda item: (not item.active, -item.signal, item.ssid.casefold()))

    def list_saved_networks(self) -> list[SavedWifiConnection]:
        saved_networks: list[SavedWifiConnection] = []
        for connection in self.client.get_connections() or []:
            setting_wifi = connection.get_setting_wireless()
            setting_connection = connection.get_setting_connection()
            if setting_wifi is None or setting_connection is None:
                continue
            ssid = setting_wifi.get_ssid()
            if ssid is None:
                continue
            raw_ssid = bytes(ssid.get_data())
            if not raw_ssid:
                continue
            saved_networks.append(SavedWifiConnection(
                uuid=setting_connection.get_uuid(),
                connection_id=setting_connection.get_id() or "Saved Wi-Fi",
                ssid=raw_ssid.decode("utf-8", errors="replace"),
            ))
        return sorted(saved_networks, key=lambda item: item.ssid.casefold())

    def forget_network_async(self, connection_uuid: str, callback: Callable[[str | None], None]) -> None:
        if not connection_uuid:
            callback("The saved network has no valid identifier.")
            return
        connection = None
        for candidate in self.client.get_connections() or []:
            setting = candidate.get_setting_connection()
            if setting is not None and setting.get_uuid() == connection_uuid:
                connection = candidate
                break
        if connection is None:
            callback("The saved network is no longer available. Refresh and retry.")
            return
        try:
            connection.delete_async(None, self._forget_done, callback)
        except GLib.Error as exc:
            callback(str(exc))

    @staticmethod
    def _forget_done(connection, result, callback) -> None:
        try:
            connection.delete_finish(result)
            callback(None)
        except GLib.Error as exc:
            callback(str(exc))

    def scan_async(self, callback: Callable[[list[WifiNetwork] | None, str | None], None]) -> None:
        devices = self._wifi_devices()
        if not devices:
            callback(None, "No Wi-Fi adapter is available")
            return

        pending = {device.get_path() for device in devices}
        scan_error: list[str] = []
        finish_scheduled = False

        def schedule_finish() -> None:
            nonlocal finish_scheduled
            if not finish_scheduled:
                finish_scheduled = True
                GLib.timeout_add(1800, finish_scan)

        def scan_done(device, result, _user_data=None) -> None:
            try:
                device.request_scan_finish(result)
            except GLib.Error as exc:
                scan_error.append(str(exc))
            pending.discard(device.get_path())
            if pending:
                return
            # NetworkManager reports scan-request completion before all APs are
            # necessarily present in its cache. Read again shortly afterwards.
            schedule_finish()

        def finish_scan() -> bool:
            try:
                callback(self.list_networks(), None)
            except (GLib.Error, NetworkError, TypeError, ValueError) as exc:
                callback(None, scan_error[0] if scan_error else str(exc))
            return GLib.SOURCE_REMOVE

        for device in devices:
            try:
                device.request_scan_async(None, None, scan_done, None)
            except GLib.Error as exc:
                scan_error.append(str(exc))
                pending.discard(device.get_path())
        if not pending:
            schedule_finish()

    def connect_async(
        self,
        network: WifiNetwork,
        password: str,
        callback: Callable[[str | None], None],
    ) -> None:
        if not network.supported or (network.secure and network.security_type not in {"wpa-psk", "sae"}):
            callback("This network uses a security mode Mist does not support.")
            return
        ssid_bytes = network.ssid.encode("utf-8")
        if not 1 <= len(ssid_bytes) <= 32:
            callback("The network name must be between 1 and 32 UTF-8 bytes.")
            return
        password_bytes = password.encode("utf-8")
        if network.secure and network.security_type == "sae" and not 1 <= len(password_bytes) <= 63:
            callback("The WPA3 password must be between 1 and 63 UTF-8 bytes.")
            return
        if network.secure and network.security_type != "sae" and not (
            8 <= len(password_bytes) <= 63
            or (len(password) == 64 and all(char in "0123456789abcdefABCDEF" for char in password))
        ):
            callback("The Wi-Fi password must be 8–63 characters, or a 64-digit hexadecimal key.")
            return

        device = self.client.get_object_by_path(network.device_path)
        ap = self.client.get_object_by_path(network.access_point_path) if network.access_point_path else None
        if device is None or (network.access_point_path and ap is None):
            callback("The Wi-Fi network disappeared. Scan again and retry.")
            return

        # Reuse a saved connection when possible; NetworkManager already holds
        # its secret securely and can activate it without asking again.
        wanted_ssid = network.ssid.encode("utf-8")
        if not password:
            for saved in self.client.get_connections() or []:
                setting_wifi = saved.get_setting_wireless()
                if setting_wifi is None:
                    continue
                saved_ssid = setting_wifi.get_ssid()
                if saved_ssid is not None and bytes(saved_ssid.get_data()) == wanted_ssid:
                    try:
                        self.client.activate_connection_async(
                            saved,
                            device,
                            network.access_point_path or None,
                            None,
                            self._activate_done,
                            callback,
                        )
                    except GLib.Error as exc:
                        callback(str(exc))
                    return

        connection = NM.SimpleConnection.new()
        setting_connection = NM.SettingConnection.new()
        setting_connection.set_property("id", f"Mist Wi-Fi {network.ssid}")
        setting_connection.set_property("uuid", str(uuid.uuid4()))
        setting_connection.set_property("type", "802-11-wireless")
        setting_connection.set_property("autoconnect", True)
        setting_connection.add_permission("user", GLib.get_user_name(), None)

        setting_wifi = NM.SettingWireless.new()
        setting_wifi.set_property("ssid", GLib.Bytes.new(wanted_ssid))
        setting_wifi.set_property("mode", "infrastructure")
        if not network.access_point_path:
            setting_wifi.set_property("hidden", True)

        connection.add_setting(setting_connection)
        connection.add_setting(setting_wifi)

        if network.secure:
            if not password:
                callback("A Wi-Fi password is required.")
                return
            security = NM.SettingWirelessSecurity.new()
            security.set_property("key-mgmt", network.security_type)
            security.set_property("psk", password)
            if network.security_type == "sae":
                security.set_property("pmf", 3)
            setting_wifi.set_property("security", "802-11-wireless-security")
            connection.add_setting(security)

        ipv4 = NM.SettingIP4Config.new()
        ipv4.set_property("method", "auto")
        connection.add_setting(ipv4)
        ipv6 = NM.SettingIP6Config.new()
        ipv6.set_property("method", "auto")
        connection.add_setting(ipv6)

        try:
            self.client.add_and_activate_connection_async(
                connection,
                device,
                network.access_point_path or None,
                None,
                self._add_and_activate_done,
                callback,
            )
        except GLib.Error as exc:
            callback(str(exc))

    def _activate_done(self, client, result, callback) -> None:
        try:
            client.activate_connection_finish(result)
            callback(None)
        except GLib.Error as exc:
            callback(str(exc))

    def _add_and_activate_done(self, client, result, callback) -> None:
        try:
            client.add_and_activate_connection_finish(result)
            callback(None)
        except GLib.Error as exc:
            callback(str(exc))
