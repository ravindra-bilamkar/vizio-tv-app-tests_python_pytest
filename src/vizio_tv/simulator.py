"""Local stateful Vizio SmartCast TV simulator with interactive TV screen UI."""

from __future__ import annotations

import argparse
import json
import secrets
import sys
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

from vizio_tv.apps import SMARTCAST_APPS
from vizio_tv.client import KEY_CODES


def _default_app_list() -> list[dict[str, Any]]:
    return [
        {
            "key": key,
            "name": app.name or key,
            "app_id": app.app_id,
            "name_space": app.name_space,
            "url": app.url,
        }
        for key, app in SMARTCAST_APPS.items()
        if key != "home"
    ]


@dataclass
class SimulatedTVState:
    """In-memory state of a simulated Vizio SmartCast TV."""

    pin: str = "1234"
    powered_on: bool = True
    volume: int = 20
    muted: bool = False
    cc_enabled: bool = False
    channel: int = 2
    previous_channel: int = 2
    playback_state: str = "playing"
    current_input: str = "SMARTCAST"
    inputs: list[str] = field(default_factory=lambda: ["SMARTCAST", "HDMI-1", "HDMI-2", "HDMI-3"])
    focused_index: int = 0
    pairing_active: bool = False
    apps: list[dict[str, Any]] = field(default_factory=_default_app_list)
    current_app: dict[str, Any] = field(
        default_factory=lambda: {
            "NAME": "SmartCast Home",
            "VALUE": {"APP_ID": "0", "NAME_SPACE": 0},
        }
    )
    pending_challenges: dict[str, int] = field(default_factory=dict)
    auth_tokens: set[str] = field(default_factory=lambda: {"sim-default-token"})
    key_history: list[dict[str, Any]] = field(default_factory=list)


