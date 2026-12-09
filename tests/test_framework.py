"""Framework tests that run seamlessly against VizioTVSimulator or a real TV."""

from __future__ import annotations

from vizio_tv import VizioTVTestFramework


def test_framework_power_and_app_switching(tv_harness: VizioTVTestFramework) -> None:
    """Verify power control, launching apps by catalog name, and returning Home."""
    tv_harness.ensure_powered_on()
    tv_harness.assert_power_state(True)

    tv_harness.launch_and_verify("netflix")
    tv_harness.assert_current_app(app_id="1", name_space=2, name="Netflix")

    tv_harness.launch_and_verify("youtube")
    tv_harness.assert_current_app(app_id="1", name_space=5, name="YouTube")

    tv_harness.navigate(["home"])
    tv_harness.assert_current_app(app_id="0", name_space=0, name="SmartCast Home")


def test_framework_dpad_navigation_launches_focused_app(tv_harness: VizioTVTestFramework) -> None:
    """Verify D-pad navigation on SmartCast Home selects and launches an app."""
    tv_harness.ensure_powered_on()
    tv_harness.navigate(["home", "right", "ok"])
    tv_harness.assert_current_app(app_id="1", name_space=5, name="YouTube")

    tv_harness.navigate(["back"])
    tv_harness.assert_current_app(app_id="0", name_space=0, name="SmartCast Home")


def test_framework_power_off_and_wake_on_launch(tv_harness: VizioTVTestFramework) -> None:
    """Verify powering off puts TV in standby and launching an app wakes it."""
    tv_harness.ensure_powered_off()
    tv_harness.assert_power_state(False)

    tv_harness.launch_and_verify("netflix")
    tv_harness.assert_power_state(True)
    tv_harness.assert_current_app(app_id="1", name_space=2, name="Netflix")
