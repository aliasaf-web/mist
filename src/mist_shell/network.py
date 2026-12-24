"""NetworkManager-backed Wi-Fi discovery and connection flow."""

from __future__ import annotations

import uuid
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import gi

gi.require_version("NM", "1.0")
gi.require_version("GLib", "2.0")
from gi.repository import GLib, NM


class NetworkError(RuntimeError):
    """A Wi-Fi operation could not be completed."""


_EAP_CHOICES = (
    ("peap", "mschapv2"),
    ("ttls", "pap"),
    ("ttls", "mschapv2"),
    ("tls", ""),
)


def eap_parameters(selected: int) -> tuple[str, str]:
    """Return a safe default for invalid dropdown state instead of choosing TLS."""
    if type(selected) is not int or not 0 <= selected < len(_EAP_CHOICES):
        selected = 0
    return _EAP_CHOICES[selected]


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
    eap_method: str = "peap"
    phase2_auth: str = "mschapv2"
    raw_ssid: bytes | None = None


@dataclass(frozen=True)
class SavedWifiConnection:
    uuid: str
    connection_id: str
    ssid: str


@dataclass(frozen=True)
class EthernetInterface:
    name: str
    state: str


def _display_ssid(raw_ssid: bytes) -> str:
    """Decode an SSID for labels while escaping control and bidirectional characters."""
    decoded = raw_ssid.decode("utf-8", errors="replace")
    return "".join(
        character
        if character.isprintable()
        else f"\\u{ord(character):04x}"
        if ord(character) <= 0xFFFF
        else f"\\U{ord(character):08x}"
        for character in decoded
    )


