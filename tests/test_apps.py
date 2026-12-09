"""Unit tests for launching and inspecting apps on a Vizio SmartCast TV."""

from __future__ import annotations

import io
import json
import urllib.error
from unittest.mock import patch

import pytest

from vizio_tv import AppInfo, VizioApiError, VizioSmartCastClient
from conftest import FakeTransport


def test_launch_app_sends_expected_payload(
    tv_client: VizioSmartCastClient,
    fake_transport: FakeTransport,
) -> None:
    app = AppInfo(app_id="1", name_space=2, name="Netflix")

    response = tv_client.launch_app(app)

    assert response["STATUS"]["RESULT"] == "SUCCESS"
    req = fake_transport.requests[-1]
    assert req.method == "PUT"
    assert req.path == "/app/launch"
    assert req.headers["Auth"] == "Z123456789"
    assert req.body == {"APP_ID": "1", "NAME_SPACE": 2, "NAME": "Netflix"}


def test_get_current_app_returns_active_app(
    tv_client: VizioSmartCastClient,
    fake_transport: FakeTransport,
) -> None:
    current = tv_client.get_current_app()

    assert current["NAME"] == "Netflix"
    assert current["VALUE"] == {"APP_ID": "1", "NAME_SPACE": 2}
    req = fake_transport.requests[-1]
    assert req.method == "GET"
    assert req.path == "/app/current"
    assert req.headers["Auth"] == "Z123456789"


def test_app_endpoints_require_auth_token(fake_transport: FakeTransport) -> None:
    unauthenticated = VizioSmartCastClient(ip="192.168.1.50", transport=fake_transport)

    with pytest.raises(VizioApiError, match="Authentication token is required"):
        unauthenticated.get_current_app()

    with pytest.raises(VizioApiError, match="Authentication token is required"):
        unauthenticated.launch_app(AppInfo(app_id="1", name_space=2))


def test_launch_app_raises_on_api_failure(
    tv_client: VizioSmartCastClient,
    fake_transport: FakeTransport,
) -> None:
    fake_transport.routes[("PUT", "/app/launch")] = (
        200,
        {"STATUS": {"RESULT": "INVALID_PARAMETER", "DETAIL": "Unknown APP_ID"}},
    )

    with pytest.raises(VizioApiError, match="Unknown APP_ID") as exc_info:
        tv_client.launch_app(AppInfo(app_id="999999"))

    assert exc_info.value.result == "INVALID_PARAMETER"


def test_urllib_transport_success_and_http_error() -> None:
    """Exercise _default_transport request serialization, response parsing, and HTTPError handling."""
    client = VizioSmartCastClient(
        ip="192.168.1.50",
        port=7345,
        auth_token="local-test-token",
    )

    class FakeResponse:
        status = 200

        def __enter__(self) -> FakeResponse:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def read(self) -> bytes:
            return json.dumps({"STATUS": {"RESULT": "SUCCESS"}}).encode("utf-8")

    with patch.object(client._opener, "open", return_value=FakeResponse()) as mock_open:
        res = client.launch_app(AppInfo(app_id="1", name_space=5, name="YouTube"))
        assert res["STATUS"]["RESULT"] == "SUCCESS"
        req = mock_open.call_args.args[0]
        assert req.get_method() == "PUT"
        assert req.full_url == "https://192.168.1.50:7345/app/launch"
        assert req.get_header("Auth") == "local-test-token"
        assert json.loads(req.data.decode("utf-8")) == {
            "APP_ID": "1",
            "NAME_SPACE": 5,
            "NAME": "YouTube",
        }

    http_err = urllib.error.HTTPError(
        url="https://192.168.1.50:7345/app/launch",
        code=403,
        msg="Forbidden",
        hdrs=None,
        fp=io.BytesIO(b'{"STATUS":{"RESULT":"BLOCKED"}}'),
    )
    with patch.object(client._opener, "open", side_effect=http_err):
        with pytest.raises(VizioApiError, match="HTTP 403") as exc_info:
            client.launch_app(AppInfo(app_id="1"))
        assert exc_info.value.status_code == 403
