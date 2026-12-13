"""Tiny helpers for progressive-enhancement HTMX flows."""

from __future__ import annotations

from django.http import HttpRequest, HttpResponse


def is_htmx(request: HttpRequest) -> bool:
    return request.headers.get("HX-Request") == "true"


def htmx_redirect(url: str, status: int = 200) -> HttpResponse:
    """Return an empty response that tells HTMX to do a full page navigation."""
    response = HttpResponse(status=status)
    response["HX-Redirect"] = url
    return response


def htmx_trigger(response: HttpResponse, event: str, payload: dict | None = None) -> HttpResponse:
    import json

    response[f"HX-Trigger-{event}"] = json.dumps(payload or {})
    return response