class VizioTVSimulator:
    """HTTP server emulating a real Vizio SmartCast TV and its on-screen UI."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 0,
        pin: str = "1234",
        initial_token: str | None = "sim-default-token",
        verbose: bool = False,
    ) -> None:
        self.state = SimulatedTVState(
            pin=pin,
            auth_tokens={initial_token} if initial_token else set(),
        )
        self.verbose = verbose
        self._lock = threading.Lock()
        self._server = ThreadingHTTPServer((host, port), self._make_handler())
        self._thread: threading.Thread | None = None

    @property
    def host(self) -> str:
        return str(self._server.server_address[0])

    @property
    def port(self) -> int:
        return int(self._server.server_address[1])

    def start(self) -> None:
        """Start serving in a background daemon thread."""
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop the simulator server."""
        self._server.shutdown()
        self._server.server_close()
        self._thread = None

    def serve_forever(self) -> None:
        """Run the simulator in the foreground until interrupted."""
        self._server.serve_forever()

    def __enter__(self) -> VizioTVSimulator:
        self.start()
        return self

    def __exit__(self, *args: object) -> None:
        self.stop()

    def _apply_key(self, codeset: int, code: int) -> None:
        """Apply a SmartCast key command to the simulated TV state (caller holds _lock)."""
        self.state.key_history.append({"CODESET": codeset, "CODE": code, "ACTION": "KEYPRESS"})
        if codeset == 11:
            if code == 0:
                self.state.powered_on = False
            elif code == 1:
                self.state.powered_on = True
            elif code == 2:
                self.state.powered_on = not self.state.powered_on
            return

        if not self.state.powered_on:
            return

        if codeset == 5:
            if code == 0:
                self.state.volume = max(0, self.state.volume - 1)
            elif code == 1:
                self.state.volume = min(100, self.state.volume + 1)
            elif code == 4:
                self.state.muted = not self.state.muted
            return

        if codeset == 2:
            playback_map = {
                0: "fast_forward",
                1: "rewind",
                2: "paused",
                3: "playing",
            }
            if code in playback_map:
                self.state.playback_state = playback_map[code]
            return

        if (codeset, code) == (4, 4):
            self.state.cc_enabled = not self.state.cc_enabled
            return

        if (codeset, code) == (7, 1) and self.state.inputs:
            idx = (
                self.state.inputs.index(self.state.current_input)
                if self.state.current_input in self.state.inputs
                else 0
            )
            self.state.current_input = self.state.inputs[(idx + 1) % len(self.state.inputs)]
            return

        if codeset == 8:
            if code == 1:
                self.state.previous_channel = self.state.channel
                self.state.channel += 1
            elif code == 0:
                self.state.previous_channel = self.state.channel
                self.state.channel = max(1, self.state.channel - 1)
            elif code == 2:
                self.state.channel, self.state.previous_channel = (
                    self.state.previous_channel,
                    self.state.channel,
                )
            return

        # Home (4, 3), Back (4, 0), or Exit (9, 0) returns to SmartCast Home
        if (codeset, code) in {(4, 3), (4, 0), (9, 0)}:
            self.state.current_app = {
                "NAME": "SmartCast Home",
                "VALUE": {"APP_ID": "0", "NAME_SPACE": 0},
            }
            return

        # D-pad navigation when on SmartCast Home
        if self.state.current_app.get("VALUE", {}).get("APP_ID") == "0":
            total = len(self.state.apps)
            if total == 0:
                return
            if (codeset, code) == (3, 7):
                self.state.focused_index = (self.state.focused_index + 1) % total
            elif (codeset, code) == (3, 1):
                self.state.focused_index = (self.state.focused_index - 1) % total
            elif (codeset, code) == (3, 0):
                self.state.focused_index = (self.state.focused_index + 4) % total
            elif (codeset, code) == (3, 8):
                self.state.focused_index = (self.state.focused_index - 4) % total
            elif (codeset, code) == (3, 2):
                selected = self.state.apps[self.state.focused_index]
                self.state.current_app = {
                    "NAME": selected["name"],
                    "URL": selected.get("url"),
                    "VALUE": {
                        "APP_ID": selected["app_id"],
                        "NAME_SPACE": selected["name_space"],
                    },
                }

    def _resolve_app_url(
        self,
        app_id: str,
        name_space: Any,
        explicit_url: str | None = None,
        message: str | None = None,
    ) -> str | None:
        if explicit_url:
            return explicit_url
        if isinstance(message, str) and message.startswith(("http://", "https://")):
            return message
        for app in self.state.apps:
            if str(app["app_id"]) == str(app_id) and (
                name_space is None or app.get("name_space") == name_space
            ):
                return app.get("url")
        return None

    def _make_handler(self) -> type[BaseHTTPRequestHandler]:
        sim = self

        class SmartCastHandler(BaseHTTPRequestHandler):
            def _read_json(self) -> dict[str, Any]:
                length = int(self.headers.get("Content-Length", "0"))
                if length <= 0:
                    return {}
                raw = self.rfile.read(length).decode("utf-8")
                return json.loads(raw) if raw else {}

            def _send_json(self, status_code: int, payload: dict[str, Any]) -> None:
                encoded = json.dumps(payload).encode("utf-8")
                self.send_response(status_code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)

            def _send_html(self, status_code: int, html: str) -> None:
                encoded = html.encode("utf-8")
                self.send_response(status_code)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)

            def _require_auth(self) -> bool:
                token = self.headers.get("Auth")
                with sim._lock:
                    authorized = bool(token and token in sim.state.auth_tokens)
                if not authorized:
                    self._send_json(
                        401,
                        {"STATUS": {"RESULT": "BLOCKED", "DETAIL": "Invalid or missing Auth token"}},
                    )
                return authorized

            def do_GET(self) -> None:
                path = urlparse(self.path).path
                if path == "/favicon.ico":
                    self.send_response(204)
                    self.end_headers()
                    return
                if path in {"/", "/index.html"}:
                    self._send_html(200, _render_tv_dashboard_html())
                    return
                if path == "/api/state":
                    with sim._lock:
                        snapshot = {
                            "powered_on": sim.state.powered_on,
                            "volume": sim.state.volume,
                            "muted": sim.state.muted,
                            "cc_enabled": sim.state.cc_enabled,
                            "channel": sim.state.channel,
                            "playback_state": sim.state.playback_state,
                            "current_input": sim.state.current_input,
                            "focused_index": sim.state.focused_index,
                            "pairing_active": sim.state.pairing_active,
                            "pin": sim.state.pin,
                            "apps": sim.state.apps,
                            "current_app": sim.state.current_app,
                            "key_history": sim.state.key_history[-10:],
                        }
                    self._send_json(200, snapshot)
                    return

                if not self._require_auth():
                    return

                with sim._lock:
                    if path == "/state/device/power_mode":
                        self._send_json(
                            200,
                            {
                                "STATUS": {"RESULT": "SUCCESS"},
                                "ITEMS": [
                                    {"CNAME": "power_mode", "VALUE": 1 if sim.state.powered_on else 0}
                                ],
                            },
                        )
                        return
                    if path == "/app/current":
                        self._send_json(
                            200,
                            {"STATUS": {"RESULT": "SUCCESS"}, "ITEM": sim.state.current_app},
                        )
                        return
                    if path == "/menu_native/dynamic/tv_settings/audio/volume":
                        self._send_json(
                            200,
                            {
                                "STATUS": {"RESULT": "SUCCESS"},
                                "ITEMS": [{"CNAME": "volume", "VALUE": sim.state.volume}],
                            },
                        )
                        return
                    if path == "/menu_native/dynamic/tv_settings/devices/current_input":
                        self._send_json(
                            200,
                            {
                                "STATUS": {"RESULT": "SUCCESS"},
                                "ITEMS": [{"CNAME": "current_input", "VALUE": sim.state.current_input}],
                            },
                        )
                        return

                self._send_json(
                    404,
                    {"STATUS": {"RESULT": "URI_NOT_FOUND", "DETAIL": f"Unknown GET {self.path}"}},
                )

            def do_POST(self) -> None:
                """Browser-UI helper endpoints for clicking remote buttons or app tiles."""
                body = self._read_json()
                if self.path == "/api/remote":
                    key_name = str(body.get("key", "")).lower()
                    if key_name not in KEY_CODES:
                        self._send_json(400, {"error": f"Unknown key {key_name}"})
                        return
                    codeset, code = KEY_CODES[key_name]
                    with sim._lock:
                        sim._apply_key(codeset, code)
                    self._send_json(200, {"ok": True})
                    return

                if self.path == "/api/launch":
                    app_id = body.get("app_id")
                    name_space = body.get("name_space")
                    name = body.get("name")
                    if not app_id:
                        self._send_json(400, {"error": "Missing app_id"})
                        return
                    with sim._lock:
                        sim.state.powered_on = True
                        url = sim._resolve_app_url(str(app_id), name_space, explicit_url=body.get("url"))
                        sim.state.current_app = {
                            "NAME": name or f"App {app_id}",
                            "URL": url,
                            "VALUE": {"APP_ID": str(app_id), "NAME_SPACE": name_space},
                        }
                    self._send_json(200, {"ok": True})
                    return

                self._send_json(404, {"error": f"Unknown POST {self.path}"})

            def do_PUT(self) -> None:
                body = self._read_json()

                if self.path == "/pairing/start":
                    device_id = str(body.get("DEVICE_ID", ""))
                    if not device_id:
                        self._send_json(
                            400,
                            {"STATUS": {"RESULT": "INVALID_PARAMETER", "DETAIL": "Missing DEVICE_ID"}},
                        )
                        return
                    challenge_token = 100000 + secrets.randbelow(899999)
                    with sim._lock:
                        sim.state.pending_challenges[device_id] = challenge_token
                        sim.state.pairing_active = True
                        pin = sim.state.pin
                    if sim.verbose:
                        print(f"[VizioTVSimulator] Pairing PIN on TV screen: {pin}", flush=True)
                    self._send_json(
                        200,
                        {
                            "STATUS": {"RESULT": "SUCCESS"},
                            "ITEM": {"PAIRING_REQ_TOKEN": challenge_token, "CHALLENGE_TYPE": 1},
                        },
                    )
                    return

                if self.path == "/pairing/cancel":
                    device_id = str(body.get("DEVICE_ID", ""))
                    with sim._lock:
                        sim.state.pending_challenges.pop(device_id, None)
                        sim.state.pairing_active = bool(sim.state.pending_challenges)
                    self._send_json(200, {"STATUS": {"RESULT": "SUCCESS"}})
                    return

                if self.path == "/pairing/pair":
                    device_id = str(body.get("DEVICE_ID", ""))
                    req_token = body.get("PAIRING_REQ_TOKEN")
                    pin = str(body.get("RESPONSE_VALUE", ""))
                    with sim._lock:
                        expected_token = sim.state.pending_challenges.get(device_id)
                        if expected_token is None or req_token != expected_token or pin != sim.state.pin:
                            self._send_json(
                                200,
                                {"STATUS": {"RESULT": "PAIRING_DENIED", "DETAIL": "Incorrect PIN or token"}},
                            )
                            return
                        sim.state.pending_challenges.pop(device_id, None)
                        sim.state.pairing_active = bool(sim.state.pending_challenges)
                        new_token = f"sim-{secrets.token_hex(6)}"
                        sim.state.auth_tokens.add(new_token)
                    self._send_json(
                        200,
                        {"STATUS": {"RESULT": "SUCCESS"}, "ITEM": {"AUTH_TOKEN": new_token}},
                    )
                    return

                if not self._require_auth():
                    return

                if self.path == "/app/launch":
                    app_id = body.get("APP_ID")
                    if not app_id:
                        self._send_json(
                            200,
                            {"STATUS": {"RESULT": "INVALID_PARAMETER", "DETAIL": "Missing APP_ID"}},
                        )
                        return
                    with sim._lock:
                        sim.state.powered_on = True
                        name_space = body.get("NAME_SPACE")
                        url = sim._resolve_app_url(
                            str(app_id),
                            name_space,
                            message=body.get("MESSAGE"),
                        )
                        sim.state.current_app = {
                            "NAME": body.get("NAME") or f"App {app_id}",
                            "URL": url,
                            "VALUE": {
                                "APP_ID": str(app_id),
                                "NAME_SPACE": name_space,
                            },
                        }
                    self._send_json(200, {"STATUS": {"RESULT": "SUCCESS"}})
                    return

                if self.path == "/key_command/":
                    keylist = body.get("KEYLIST", [])
                    with sim._lock:
                        for key in keylist:
                            codeset = int(key.get("CODESET", 0))
                            code = int(key.get("CODE", 0))
                            sim._apply_key(codeset, code)
                    self._send_json(200, {"STATUS": {"RESULT": "SUCCESS"}})
                    return

                self._send_json(
                    404,
                    {"STATUS": {"RESULT": "URI_NOT_FOUND", "DETAIL": f"Unknown PUT {self.path}"}},
                )

            def log_message(self, format: str, *args: object) -> None:
                if sim.verbose:
                    super().log_message(format, *args)

        return SmartCastHandler


