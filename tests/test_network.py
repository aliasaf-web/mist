"""Small unit tests for Wi-Fi list interpretation (without system D-Bus)."""

from __future__ import annotations

import importlib
import sys
import tempfile
import types
import unittest
from pathlib import Path
from types import SimpleNamespace


class _GLibError(Exception):
    pass


class _Bytes:
    def __init__(self, data: bytes):
        self.data = data

    @staticmethod
    def new(data: bytes):
        return _Bytes(data)

    def get_data(self) -> bytes:
        return self.data


class _FakeSetting:
    def __init__(self):
        self.properties = {}
        self.permissions = []

    def set_property(self, name, value):
        self.properties[name] = value

    def add_permission(self, *permission):
        self.permissions.append(permission)


class _FakeConnection:
    def __init__(self):
        self.settings = []

    def add_setting(self, setting):
        self.settings.append(setting)


class _AccessPoint:
    def __init__(self, ssid, strength, flags=0, wpa=0, rsn=0, path="/ap"):
        self.ssid = ssid
        self.strength = strength
        self.flags = flags
        self.wpa = wpa
        self.rsn = rsn
        self.path = path

    def get_ssid(self):
        return _Bytes(self.ssid) if self.ssid is not None else None

    def get_strength(self):
        return self.strength

    def get_flags(self):
        return self.flags

    def get_wpa_flags(self):
        return self.wpa

    def get_rsn_flags(self):
        return self.rsn

    def get_path(self):
        return self.path


class _Device:
    def __init__(self, access_points, active=None, path="/device"):
        self.access_points = access_points
        self.active = active
        self.path = path

    def get_device_type(self):
        return 2

    def get_active_access_point(self):
        return self.active

    def get_access_points(self):
        return self.access_points

    def get_path(self):
        return self.path


