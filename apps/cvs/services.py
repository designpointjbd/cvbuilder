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
        chronology=cv.chronology,
        section_order=list(cv.section_order or []),
        hidden_sections=list(cv.hidden_sections or []),
        excluded_entries=dict(cv.excluded_entries or {}),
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


def sync_profile_to_cv(profile, cv: CV) -> None:
    """Import reusable profile data while preserving independently edited CV content."""
    if not cv.first_name:
        cv.first_name = profile.user.first_name
    if not cv.last_name:
        cv.last_name = profile.user.last_name
    if not cv.email:
        cv.email = profile.user.email
    if not cv.phone:
        cv.phone = profile.user.phone
    if not cv.address:
        cv.address = profile.address
    if not cv.summary:
        cv.summary = profile.about_me
    cv.save(
        update_fields=(
            "first_name",
            "last_name",
            "email",
            "phone",
            "address",
            "summary",
            "updated_at",
        )
    )

    if not cv.experiences.exists():
        for item in profile.work_experiences.all():
            models.WorkExperience.objects.create(
                cv=cv,
                company=item.company,
                designation=item.designation,
                location=item.location,
                start_date=item.start_date,
                end_date=None if item.is_current else item.end_date,
                is_current=item.is_current,
                responsibilities=item.responsibilities,
            )

    if not cv.education.exists():
        for item in profile.education.all():
            models.Education.objects.create(
                cv=cv,
                degree=item.degree,
                institution=item.institution,
                location=item.location,
                start_date=item.start_date or cv.owner.date_joined.date(),
                end_date=None if item.is_current else item.end_date,
                is_current=item.is_current,
                grade=item.grade,
            )

    if not cv.skills.exists():
        for item in profile.skills.all():
            models.Skill.objects.create(
                cv=cv,
                name=item.name,
                category=item.category,
                level=item.level,
            )

    if not cv.cv_languages.exists():
        for item in profile.languages.all():
            models.CVLanguage.objects.create(
                cv=cv,
                name=item.name,
                level=item.level,
                certificate=item.certificate,
            )

    if not cv.projects.exists():
        for item in profile.projects.all():
            models.Project.objects.create(
                cv=cv,
                title=item.title,
                description=item.description,
                url=item.url,
                start_date=item.start_date,
                end_date=item.end_date,
            )

    if not cv.certifications.exists():
        for item in profile.certifications.all():
            models.Certification.objects.create(
                cv=cv,
                name=item.name,
                issuer=item.issuer,
                issue_date=item.issue_date,
                url=item.url,
            )

    if cv.additional.exists():
        profile_items: dict[tuple[str, str], list[str]] = {}
        for item in profile.additional_entries.all():
            description = _profile_additional_description(item)
            profile_items.setdefault((item.title, description), []).append(item.category)

        cv_items: dict[tuple[str, str], list[models.AdditionalEntry]] = {}
        legacy_categories = {
            models.AdditionalEntry.Category.ACHIEVEMENT,
            models.AdditionalEntry.Category.AWARD,
        }
        for item in cv.additional.all():
            if item.category in legacy_categories:
                cv_items.setdefault((item.title, item.description), []).append(item)

        for content, categories in profile_items.items():
            matches = cv_items.get(content, [])
            if len(categories) != 1 or len(matches) != 1:
                continue
            category = categories[0]
            if category in models.AdditionalEntry.Category.values and matches[0].category != category:
                matches[0].category = category
                matches[0].save(update_fields=("category", "updated_at"))
    else:
        for item in profile.additional_entries.all():
            description = _profile_additional_description(item)
            category = item.category
            if category not in models.AdditionalEntry.Category.values:
                category = models.AdditionalEntry.Category.ACHIEVEMENT
            models.AdditionalEntry.objects.create(
                cv=cv,
                category=category,
                title=item.title,
                description=description,
            )


def _profile_additional_description(item) -> str:
    description = item.description
    if item.date:
        date_label = item.date.strftime("%d %b %Y")
        description = f"{description}\nDate: {date_label}".strip()
    if item.url:
        description = f"{description}\nLink: {item.url}".strip()
    return description
