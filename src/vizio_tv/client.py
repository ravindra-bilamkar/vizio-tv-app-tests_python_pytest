"""Client for interacting with a Vizio SmartCast TV over the local network."""

from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

from vizio_tv.models import AppInfo, PairingChallenge, VizioApiError

# Standard Vizio SmartCast remote key codes: (codeset, code)
KEY_CODES: dict[str, tuple[int, int]] = {
    "num_0": (0, 48),
    "num_1": (0, 49),
    "num_2": (0, 50),
    "num_3": (0, 51),
    "num_4": (0, 52),
    "num_5": (0, 53),
    "num_6": (0, 54),
    "num_7": (0, 55),
    "num_8": (0, 56),
    "num_9": (0, 57),
    "fast_forward": (2, 0),
    "rewind": (2, 1),
    "pause": (2, 2),
    "play": (2, 3),
    "up": (3, 8),
    "down": (3, 0),
    "left": (3, 1),
    "right": (3, 7),
    "ok": (3, 2),
    "back": (4, 0),
    "home": (4, 3),
    "cc_toggle": (4, 4),
    "info": (4, 6),
    "menu": (4, 8),
    "vol_down": (5, 0),
    "vol_up": (5, 1),
    "mute_toggle": (5, 4),
    "input_next": (7, 1),
    "ch_down": (8, 0),
    "ch_up": (8, 1),
    "ch_prev": (8, 2),
    "exit": (9, 0),
    "power_off": (11, 0),
    "power_on": (11, 1),
    "power_toggle": (11, 2),
}


class VizioSmartCastClient:
    """HTTP/HTTPS client for the Vizio SmartCast local REST API."""

    def __init__(
        self,
        ip: str,
        port: int = 7345,
        auth_token: str | None = None,
        timeout: float = 5.0,
        verify_ssl: bool = False,
        scheme: str = "https",
        transport: Callable[[str, str, dict[str, str], dict[str, Any] | None, float], tuple[int, dict[str, Any]]] | None = None,
    ) -> None:
        if not ip:
            raise ValueError("TV IP address must not be empty.")
        self.ip = ip
        self.port = port
        self.auth_token = auth_token
        self.timeout = timeout
        self.scheme = scheme
        self._transport = transport
        self._ssl_context = (
            ssl.create_default_context()
            if verify_ssl
            else ssl._create_unverified_context()
        )
        # SmartCast TVs live on the local LAN; bypass system HTTP/HTTPS proxies.
        self._opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            urllib.request.HTTPSHandler(context=self._ssl_context),
        )

    @property
    def base_url(self) -> str:
        """Return the base URL for the SmartCast TV."""
        return f"{self.scheme}://{self.ip}:{self.port}"

    def _default_transport(
        self,
        method: str,
        url: str,
        headers: dict[str, str],
        body: dict[str, Any] | None,
        timeout: float,
    ) -> tuple[int, dict[str, Any]]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(url=url, data=data, headers=headers, method=method)
        try:
            with self._opener.open(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8")
                parsed = json.loads(raw) if raw else {}
                return resp.status, parsed
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                parsed = {"raw": raw}
            raise VizioApiError(
                f"HTTP {exc.code} calling {url}",
                status_code=exc.code,
                payload=parsed,
            ) from exc
        except urllib.error.URLError as exc:
            raise VizioApiError(f"Connection error calling {url}: {exc.reason}") from exc

    def _request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        require_auth: bool = True,
    ) -> dict[str, Any]:
        if require_auth and not self.auth_token:
            raise VizioApiError("Authentication token is required. Pair the TV first.")

        headers: dict[str, str] = {"Content-Type": "application/json"}
        if require_auth and self.auth_token:
            headers["Auth"] = self.auth_token

        url = f"{self.base_url}{path}"
        sender = self._transport or self._default_transport
        status_code, payload = sender(method, url, headers, body, self.timeout)

        status_block = payload.get("STATUS")
        if isinstance(status_block, dict):
            result = status_block.get("RESULT")
            if result and result != "SUCCESS":
                detail = status_block.get("DETAIL", result)
                raise VizioApiError(
                    f"Vizio API error on {path}: {detail}",
                    status_code=status_code,
                    result=result,
                    payload=payload,
                )
        return payload

    def start_pairing(self, device_name: str, device_id: str) -> PairingChallenge:
        """Initiate pairing; causes a 4-digit PIN to appear on the TV."""
        payload = self._request(
            "PUT",
            "/pairing/start",
            body={"DEVICE_NAME": device_name, "DEVICE_ID": device_id},
            require_auth=False,
        )
        item = payload.get("ITEM", {})
        if "PAIRING_REQ_TOKEN" not in item:
            raise VizioApiError("Missing PAIRING_REQ_TOKEN in pairing/start response.", payload=payload)
        return PairingChallenge(
            pairing_req_token=int(item["PAIRING_REQ_TOKEN"]),
            challenge_type=int(item.get("CHALLENGE_TYPE", 1)),
        )

    def complete_pairing(
        self,
        device_id: str,
        pairing_req_token: int,
        pin: str,
        challenge_type: int = 1,
    ) -> str:
        """Submit the on-screen PIN and store/return the permanent AUTH_TOKEN."""
        payload = self._request(
            "PUT",
            "/pairing/pair",
            body={
                "DEVICE_ID": device_id,
                "PAIRING_REQ_TOKEN": pairing_req_token,
                "CHALLENGE_TYPE": challenge_type,
                "RESPONSE_VALUE": pin,
            },
            require_auth=False,
        )
        item = payload.get("ITEM", {})
        token = item.get("AUTH_TOKEN")
        if not token:
            raise VizioApiError("Missing AUTH_TOKEN in pairing/pair response.", payload=payload)
        self.auth_token = str(token)
        return self.auth_token

    def get_power_state(self) -> bool:
        """Return True if the TV is powered on, False otherwise."""
        payload = self._request("GET", "/state/device/power_mode")
        items = payload.get("ITEMS", [])
        if not items:
            raise VizioApiError("Missing ITEMS in power_mode response.", payload=payload)
        return int(items[0].get("VALUE", 0)) == 1

    def get_current_app(self) -> dict[str, Any]:
        """Return the currently active SmartCast app metadata."""
        payload = self._request("GET", "/app/current")
        item = payload.get("ITEM")
        if item is None:
            raise VizioApiError("Missing ITEM in /app/current response.", payload=payload)
        return item

    def launch_app(self, app: AppInfo) -> dict[str, Any]:
        """Launch a SmartCast app on the TV."""
        return self._request("PUT", "/app/launch", body=app.to_launch_payload())

    def send_key(self, codeset: int, code: int, action: str = "KEYPRESS") -> dict[str, Any]:
        """Send a raw key command to the TV."""
        return self._request(
            "PUT",
            "/key_command/",
            body={
                "KEYLIST": [
                    {
                        "CODESET": codeset,
                        "CODE": code,
                        "ACTION": action,
                    }
                ]
            },
        )

    def press_key(self, key_name: str) -> dict[str, Any]:
        """Send a named remote key command from KEY_CODES."""
        normalized = key_name.lower()
        if normalized not in KEY_CODES:
            valid = ", ".join(sorted(KEY_CODES))
            raise ValueError(f"Unknown key '{key_name}'. Valid keys: {valid}")
        codeset, code = KEY_CODES[normalized]
        return self.send_key(codeset, code)
