"""Request helpers: device id, client IP, hashed subjects. Never log raw values."""

from __future__ import annotations

from fastapi import Header, Request

from backend.config import Settings, get_settings
from backend.credits.meter import hash_subject


def client_ip(request: Request) -> str:
    """Caller address. Prefer the headers the Cloudflare edge overwrites; otherwise count
    trusted_proxy_hops from the right of X-Forwarded-For (further left is client-supplied)."""
    for header in ("true-client-ip", "cf-connecting-ip"):
        if value := request.headers.get(header, "").strip():
            return value
    forwarded = ",".join(request.headers.getlist("x-forwarded-for")).split(",")
    if parts := [p.strip() for p in forwarded if p.strip()]:
        return parts[-min(get_settings().trusted_proxy_hops, len(parts))]
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def identities(
    request: Request,
    settings: Settings,
    x_device_id: str | None = Header(default=None, alias="X-Device-Id"),
) -> tuple[str, str, str, str]:
    raw_device = (x_device_id or "").strip() or "anonymous-device"
    raw_ip = client_ip(request)
    device_hash = hash_subject(raw_device, settings.credit_salt)
    ip_hash = hash_subject(raw_ip, settings.credit_salt)
    return raw_device, raw_ip, device_hash, ip_hash