class NetworkListTests(unittest.TestCase):
    def test_eap_dropdown_invalid_state_falls_back_to_peap_not_tls(self):
        self.assertEqual(self.network_module.eap_parameters(0), ("peap", "mschapv2"))
        self.assertEqual(self.network_module.eap_parameters(3), ("tls", ""))
        for invalid in (-1, 4, 2**32 - 1, None, "3"):
            with self.subTest(invalid=invalid):
                self.assertEqual(self.network_module.eap_parameters(invalid), ("peap", "mschapv2"))

    @classmethod
    def setUpClass(cls):
        # Debian supplies PyGObject and libnm. The test only needs tiny GI
        # stand-ins to exercise list formatting and security classification.
        gi = types.ModuleType("gi")
        gi.require_version = lambda *_args: None
        repository = types.ModuleType("gi.repository")
        repository.GLib = SimpleNamespace(
            Error=_GLibError,
            SOURCE_REMOVE=False,
            timeout_add=lambda _milliseconds, callback: callback(),
            Bytes=_Bytes,
            get_user_name=lambda: "mist-test",
        )
        setting_type = SimpleNamespace(new=lambda: _FakeSetting())
        repository.NM = SimpleNamespace(
            **{
                "80211ApFlags": SimpleNamespace(PRIVACY=1),
                "80211ApSecurityFlags": SimpleNamespace(KEY_MGMT_PSK=0x100, KEY_MGMT_SAE=0x200, KEY_MGMT_802_1X=0x400),
                "SimpleConnection": SimpleNamespace(new=lambda: _FakeConnection()),
                "SettingConnection": setting_type,
                "SettingWireless": setting_type,
                "SettingWirelessSecurity": setting_type,
                "Setting8021x": setting_type,
                "SettingIP4Config": setting_type,
                "SettingIP6Config": setting_type,
            }
        )
        gi.repository = repository
        cls._original_gi = sys.modules.get("gi")
        cls._original_repository = sys.modules.get("gi.repository")
        sys.modules["gi"] = gi
        sys.modules["gi.repository"] = repository
        sys.path.insert(0, "src")
        sys.modules.pop("mist_shell.network", None)
        cls.network_module = importlib.import_module("mist_shell.network")

    @classmethod
    def tearDownClass(cls):
        sys.modules.pop("mist_shell.network", None)
        if cls._original_gi is None:
            sys.modules.pop("gi", None)
        else:
            sys.modules["gi"] = cls._original_gi
        if cls._original_repository is None:
            sys.modules.pop("gi.repository", None)
        else:
            sys.modules["gi.repository"] = cls._original_repository
        try:
            sys.path.remove("src")
        except ValueError:
            pass

    def controller_for(self, devices):
        controller = self.network_module.NetworkManagerController.__new__(
            self.network_module.NetworkManagerController
        )
        controller.client = SimpleNamespace(get_devices=lambda: devices)
        return controller

    def test_ethernet_status_distinguishes_connected_and_unplugged_links(self):
        class WiredDevice:
            def __init__(self, name, state, carrier):
                self.name = name
                self.state = state
                self.carrier = carrier

            def get_device_type(self):
                return 1

            def get_iface(self):
                return self.name

            def get_state(self):
                return self.state

            def get_carrier(self):
                return self.carrier

        controller = self.controller_for([
            WiredDevice("enp1s0", 100, True),
            WiredDevice("enp2s0", 30, False),
            WiredDevice("enp3s0", 70, True),
        ])
        statuses = {item.name: item.state for item in controller.ethernet_status()}
        self.assertEqual(statuses, {
            "enp1s0": "Connected",
            "enp2s0": "Cable unplugged",
            "enp3s0": "Connecting",
        })

    def test_wifi_connection_status_shows_active_ssid_and_states_safely(self):
        active_device = SimpleNamespace(
            get_device_type=lambda: 2,
            get_state=lambda: 100,
            get_active_access_point=lambda: _AccessPoint(bytes((76, 97, 98, 27, 87, 105, 70, 105)), 85),
        )
        controller = self.controller_for([active_device])
        self.assertEqual(
            controller.wifi_connection_status(), "Connected · Lab" + chr(92) + "u001bWiFi"
        )

        connecting_device = SimpleNamespace(
            get_device_type=lambda: 2,
            get_state=lambda: 70,
            get_active_access_point=lambda: None,
        )
        self.assertEqual(
            self.controller_for([connecting_device]).wifi_connection_status(), "Connecting"
        )

        idle_device = SimpleNamespace(
            get_device_type=lambda: 2,
            get_state=lambda: 30,
            get_active_access_point=lambda: None,
        )
        self.assertEqual(
            self.controller_for([idle_device]).wifi_connection_status(), "Not connected"
        )

    def test_wifi_connection_status_rejects_missing_adapter(self):
        with self.assertRaisesRegex(self.network_module.NetworkError, "No Wi-Fi adapter"):
            self.controller_for([]).wifi_connection_status()

    def test_enterprise_profile_requires_ca_and_builds_peap_mschapv2(self):
        with tempfile.TemporaryDirectory() as directory:
            ca_file = Path(directory) / "enterprise CA.pem"
            ca_file.write_text("test certificate placeholder")
            device = _Device([], path="/wifi-device")
            profile = _FakeConnection()
            calls = []
            original_new = self.network_module.NM.SimpleConnection.new
            self.network_module.NM.SimpleConnection.new = lambda: profile
            try:
                controller = self.network_module.NetworkManagerController.__new__(
                    self.network_module.NetworkManagerController
                )
                controller.client = SimpleNamespace(
                    get_object_by_path=lambda path: device if path == device.path else None,
                    get_connections=lambda: [],
                    add_and_activate_connection_async=lambda *arguments: calls.append(arguments),
                )
                network = self.network_module.WifiNetwork(
                    ssid="Campus", signal=80, secure=True, supported=True,
                    active=False, access_point_path="/ap", device_path=device.path,
                    security_type="wpa-eap", eap_method="peap", phase2_auth="mschapv2",
                )
                # Visible APs must still resolve to a libnm object.
                controller.client.get_object_by_path = lambda path: device if path == device.path else _AccessPoint(b"Campus", 80) if path == "/ap" else None
                results = []
                controller.connect_async(network, "student-password", results.append, "student@example.edu", str(ca_file))
            finally:
                self.network_module.NM.SimpleConnection.new = original_new

            self.assertEqual(results, [])
            self.assertEqual(len(calls), 1)
            security = next(
                setting for setting in profile.settings
                if setting.properties.get("key-mgmt") == "wpa-eap"
            )
            self.assertEqual(security.properties, {"key-mgmt": "wpa-eap"})
            enterprise = next(
                setting for setting in profile.settings
                if setting.properties.get("eap") == ["peap"]
            )
            self.assertEqual(enterprise.properties["identity"], "student@example.edu")
            self.assertEqual(enterprise.properties["password"], "student-password")
            self.assertEqual(enterprise.properties["phase2-auth"], "mschapv2")
            expected_ca = ca_file.resolve().as_uri().encode("utf-8") + b"\0"
            self.assertEqual(enterprise.properties["ca-cert"].get_data(), expected_ca)

    def test_enterprise_tls_profile_uses_client_certificate_and_private_key(self):
        with tempfile.TemporaryDirectory() as directory:
            ca_file = Path(directory) / "ca.pem"
            client_file = Path(directory) / "client.pem"
            key_file = Path(directory) / "private key.pem"
            for path in (ca_file, client_file, key_file):
                path.write_text("test PEM placeholder")
            device = _Device([], path="/wifi-device")
            profile = _FakeConnection()
            calls = []
            original_new = self.network_module.NM.SimpleConnection.new
            self.network_module.NM.SimpleConnection.new = lambda: profile
            try:
                controller = self.network_module.NetworkManagerController.__new__(
                    self.network_module.NetworkManagerController
                )
                controller.client = SimpleNamespace(
                    get_object_by_path=lambda path: device if path == device.path else _AccessPoint(b"Campus", 80),
                    get_connections=lambda: [],
                    add_and_activate_connection_async=lambda *arguments: calls.append(arguments),
                )
                network = self.network_module.WifiNetwork(
                    ssid="Campus", signal=80, secure=True, supported=True,
                    active=False, access_point_path="/ap", device_path=device.path,
                    security_type="wpa-eap", eap_method="tls", phase2_auth="",
                )
                results = []
                controller.connect_async(
                    network,
                    "key-passphrase",
                    results.append,
                    "student@example.edu",
                    str(ca_file),
                    str(client_file),
                    str(key_file),
                )
            finally:
                self.network_module.NM.SimpleConnection.new = original_new

            self.assertEqual(results, [])
            self.assertEqual(len(calls), 1)
            enterprise = next(
                setting for setting in profile.settings
                if setting.properties.get("eap") == ["tls"]
            )
            self.assertEqual(enterprise.properties["identity"], "student@example.edu")
            self.assertEqual(enterprise.properties["private-key-password"], "key-passphrase")
            self.assertNotIn("password", enterprise.properties)
            self.assertNotIn("phase2-auth", enterprise.properties)
            for property_name, path in (
                ("ca-cert", ca_file),
                ("client-cert", client_file),
                ("private-key", key_file),
            ):
                expected = path.resolve().as_uri().encode("utf-8") + b"\0"
                self.assertEqual(enterprise.properties[property_name].get_data(), expected)

    def test_enterprise_tls_requires_client_certificate_and_key(self):
        with tempfile.TemporaryDirectory() as directory:
            ca_file = Path(directory) / "ca.pem"
            client_file = Path(directory) / "client.pem"
            ca_file.write_text("CA placeholder")
            client_file.write_text("client placeholder")
            device = _Device([], path="/wifi-device")
            calls = []
            controller = self.network_module.NetworkManagerController.__new__(
                self.network_module.NetworkManagerController
            )
            controller.client = SimpleNamespace(
                get_object_by_path=lambda path: device if path == device.path else _AccessPoint(b"Campus", 80),
                get_connections=lambda: [],
                add_and_activate_connection_async=lambda *arguments: calls.append(arguments),
            )
            network = self.network_module.WifiNetwork(
                ssid="Campus", signal=80, secure=True, supported=True,
                active=False, access_point_path="/ap", device_path=device.path,
                security_type="wpa-eap", eap_method="tls", phase2_auth="",
            )
            for cert_path, key_path, expected in (
                ("", "", "client certificate"),
                (str(client_file), "", "private key"),
            ):
                errors = []
                controller.connect_async(
                    network, "", errors.append, "student", str(ca_file), cert_path, key_path
                )
                self.assertEqual(len(errors), 1)
                self.assertIn(expected, errors[0])
            self.assertEqual(calls, [])

    def test_enterprise_profile_rejects_missing_ca_certificate(self):
        device = _Device([], path="/wifi-device")
        calls = []
        controller = self.network_module.NetworkManagerController.__new__(
            self.network_module.NetworkManagerController
        )
        controller.client = SimpleNamespace(
            get_object_by_path=lambda path: device if path == device.path else _AccessPoint(b"Campus", 80),
            get_connections=lambda: [],
            add_and_activate_connection_async=lambda *arguments: calls.append(arguments),
        )
        network = self.network_module.WifiNetwork(
            ssid="Campus", signal=80, secure=True, supported=True,
            active=False, access_point_path="/ap", device_path=device.path,
            security_type="wpa-eap",
        )
        errors = []
        controller.connect_async(network, "password", errors.append, "student", "/missing/ca.pem")
        self.assertEqual(calls, [])
        self.assertEqual(len(errors), 1)
        self.assertIn("CA certificate", errors[0])

    def test_saved_profile_reconnects_without_reentering_password(self):
        ap = _AccessPoint(b"Home", 70, rsn=0x100, path="/home-ap")
        device = _Device([ap], path="/wifi-device")
        saved = SimpleNamespace(
            get_setting_wireless=lambda: SimpleNamespace(get_ssid=lambda: _Bytes(b"Home")),
            get_setting_wireless_security=lambda: SimpleNamespace(get_key_mgmt=lambda: "wpa-psk"),
        )
        activation_calls = []
        added_calls = []
        controller = self.network_module.NetworkManagerController.__new__(
            self.network_module.NetworkManagerController
        )
        controller.client = SimpleNamespace(
            get_object_by_path={device.path: device, ap.path: ap}.get,
            get_connections=lambda: [saved],
            activate_connection_async=lambda *arguments: activation_calls.append(arguments),
            add_and_activate_connection_async=lambda *arguments: added_calls.append(arguments),
        )
        network = self.network_module.WifiNetwork(
            ssid="Home", signal=70, secure=True, supported=True,
            active=False, access_point_path=ap.path, device_path=device.path,
        )
        results = []
        self.assertTrue(controller.has_saved_profile(network))
        controller.connect_async(network, "", results.append)
        self.assertEqual(len(activation_calls), 1)
        self.assertIs(activation_calls[0][0], saved)
        self.assertEqual(added_calls, [])
        self.assertEqual(results, [])

    def test_saved_profile_lookup_requires_matching_ssid_and_security(self):
        saved = SimpleNamespace(
            get_setting_wireless=lambda: SimpleNamespace(get_ssid=lambda: _Bytes(b"Other WiFi")),
            get_setting_wireless_security=lambda: SimpleNamespace(get_key_mgmt=lambda: "wpa-eap"),
        )
        controller = self.controller_for([])
        controller.client = SimpleNamespace(get_connections=lambda: [saved])
        network = self.network_module.WifiNetwork(
            ssid="Home", signal=40, secure=True, supported=True,
            active=False, access_point_path="", device_path="/wifi-device",
            security_type="wpa-psk",
        )
        self.assertFalse(controller.has_saved_profile(network))

    def test_lists_saved_wifi_profiles_without_exposing_secrets(self):
        saved_setting = SimpleNamespace(
            get_uuid=lambda: "profile-uuid",
            get_id=lambda: "Home profile",
        )
        wifi_setting = SimpleNamespace(get_ssid=lambda: _Bytes(b"Home WiFi"))
        profile = SimpleNamespace(
            get_setting_wireless=lambda: wifi_setting,
            get_setting_connection=lambda: saved_setting,
        )
        other_profile = SimpleNamespace(
            get_setting_wireless=lambda: None,
            get_setting_connection=lambda: saved_setting,
        )
        controller = self.controller_for([])
        controller.client = SimpleNamespace(get_connections=lambda: [other_profile, profile])

        networks = controller.list_saved_networks()
        self.assertEqual(len(networks), 1)
        self.assertEqual(networks[0].uuid, "profile-uuid")
        self.assertEqual(networks[0].connection_id, "Home profile")
        self.assertEqual(networks[0].ssid, "Home WiFi")
        self.assertFalse(hasattr(networks[0], "password"))

    def test_forget_saved_network_uses_async_delete(self):
        calls = []
        setting = SimpleNamespace(get_uuid=lambda: "profile-uuid")
        class RemoteProfile:
            def get_setting_connection(self):
                return setting

            def delete_async(self, cancellable, callback, user_data):
                calls.append((cancellable, callback, user_data))

            def delete_finish(self, _result):
                return True

        profile = RemoteProfile()
        controller = self.controller_for([])
        controller.client = SimpleNamespace(get_connections=lambda: [profile])
        results = []
        controller.forget_network_async("profile-uuid", results.append)

        self.assertEqual(calls[0][0], None)
        self.assertIs(calls[0][2].__self__, results)
        calls[0][1](profile, object(), calls[0][2])
        self.assertEqual(results, [None])

    def test_missing_saved_network_returns_clear_error(self):
        controller = self.controller_for([])
        controller.client = SimpleNamespace(get_connections=lambda: [])
        errors = []
        controller.forget_network_async("missing", errors.append)
        self.assertEqual(len(errors), 1)
        self.assertIn("no longer available", errors[0])

    def test_classifies_open_personal_and_enterprise_networks(self):
        aps = [
            _AccessPoint(b"Open", 35, path="/open"),
            _AccessPoint(b"Personal", 75, wpa=0x100, path="/personal"),
            _AccessPoint(b"Enterprise", 90, rsn=0x400, path="/enterprise"),
            _AccessPoint(b"WPA3", 82, rsn=0x200, path="/wpa3"),
            _AccessPoint(b"Transition", 78, rsn=0x300, path="/transition"),
            _AccessPoint(b"Unknown enterprise", 70, rsn=0x800, path="/unknown"),
            _AccessPoint(b"Legacy WEP", 30, flags=1, path="/wep"),
        ]
        networks = self.controller_for([_Device(aps)]).list_networks()
        by_ssid = {network.ssid: network for network in networks}

        self.assertEqual(set(by_ssid), {"Open", "Personal", "Enterprise", "WPA3", "Transition", "Unknown enterprise", "Legacy WEP"})
        self.assertFalse(by_ssid["Open"].secure)
        self.assertTrue(by_ssid["Open"].supported)
        self.assertTrue(by_ssid["Personal"].secure)
        self.assertTrue(by_ssid["Personal"].supported)
        self.assertTrue(by_ssid["Enterprise"].secure)
        self.assertTrue(by_ssid["Enterprise"].supported)
        self.assertEqual(by_ssid["Enterprise"].security_type, "wpa-eap")
        self.assertFalse(by_ssid["Unknown enterprise"].supported)
        self.assertTrue(by_ssid["WPA3"].supported)
        self.assertEqual(by_ssid["WPA3"].security_type, "sae")
        self.assertTrue(by_ssid["Transition"].supported)
        self.assertEqual(by_ssid["Transition"].security_type, "wpa-psk")
        self.assertTrue(by_ssid["Legacy WEP"].secure)
        self.assertFalse(by_ssid["Legacy WEP"].supported)

    def test_prefers_supported_duplicate_and_preserves_ssid_spaces(self):
        weak = _AccessPoint(b" Cafe ", 20, path="/weak")
        strong_unsupported = _AccessPoint(b" Cafe ", 90, rsn=0x800, path="/unsupported")
        supported = _AccessPoint(b" Cafe ", 55, rsn=0x100, path="/personal")
        active = _AccessPoint(b"Active", 40, path="/active")
        device = _Device([weak, strong_unsupported, supported, active], active=active)

        networks = self.controller_for([device]).list_networks()
        personal = [network for network in networks if network.ssid == " Cafe " and network.secure]
        open_network = next(
            network for network in networks if network.ssid == " Cafe " and not network.secure
        )

        self.assertEqual(len(personal), 2)
        supported = next(network for network in personal if network.supported)
        self.assertEqual(supported.signal, 55)
        self.assertEqual(supported.security_type, "wpa-psk")
        self.assertEqual(open_network.signal, 20)
        self.assertTrue(next(network for network in networks if network.ssid == "Active").active)
        self.assertEqual(networks[0].ssid, "Active")

    def test_non_utf8_and_control_characters_in_ssids_are_displayed_safely_and_connect(self):
        raw_ssid = b"Cafe\xff\nGuest" + "\U000e0001".encode("utf-8")
        access_point = _AccessPoint(raw_ssid, 75, path="/odd-ap")
        device = _Device([access_point], path="/wifi-device")
        profile = _FakeConnection()
        original_new = self.network_module.NM.SimpleConnection.new
        self.network_module.NM.SimpleConnection.new = lambda: profile
        try:
            controller = self.network_module.NetworkManagerController.__new__(
                self.network_module.NetworkManagerController
            )
            controller.client = SimpleNamespace(
                get_devices=lambda: [device],
                get_object_by_path={device.path: device, access_point.path: access_point}.get,
                get_connections=lambda: [],
                add_and_activate_connection_async=lambda *_arguments: None,
            )
            network = controller.list_networks()[0]
            self.assertEqual(network.ssid, "Cafe�\\u000aGuest\\U000e0001")
            self.assertEqual(network.raw_ssid, raw_ssid)
            results = []
            controller.connect_async(network, "", results.append)
        finally:
            self.network_module.NM.SimpleConnection.new = original_new

        self.assertEqual(results, [])
        wifi_setting = next(
            setting for setting in profile.settings if "ssid" in setting.properties
        )
        self.assertEqual(wifi_setting.properties["ssid"].get_data(), raw_ssid)

    def test_same_ssid_advertising_personal_and_enterprise_is_not_collapsed(self):
        personal_ap = _AccessPoint(b"Campus", 65, rsn=0x100, path="/personal")
        enterprise_ap = _AccessPoint(b"Campus", 90, rsn=0x400, path="/enterprise")
        device = _Device([personal_ap, enterprise_ap], path="/wifi-device")

        networks = self.controller_for([device]).list_networks()
        campus_networks = [network for network in networks if network.ssid == "Campus"]

        self.assertEqual(
            {(network.security_type, network.signal) for network in campus_networks},
            {("wpa-psk", 65), ("wpa-eap", 90)},
        )

    def test_scan_uses_async_libnm_signature_and_returns_cached_networks(self):
        access_point = _AccessPoint(b"Scan result", 62, path="/scan-result")

        class ScanDevice(_Device):
            def request_scan_async(self, options, cancellable, callback, user_data):
                self.scan_arguments = (options, cancellable, user_data)
                callback(self, object(), user_data)

            def request_scan_finish(self, _result):
                return True

        device = ScanDevice([access_point])
        controller = self.controller_for([device])
        completed = []
        controller.scan_async(lambda networks, error: completed.append((networks, error)))

        self.assertEqual(device.scan_arguments, (None, None, None))
        self.assertEqual(len(completed), 1)
        self.assertIsNone(completed[0][1])
        self.assertEqual(completed[0][0][0].ssid, "Scan result")

    def test_personal_connection_builds_user_scoped_wpa_profile(self):
        ap = _AccessPoint(b"Home WiFi", 88, rsn=0x100, path="/home-ap")
        device = _Device([ap], path="/wifi-device")
        calls = []
        objects = {device.path: device, ap.path: ap}
        controller = self.network_module.NetworkManagerController.__new__(
            self.network_module.NetworkManagerController
        )
        controller.client = SimpleNamespace(
            get_object_by_path=objects.get,
            get_connections=lambda: [],
            add_and_activate_connection_async=lambda *arguments: calls.append(arguments),
            add_and_activate_connection_finish=lambda _result: object(),
        )
        network = self.network_module.WifiNetwork(
            ssid="Home WiFi",
            signal=88,
            secure=True,
            supported=True,
            active=False,
            access_point_path=ap.path,
            device_path=device.path,
        )
        callback_results = []
        completion_callback = callback_results.append

        controller.connect_async(network, "test-password", completion_callback)

        self.assertEqual(len(calls), 1)
        connection, passed_device, specific_object, cancellable, _callback, user_data = calls[0]
        self.assertIs(passed_device, device)
        self.assertEqual(specific_object, ap.path)
        self.assertIsNone(cancellable)
        self.assertIs(user_data, completion_callback)
        self.assertEqual(len(connection.settings), 5)
        connection_setting, wireless, security, ipv4, ipv6 = connection.settings
        self.assertEqual(connection_setting.properties["type"], "802-11-wireless")
        self.assertEqual(connection_setting.permissions, [("user", "mist-test", None)])
        self.assertEqual(wireless.properties["ssid"].get_data(), b"Home WiFi")
        self.assertEqual(wireless.properties["security"], "802-11-wireless-security")
        self.assertEqual(security.properties["key-mgmt"], "wpa-psk")
        self.assertEqual(security.properties["psk"], "test-password")
        self.assertEqual(ipv4.properties["method"], "auto")
        self.assertEqual(ipv6.properties["method"], "auto")
        self.assertEqual(callback_results, [])
        _callback(controller.client, object(), user_data)
        self.assertEqual(callback_results, [None])

    def test_wpa3_sae_profile_requires_protected_management_frames(self):
        device = _Device([], path="/wifi-device")
        calls = []
        profile = _FakeConnection()
        original_new = self.network_module.NM.SimpleConnection.new
        self.network_module.NM.SimpleConnection.new = lambda: profile
        try:
            controller = self.network_module.NetworkManagerController.__new__(
                self.network_module.NetworkManagerController
            )
            controller.client = SimpleNamespace(
                get_object_by_path=lambda path: device if path == device.path else None,
                get_connections=lambda: [],
                add_and_activate_connection_async=lambda *arguments: calls.append(arguments),
            )
            network = self.network_module.WifiNetwork(
                ssid="Modern WiFi", signal=75, secure=True, supported=True,
                active=False, access_point_path="", device_path=device.path,
                security_type="sae",
            )
            controller.connect_async(network, "sae-passphrase", lambda _error: None)
        finally:
            self.network_module.NM.SimpleConnection.new = original_new

        security = next(
            setting for setting in profile.settings
            if setting.properties.get("key-mgmt") == "sae"
        )
        self.assertEqual(security.properties["psk"], "sae-passphrase")
        self.assertEqual(security.properties["pmf"], 3)
        self.assertEqual(len(calls), 1)

    def test_hidden_network_profile_uses_hidden_ssid_and_no_ap_path(self):
        device = _Device([], path="/wifi-device")
        calls = []
        connection_holder = []
        original_new = self.network_module.NM.SimpleConnection.new

        def new_connection():
            connection = _FakeConnection()
            connection_holder.append(connection)
            return connection

        self.network_module.NM.SimpleConnection.new = new_connection
        try:
            controller = self.network_module.NetworkManagerController.__new__(
                self.network_module.NetworkManagerController
            )
            controller.client = SimpleNamespace(
                get_object_by_path=lambda path: device if path == device.path else None,
                get_connections=lambda: [],
                add_and_activate_connection_async=lambda *arguments: calls.append(arguments),
            )
            hidden = self.network_module.WifiNetwork(
                ssid="Hidden home", signal=0, secure=True, supported=True,
                active=False, access_point_path="", device_path=device.path,
            )
            results = []
            controller.connect_async(hidden, "hidden-password", results.append)
        finally:
            self.network_module.NM.SimpleConnection.new = original_new

        self.assertEqual(len(calls), 1)
        self.assertIsNone(calls[0][2])
        self.assertEqual(calls[0][0], connection_holder[0])
        wireless = next(
            setting for setting in connection_holder[0].settings
            if setting.properties.get("mode") == "infrastructure"
        )
        self.assertTrue(wireless.properties["hidden"])
        self.assertEqual(wireless.properties["ssid"].get_data(), b"Hidden home")
        self.assertEqual(results, [])

    def test_invalid_wifi_password_is_rejected_before_profile_creation(self):
        device = _Device([], path="/wifi-device")
        calls = []
        controller = self.network_module.NetworkManagerController.__new__(
            self.network_module.NetworkManagerController
        )
        controller.client = SimpleNamespace(
            get_object_by_path=lambda _path: device,
            add_and_activate_connection_async=lambda *arguments: calls.append(arguments),
        )
        network = self.network_module.WifiNetwork(
            ssid="Home", signal=50, secure=True, supported=True,
            active=False, access_point_path="", device_path=device.path,
        )
        errors = []
        controller.connect_async(network, "tiny", errors.append)
        self.assertEqual(calls, [])
        self.assertEqual(len(errors), 1)
        self.assertIn("8–63", errors[0])

    def test_rejects_network_names_outside_wifi_ssid_size(self):
        device = _Device([], path="/wifi-device")
        controller = self.network_module.NetworkManagerController.__new__(
            self.network_module.NetworkManagerController
        )
        controller.client = SimpleNamespace(get_object_by_path=lambda _path: device)
        network = self.network_module.WifiNetwork(
            ssid="x" * 33, signal=0, secure=False, supported=True,
            active=False, access_point_path="", device_path=device.path,
        )
        errors = []
        controller.connect_async(network, "", errors.append)
        self.assertEqual(len(errors), 1)
        self.assertIn("1 and 32", errors[0])

    def test_missing_wifi_adapter_reports_actionable_error(self):
        with self.assertRaisesRegex(self.network_module.NetworkError, "No Wi-Fi adapter"):
            self.controller_for([]).list_networks()


if __name__ == "__main__":
    unittest.main()
