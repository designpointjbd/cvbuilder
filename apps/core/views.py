from __future__ import annotations

from django.core.cache import cache
from django.db import connection
from django.http import JsonResponse
from django.shortcuts import render


def home(request):
    return render(request, "core/home.html")


def about(request):
    return render(request, "core/about.html")


def terms(request):
    return render(request, "core/terms.html")


def privacy(request):
    return render(request, "core/privacy.html")


def maintenance(request):
    return render(request, "core/maintenance.html", status=503)


def health(request):
    """Readiness probe used by Vercel and the Cloudflare Worker."""
    payload = {"status": "ok", "database": "ok", "cache": "ok"}
    status = 200

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:
        payload["database"] = "error"
        payload["status"] = "error"
        status = 503

    try:
        cache.set("healthz:ping", "pong", timeout=10)
        if cache.get("healthz:ping") != "pong":
            raise RuntimeError("cache round-trip failed")
    except Exception:
        # A degraded cache should not take the whole site down.
        payload["cache"] = "degraded"

    return JsonResponse(payload, status=status)


def error_404(request, exception=None):
    return render(request, "404.html", status=404)


def error_500(request):
    return render(request, "500.html", status=500)
