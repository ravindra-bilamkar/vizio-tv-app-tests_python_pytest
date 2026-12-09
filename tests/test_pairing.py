"""Unit tests for Vizio SmartCast TV pairing flow."""

from __future__ import annotations

import pytest

from vizio_tv import VizioApiError, VizioSmartCastClient
from conftest import FakeTransport


def test_start_pairing_returns_challenge(fake_transport: FakeTransport) -> None:
    client = VizioSmartCastClient(ip="192.168.1.50", transport=fake_transport)

    challenge = client.start_pairing(device_name="PyTestClient", device_id="pytest-01")

    assert challenge.pairing_req_token == 987654
    assert challenge.challenge_type == 1
    req = fake_transport.requests[-1]
    assert req.method == "PUT"
    assert req.path == "/pairing/start"
    assert "Auth" not in req.headers
    assert req.body == {"DEVICE_NAME": "PyTestClient", "DEVICE_ID": "pytest-01"}


def test_complete_pairing_stores_and_returns_auth_token(fake_transport: FakeTransport) -> None:
    client = VizioSmartCastClient(ip="192.168.1.50", transport=fake_transport)

    token = client.complete_pairing(
        device_id="pytest-01",
        pairing_req_token=987654,
        pin="4321",
    )

    assert token == "Z123456789"
    assert client.auth_token == "Z123456789"
    req = fake_transport.requests[-1]
    assert req.method == "PUT"
    assert req.path == "/pairing/pair"
    assert req.body == {
        "DEVICE_ID": "pytest-01",
        "PAIRING_REQ_TOKEN": 987654,
        "CHALLENGE_TYPE": 1,
        "RESPONSE_VALUE": "4321",
    }


def test_complete_pairing_rejects_invalid_pin(fake_transport: FakeTransport) -> None:
    fake_transport.routes[("PUT", "/pairing/pair")] = (
        200,
        {"STATUS": {"RESULT": "PAIRING_DENIED", "DETAIL": "Incorrect PIN"}},
    )
    client = VizioSmartCastClient(ip="192.168.1.50", transport=fake_transport)

    with pytest.raises(VizioApiError, match="Incorrect PIN"):
        client.complete_pairing(device_id="pytest-01", pairing_req_token=987654, pin="0000")
