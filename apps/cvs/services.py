"""CV queries and cross-view helpers (dashboard stats, duplication)."""

from __future__ import annotations

import re
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from . import models
from .models import CV

RECENT_LIMIT = 4
COPY_PATTERN = r" \(copy(?: (\d+))?\)$"

SECTION_MODELS = (
    models.WorkExperience,
    models.Education,
    models.Skill,
    models.CVLanguage,
    models.Project,
    models.Certification,
    models.Reference,
    models.AdditionalEntry,
)


def cv_queryset(user):
    return CV.objects.filter(owner=user)


def dashboard_context(user) -> dict:
    """Aggregates for the account dashboard (counts stay cheap: max 50 CVs)."""
    all_cvs = list(
        cv_queryset(user)
        .select_related("owner")
        .prefetch_related("experiences", "education", "skills")
    )
    week_ago = timezone.now() - timedelta(days=7)

    ready = sum(1 for cv in all_cvs if cv.is_ready)
    recent = all_cvs[:RECENT_LIMIT]

    return {
        "cv_total": len(all_cvs),
        "cv_ready": ready,
        "cv_updated_week": sum(1 for cv in all_cvs if cv.updated_at >= week_ago),
        "recent_cvs": recent,
        "cv_max": getattr(settings, "CV_MAX_PER_USER", 50),
    }


def _copy_sections(source: CV, target: CV) -> None:
    for model in SECTION_MODELS:
        copy_fields = [
            field.name
            for field in model._meta.concrete_fields
            if field.name not in {"id", "cv", "created_at", "updated_at"}
        ]
        for item in model.objects.filter(cv=source):
            model.objects.create(
                cv=target, **{name: getattr(item, name) for name in copy_fields}
            )


def duplicate_cv(cv: CV) -> CV:
    """Create a copy of ``cv`` with a unique “(copy)” title."""
    base = re.sub(COPY_PATTERN, "", cv.title).strip() or "Untitled CV"

    numbers: list[int] = []
    pattern = re.compile(re.escape(base) + COPY_PATTERN)
    for existing_title in CV.objects.filter(
        owner=cv.owner, title__startswith=base
    ).values_list("title", flat=True):
        match = pattern.fullmatch(existing_title)
        if match:
            numbers.append(int(match.group(1)) if match.group(1) else 1)

    suffix = " (copy)" if not numbers else f" (copy {max(numbers) + 1})"
    title = base[: max(1, 120 - len(suffix))].rstrip() + suffix

    clone = CV(
        owner=cv.owner,
        title=title,
        target_role=cv.target_role,
        summary=cv.summary,
        template=cv.template,
        language=cv.language,
        primary_color=cv.primary_color,
        accent_color=cv.accent_color,
        font_family=cv.font_family,
        first_name=cv.first_name,
        last_name=cv.last_name,
        email=cv.email,
        phone=cv.phone,
        address=cv.address,
        photo=cv.photo,
    )
    clone.save()
    _copy_sections(cv, clone)
    return clone
