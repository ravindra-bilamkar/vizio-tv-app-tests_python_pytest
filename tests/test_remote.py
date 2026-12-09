"""Unit tests for Vizio SmartCast power state and remote key commands."""

from __future__ import annotations

import pytest

from vizio_tv import VizioSmartCastClient
from conftest import FakeTransport


@pytest.mark.parametrize("power_value,expected", [(1, True), (0, False)])
def test_get_power_state(
    tv_client: VizioSmartCastClient,
    fake_transport: FakeTransport,
    power_value: int,
    expected: bool,
) -> None:
    fake_transport.routes[("GET", "/state/device/power_mode")] = (
        200,
        {"STATUS": {"RESULT": "SUCCESS"}, "ITEMS": [{"CNAME": "power_mode", "VALUE": power_value}]},
    )

    assert tv_client.get_power_state() is expected


def test_press_key_sends_keylist(
    tv_client: VizioSmartCastClient,
    fake_transport: FakeTransport,
) -> None:
    tv_client.press_key("home")

    req = fake_transport.requests[-1]
    assert req.method == "PUT"
    assert req.path == "/key_command/"
    assert req.body == {
        "KEYLIST": [{"CODESET": 4, "CODE": 3, "ACTION": "KEYPRESS"}],
    }


def test_press_key_rejects_unknown_key(tv_client: VizioSmartCastClient) -> None:
    with pytest.raises(ValueError, match="Unknown key"):
        tv_client.press_key("nonexistent_button")
