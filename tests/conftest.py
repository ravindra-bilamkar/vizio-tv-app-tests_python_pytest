"""Shared pytest fixtures for Vizio SmartCast TV tests."""

from __future__ import annotations

import os
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

import pytest

from vizio_tv import VizioSmartCastClient, VizioTVSimulator, VizioTVTestFramework


@dataclass
class RecordedRequest:
    """Captured HTTP request sent by VizioSmartCastClient."""

    method: str
    path: str
    headers: dict[str, str]
    body: dict[str, Any] | None


@dataclass
class FakeTransport:
    """In-memory SmartCast API transport for deterministic unit tests."""

    routes: dict[tuple[str, str], tuple[int, dict[str, Any]]] = field(default_factory=dict)
    requests: list[RecordedRequest] = field(default_factory=list)

    def __call__(
        self,
        method: str,
        url: str,
        headers: dict[str, str],
        body: dict[str, Any] | None,
        timeout: float,
    ) -> tuple[int, dict[str, Any]]:
        path = urlparse(url).path
        self.requests.append(
            RecordedRequest(method=method, path=path, headers=headers, body=body)
        )
        if (method, path) not in self.routes:
            return 404, {"STATUS": {"RESULT": "URI_NOT_FOUND", "DETAIL": f"No route for {method} {path}"}}
        return self.routes[(method, path)]


@pytest.fixture
def fake_transport() -> FakeTransport:
    """Return a FakeTransport pre-seeded with common SmartCast routes."""
    return FakeTransport(
        routes={
            ("PUT", "/pairing/start"): (
                200,
                {
                    "STATUS": {"RESULT": "SUCCESS"},
                    "ITEM": {"PAIRING_REQ_TOKEN": 987654, "CHALLENGE_TYPE": 1},
                },
            ),
            ("PUT", "/pairing/pair"): (
                200,
                {
                    "STATUS": {"RESULT": "SUCCESS"},
                    "ITEM": {"AUTH_TOKEN": "Z123456789"},
                },
            ),
            ("GET", "/state/device/power_mode"): (
                200,
                {
                    "STATUS": {"RESULT": "SUCCESS"},
                    "ITEMS": [{"CNAME": "power_mode", "VALUE": 1}],
                },
            ),
            ("GET", "/app/current"): (
                200,
                {
                    "STATUS": {"RESULT": "SUCCESS"},
                    "ITEM": {
                        "NAME": "Netflix",
                        "VALUE": {"APP_ID": "1", "NAME_SPACE": 2},
                    },
                },
            ),
            ("PUT", "/app/launch"): (
                200,
                {"STATUS": {"RESULT": "SUCCESS"}},
            ),
            ("PUT", "/key_command/"): (
                200,
                {"STATUS": {"RESULT": "SUCCESS"}},
            ),
        }
    )


@pytest.fixture
def tv_client(fake_transport: FakeTransport) -> VizioSmartCastClient:
    """Return an authenticated VizioSmartCastClient backed by FakeTransport."""
    return VizioSmartCastClient(
        ip="192.168.1.50",
        port=7345,
        auth_token="Z123456789",
        transport=fake_transport,
    )


@pytest.fixture
def live_tv_client() -> VizioSmartCastClient:
    """Return a client connected to a real Vizio TV when env vars are configured."""
    ip = os.getenv("VIZIO_TV_IP")
    token = os.getenv("VIZIO_AUTH_TOKEN")
    if not ip or not token:
        pytest.skip("Set VIZIO_TV_IP and VIZIO_AUTH_TOKEN to run live TV tests.")
    port = int(os.getenv("VIZIO_TV_PORT", "7345"))
    scheme = os.getenv("VIZIO_TV_SCHEME", "https")
    return VizioSmartCastClient(ip=ip, port=port, auth_token=token, scheme=scheme)


@pytest.fixture
def tv_harness() -> Iterator[VizioTVTestFramework]:
    """Provide a VizioTVTestFramework targeting a real TV if configured, else the local simulator."""
    ip = os.getenv("VIZIO_TV_IP")
    token = os.getenv("VIZIO_AUTH_TOKEN")
    if ip and token:
        port = int(os.getenv("VIZIO_TV_PORT", "7345"))
        scheme = os.getenv("VIZIO_TV_SCHEME", "https")
        client = VizioSmartCastClient(ip=ip, port=port, auth_token=token, scheme=scheme)
        yield VizioTVTestFramework(client)
        return

    with VizioTVSimulator(pin="1234", initial_token="sim-default-token") as sim:
        client = VizioSmartCastClient(
            ip=sim.host,
            port=sim.port,
            auth_token="sim-default-token",
            scheme="http",
        )
        yield VizioTVTestFramework(client)
