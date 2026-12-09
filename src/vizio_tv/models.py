"""Data models and exceptions for the Vizio SmartCast API."""

from dataclasses import dataclass
from typing import Any


class VizioApiError(Exception):
    """Raised when the Vizio SmartCast API returns an error or invalid response."""

    def __init__(
        self,
        message: str,
        status_code: int | None = None,
        result: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.result = result
        self.payload = payload


@dataclass(frozen=True)
class PairingChallenge:
    """Challenge details returned when starting TV pairing."""

    pairing_req_token: int
    challenge_type: int = 1


@dataclass(frozen=True)
class AppInfo:
    """Descriptor for launching or identifying a SmartCast application."""

    app_id: str
    name_space: int | None = None
    name: str | None = None
    message: str | None = None
    url: str | None = None

    def to_launch_payload(self) -> dict[str, Any]:
        """Serialize this app descriptor into a /app/launch request body."""
        payload: dict[str, Any] = {"APP_ID": self.app_id}
        if self.name_space is not None:
            payload["NAME_SPACE"] = self.name_space
        if self.name is not None:
            payload["NAME"] = self.name
        if self.message is not None:
            payload["MESSAGE"] = self.message
        return payload
