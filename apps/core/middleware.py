from __future__ import annotations

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.urls import reverse

from .models import SiteSettings

# Paths that must stay reachable while maintenance mode is on, so staff can log
# in and health checks keep working.
MAINTENANCE_EXEMPT_PREFIXES = (
    "/admin/",
    "/static/",
    "/media/",
    "/healthz",
    "/favicon",
    "/robots.txt",
    "/accounts/login/",
    "/accounts/logout/",
)


class SiteSettingsMiddleware:
    """Attach the cached singleton to every request (one cache hit, no queries)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        request.site_settings = SiteSettings.load()
        return self.get_response(request)


class MaintenanceModeMiddleware:
    """Return a branded 503 page for anonymous visitors while maintenance is on."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        site = getattr(request, "site_settings", None) or SiteSettings.load()

        if not site.maintenance_mode:
            return self.get_response(request)

        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and user.is_staff:
            return self.get_response(request)

        path = request.path
        if any(path.startswith(prefix) for prefix in MAINTENANCE_EXEMPT_PREFIXES):
            return self.get_response(request)
        if path == reverse("core:maintenance"):
            return self.get_response(request)

        response = render(request, "core/maintenance.html", {"brand": site}, status=503)
        response["Retry-After"] = "300"
        response["Cache-Control"] = "no-store"
        return response
