"""Safe device metadata helpers (no raw tokens or full IP addresses)."""

from __future__ import annotations

import hashlib
import ipaddress
import re

_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


def derive_device_id(token_hash: str) -> str:
    """Return a short derived device id; never expose the session token hash."""
    digest = hashlib.sha256(f"athena-device:{token_hash}".encode("utf-8")).hexdigest()
    return digest[:16]


def clean_device_name(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = _CONTROL_RE.sub(" ", value).strip()
    cleaned = " ".join(cleaned.split())
    if not cleaned:
        return None
    return cleaned[:80]


def summarize_user_agent(value: str | None) -> str:
    cleaned = clean_device_name(value)
    if not cleaned:
        return "Unknown device"
    lowered = cleaned.lower()
    browser = "Browser"
    if "edg/" in lowered:
        browser = "Edge"
    elif "firefox/" in lowered:
        browser = "Firefox"
    elif "chrome/" in lowered or "cri/os" in lowered:
        browser = "Chrome"
    elif "safari/" in lowered:
        browser = "Safari"
    os_name = "Unknown OS"
    if "android" in lowered:
        os_name = "Android"
    elif "iphone" in lowered or "ipad" in lowered:
        os_name = "iOS"
    elif "windows" in lowered:
        os_name = "Windows"
    elif "mac os" in lowered or "macintosh" in lowered:
        os_name = "macOS"
    elif "linux" in lowered:
        os_name = "Linux"
    return f"{browser} on {os_name}"[:100]


def ip_network_prefix(value: str | None) -> str:
    """Return a coarse network prefix (/24 IPv4, /48 IPv6), never the full IP."""
    if not value:
        return "unknown"
    candidate = value.split(",")[0].strip()
    try:
        ip = ipaddress.ip_address(candidate)
    except ValueError:
        return "unknown"
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if isinstance(ip, ipaddress.IPv4Address):
        return str(ipaddress.ip_network(f"{ip}/24", strict=False))
    return str(ipaddress.ip_network(f"{ip}/48", strict=False))
