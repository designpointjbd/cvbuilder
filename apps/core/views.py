from __future__ import annotations

import logging

from django.core.cache import cache
from django.db import connection
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render

from .models import SitePage, SitePageBlock

logger = logging.getLogger(__name__)


def _published_page(slug: str) -> SitePage:
    return get_object_or_404(
        SitePage.objects.prefetch_related("blocks"),
        slug=slug,
        is_published=True,
    )


def _published_blocks(
    page: SitePage, block_type: str | None = None
) -> list[SitePageBlock]:
    # Defer optional image fields so pages still render before migrations are applied.
    try:
        qs = page.blocks.filter(is_published=True).order_by("sort_order", "pk")
        if block_type is not None:
            qs = qs.filter(block_type=block_type)
        blocks = list(qs.defer("image", "image_alt"))
    except Exception:
        logger.exception("Falling back to block load without image defer.")
        blocks = [block for block in page.blocks.all() if block.is_published]
        if block_type is not None:
            blocks = [block for block in blocks if block.block_type == block_type]
    return blocks


def home(request):
    page = _published_page(SitePage.Slug.HOME)
    cv_templates = []
    try:
        from apps.cvs.models import CVTemplate

        qs = CVTemplate.objects.filter(is_active=True).order_by("name")
        try:
            rows = list(
                qs.only(
                    "slug",
                    "name",
                    "description",
                    "is_premium",
                    "is_active",
                    "preview_image",
                )
            )
            for template in rows:
                preview_url = ""
                try:
                    if template.preview_image:
                        preview_url = template.preview_image.url
                except Exception:
                    preview_url = ""
                cv_templates.append(
                    {
                        "name": template.name,
                        "description": template.description,
                        "is_premium": template.is_premium,
                        "preview_url": preview_url,
                    }
                )
        except Exception:
            # Migration not applied yet: load without preview_image column.
            rows = list(
                qs.only("slug", "name", "description", "is_premium", "is_active")
            )
            cv_templates = [
                {
                    "name": template.name,
                    "description": template.description,
                    "is_premium": template.is_premium,
                    "preview_url": "",
                }
                for template in rows
            ]
    except Exception:
        logger.exception("Homepage template gallery unavailable; showing page without templates.")
        cv_templates = []

    return render(
        request,
        "core/home.html",
        {
            "page": page,
            "features": _published_blocks(page, SitePageBlock.Type.FEATURE),
            "steps": _published_blocks(page, SitePageBlock.Type.STEP),
            "cv_templates": cv_templates,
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
