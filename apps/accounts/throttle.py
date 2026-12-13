"""Cache-backed login throttling to slow down credential stuffing."""

from __future__ import annotations

import ipaddress

from django.conf import settings
from django.core.cache import cache
from django.http import HttpRequest


def client_ip(request: HttpRequest) -> str:
    """Best-effort client IP, honouring Cloudflare and generic proxies."""
    candidates = [
        request.META.get("HTTP_CF_CONNECTING_IP"),
        request.META.get("HTTP_X_REAL_IP"),
        (request.META.get("HTTP_X_FORWARDED_FOR") or "").split(",")[0],
        request.META.get("REMOTE_ADDR"),
    ]
    for candidate in candidates:
        candidate = (candidate or "").strip()
        if not candidate:
            continue
        try:
            return str(ipaddress.ip_address(candidate))
        except ValueError:
            continue
    return "unknown"


def _key(request: HttpRequest) -> str:
    return f"accounts:login-fail:{client_ip(request)}"


def _window() -> int:
    return int(getattr(settings, "LOGIN_LOCKOUT_SECONDS", 900))


def _limit() -> int:
    return int(getattr(settings, "LOGIN_MAX_ATTEMPTS", 8))


def is_locked(request: HttpRequest) -> bool:
    return int(cache.get(_key(request), 0)) >= _limit()


def register_failure(request: HttpRequest) -> int:
    key = _key(request)
    if cache.add(key, 1, timeout=_window()):
        return 1
    try:
        return int(cache.incr(key))
    except ValueError:
        cache.set(key, 1, timeout=_window())
        return 1


def reset(request: HttpRequest) -> None:
    cache.delete(_key(request))


def retry_after(request: HttpRequest) -> int:
    key = _key(request)
    try:
        ttl = cache.ttl(key)
    except (AttributeError, NotImplementedError):
        # LocMemCache (dev/tests) has no TTL introspection.
        return _window()
    if ttl is None or ttl < 0:
        return _window()
    return max(int(ttl), 1)