class NetworkManagerController:
    """Connect to Wi-Fi using libnm and its supported asynchronous API."""

    def __init__(self) -> None:
        try:
            self.client = NM.Client.new(None)
        except GLib.Error as exc:
            raise NetworkError(str(exc)) from exc

    def _wifi_devices(self):
        return [device for device in (self.client.get_devices() or []) if int(device.get_device_type()) == 2]

    def wifi_connection_status(self) -> str:
        devices = self._wifi_devices()
        if not devices:
            raise NetworkError("No Wi-Fi adapter is available")

        connecting = False
        for device in devices:
            state = int(device.get_state())
            if state == 100:  # NM_DEVICE_STATE_ACTIVATED
                active_ap = device.get_active_access_point()
                if active_ap is not None:
                    ssid = active_ap.get_ssid()
                    if ssid is not None:
                        name = _display_ssid(bytes(ssid.get_data()))
                        if name:
                            return f"Connected · {name}"
                return "Connected"
            if state in {40, 50, 60, 70, 80, 90}:
                connecting = True
        return "Connecting" if connecting else "Not connected"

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

        strongest: dict[tuple[bytes, str], WifiNetwork] = {}
        for device in devices:
            active_ap = device.get_active_access_point()
            active_path = active_ap.get_path() if active_ap is not None else None
            for ap in device.get_access_points() or []:
                ssid_bytes = ap.get_ssid()
                if ssid_bytes is None:
                    continue
                raw_ssid = bytes(ssid_bytes.get_data())
                if not raw_ssid:
                    continue
                ssid = _display_ssid(raw_ssid)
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
                eap_flag = int(getattr(security_flags, "KEY_MGMT_802_1X", 0))
                supports_eap = bool(eap_flag and combined_security & eap_flag)
                # Prefer broadly compatible WPA-PSK for transition APs; WPA3
                # SAE-only and enterprise APs get their own authentication path.
                security_type = (
                    "wpa-psk" if supports_psk else
                    "sae" if supports_sae else
                    "wpa-eap" if supports_eap else
                    "unsupported"
                )
                network = WifiNetwork(
                    ssid=ssid,
                    signal=int(ap.get_strength()),
                    secure=secure,
                    supported=(not secure or supports_psk or supports_sae or supports_eap),
                    active=ap.get_path() == active_path,
                    access_point_path=ap.get_path(),
                    device_path=device.get_path(),
                    security_type=security_type,
                    raw_ssid=raw_ssid,
                )
                security_key = network.security_type if network.secure else "open"
                network_key = (raw_ssid, security_key)
                previous = strongest.get(network_key)
                score = (network.active, network.supported, network.signal)
                previous_score = (
                    (previous.active, previous.supported, previous.signal) if previous is not None else None
                )
                if previous_score is None or score > previous_score:
                    strongest[network_key] = network
        return sorted(
            strongest.values(),
            key=lambda item: (
                not item.active,
                -item.signal,
                item.ssid.casefold(),
                item.security_type,
            ),
        )

    def _find_saved_profile(self, network: WifiNetwork):
        wanted_ssid = network.raw_ssid or network.ssid.encode("utf-8")
        accepted_keys = {
            "wpa-psk": {"wpa-psk", "sae"},
            "sae": {"wpa-psk", "sae"},
            "wpa-eap": {"wpa-eap"},
        }.get(network.security_type, set())
        for saved in self.client.get_connections() or []:
            setting_wifi = saved.get_setting_wireless()
            setting_security = saved.get_setting_wireless_security()
            if setting_wifi is None or (setting_security is not None) != network.secure:
                continue
            saved_ssid = setting_wifi.get_ssid()
            if saved_ssid is None or bytes(saved_ssid.get_data()) != wanted_ssid:
                continue
            if network.secure:
                if setting_security.get_key_mgmt() not in accepted_keys:
                    continue
            return saved
        return None

    def has_saved_profile(self, network: WifiNetwork) -> bool:
        return self._find_saved_profile(network) is not None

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
                ssid=_display_ssid(raw_ssid),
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

    @staticmethod
    def _certificate_uri(path: str, label: str, required: bool = True):
        if not path.strip():
            if required:
                raise ValueError(f"Choose a {label} file.")
            return None
        try:
            resolved = Path(path).expanduser().resolve(strict=True)
            if not resolved.is_file() or not os.access(resolved, os.R_OK):
                raise OSError("not a readable file")
        except (OSError, RuntimeError, ValueError) as exc:
            raise ValueError(f"Choose a readable {label} file: {exc}") from exc
        return GLib.Bytes.new(resolved.as_uri().encode("utf-8") + b"\0")

    def connect_async(
        self,
        network: WifiNetwork,
        password: str,
        callback: Callable[[str | None], None],
        identity: str = "",
        ca_certificate_path: str = "",
        client_certificate_path: str = "",
        private_key_path: str = "",
    ) -> None:
        supported_modes = {"wpa-psk", "sae", "wpa-eap"}
        if not network.supported or (network.secure and network.security_type not in supported_modes):
            callback("This network uses a security mode Mist does not support.")
            return
        ssid_bytes = network.raw_ssid or network.ssid.encode("utf-8")
        if not 1 <= len(ssid_bytes) <= 32:
            callback("The network name must be between 1 and 32 UTF-8 bytes.")
            return

        device = self.client.get_object_by_path(network.device_path)
        ap = self.client.get_object_by_path(network.access_point_path) if network.access_point_path else None
        if device is None or (network.access_point_path and ap is None):
            callback("The Wi-Fi network disappeared. Scan again and retry.")
            return

        # Saved secrets stay under NetworkManager control. Allow a user to
        # reconnect without re-entering credentials or the CA certificate.
        if (
            not password
            and not identity
            and not ca_certificate_path
            and not client_certificate_path
            and not private_key_path
        ):
            saved = self._find_saved_profile(network)
            if saved is not None:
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

        password_bytes = password.encode("utf-8")
        ca_certificate = None
        client_certificate = None
        private_key = None
        if network.secure and network.security_type == "sae":
            if not 1 <= len(password_bytes) <= 63:
                callback("The WPA3 password must be between 1 and 63 UTF-8 bytes.")
                return
        elif network.secure and network.security_type == "wpa-psk":
            if not (
                8 <= len(password_bytes) <= 63
                or (len(password) == 64 and all(char in "0123456789abcdefABCDEF" for char in password))
            ):
                callback("The Wi-Fi password must be 8–63 characters, or a 64-digit hexadecimal key.")
                return
        elif network.secure and network.security_type == "wpa-eap":
            allowed_phase2 = {
                "peap": {"mschapv2"},
                "ttls": {"pap", "mschapv2"},
                "tls": {""},
            }
            if network.eap_method not in allowed_phase2 or network.phase2_auth not in allowed_phase2[network.eap_method]:
                callback("This enterprise authentication method is not supported.")
                return
            if not identity.strip():
                callback("An enterprise username is required.")
                return
            if network.eap_method == "tls":
                if len(password_bytes) > 4096:
                    callback("The private-key passphrase is too long.")
            elif not password_bytes or len(password_bytes) > 4096:
                callback("An enterprise password is required.")
                return
            try:
                ca_certificate = self._certificate_uri(
                    ca_certificate_path, "CA certificate", required=True
                )
                if network.eap_method == "tls":
                    client_certificate = self._certificate_uri(
                        client_certificate_path, "client certificate", required=True
                    )
                    private_key = self._certificate_uri(private_key_path, "private key", required=True)
            except (OSError, RuntimeError, ValueError) as exc:
                callback(str(exc))
                return

        wanted_ssid = ssid_bytes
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
            security = NM.SettingWirelessSecurity.new()
            security.set_property("key-mgmt", network.security_type)
            if network.security_type == "wpa-eap":
                security_8021x = NM.Setting8021x.new()
                security_8021x.set_property("eap", [network.eap_method])
                security_8021x.set_property("identity", identity.strip())
                security_8021x.set_property("ca-cert", ca_certificate)
                if network.eap_method == "tls":
                    security_8021x.set_property("client-cert", client_certificate)
                    security_8021x.set_property("private-key", private_key)
                    if password:
                        security_8021x.set_property("private-key-password", password)
                else:
                    security_8021x.set_property("password", password)
                    security_8021x.set_property("phase2-auth", network.phase2_auth)
                connection.add_setting(security_8021x)
            else:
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
