"""Reusable test automation framework for Vizio SmartCast TVs and simulator."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable
from typing import Any

from vizio_tv.apps import get_app
from vizio_tv.client import VizioSmartCastClient
from vizio_tv.models import AppInfo


class VizioTVTestFramework:
    """High-level test harness for driving and asserting Vizio SmartCast TV behavior."""

    def __init__(self, client: VizioSmartCastClient) -> None:
        self.client = client

    def ensure_powered_on(self, timeout: float = 5.0, poll_interval: float = 0.1) -> None:
        """Ensure the TV is powered on, sending power_on if currently off."""
        if not self.client.get_power_state():
            self.client.press_key("power_on")
        self.wait_until(
            lambda: self.client.get_power_state() is True,
            timeout=timeout,
            poll_interval=poll_interval,
            error_message="TV did not power on within timeout.",
        )

    def ensure_powered_off(self, timeout: float = 5.0, poll_interval: float = 0.1) -> None:
        """Ensure the TV is powered off, sending power_off if currently on."""
        if self.client.get_power_state():
            self.client.press_key("power_off")
        self.wait_until(
            lambda: self.client.get_power_state() is False,
            timeout=timeout,
            poll_interval=poll_interval,
            error_message="TV did not power off within timeout.",
        )

    def launch_and_verify(
        self,
        app: AppInfo | str,
        timeout: float = 5.0,
        poll_interval: float = 0.1,
    ) -> dict[str, Any]:
        """Launch an app (by AppInfo or catalog name) and verify it becomes active."""
        target = get_app(app) if isinstance(app, str) else app
        self.client.launch_app(target)

        def _is_active() -> dict[str, Any] | None:
            current = self.client.get_current_app()
            value = current.get("VALUE", {})
            if str(value.get("APP_ID")) != str(target.app_id):
                return None
            if target.name_space is not None and value.get("NAME_SPACE") != target.name_space:
                return None
            return current

        return self.wait_until(
            _is_active,
            timeout=timeout,
            poll_interval=poll_interval,
            error_message=f"App {target.name or target.app_id} did not become active.",
        )

    def navigate(self, keys: Iterable[str], delay: float = 0.05) -> None:
        """Send a sequence of named remote key presses."""
        for index, key in enumerate(keys):
            if index > 0 and delay > 0:
                time.sleep(delay)
            self.client.press_key(key)

    def assert_current_app(self, app_id: str, name_space: int | None = None, name: str | None = None) -> dict[str, Any]:
        """Assert the currently active SmartCast app matches expected identifiers."""
        current = self.client.get_current_app()
        value = current.get("VALUE", {})
        assert str(value.get("APP_ID")) == str(app_id), (
            f"Expected APP_ID={app_id!r}, got {value.get('APP_ID')!r} ({current})"
        )
        if name_space is not None:
            assert value.get("NAME_SPACE") == name_space, (
                f"Expected NAME_SPACE={name_space!r}, got {value.get('NAME_SPACE')!r} ({current})"
            )
        if name is not None:
            assert current.get("NAME") == name, (
                f"Expected app NAME={name!r}, got {current.get('NAME')!r} ({current})"
            )
        return current

    def assert_power_state(self, expected: bool) -> None:
        """Assert TV power state matches expected boolean."""
        actual = self.client.get_power_state()
        assert actual is expected, f"Expected power_state={expected}, got {actual}"

    @staticmethod
    def wait_until(
        predicate: Callable[[], Any],
        timeout: float = 5.0,
        poll_interval: float = 0.1,
        error_message: str = "Condition was not met before timeout.",
    ) -> Any:
        """Poll predicate until it returns a truthy value or raise AssertionError."""
        deadline = time.monotonic() + timeout
        last_error: Exception | None = None
        while True:
            try:
                result = predicate()
                if result:
                    return result
            except Exception as exc:
                last_error = exc
            if time.monotonic() >= deadline:
                if last_error is not None:
                    raise AssertionError(f"{error_message} Last error: {last_error}") from last_error
                raise AssertionError(error_message)
            time.sleep(poll_interval)
