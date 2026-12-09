"""Catalog of well-known Vizio SmartCast applications."""

from __future__ import annotations

from vizio_tv.models import AppInfo

SMARTCAST_APPS: dict[str, AppInfo] = {
    "home": AppInfo(app_id="0", name_space=0, name="SmartCast Home"),
    "netflix": AppInfo(
        app_id="1",
        name_space=2,
        name="Netflix",
        url="https://www.netflix.com",
    ),
    "youtube": AppInfo(
        app_id="1",
        name_space=5,
        name="YouTube",
        url="https://www.youtube-nocookie.com/embed/aqz-KE-bpKQ?rel=0",
    ),
    "prime_video": AppInfo(
        app_id="4",
        name_space=2,
        name="Prime Video",
        url="https://www.amazon.com/gp/video/storefront",
    ),
    "hulu": AppInfo(
        app_id="3",
        name_space=2,
        name="Hulu",
        url="https://www.hulu.com",
    ),
    "disney_plus": AppInfo(
        app_id="75",
        name_space=4,
        name="Disney+",
        url="https://www.disneyplus.com",
    ),
    "apple_tv": AppInfo(
        app_id="74",
        name_space=4,
        name="Apple TV+",
        url="https://tv.apple.com",
    ),
    "peacock": AppInfo(
        app_id="43",
        name_space=4,
        name="Peacock",
        url="https://www.peacocktv.com",
    ),
    "pluto_tv": AppInfo(
        app_id="65",
        name_space=4,
        name="Pluto TV",
        url="https://pluto.tv",
    ),
}


def get_app(name: str) -> AppInfo:
    """Look up a SmartCast app by normalized key (e.g. 'netflix', 'youtube')."""
    key = name.strip().lower().replace(" ", "_").replace("+", "_plus")
    if key not in SMARTCAST_APPS:
        available = ", ".join(sorted(SMARTCAST_APPS))
        raise KeyError(f"Unknown SmartCast app '{name}'. Available: {available}")
    return SMARTCAST_APPS[key]
