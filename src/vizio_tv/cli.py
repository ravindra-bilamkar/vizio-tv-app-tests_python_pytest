"""Command-line interface for pairing with and controlling a Vizio SmartCast TV."""

from __future__ import annotations

import argparse
import json
import os
import sys

from vizio_tv.client import KEY_CODES, VizioSmartCastClient
from vizio_tv.models import AppInfo


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Control and inspect apps on a Vizio SmartCast TV.")
    parser.add_argument("--ip", default=os.getenv("VIZIO_TV_IP"), help="TV IP address (or VIZIO_TV_IP)")
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.getenv("VIZIO_TV_PORT", "7345")),
        help="SmartCast port (default: 7345)",
    )
    parser.add_argument("--token", default=os.getenv("VIZIO_AUTH_TOKEN"), help="Auth token (or VIZIO_AUTH_TOKEN)")
    parser.add_argument(
        "--scheme",
        choices=["https", "http"],
        default=os.getenv("VIZIO_TV_SCHEME", "https"),
        help="URL scheme (https for real TV, http for local simulator)",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    pair_cmd = sub.add_parser("pair", help="Pair with the TV and print the auth token")
    pair_cmd.add_argument("--device-name", default="PyTestClient")
    pair_cmd.add_argument("--device-id", default="pytest-vizio-01")

    sub.add_parser("power", help="Check TV power state")
    sub.add_parser("current-app", help="Get currently running app")

    launch_cmd = sub.add_parser("launch", help="Launch an app on the TV")
    launch_cmd.add_argument("--app-id", required=True, help="SmartCast APP_ID")
    launch_cmd.add_argument("--namespace", type=int, default=None, help="SmartCast NAME_SPACE")
    launch_cmd.add_argument("--name", default=None, help="Optional app NAME")

    key_cmd = sub.add_parser("key", help="Send a named remote key command")
    key_cmd.add_argument("name", choices=sorted(KEY_CODES))

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.ip:
        parser.error("--ip or VIZIO_TV_IP is required.")

    client = VizioSmartCastClient(
        ip=args.ip,
        port=args.port,
        auth_token=args.token,
        scheme=args.scheme,
    )

    if args.command == "pair":
        challenge = client.start_pairing(args.device_name, args.device_id)
        pin = input("Enter the 4-digit PIN shown on the TV: ").strip()
        token = client.complete_pairing(
            device_id=args.device_id,
            pairing_req_token=challenge.pairing_req_token,
            pin=pin,
            challenge_type=challenge.challenge_type,
        )
        print(f"AUTH_TOKEN={token}")
        return 0

    if args.command == "power":
        print("on" if client.get_power_state() else "off")
        return 0

    if args.command == "current-app":
        print(json.dumps(client.get_current_app(), indent=2))
        return 0

    if args.command == "launch":
        result = client.launch_app(AppInfo(app_id=args.app_id, name_space=args.namespace, name=args.name))
        print(json.dumps(result, indent=2))
        return 0

    if args.command == "key":
        result = client.press_key(args.name)
        print(json.dumps(result, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
