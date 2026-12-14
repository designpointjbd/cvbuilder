from __future__ import annotations

from django.core.cache import cache
from django.db import connection
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render

from .models import SitePage, SitePageBlock


def _published_page(slug: str) -> SitePage:
    return get_object_or_404(
        SitePage.objects.prefetch_related("blocks"),
        slug=slug,
        is_published=True,
    )


def _published_blocks(
    page: SitePage, block_type: str | None = None
) -> list[SitePageBlock]:
    blocks = [block for block in page.blocks.all() if block.is_published]
    if block_type is not None:
        blocks = [block for block in blocks if block.block_type == block_type]
    return blocks


def home(request):
    page = _published_page(SitePage.Slug.HOME)
    templates = list(CVTemplate.objects.filter(is_active=True).order_by("name"))
    return render(
        request,
        "core/home.html",
        {
            "page": page,
            "features": _published_blocks(page, SitePageBlock.Type.FEATURE),
            "steps": _published_blocks(page, SitePageBlock.Type.STEP),
            "cv_templates": templates,
        },
    )


def about(request):
    page = _published_page(SitePage.Slug.ABOUT)
    return render(
        request,
        "core/about.html",
        {"page": page, "blocks": _published_blocks(page, SitePageBlock.Type.CONTENT)},
    )


def terms(request):
    page = _published_page(SitePage.Slug.TERMS)
    return render(
        request,
        "core/terms.html",
        {"page": page, "blocks": _published_blocks(page, SitePageBlock.Type.CONTENT)},
    )


def privacy(request):
    page = _published_page(SitePage.Slug.PRIVACY)
    return render(
        request,
        "core/privacy.html",
        {"page": page, "blocks": _published_blocks(page, SitePageBlock.Type.CONTENT)},
    )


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