def _render_tv_dashboard_html() -> str:
    """Return an interactive HTML UI simulating a real Vizio SmartCast TV & remote."""
    return """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Vizio SmartCast TV Simulator</title>
  <style>
    :root {
      color-scheme: dark;
      --bg: #070a10;
      --panel: #121824;
      --card: #1a2333;
      --border: #2a3952;
      --text: #eef3fb;
      --muted: #8ea0bc;
      --accent: #38bdf8;
      --ok: #34d399;
      --off: #f87171;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      padding: 16px;
    }
    .layout {
      max-width: 1520px;
      margin: 0 auto;
      display: grid;
      grid-template-columns: 1fr 250px;
      gap: 20px;
      align-items: start;
    }
    @media (max-width: 960px) {
      .layout { grid-template-columns: 1fr; }
    }
    .tv-bezel {
      background: #04060a;
      border: 8px solid #202938;
      border-radius: 18px;
      padding: 14px;
      box-shadow: 0 28px 70px rgba(0, 0, 0, 0.65);
    }
    .tv-screen {
      position: relative;
      aspect-ratio: 16 / 9;
      min-height: 580px;
      background: radial-gradient(circle at 80% 10%, #1c3152, #0d1422 65%);
      border-radius: 10px;
      padding: 28px;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      overflow: hidden;
    }
    #stage {
      flex: 1;
      display: flex;
      flex-direction: column;
    }
    .tv-screen.off {
      background: #030406;
    }
    .tv-header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
    }
    .vizio-brand {
      font-weight: 800;
      letter-spacing: 0.14em;
      font-size: 16px;
      color: #fff;
    }
    .status-pills {
      display: flex;
      gap: 8px;
      align-items: center;
      flex-wrap: wrap;
    }
    .pill {
      padding: 5px 11px;
      border-radius: 999px;
      font-size: 12px;
      font-weight: 600;
      background: rgba(255,255,255,0.08);
      color: var(--text);
    }
    .pill.on { background: rgba(52, 211, 153, 0.18); color: var(--ok); }
    .pill.off { background: rgba(248, 113, 113, 0.18); color: var(--off); }
    .apps-grid {
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 14px;
      margin: 22px 0;
    }
    .app-tile {
      background: rgba(26, 35, 51, 0.9);
      border: 2px solid var(--border);
      border-radius: 12px;
      padding: 18px 14px;
      cursor: pointer;
      text-align: left;
      color: var(--text);
      transition: transform 0.12s ease, border-color 0.12s ease;
    }
    .app-tile:hover, .app-tile.focused {
      border-color: var(--accent);
      transform: translateY(-2px);
      box-shadow: 0 0 0 2px rgba(56, 189, 248, 0.25);
    }
    .app-tile .name { font-weight: 700; font-size: 15px; }
    .app-tile .meta { font-size: 11px; color: var(--muted); margin-top: 4px; }
    .active-app-stage {
      flex: 1;
      display: flex;
      flex-direction: column;
      justify-content: center;
      align-items: center;
      text-align: center;
      gap: 12px;
    }
    .active-app-stage h1 {
      margin: 0;
      font-size: 38px;
      letter-spacing: -0.02em;
    }
    .standby-msg {
      flex: 1;
      display: flex;
      flex-direction: column;
      justify-content: center;
      align-items: center;
      color: #5b677d;
      gap: 8px;
    }
    .pin-overlay {
      position: absolute;
      top: 20px;
      right: 20px;
      background: rgba(15, 23, 42, 0.95);
      border: 2px solid var(--accent);
      border-radius: 12px;
      padding: 14px 18px;
      box-shadow: 0 12px 30px rgba(0,0,0,0.6);
    }
    .pin-code {
      font-size: 28px;
      font-weight: 800;
      letter-spacing: 0.2em;
      color: var(--accent);
    }
    .remote {
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 18px;
      padding: 18px;
      display: flex;
      flex-direction: column;
      gap: 14px;
    }
    .remote h3 {
      margin: 0;
      font-size: 14px;
      text-transform: uppercase;
      letter-spacing: 0.08em;
      color: var(--muted);
      text-align: center;
    }
    .btn-row, .dpad {
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 8px;
    }
    button.rbtn {
      background: var(--card);
      border: 1px solid var(--border);
      color: var(--text);
      border-radius: 10px;
      padding: 10px 8px;
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
    }
    button.rbtn:hover { border-color: var(--accent); }
    button.rbtn.power { color: var(--off); }
    button.rbtn.ok { background: #1e3a5f; border-color: var(--accent); }
    .tv-footer {
      display: flex;
      justify-content: space-between;
      font-size: 12px;
      color: var(--muted);
    }
  </style>
</head>
<body>
  <div class="layout">
    <div class="tv-bezel">
      <div id="screen" class="tv-screen">
        <div class="tv-header">
          <div class="vizio-brand">VIZIO SMARTCAST</div>
          <div class="status-pills">
            <span id="powerPill" class="pill on">POWER ON</span>
            <span id="audioPill" class="pill">VOL 20</span>
            <span id="inputPill" class="pill">SMARTCAST</span>
            <span id="chPill" class="pill">CH 2</span>
            <span id="ccPill" class="pill" style="display:none;">CC</span>
          </div>
        </div>

        <div id="stage"></div>

        <div class="tv-footer">
          <span id="footerHint">Use Arrow Keys + Enter or Remote to navigate</span>
          <span>PIN: <strong id="pinFoot">1234</strong></span>
        </div>

        <div id="pinOverlay" class="pin-overlay" style="display:none;">
          <div style="font-size:11px;color:var(--muted);text-transform:uppercase;">Pairing Request</div>
          <div id="pinOverlayCode" class="pin-code">1234</div>
        </div>
      </div>
    </div>

    <div class="remote">
      <h3>Virtual Remote</h3>
      <div class="btn-row" style="grid-template-columns:repeat(4,1fr);">
        <button class="rbtn power" onclick="sendKey('power_toggle')">Power</button>
        <button class="rbtn" onclick="sendKey('input_next')">Input</button>
        <button class="rbtn" onclick="sendKey('info')">Info</button>
        <button class="rbtn" onclick="sendKey('cc_toggle')">CC</button>
      </div>
      <div class="btn-row" style="grid-template-columns:repeat(4,1fr);">
        <button class="rbtn" onclick="sendKey('home')">Home</button>
        <button class="rbtn" onclick="sendKey('back')">Back</button>
        <button class="rbtn" onclick="sendKey('menu')">Menu</button>
        <button class="rbtn" onclick="sendKey('exit')">Exit</button>
      </div>
      <div class="dpad">
        <div></div>
        <button class="rbtn" onclick="sendKey('up')">▲</button>
        <div></div>
        <button class="rbtn" onclick="sendKey('left')">◀</button>
        <button class="rbtn ok" onclick="sendKey('ok')">OK</button>
        <button class="rbtn" onclick="sendKey('right')">▶</button>
        <div></div>
        <button class="rbtn" onclick="sendKey('down')">▼</button>
        <div></div>
      </div>
      <div class="btn-row">
        <button class="rbtn" onclick="sendKey('vol_down')">Vol -</button>
        <button class="rbtn" onclick="sendKey('mute_toggle')">Mute</button>
        <button class="rbtn" onclick="sendKey('vol_up')">Vol +</button>
      </div>
      <div class="btn-row">
        <button class="rbtn" onclick="sendKey('ch_down')">Ch -</button>
        <button class="rbtn" onclick="sendKey('ch_prev')">Last</button>
        <button class="rbtn" onclick="sendKey('ch_up')">Ch +</button>
      </div>
      <div class="btn-row" style="grid-template-columns:repeat(4,1fr);">
        <button class="rbtn" onclick="sendKey('rewind')">⏮</button>
        <button class="rbtn" onclick="sendKey('play')">▶</button>
        <button class="rbtn" onclick="sendKey('pause')">⏸</button>
        <button class="rbtn" onclick="sendKey('fast_forward')">⏭</button>
      </div>
      <div class="btn-row" style="grid-template-columns:repeat(2,1fr);">
        <button class="rbtn" onclick="launchApp({app_id:'1',name_space:2,name:'Netflix',url:'https://www.netflix.com'})">Netflix</button>
        <button class="rbtn" onclick="launchApp({app_id:'1',name_space:5,name:'YouTube',url:'https://www.youtube-nocookie.com/embed/aqz-KE-bpKQ?rel=0'})">YouTube</button>
        <button class="rbtn" onclick="launchApp({app_id:'4',name_space:2,name:'Prime Video',url:'https://www.amazon.com/gp/video/storefront'})">Prime Video</button>
        <button class="rbtn" onclick="launchApp({app_id:'65',name_space:4,name:'Pluto TV',url:'https://pluto.tv'})">Pluto TV</button>
      </div>
      <div style="font-size:11px;color:var(--muted);">
        Recent keys:
        <pre id="keyLog" style="margin:6px 0 0;white-space:pre-wrap;color:var(--accent);"></pre>
      </div>
    </div>
  </div>

  <script>
    let lastStageSig = '';

    const APP_THEMES = {
      Netflix: {
        accent: '#e50914',
        titles: [
          { title: 'Netflix Official Trailer — For Bigger Blazes', video: 'https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/ForBiggerBlazes.mp4' },
          { title: 'Netflix Sci-Fi Trailer — Elephants Dream', video: 'https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/ElephantsDream.mp4' },
          { title: 'Netflix Action Trailer — For Bigger Escapes', video: 'https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/ForBiggerEscapes.mp4' },
        ],
      },
      'Prime Video': {
        accent: '#00a8e1',
        titles: [
          { title: 'Prime Video Trailer — Big Buck Bunny', video: 'https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/BigBuckBunny.mp4' },
          { title: 'Prime Video Fantasy Trailer — Sintel', video: 'https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/Sintel.mp4' },
          { title: 'Prime Video Comedy Trailer — For Bigger Fun', video: 'https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/ForBiggerFun.mp4' },
        ],
      },
      Hulu: {
        accent: '#1ce783',
        titles: [
          { title: 'Hulu Original Trailer — For Bigger Joy', video: 'https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/ForBiggerJoy.mp4' },
          { title: 'Hulu Drama Trailer — For Bigger Meltdowns', video: 'https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/ForBiggerMeltdowns.mp4' },
          { title: 'Hulu Sci-Fi Trailer — Tears of Steel', video: 'https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/TearsOfSteel.mp4' },
        ],
      },
      'Disney+': {
        accent: '#113ccf',
        titles: [
          { title: 'Disney+ Adventure Trailer — Sintel', video: 'https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/Sintel.mp4' },
          { title: 'Disney+ Sci-Fi Trailer — Tears of Steel', video: 'https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/TearsOfSteel.mp4' },
          { title: 'Disney+ Animated Trailer — Big Buck Bunny', video: 'https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/BigBuckBunny.mp4' },
        ],
      },
      'Apple TV+': {
        accent: '#a3aaae',
        titles: [
          { title: 'Apple TV+ Feature Trailer — Outback', video: 'https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/SubaruOutbackOnStreetAndDirt.mp4' },
          { title: 'Apple TV+ Comedy Trailer — For Bigger Fun', video: 'https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/ForBiggerFun.mp4' },
          { title: 'Apple TV+ Indie Trailer — Elephants Dream', video: 'https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/ElephantsDream.mp4' },
        ],
      },
      Peacock: {
        accent: '#f5b800',
        titles: [
          { title: 'Peacock Comedy Trailer — For Bigger Joy', video: 'https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/ForBiggerJoy.mp4' },
          { title: 'Peacock Action Trailer — For Bigger Blazes', video: 'https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/ForBiggerBlazes.mp4' },
          { title: 'Peacock Sports Trailer — Bullrun', video: 'https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/WeAreGoingOnBullrun.mp4' },
        ],
      },
      'Pluto TV': {
        accent: '#fff200',
        titles: [
          { title: 'Pluto TV Live Trailer — Bullrun', video: 'https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/WeAreGoingOnBullrun.mp4' },
          { title: 'Pluto TV Sci-Fi Trailer — Tears of Steel', video: 'https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/TearsOfSteel.mp4' },
          { title: 'Pluto TV Movies Trailer — Big Buck Bunny', video: 'https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/BigBuckBunny.mp4' },
        ],
      },
    };

    let playingItem = null;
    let lastAutoAppKey = '0:0';

    function playTitle(item) {
      playingItem = item;
      lastStageSig = '';
      refreshState();
    }

    function stopPlayback() {
      playingItem = null;
      lastStageSig = '';
      refreshState();
    }

    function startOfflineFallback(videoEl, title, accent) {
      if (videoEl.dataset.fallbackStarted) return;
      videoEl.dataset.fallbackStarted = '1';
      const canvas = document.createElement('canvas');
      canvas.width = 960;
      canvas.height = 540;
      const ctx = canvas.getContext('2d');
      let frame = 0;
      const draw = () => {
        if (!document.body.contains(videoEl)) return;
        frame += 1;
        ctx.fillStyle = '#070b12';
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        ctx.fillStyle = accent || '#38bdf8';
        ctx.fillRect(40 + ((frame * 4) % 820), 420, 60, 8);
        ctx.fillStyle = '#eef3fb';
        ctx.font = 'bold 42px sans-serif';
        ctx.fillText(title, 60, 240);
        ctx.fillStyle = '#8ea0bc';
        ctx.font = '22px monospace';
        ctx.fillText('Simulated SmartCast Stream · Frame ' + frame, 60, 290);
        requestAnimationFrame(draw);
      };
      draw();
      if (canvas.captureStream) {
        videoEl.srcObject = canvas.captureStream(30);
        videoEl.play().catch(() => {});
      }
    }

    async function sendKey(key) {
      if (key === 'home' || key === 'back') {
        playingItem = null;
      }
      const player = document.getElementById('tvPlayer');
      if (player) {
        if (key === 'play') player.play().catch(() => {});
        if (key === 'pause') player.pause();
        if (key === 'rewind') player.currentTime = Math.max(0, player.currentTime - 10);
        if (key === 'fast_forward') player.currentTime = player.currentTime + 10;
      }
      await fetch('/api/remote', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({key}),
      });
      await refreshState();
    }

    async function launchApp(app) {
      playingItem = null;
      await fetch('/api/launch', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(app),
      });
      await refreshState();
    }

    document.addEventListener('keydown', (e) => {
      const map = {
        ArrowUp: 'up',
        ArrowDown: 'down',
        ArrowLeft: 'left',
        ArrowRight: 'right',
        Enter: 'ok',
        Backspace: 'back',
        Escape: 'home',
      };
      if (map[e.key]) {
        e.preventDefault();
        sendKey(map[e.key]);
      }
    });

    async function refreshState() {
      try {
        const res = await fetch('/api/state');
        if (!res.ok) return;
        const data = await res.json();

        const screen = document.getElementById('screen');
        const powerPill = document.getElementById('powerPill');
        screen.classList.toggle('off', !data.powered_on);
        powerPill.className = 'pill ' + (data.powered_on ? 'on' : 'off');
        powerPill.textContent = data.powered_on ? 'POWER ON' : 'STANDBY';

        const audioPill = document.getElementById('audioPill');
        audioPill.textContent = data.muted ? `MUTED (${data.volume})` : `VOL ${data.volume}`;
        document.getElementById('inputPill').textContent = data.current_input || 'SMARTCAST';
        document.getElementById('chPill').textContent = `CH ${data.channel ?? 2}`;
        document.getElementById('ccPill').style.display = data.cc_enabled ? 'inline-block' : 'none';
        document.getElementById('pinFoot').textContent = data.pin;

        const pinOverlay = document.getElementById('pinOverlay');
        pinOverlay.style.display = data.pairing_active ? 'block' : 'none';
        document.getElementById('pinOverlayCode').textContent = data.pin;

        const cur = data.current_app || {};
        const val = cur.VALUE || {};
        const appKey = `${val.APP_ID ?? ''}:${val.NAME_SPACE ?? ''}`;

        if (appKey !== lastAutoAppKey) {
          lastAutoAppKey = appKey;
          if (String(val.APP_ID) === '0') {
            playingItem = null;
          } else if (!isEmbeddable(cur.URL)) {
            const appName = cur.NAME || 'App';
            const theme = APP_THEMES[appName];
            if (theme && theme.titles && theme.titles.length > 0) {
              playingItem = theme.titles[0];
            }
          }
        }

        const stageSig = data.powered_on
          ? (String(val.APP_ID) === '0'
              ? `home:${data.focused_index}`
              : `app:${appKey}:${cur.URL || ''}:${playingItem ? playingItem.title : ''}`)
          : 'off';

        const isEmbeddable = (url) => {
          if (!url) return false;
          return (
            url.includes('/embed') ||
            url.startsWith('http://127.0.0.1') ||
            url.startsWith('http://localhost')
          );
        };

        if (stageSig !== lastStageSig) {
          lastStageSig = stageSig;
          const stage = document.getElementById('stage');
          if (!data.powered_on) {
            stage.innerHTML = '<div class="standby-msg"><h2>TV is in Standby</h2><div>Press Power to turn on</div></div>';
          } else if (String(val.APP_ID) === '0') {
            const tiles = (data.apps || []).map((app, idx) => {
              const cls = idx === data.focused_index ? 'app-tile focused' : 'app-tile';
              const payload = JSON.stringify(app).replace(/"/g, '&quot;');
              return `<button class="${cls}" onclick="launchApp(${payload})">
                <div class="name">${app.name}</div>
                <div class="meta">APP_ID ${app.app_id} · NS ${app.name_space}</div>
              </button>`;
            }).join('');
            stage.innerHTML = `<div class="apps-grid">${tiles}</div>`;
          } else if (cur.URL && isEmbeddable(cur.URL)) {
            stage.innerHTML = `<div style="flex:1;display:flex;flex-direction:column;gap:8px;margin:10px 0;">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
                <span class="pill on">${cur.NAME || 'App'} (APP_ID ${val.APP_ID ?? '-'})</span>
                <button class="rbtn" onclick="sendKey('home')">Home</button>
              </div>
              <iframe
                src="${cur.URL}"
                allow="autoplay; fullscreen; encrypted-media"
                style="width:100%;flex:1;min-height:460px;border:1px solid var(--border);border-radius:8px;background:#000;"
              ></iframe>
            </div>`;
          } else {
            const appName = cur.NAME || 'App';
            const theme = APP_THEMES[appName] || {
              accent: '#38bdf8',
              titles: [
                { title: 'Featured Stream', video: 'https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/BigBuckBunny.mp4' },
                { title: 'Live Channel', video: 'https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/ForBiggerBlazes.mp4' },
                { title: 'Recommended', video: 'https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/Sintel.mp4' },
              ],
            };
            if (playingItem) {
              const safeTitle = playingItem.title.replace(/'/g, "\\'");
              const switcher = theme.titles.map((item) => {
                const active = item.title === playingItem.title;
                const payload = JSON.stringify(item).replace(/"/g, '&quot;');
                return `<button class="rbtn ${active ? 'ok' : ''}" onclick="playTitle(${payload})">${item.title.split('—')[1]?.trim() || item.title}</button>`;
              }).join('');
              stage.innerHTML = `<div style="flex:1;display:flex;flex-direction:column;gap:8px;margin:10px 0;">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
                  <div>
                    <span class="pill" style="background:${theme.accent};color:#000;font-weight:800;">${appName}</span>
                    <strong style="margin-left:8px;">${playingItem.title}</strong>
                  </div>
                  <div style="display:flex;gap:8px;">
                    ${switcher}
                    <button class="rbtn" onclick="sendKey('home')">Home</button>
                  </div>
                </div>
                <video
                  id="tvPlayer"
                  src="${playingItem.video}"
                  controls
                  autoplay
                  muted
                  playsinline
                  onerror="startOfflineFallback(this, '${safeTitle}', '${theme.accent}')"
                  style="width:100%;flex:1;min-height:430px;border:2px solid ${theme.accent};border-radius:8px;background:#000;"
                ></video>
              </div>`;
            } else {
              const cards = theme.titles.map((item) => {
                const payload = JSON.stringify(item).replace(/"/g, '&quot;');
                return `<button class="app-tile" style="border-color:${theme.accent}55;" onclick="playTitle(${payload})">
                  <div class="name">▶ ${item.title}</div>
                  <div class="meta">Click to play video in TV screen</div>
                </button>`;
              }).join('');
              stage.innerHTML = `<div style="flex:1;display:flex;flex-direction:column;justify-content:space-between;margin:12px 0;padding:18px;border-radius:10px;background:rgba(12,18,30,0.92);border:2px solid ${theme.accent};">
                <div style="display:flex;justify-content:space-between;align-items:center;">
                  <div>
                    <span class="pill" style="background:${theme.accent};color:#000;font-weight:800;">${appName}</span>
                    <span style="color:var(--muted);font-size:12px;margin-left:8px;">APP_ID: ${val.APP_ID ?? '-'} · NS: ${val.NAME_SPACE ?? '-'}</span>
                  </div>
                  <button class="rbtn" onclick="sendKey('home')">Home</button>
                </div>
                <div class="apps-grid" style="grid-template-columns:repeat(3,minmax(0,1fr));margin:14px 0;">
                  ${cards}
                </div>
                <div style="font-size:12px;color:var(--muted);">
                  Running ${appName} inside simulated SmartCast TV screen. Select a title to play video or press Home to exit.
                </div>
              </div>`;
            }
          }
        }

        const player = document.getElementById('tvPlayer');
        if (player) {
          player.volume = Math.max(0, Math.min(1, (data.volume ?? 20) / 100));
          player.muted = Boolean(data.muted);
        }

        const keys = (data.key_history || []).slice(-4);
        document.getElementById('keyLog').textContent = keys.length
          ? keys.map(k => `CS=${k.CODESET} C=${k.CODE}`).join('\\n')
          : 'None';
      } catch (_) {}
    }

    refreshState();
    setInterval(refreshState, 1000);
  </script>
</body>
</html>
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run a local Vizio SmartCast TV simulator.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=7345, help="Bind port (default: 7345)")
    parser.add_argument("--pin", default="1234", help="4-digit pairing PIN (default: 1234)")
    args = parser.parse_args(argv)

    sim = VizioTVSimulator(host=args.host, port=args.port, pin=args.pin, verbose=True)
    print(f"Vizio TV Simulator listening on http://{sim.host}:{sim.port}")
    print(f"Default token: sim-default-token | Pairing PIN: {args.pin}")
    try:
        sim.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping Vizio TV Simulator.")
        sim.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
