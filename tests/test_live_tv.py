"""Optional live integration tests against a physical Vizio SmartCast TV."""

from __future__ import annotations

import os

import pytest

from vizio_tv import AppInfo, VizioSmartCastClient


@pytest.mark.live
def test_live_tv_power_and_current_app(live_tv_client: VizioSmartCastClient) -> None:
    is_on = live_tv_client.get_power_state()
    assert isinstance(is_on, bool)
    if is_on:
        current = live_tv_client.get_current_app()
        assert isinstance(current, dict)


@pytest.mark.live
def test_live_tv_launch_configured_app(live_tv_client: VizioSmartCastClient) -> None:
    app_id = os.getenv("VIZIO_APP_ID")
    if not app_id:
        pytest.skip("Set VIZIO_APP_ID (and optionally VIZIO_APP_NAMESPACE, VIZIO_APP_NAME) to test app launch.")

    ns_raw = os.getenv("VIZIO_APP_NAMESPACE")
    app = AppInfo(
        app_id=app_id,
        name_space=int(ns_raw) if ns_raw else None,
        name=os.getenv("VIZIO_APP_NAME"),
    )
    response = live_tv_client.launch_app(app)
    assert response.get("STATUS", {}).get("RESULT") == "SUCCESS"
