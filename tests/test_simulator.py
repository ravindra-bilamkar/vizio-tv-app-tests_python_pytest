"""End-to-end tests against the local VizioTVSimulator."""

from __future__ import annotations

import json
import urllib.request

import pytest

from vizio_tv import AppInfo, VizioApiError, VizioSmartCastClient, VizioTVSimulator


def test_simulator_pairing_and_app_lifecycle() -> None:
    """Pair with the local simulator, launch an app, and verify TV state changes."""
    with VizioTVSimulator(pin="5678", initial_token=None) as sim:
        client = VizioSmartCastClient(
            ip=sim.host,
            port=sim.port,
            scheme="http",
        )

        # Unauthenticated calls are rejected before pairing
        with pytest.raises(VizioApiError):
            client.get_current_app()

        # Pair using the simulator's PIN
        challenge = client.start_pairing("SimTest", "sim-test-01")
        token = client.complete_pairing(
            device_id="sim-test-01",
            pairing_req_token=challenge.pairing_req_token,
            pin="5678",
            challenge_type=challenge.challenge_type,
        )
        assert token.startswith("sim-")

        # Initial app is SmartCast Home
        assert client.get_current_app()["NAME"] == "SmartCast Home"

        # Launch Netflix and verify current app updates
        client.launch_app(AppInfo(app_id="1", name_space=2, name="Netflix"))
        current = client.get_current_app()
        assert current["NAME"] == "Netflix"
        assert current["VALUE"] == {"APP_ID": "1", "NAME_SPACE": 2}

        # Power off via remote key command and verify power state
        client.press_key("power_off")
        assert client.get_power_state() is False
        assert sim.state.powered_on is False

        # Volume keys are ignored while in standby, and work once powered on
        initial_vol = sim.state.volume
        client.press_key("vol_up")
        assert sim.state.volume == initial_vol

        client.press_key("power_on")
        assert client.get_power_state() is True
        client.press_key("vol_up")
        assert sim.state.volume == initial_vol + 1


def test_simulator_browser_dashboard_and_state_endpoint() -> None:
    """Verify the simulator serves the browser TV screen UI and /api/state JSON."""
    with VizioTVSimulator(pin="2468") as sim:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"http://{sim.host}:{sim.port}/", timeout=5.0) as resp:
            assert resp.status == 200
            html = resp.read().decode("utf-8")
            assert "Vizio SmartCast TV Simulator" in html

        with opener.open(f"http://{sim.host}:{sim.port}/api/state", timeout=5.0) as resp:
            assert resp.status == 200
            state = json.loads(resp.read().decode("utf-8"))
            assert state["powered_on"] is True
            assert state["pin"] == "2468"
            assert state["current_app"]["NAME"] == "SmartCast Home"


def test_simulator_resolves_real_app_urls() -> None:
    """Launching catalog apps or MESSAGE URLs populates URL on current_app."""
    with VizioTVSimulator(initial_token="sim-default-token") as sim:
        client = VizioSmartCastClient(
            ip=sim.host,
            port=sim.port,
            auth_token="sim-default-token",
            scheme="http",
        )
        client.launch_app(AppInfo(app_id="1", name_space=2, name="Netflix"))
        assert client.get_current_app()["URL"] == "https://www.netflix.com"

        client.launch_app(
            AppInfo(
                app_id="999",
                name_space=9,
                name="CustomApp",
                message="https://example.com/smartcast",
            )
        )
        assert client.get_current_app()["URL"] == "https://example.com/smartcast"


def test_simulator_extended_remote_keys() -> None:
    """Verify input, channel, CC, and media playback keys update simulator state."""
    with VizioTVSimulator(initial_token="sim-default-token") as sim:
        client = VizioSmartCastClient(
            ip=sim.host,
            port=sim.port,
            auth_token="sim-default-token",
            scheme="http",
        )
        client.press_key("input_next")
        assert sim.state.current_input == "HDMI-1"

        client.press_key("ch_up")
        assert sim.state.channel == 3
        client.press_key("ch_prev")
        assert sim.state.channel == 2

        client.press_key("cc_toggle")
        assert sim.state.cc_enabled is True

        client.press_key("pause")
        assert sim.state.playback_state == "paused"
        client.press_key("play")
        assert sim.state.playback_state == "playing"
