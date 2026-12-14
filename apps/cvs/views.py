from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlsplit

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.staticfiles import finders
from django.core.paginator import Paginator
from django.db.models import Count, Prefetch, Q
from django.http import HttpRequest, HttpResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.billing.entitlements import has_premium_access
from apps.core.ai import AIQuotaExhausted, AIRateLimited, AIServiceError
from apps.core.activity import record_user_activity
from apps.core.htmx import htmx_redirect, is_htmx
from apps.core.models import AISettings, UserActivity

from .ai import (
    MAX_JOB_DESCRIPTION_LENGTH,
    ats_readiness,
    extract_job_keywords,
    generate_cover_letter,
    generate_cover_letter_sections,
    generate_summary,
    proofread_cover_letter_sections,
    review_ats,
    suggest_improvements,
    vacancy_match,
)
from .forms import (
    CVCreateForm,
    CVForm,
    CVSettingsForm,
    CVSummaryForm,
    CoverLetterForm,
    PersonalDetailsForm,
)
from .models import (
    AdditionalEntry,
    CV,
    CVLanguage,
    Certification,
    CoverLetter,
    Education,
    Project,
    Reference,
    Skill,
    WorkExperience,
    CVTemplate,
)
from .sections import editor_sections, get_section, section_items
from .services import cv_queryset, duplicate_cv, sync_profile_to_cv

PAGE_SIZE = 12
SORT_OPTIONS = {
    "updated": "-updated_at",
    "created": "-created_at",
    "title": "title",
}

# The live builder steps, in order: (slug, label, hint).
BUILDER_STEPS: tuple[tuple[str, str, str], ...] = (
    ("basics", "Basics", "Name, target role and layout"),
    ("personal", "Personal", "Contact details and photo"),
    ("summary", "Summary", "Your professional profile"),
    ("experience", "Experience", "Roles and achievements"),
    ("education", "Education", "Degrees and training"),
    ("skills", "Skills", "Technical and soft skills"),
    ("languages", "Languages", "Languages and levels"),
    ("extras", "Review", "Extras, PDF and download"),
)
BUILDER_STEP_SLUGS = {slug for slug, _, _ in BUILDER_STEPS}
EXTRA_SECTION_SLUGS = ("projects", "certifications", "references", "additional")

# Autosave scopes: scope -> (form, builder step it belongs to).
AUTOSAVE_SCOPES = {
    "settings": (CVSettingsForm, "basics"),
    "summary": (CVSummaryForm, "summary"),
    "personal": (PersonalDetailsForm, "personal"),
}

# Keeps completion checks (experience/education/skills) query-free.
COMPLETION_PREFETCH = ("experiences", "education", "skills")


def _max_cvs() -> int:
    return int(getattr(settings, "CV_MAX_PER_USER", 50))


def _owned_cv(request: HttpRequest, pk: int) -> CV:
    return get_object_or_404(
        cv_queryset(request.user)
        .select_related("owner")
        .prefetch_related(*COMPLETION_PREFETCH),
        pk=pk,
    )


def _section_or_404(slug: str):
    spec = get_section(slug)
    if spec is None:
        raise Http404("Unknown CV section")
    return spec


def _editor_context(cv: CV, form: CVForm, personal_form: PersonalDetailsForm) -> dict:
    sections = editor_sections(cv)
    return {
        "cv": cv,
        "form": form,
        "personal_form": personal_form,
        "sections": sections,
        "section_total": sum(len(section["items"]) for section in sections),
        "missing_items": cv.missing_items,
        "cv_completion": cv.completion,
        "pdf_available": _weasyprint_components() is not None,
        "template_gallery": _template_gallery(cv.owner),
        **_template_render_context(cv, cv.owner),
    }


def _template_render_context(cv: CV, user) -> dict[str, str | bool]:
    template = CVTemplate.objects.filter(pk=cv.template).first()
    if template and template.is_premium and not has_premium_access(user):
        free_template = CVTemplate.objects.get(pk=CV.Template.EUROPASS)
        return {
            "preview_template": free_template.slug,
            "preview_template_name": free_template.name,
            "template_locked": True,
        }
    return {
        "preview_template": cv.template,
        "preview_template_name": cv.template_name,
        "template_locked": False,
    }


def _render_editor(
    request: HttpRequest, cv: CV, form: CVForm, personal_form: PersonalDetailsForm
) -> HttpResponse:
    return render(request, "cvs/editor.html", _editor_context(cv, form, personal_form))


def _reset_section_cache(cv: CV) -> None:
    """Drop prefetched section lists so a fresh save/delete shows up."""
    cv._prefetched_objects_cache = {}


def _section_response(
    request: HttpRequest, cv: CV, spec, *, builder_mode: bool = False
) -> HttpResponse:
    """Render one section card and ask the page to refresh its preview."""
    _reset_section_cache(cv)
    response = render(
        request,
        "cvs/partials/section.html",
        {
            "cv": cv,
            "spec": spec,
            "items": section_items(cv, spec),
            "builder_mode": builder_mode,
        },
    )
    # The card swaps itself, so the triggering element is detached by the time
    # the header is handled; htmx fires after-settle events on <body> instead.
    response["HX-Trigger-After-Settle"] = "cv-updated"
    return response


def _personal_response(request: HttpRequest, cv: CV, form: PersonalDetailsForm) -> HttpResponse:
    response = render(
        request, "cvs/partials/personal.html", {"cv": cv, "personal_form": form}
    )
    response["HX-Trigger-After-Settle"] = "cv-updated"
    return response


# ---------------------------------------------------------------------------
# Library
# ---------------------------------------------------------------------------


@login_required
def cv_list(request: HttpRequest) -> HttpResponse:
    """Saved CVs with search, sort and pagination."""
    qs = (
        cv_queryset(request.user)
        .select_related("owner")
        .prefetch_related(*COMPLETION_PREFETCH)
    )

    query = (request.GET.get("q") or "").strip()
    if query:
        qs = qs.filter(
            Q(title__icontains=query)
            | Q(target_role__icontains=query)
            | Q(summary__icontains=query)
        )

    sort = request.GET.get("sort", "updated")
    qs = qs.order_by(SORT_OPTIONS.get(sort, "-updated_at"))

    total = qs.count()
    page_obj = Paginator(qs, PAGE_SIZE).get_page(request.GET.get("page"))

    context = {
        "cvs": page_obj.object_list,
        "page_obj": page_obj,
        "total": total,
        "q": query,
        "sort": sort if sort in SORT_OPTIONS else "updated",
        "cv_max": _max_cvs(),
        "can_create": total < _max_cvs(),
    }

    if is_htmx(request):
        return render(request, "cvs/partials/results.html", context)
    return render(request, "cvs/list.html", context)


def _template_gallery(user) -> list[dict[str, object]]:
    has_premium = has_premium_access(user)
    templates = []
    for template in CVTemplate.objects.filter(is_active=True).order_by("name"):
        templates.append(
            {
                "slug": template.slug,
                "name": template.name,
                "description": template.description,
                "preview_url": template.preview_image.url if template.preview_image else "",
                "is_premium": template.is_premium,
                "locked": template.is_premium and not has_premium,
            }
        )
    return templates


@login_required
def cv_create(request: HttpRequest) -> HttpResponse:
    limit = _max_cvs()
    current = cv_queryset(request.user).count()

    if current >= limit:
        messages.warning(
            request,
            f"You have reached the limit of {limit} CVs. Delete one before creating another.",
        )
        if is_htmx(request):
            return htmx_redirect(reverse("cvs:list"))
        return redirect("cvs:list")

    form = CVCreateForm(request.POST or None, user=request.user)

    if request.method == "POST" and form.is_valid():
        cv = form.save(commit=False)
        cv.owner = request.user
        cv.prefill_from_owner()
        cv.save()
        from apps.accounts.models import MasterProfile
        master_profile = MasterProfile.objects.filter(user=request.user).first()
        if master_profile:
            sync_profile_to_cv(master_profile, cv)
        record_user_activity(request.user, UserActivity.Event.CV_CREATED, cv=cv)
        messages.success(request, f"“{cv.title}” is ready to edit.")
        if is_htmx(request):
            return htmx_redirect(cv.get_absolute_url())
        return redirect(cv)

    context = {
        "form": form,
        "count": current,
        "cv_max": limit,
        "template_gallery": _template_gallery(request.user),
    }

    if is_htmx(request) and request.method == "POST":
        return render(request, "cvs/partials/create_form.html", context)
    return render(request, "cvs/create.html", context)


# ---------------------------------------------------------------------------
# Editor
# ---------------------------------------------------------------------------


@login_required
def cv_editor(request: HttpRequest, pk: int) -> HttpResponse:
    cv = _owned_cv(request, pk)

    if request.method == "POST":
        form_data = request.POST.copy()
        for field_name in ("primary_color", "accent_color", "font_family", "chronology"):
            form_data.setdefault(field_name, getattr(cv, field_name))
        form = CVForm(form_data, request.FILES, instance=cv, user=request.user)
        if form.is_valid():
            form.save()
            record_user_activity(
                request.user, UserActivity.Event.CV_UPDATED, cv=cv
            )
            messages.success(request, "Your changes have been saved.")
            return redirect("cvs:editor", pk=cv.pk)
        messages.error(request, "Please check the highlighted fields.")
        return _render_editor(request, cv, form, PersonalDetailsForm(instance=cv))

    return _render_editor(
        request,
        cv,
        CVForm(instance=cv, user=request.user),
        PersonalDetailsForm(instance=cv),
    )


@login_required
@require_http_methods(["GET", "POST"])
def personal_details(request: HttpRequest, pk: int) -> HttpResponse:
    cv = _owned_cv(request, pk)

    if request.method == "GET":
        return redirect(f"{cv.get_absolute_url()}#section-personal")

    form = PersonalDetailsForm(request.POST, request.FILES, instance=cv)
    if form.is_valid():
        form.save()
        record_user_activity(request.user, UserActivity.Event.CV_UPDATED, cv=cv)
        messages.success(request, "Personal details updated.")
        if is_htmx(request):
            cv.refresh_from_db()
            return _personal_response(
                request, cv, PersonalDetailsForm(instance=cv)
            )
        return redirect(f"{cv.get_absolute_url()}#section-personal")

    if is_htmx(request):
        return _personal_response(request, cv, form)

    messages.error(request, "Please check the highlighted fields.")
    return _render_editor(request, cv, CVForm(instance=cv, user=request.user), form)


# ---------------------------------------------------------------------------
# Live builder (Module 5)
# ---------------------------------------------------------------------------


def _builder_step(value: str | None) -> str:
    value = (value or "").strip()
    return value if value in BUILDER_STEP_SLUGS else "basics"


def _builder_context(cv: CV, active_step: str = "basics") -> dict:
    sections = {section["spec"].slug: section for section in editor_sections(cv)}
    role_text = cv.target_role.lower()
    recommendations = []
    if any(word in role_text for word in ("developer", "engineer", "technical", "it")):
        recommendations = ["experience", "skills", "projects", "education", "languages"]
    elif any(word in role_text for word in ("manager", "director", "lead")):
        recommendations = ["experience", "education", "skills", "projects", "languages"]
    elif any(word in role_text for word in ("finance", "account", "analyst")):
        recommendations = ["experience", "education", "skills", "certifications", "languages"]
    else:
        recommendations = ["experience", "education", "skills", "languages", "projects"]
    step_complete = {
        "basics": bool(cv.title.strip() and cv.target_role.strip()),
        "personal": bool(
            (cv.first_name.strip() or cv.owner.first_name.strip())
            and (cv.last_name.strip() or cv.owner.last_name.strip())
            and cv.contact_email
        ),
        "summary": bool(cv.summary.strip()),
        "experience": cv.experiences.exists(),
        "education": cv.education.exists(),
        "skills": cv.skills.exists(),
        "languages": cv.cv_languages.exists(),
        "extras": cv.completion >= 80,
    }
    return {
        "cv": cv,
        "active_step": active_step,
        "recommended_sections": recommendations,
        "section_order": (
            cv.section_order
            if cv.section_order
            else [
                "profile",
                "experience",
                "education",
                "skills",
                "languages",
                "projects",
                "certifications",
                "references",
                "additional",
            ]
        ),
        "hidden_sections": set(cv.hidden_sections or []),
        "steps": [
            {
                "slug": slug,
                "label": label,
                "hint": hint,
                "number": number,
                "is_complete": step_complete[slug],
            }
            for number, (slug, label, hint) in enumerate(BUILDER_STEPS, start=1)
        ],
        "sections_by_slug": sections,
        "settings_form": CVSettingsForm(instance=cv, user=cv.owner),
        "summary_form": CVSummaryForm(instance=cv),
        "personal_form": PersonalDetailsForm(instance=cv),
        "cv_completion": cv.completion,
        "missing_items": cv.missing_items,
        "template_gallery": _template_gallery(cv.owner),
        "pdf_available": _weasyprint_components() is not None,
        "ai_configured": AISettings.load().is_configured,
        "ai_access": has_premium_access(cv.owner),
        "estimated_pages": cv.estimated_pages,
        "page_warning": cv.page_warning,
        **_template_render_context(cv, cv.owner),
    }


@login_required
@require_http_methods(["GET", "POST"])
def builder_new(request: HttpRequest) -> HttpResponse:
    """Step 1 of the live builder: create the draft, then autosave everything."""
    limit = _max_cvs()
    current = cv_queryset(request.user).count()

    if current >= limit:
        messages.warning(
            request,
            f"You have reached the limit of {limit} CVs. Delete one before creating another.",
        )
        return redirect("cvs:list")

    form_data = request.POST.copy() if request.method == "POST" else None
    if form_data is not None:
        form_data.setdefault("target_role", "")
        form_data.setdefault("template", "europass")
        form_data.setdefault("language", "en")

    form = CVCreateForm(form_data, user=request.user)

    if request.method == "POST" and form.is_valid():
        cv = form.save(commit=False)
        cv.owner = request.user
        cv.prefill_from_owner()
        cv.save()
        from apps.accounts.models import MasterProfile
        master_profile = MasterProfile.objects.filter(user=request.user).first()
        if master_profile:
            sync_profile_to_cv(master_profile, cv)
        record_user_activity(request.user, UserActivity.Event.CV_CREATED, cv=cv)
        messages.success(
            request, f"“{cv.title}” is ready — the builder saves your changes automatically."
        )
        return redirect(f"{reverse('cvs:builder', args=[cv.pk])}?step=personal")

    context = {
        "form": form,
        "count": current,
        "cv_max": limit,
        "template_gallery": _template_gallery(request.user),
        "steps": [
            {"slug": slug, "label": label, "hint": hint}
            for slug, label, hint in BUILDER_STEPS[1:]
        ],
    }
    return render(request, "cvs/builder_new.html", context)


@login_required
@require_GET
def cv_builder(request: HttpRequest, pk: int) -> HttpResponse:
    cv = _owned_cv(request, pk)
    return render(
        request, "cvs/builder.html", _builder_context(cv, _builder_step(request.GET.get("step")))
    )


def _summary_step_response(request: HttpRequest, cv: CV) -> HttpResponse:
    url = f"{reverse('cvs:builder', args=[cv.pk])}?step=summary"
    return htmx_redirect(url) if is_htmx(request) else redirect(url)


@login_required
@require_POST
def set_ai_mode(request: HttpRequest, pk: int) -> HttpResponse:
    cv = _owned_cv(request, pk)
    mode = request.POST.get("mode")

    if mode == "manual":
        request.user.ai_mode = False
        request.user.save(update_fields=("ai_mode",))
        messages.success(request, "Manual mode is on. Your CV stays editable as usual.")
    elif mode == "ai":
        if not has_premium_access(request.user):
            messages.error(request, "An active Premium subscription is required for AI tools.")
            return _summary_step_response(request, cv)
        if not AISettings.load().is_configured:
            messages.error(request, "AI assistance is not configured right now.")
            return _summary_step_response(request, cv)
        if request.POST.get("consent") != "on":
            messages.error(
                request,
                "Accept the AI data-sharing notice before enabling AI mode.",
            )
            return _summary_step_response(request, cv)
        request.user.ai_mode = True
        request.user.ai_data_sharing_consent_at = timezone.now()
        request.user.save(update_fields=("ai_mode", "ai_data_sharing_consent_at"))
        messages.success(
            request,
            "AI mode is on. Review generated text before adding it to your CV.",
        )
    else:
        return HttpResponse("Unknown AI mode.", status=400)

    return _summary_step_response(request, cv)


@login_required
@require_POST
def vacancy_match_view(request: HttpRequest, pk: int) -> HttpResponse:
    cv = _owned_cv(request, pk)
    job_description = (request.POST.get("job_description") or "").strip()
    if len(job_description) > MAX_JOB_DESCRIPTION_LENGTH:
        return render(
            request,
            "cvs/partials/vacancy_match.html",
            {"error": f"Keep the job description to {MAX_JOB_DESCRIPTION_LENGTH} characters or fewer."},
        )
    result = vacancy_match(cv, job_description)
    return render(
        request,
        "cvs/partials/vacancy_match.html",
        {"match": result},
    )


@login_required
@require_POST
def ai_assist(request: HttpRequest, pk: int) -> HttpResponse:
    cv = _owned_cv(request, pk)
    task = (request.POST.get("task") or "").strip()
    if task not in {"summary", "suggestions", "cover_letter", "ats_check"}:
        return HttpResponse("Unknown AI task.", status=400)
    if not has_premium_access(request.user):
        if request.user.ai_mode:
            request.user.ai_mode = False
            request.user.save(update_fields=("ai_mode",))
        messages.error(request, "AI tools require an active Premium subscription. Manual editing is still available.")
        return _summary_step_response(request, cv)
    if not request.user.ai_mode or not request.user.ai_data_sharing_consent_at:
        messages.error(request, "Enable AI mode and accept its data-sharing notice first.")
        return _summary_step_response(request, cv)

    job_description = (request.POST.get("job_description") or "").strip()
    if task == "cover_letter" and not job_description:
        return render(
            request,
            "cvs/partials/ai_result.html",
            {"task": task, "error": "Paste a job description to generate a tailored cover letter."},
        )
    if len(job_description) > MAX_JOB_DESCRIPTION_LENGTH:
        return render(
            request,
            "cvs/partials/ai_result.html",
            {
                "task": task,
                "error": f"Keep the job description to {MAX_JOB_DESCRIPTION_LENGTH} characters or fewer.",
            },
        )

    config = AISettings.load()
    if not config.is_configured:
        messages.error(request, "AI assistance is not configured right now.")
        return _summary_step_response(request, cv)

    try:
        if task == "summary":
            result = generate_summary(cv, config)
        elif task == "suggestions":
            result = suggest_improvements(cv, config)
        elif task == "cover_letter":
            result = generate_cover_letter(cv, config, job_description)
        else:
            result = review_ats(cv, config, job_description)
    except AIQuotaExhausted:
        request.user.ai_mode = False
        request.user.save(update_fields=("ai_mode",))
        messages.warning(
            request,
            "The AI provider quota is exhausted. You have been switched to manual mode; your CV was not changed.",
        )
        return _summary_step_response(request, cv)
    except AIRateLimited:
        messages.warning(
            request,
            "The AI provider is rate-limiting this request. Your AI preference and CV were not changed; try again shortly.",
        )
        return _summary_step_response(request, cv)
    except AIServiceError as error:
        messages.error(request, f"{error} Your CV was not changed.")
        return _summary_step_response(request, cv)

    return render(
        request,
        "cvs/partials/ai_result.html",
        {
            "task": task,
            "result": result,
            "ats_checks": ats_readiness(cv) if task == "ats_check" else [],
            "job_description_provided": bool(job_description),
        },
    )


@login_required
@require_GET
def builder_status(request: HttpRequest, pk: int) -> HttpResponse:
    """Completion card, refreshed whenever the builder emits ``cv-updated``."""
    cv = _owned_cv(request, pk)
    return render(
        request,
        "cvs/partials/builder_status.html",
        {
            "cv": cv,
            "cv_completion": cv.completion,
            "missing_items": cv.missing_items,
            "status_label": cv.status_label,
        },
    )


@login_required
@require_POST
def application_settings(request: HttpRequest, pk: int) -> HttpResponse:
    cv = _owned_cv(request, pk)
    action = (request.POST.get("action") or "").strip()

    if action == "sections":
        raw_order = request.POST.get("section_order") or ""
        raw_hidden = request.POST.get("hidden_sections") or ""
        cv.section_order = [value for value in raw_order.split(",") if value]
        cv.hidden_sections = [value for value in raw_hidden.split(",") if value]
    elif action == "entry_order":
        section = (request.POST.get("section") or "").strip()
        spec = _section_or_404(section)
        raw_order = request.POST.get("order") or ""
        order = [int(value) for value in raw_order.split(",") if value.isdigit()]
        for sort_order, item_id in enumerate(order):
            spec.model.objects.filter(cv=cv, pk=item_id).update(sort_order=sort_order)
    elif action == "recommend":
        role = (request.POST.get("role") or cv.target_role).strip()
        cv.target_role = role
        cv.save(update_fields=("target_role", "updated_at"))
    else:
        raise Http404("Unknown application settings action")

    cv.save(update_fields=("section_order", "hidden_sections", "updated_at")) if action == "sections" else None
    record_user_activity(request.user, UserActivity.Event.CV_UPDATED, cv=cv)
    response = render(request, "cvs/partials/save_status.html", {"saved": True})
    response["HX-Trigger-After-Settle"] = "cv-updated"
    return response


@login_required
@require_POST
def entry_settings(request: HttpRequest, pk: int, section: str, item_id: int) -> HttpResponse:
    cv = _owned_cv(request, pk)
    spec = _section_or_404(section)
    item = get_object_or_404(spec.model, cv=cv, pk=item_id)
    item.is_included = (request.POST.get("included") or "").lower() in {"1", "true", "on", "yes"}
    item.save(update_fields=("is_included", "updated_at"))
    record_user_activity(request.user, UserActivity.Event.CV_UPDATED, cv=cv)
    response = render(request, "cvs/partials/save_status.html", {"saved": True})
    response["HX-Trigger-After-Settle"] = "cv-updated"
    return response


@login_required
@require_POST
def autosave(request: HttpRequest, pk: int) -> HttpResponse:
    """Validate and save one builder scope, returning only the status chip."""
    cv = _owned_cv(request, pk)
    scope = (request.POST.get("scope") or "").strip()
    entry = AUTOSAVE_SCOPES.get(scope)
    if entry is None:
        raise Http404("Unknown autosave scope")

    form_class, step = entry
    form_data = request.POST.copy()
    for field_name, field in form_class.base_fields.items():
        if isinstance(field, forms.FileField):
            continue
        if field_name not in form_data:
            value = getattr(cv, field_name, "")
            if isinstance(value, bool):
                if value:
                    form_data[field_name] = "on"
            elif value is not None:
                form_data[field_name] = str(value)
            else:
                form_data[field_name] = ""

    form_kwargs = {"instance": cv}
    if form_class is CVSettingsForm:
        form_kwargs["user"] = request.user
    form = form_class(form_data, request.FILES, **form_kwargs)
    saved = False
    error = ""

    if form.is_valid():
        form.save()
        saved = True
        record_user_activity(request.user, UserActivity.Event.CV_UPDATED, cv=cv)
        _reset_section_cache(cv)
    else:
        for errors in form.errors.values():
            error = str(errors[0])
            break
        error = error or "Please check the highlighted fields."

    if not is_htmx(request):
        return redirect(f"{reverse('cvs:builder', args=[cv.pk])}?step={step}")

    response = render(
        request,
        "cvs/partials/save_status.html",
        {"saved": saved, "error": error, "scope": scope},
    )
    if saved:
        response["HX-Trigger-After-Settle"] = "cv-updated"
    return response


# ---------------------------------------------------------------------------
# Repeatable sections
# ---------------------------------------------------------------------------


@login_required
def section_view(request: HttpRequest, pk: int, section: str) -> HttpResponse:
    """Refresh one section card (used when cancelling an inline form)."""
    cv = _owned_cv(request, pk)
    spec = _section_or_404(section)
    builder_mode = request.GET.get("builder") == "1"
    context = {
        "cv": cv,
        "spec": spec,
        "items": section_items(cv, spec),
        "builder_mode": builder_mode,
    }
    if is_htmx(request) and builder_mode:
        return render(request, "cvs/partials/section_body.html", context)
    return render(
        request,
        "cvs/partials/section.html",
        context,
    )


@login_required
def cv_preview(request: HttpRequest, pk: int) -> HttpResponse:
    """Server-rendered preview, refreshed after section/personal edits."""
    cv = _owned_cv(request, pk)
    return render(
        request,
        "cvs/partials/preview.html",
        {"cv": cv, **_template_render_context(cv, request.user)},
    )


@login_required
@require_GET
def cv_print(request: HttpRequest, pk: int) -> HttpResponse:
    """Render the complete CV in a print-optimized layout."""
    cv = _cv_for_print(request, pk)
    record_user_activity(request.user, UserActivity.Event.CV_EXPORTED, cv=cv)
    pdf_available = _weasyprint_components() is not None
    template_context = _template_render_context(cv, request.user)
    additional_sections = _additional_category_sections(cv)
    pdf_page_count = (
        _pdf_page_count(
            request,
            "cvs/print.html",
            {
                "cv": cv,
                "additional_sections": additional_sections,
                "pdf_available": False,
                "pdf_mode": True,
                **template_context,
            },
        )
        if pdf_available
        else None
    )
    return render(
        request,
        "cvs/print.html",
        {
            "cv": cv,
            "additional_sections": additional_sections,
            "pdf_available": pdf_available,
            "pdf_page_count": pdf_page_count,
            **template_context,
        },
    )


def _cv_for_print(request: HttpRequest, pk: int) -> CV:
    cv_querysetset = cv_queryset(request.user).select_related("owner")
    if cv_querysetset.filter(pk=pk).exists():
        cv = cv_querysetset.get(pk=pk)
    else:
        raise Http404

    if cv.chronology == CV.SectionChronology.CUSTOM:
        cv = cv_querysetset.prefetch_related(
            Prefetch("experiences", queryset=WorkExperience.objects.order_by("sort_order", "-start_date")),
            Prefetch("education", queryset=Education.objects.order_by("sort_order", "-start_date")),
            Prefetch("skills", queryset=Skill.objects.order_by("sort_order", "category", "name")),
            Prefetch("cv_languages", queryset=CVLanguage.objects.order_by("sort_order", "name")),
            Prefetch("projects", queryset=Project.objects.order_by("sort_order", "-start_date")),
            Prefetch("certifications", queryset=Certification.objects.order_by("sort_order", "-issue_date")),
            Prefetch("references", queryset=Reference.objects.order_by("sort_order", "name")),
            Prefetch("additional", queryset=AdditionalEntry.objects.order_by("sort_order", "category")),
        ).get(pk=pk)
    else:
        cv = cv_querysetset.prefetch_related(
            "experiences",
            "education",
            "skills",
            "cv_languages",
            "projects",
            "certifications",
            "references",
            "additional",
        ).get(pk=pk)
    return cv


def _additional_category_sections(cv: CV) -> list[dict[str, object]]:
    choices = dict(AdditionalEntry.Category.choices)
    grouped: dict[str, list[AdditionalEntry]] = {category: [] for category in choices}
    for item in cv.additional.all():
        if not item.is_included:
            continue
        category = (
            item.category
            if item.category in choices
            else AdditionalEntry.Category.ACHIEVEMENT
        )
        grouped[category].append(item)
    return [
        {"slug": category, "label": label, "items": grouped[category]}
        for category, label in choices.items()
        if grouped[category]
    ]


def _weasyprint_components():
    try:
        from weasyprint import HTML, default_url_fetcher
    except (ImportError, OSError):
        return None
    return HTML, default_url_fetcher


def _pdf_html(
    request: HttpRequest,
    template_name: str,
    context: dict[str, object],
):
    weasyprint = _weasyprint_components()
    if weasyprint is None:
        return None
    html_class, default_url_fetcher = weasyprint
    static_prefix = urlsplit(settings.STATIC_URL).path

    def fetch_pdf_resource(url: str):
        parsed_url = urlsplit(url)
        if parsed_url.path.startswith(static_prefix):
            relative_path = parsed_url.path[len(static_prefix):]
            local_path = finders.find(relative_path)
            if local_path:
                return default_url_fetcher(Path(local_path).as_uri())
        return default_url_fetcher(url)

    html = render(request, template_name, context).content.decode()
    return html_class(
        string=html,
        base_url=request.build_absolute_uri("/"),
        media_type="print",
        url_fetcher=fetch_pdf_resource,
    )


def _pdf_page_count(
    request: HttpRequest,
    template_name: str,
    context: dict[str, object],
) -> int | None:
    html = _pdf_html(request, template_name, context)
    return len(html.render().pages) if html is not None else None


def _pdf_response(
    request: HttpRequest,
    template_name: str,
    context: dict[str, object],
    filename: str,
) -> HttpResponse:
    html = _pdf_html(request, template_name, context)
    if html is None:
        return HttpResponse(
            "PDF downloads are unavailable on this server. Use Print / Save as PDF instead.",
            status=503,
            content_type="text/plain; charset=utf-8",
        )
    pdf = html.write_pdf()
    response = HttpResponse(pdf, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{filename}.pdf"'
    response["Cache-Control"] = "private, no-store"
    return response


@login_required
@require_GET
def cv_pdf(request: HttpRequest, pk: int) -> HttpResponse:
    """Download a print-quality PDF when WeasyPrint's native libraries exist."""
    cv = _cv_for_print(request, pk)
    response = _pdf_response(
        request,
        "cvs/print.html",
        {
            "cv": cv,
            "additional_sections": _additional_category_sections(cv),
            "pdf_available": False,
            "pdf_mode": True,
            **_template_render_context(cv, request.user),
        },
        slugify(cv.title) or f"cv-{cv.pk}",
    )
    if response.status_code == 200:
        record_user_activity(request.user, UserActivity.Event.CV_EXPORTED, cv=cv)
    return response


@login_required
@require_http_methods(["GET", "POST"])
def section_form(
    request: HttpRequest, pk: int, section: str, item_id: int | None = None
) -> HttpResponse:
    cv = _owned_cv(request, pk)
    spec = _section_or_404(section)
    builder_mode = request.GET.get("builder") == "1"
    instance = None

    if item_id is not None:
        instance = get_object_or_404(spec.model, pk=item_id, cv=cv)

    if request.method == "POST":
        form = spec.form(request.POST, request.FILES, instance=instance)
        if form.is_valid():
            item = form.save(commit=False)
            item.cv = cv
            item.save()
            record_user_activity(
                request.user,
                (
                    UserActivity.Event.SECTION_UPDATED
                    if instance
                    else UserActivity.Event.SECTION_ADDED
                ),
                cv=cv,
            )
            if builder_mode and instance is not None and is_htmx(request):
                _reset_section_cache(cv)
                response = render(
                    request,
                    "cvs/partials/section_body.html",
                    {
                        "cv": cv,
                        "spec": spec,
                        "items": section_items(cv, spec),
                        "form": spec.form(instance=item),
                        "editing": item,
                        "builder_mode": True,
                    },
                )
                response["HX-Trigger-After-Settle"] = "cv-updated"
                response["X-Builder-Autosave"] = "saved"
                return response
            action = "updated" if instance else "added"
            messages.success(request, f"{spec.title} {action}.")
            if is_htmx(request):
                return _section_response(
                    request, cv, spec, builder_mode=builder_mode
                )
            return redirect(f"{cv.get_absolute_url()}#section-{spec.slug}")
    else:
        form = spec.form(instance=instance)

    context = {
        "cv": cv,
        "spec": spec,
        "items": section_items(cv, spec),
        "form": form,
        "editing": instance,
        "builder_mode": builder_mode,
    }

    if is_htmx(request):
        if request.method == "GET":
            return render(request, "cvs/partials/section_body.html", context)
        if builder_mode and instance is not None:
            response = render(request, "cvs/partials/section_body.html", context)
            response["X-Builder-Autosave"] = "invalid"
            return response
        return render(request, "cvs/partials/section.html", context)
    return render(request, "cvs/section_form.html", context)


@login_required
@require_POST
def section_delete(request: HttpRequest, pk: int, section: str, item_id: int) -> HttpResponse:
    cv = _owned_cv(request, pk)
    spec = _section_or_404(section)
    item = get_object_or_404(spec.model, pk=item_id, cv=cv)
    item.delete()
    record_user_activity(
        request.user, UserActivity.Event.SECTION_DELETED, cv=cv
    )
    messages.success(request, f"{spec.title} entry removed.")

    if is_htmx(request):
        return _section_response(
            request, cv, spec, builder_mode=request.GET.get("builder") == "1"
        )
    return redirect(f"{cv.get_absolute_url()}#section-{spec.slug}")


# ---------------------------------------------------------------------------
# Delete / duplicate the whole document
# ---------------------------------------------------------------------------


@login_required
@require_http_methods(["GET", "POST"])
def cv_delete(request: HttpRequest, pk: int) -> HttpResponse:
    cv = get_object_or_404(cv_queryset(request.user), pk=pk)

    if request.method == "POST":
        title = cv.title
        owner = request.user
        cv.delete()
        record_user_activity(owner, UserActivity.Event.CV_DELETED)
        messages.success(request, f"“{title}” has been deleted.")
        if is_htmx(request):
            return htmx_redirect(reverse("cvs:list"))
        return redirect("cvs:list")

    return render(request, "cvs/confirm_delete.html", {"cv": cv})


@login_required
@require_POST
def cv_duplicate(request: HttpRequest, pk: int) -> HttpResponse:
    original = get_object_or_404(cv_queryset(request.user), pk=pk)

    if cv_queryset(request.user).count() >= _max_cvs():
        messages.warning(
            request,
            f"You have reached the limit of {_max_cvs()} CVs. Delete one before duplicating.",
        )
        if is_htmx(request):
            return htmx_redirect(reverse("cvs:list"))
        return redirect("cvs:list")

    copy = duplicate_cv(original)
    record_user_activity(
        request.user, UserActivity.Event.CV_DUPLICATED, cv=copy
    )
    messages.success(request, f"“{copy.title}” was created from “{original.title}”.")

    if is_htmx(request):
        return htmx_redirect(reverse("cvs:list"))
    return redirect("cvs:list")


# ---------------------------------------------------------------------------
# Separate cover-letter library and documents
# ---------------------------------------------------------------------------


def _owned_cover_letter(request: HttpRequest, pk: int) -> CoverLetter:
    return get_object_or_404(
        CoverLetter.objects.select_related("cv", "owner").filter(owner=request.user),
        pk=pk,
    )


def _cover_letter_context(letter: CoverLetter, form: CoverLetterForm) -> dict:
    config = AISettings.load()
    word_count = sum(
        len(str(form[name].value() or "").split())
        for name in ("motivation", "skills_evidence", "employer_fit")
    )
    can_generate = (
        letter.cv_id is not None
        and bool(letter.vacancy_text.strip())
        and has_premium_access(letter.owner)
        and letter.owner.ai_mode
        and letter.owner.ai_data_sharing_consent_at is not None
        and config.is_configured
    )
    can_proofread = (
        has_premium_access(letter.owner)
        and letter.owner.ai_mode
        and letter.owner.ai_data_sharing_consent_at is not None
        and config.is_configured
    )
    return {
        "letter": letter,
        "form": form,
        "can_generate": can_generate,
        "can_proofread": can_proofread,
        "word_count": word_count,
    }


@login_required
def cover_letter_list(request: HttpRequest) -> HttpResponse:
    letters = CoverLetter.objects.filter(owner=request.user).select_related("cv")
    query = (request.GET.get("q") or "").strip()
    if query:
        letters = letters.filter(
            Q(title__icontains=query)
            | Q(application_name__icontains=query)
            | Q(employer__icontains=query)
            | Q(position__icontains=query)
            | Q(subject__icontains=query)
        )
    total = letters.count()
    page_obj = Paginator(letters, PAGE_SIZE).get_page(request.GET.get("page"))
    application_names = {
        letter.application_name
        for letter in page_obj.object_list
        if letter.application_name
    }
    version_counts = {
        row["application_name"]: row["total"]
        for row in CoverLetter.objects.filter(
            owner=request.user, application_name__in=application_names
        )
        .values("application_name")
        .annotate(total=Count("pk"))
    }
    for letter in page_obj.object_list:
        letter.version_count = version_counts.get(letter.application_name, 1)
    return render(
        request,
        "cvs/cover_letter_list.html",
        {
            "letters": page_obj.object_list,
            "page_obj": page_obj,
            "total": total,
            "q": query,
            "version_counts": version_counts,
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def cover_letter_new(request: HttpRequest) -> HttpResponse:
    initial = {}
    if request.method == "GET":
        cv_id = request.GET.get("cv")
        valid_cv_id = None
        if cv_id and cv_id.isascii() and cv_id.isdecimal() and len(cv_id) <= 19:
            candidate_cv_id = int(cv_id)
            if 0 < candidate_cv_id <= 9_223_372_036_854_775_807:
                valid_cv_id = candidate_cv_id
        linked_cv = (
            CV.objects.filter(owner=request.user, pk=valid_cv_id).first()
            if valid_cv_id
            else None
        )
        if linked_cv:
            initial.update(cv=linked_cv, language=linked_cv.language)

    if request.method == "POST":
        form = CoverLetterForm(request.POST, user=request.user)
        if form.is_valid():
            letter = form.save(commit=False)
            letter.owner = request.user
            letter.keywords = extract_job_keywords(letter.vacancy_text)
            letter.save()
            messages.success(request, "Your cover-letter draft has been saved.")
            return redirect("cvs:cover_letter_edit", pk=letter.pk)
    else:
        form = CoverLetterForm(user=request.user, initial=initial)
    return render(
        request,
        "cvs/cover_letter_edit.html",
        _cover_letter_context(CoverLetter(owner=request.user), form),
    )


@login_required
@require_http_methods(["GET", "POST"])
def cover_letter_edit(request: HttpRequest, pk: int) -> HttpResponse:
    letter = _owned_cover_letter(request, pk)
    if request.method == "POST":
        form = CoverLetterForm(request.POST, instance=letter, user=request.user)
        if form.is_valid():
            letter = form.save(commit=False)
            letter.keywords = extract_job_keywords(letter.vacancy_text)
            letter.save()
            messages.success(request, "Your cover letter has been saved.")
            return redirect("cvs:cover_letter_edit", pk=letter.pk)
    else:
        form = CoverLetterForm(instance=letter, user=request.user)
    return render(
        request,
        "cvs/cover_letter_edit.html",
        _cover_letter_context(letter, form),
    )


@login_required
@require_POST
def cover_letter_generate(request: HttpRequest, pk: int) -> HttpResponse:
    letter = _owned_cover_letter(request, pk)
    if not has_premium_access(request.user):
        messages.error(request, "AI cover-letter drafting requires an active Premium subscription.")
        return redirect("cvs:cover_letter_edit", pk=letter.pk)
    if not request.user.ai_mode or not request.user.ai_data_sharing_consent_at:
        messages.error(
            request,
            (
                "Enable AI mode and accept its data-sharing notice in your CV "
                "builder before generating a letter."
            ),
        )
        return redirect("cvs:cover_letter_edit", pk=letter.pk)
    if not letter.cv_id:
        messages.error(request, "Link a CV to this letter before requesting an AI draft.")
        return redirect("cvs:cover_letter_edit", pk=letter.pk)
    if not letter.vacancy_text.strip():
        messages.error(request, "Add vacancy text before requesting a tailored draft.")
        return redirect("cvs:cover_letter_edit", pk=letter.pk)
    if len(letter.vacancy_text) > MAX_JOB_DESCRIPTION_LENGTH:
        messages.error(
            request,
            f"Keep the vacancy text to {MAX_JOB_DESCRIPTION_LENGTH} characters or fewer.",
        )
        return redirect("cvs:cover_letter_edit", pk=letter.pk)

    config = AISettings.load()
    if not config.is_configured:
        messages.error(request, "AI assistance is not configured right now.")
        return redirect("cvs:cover_letter_edit", pk=letter.pk)
    cv = get_object_or_404(CV.objects.filter(owner=request.user), pk=letter.cv_id)
    try:
        sections = generate_cover_letter_sections(
            cv,
            config,
            job_description=letter.vacancy_text,
            employer=letter.employer,
            position=letter.position,
            language=letter.language,
        )
    except AIQuotaExhausted:
        request.user.ai_mode = False
        request.user.save(update_fields=("ai_mode",))
        messages.warning(
            request,
            (
                "The AI provider quota is exhausted. You have been switched to "
                "manual mode; your saved letter was not changed."
            ),
        )
        return redirect("cvs:cover_letter_edit", pk=letter.pk)
    except AIRateLimited:
        messages.warning(
            request,
            (
                "The AI provider is rate-limiting this request. Your saved "
                "letter was not changed; try again shortly."
            ),
        )
        return redirect("cvs:cover_letter_edit", pk=letter.pk)
    except AIServiceError as error:
        messages.error(request, f"{error} Your saved letter was not changed.")
        return redirect("cvs:cover_letter_edit", pk=letter.pk)

    letter.motivation = sections["motivation"]
    letter.skills_evidence = sections["skills_evidence"]
    letter.employer_fit = sections["employer_fit"]
    letter.status = CoverLetter.Status.DRAFT
    letter.save(
        update_fields=(
            "motivation",
            "skills_evidence",
            "employer_fit",
            "status",
            "updated_at",
        )
    )
    messages.success(
        request,
        "AI draft saved. Review every claim and edit the sections before sending.",
    )
    return redirect("cvs:cover_letter_edit", pk=letter.pk)


@login_required
@require_POST
def cover_letter_proofread(request: HttpRequest, pk: int) -> JsonResponse:
    letter = _owned_cover_letter(request, pk)
    if not has_premium_access(request.user):
        return JsonResponse(
            {"error": "AI proofreading requires an active Premium subscription."},
            status=403,
        )
    if not request.user.ai_mode or not request.user.ai_data_sharing_consent_at:
        return JsonResponse(
            {
                "error": (
                    "Enable AI mode and accept its data-sharing notice in your CV "
                    "builder before requesting proofreading."
                )
            },
            status=403,
        )

    section_limits = {
        "motivation": 2000,
        "skills_evidence": 3000,
        "employer_fit": 2000,
    }
    sections = {
        name: request.POST.get(name, "")
        for name in section_limits
    }
    if any(len(sections[name]) > limit for name, limit in section_limits.items()):
        return JsonResponse(
            {"error": "A cover-letter section exceeds the editor limit."},
            status=400,
        )

    config = AISettings.load()
    if not config.is_configured:
        return JsonResponse(
            {"error": "AI proofreading is not configured right now."},
            status=503,
        )

    try:
        suggestions = proofread_cover_letter_sections(
            config,
            sections=sections,
            language=letter.language,
        )
    except AIQuotaExhausted:
        return JsonResponse(
            {"error": "The AI provider quota is exhausted. Try again later."},
            status=429,
        )
    except AIRateLimited:
        return JsonResponse(
            {"error": "The AI provider is rate-limiting this request. Try again shortly."},
            status=429,
        )
    except AIServiceError as error:
        return JsonResponse({"error": str(error)}, status=502)

    return JsonResponse({"suggestions": suggestions})


@login_required
@require_POST
def cover_letter_duplicate(request: HttpRequest, pk: int) -> HttpResponse:
    original = _owned_cover_letter(request, pk)
    if not original.application_name:
        original.application_name = original.title
        original.save(update_fields=("application_name", "updated_at"))
    application_name = original.application_name
    version = (
        CoverLetter.objects.filter(
            owner=request.user, application_name=application_name
        ).count()
        + 1
    )
    duplicate_fields = {
        field.name: getattr(original, field.name)
        for field in CoverLetter._meta.concrete_fields
        if field.name
        not in {
            "id",
            "owner",
            "created_at",
            "updated_at",
            "title",
            "status",
            "application_name",
        }
    }
    letter = CoverLetter.objects.create(
        owner=request.user,
        title=f"{original.title[:95]} (version {version})",
        application_name=application_name,
        status=CoverLetter.Status.DRAFT,
        **duplicate_fields,
    )
    messages.success(request, f"Version {version} was created as a separate draft.")
    return redirect("cvs:cover_letter_edit", pk=letter.pk)


@login_required
@require_POST
def cover_letter_delete(request: HttpRequest, pk: int) -> HttpResponse:
    letter = _owned_cover_letter(request, pk)
    title = letter.title
    letter.delete()
    messages.success(request, f"“{title}” was deleted.")
    return redirect("cvs:cover_letter_list")


@login_required
@require_GET
def cover_letter_print(request: HttpRequest, pk: int) -> HttpResponse:
    letter = _owned_cover_letter(request, pk)
    document_context = _cover_letter_document_context(request, letter)
    pdf_available = _weasyprint_components() is not None
    pdf_page_count = (
        _pdf_page_count(
            request,
            "cvs/cover_letter_print.html",
            {
                **document_context,
                "pdf_available": False,
                "pdf_mode": True,
            },
        )
        if pdf_available
        else None
    )
    return render(
        request,
        "cvs/cover_letter_print.html",
        {
            **document_context,
            "pdf_available": pdf_available,
            "pdf_page_count": pdf_page_count,
        },
    )


def _cover_letter_document_context(
    request: HttpRequest, letter: CoverLetter
) -> dict[str, object]:
    return {
        "letter": letter,
        "sender_name": (
            letter.cv.display_name
            if letter.cv_id
            else request.user.get_full_name() or request.user.email
        ),
        "sender_email": letter.cv.contact_email if letter.cv_id else request.user.email,
        "sender_phone": (
            letter.cv.contact_phone
            if letter.cv_id
            else getattr(request.user, "phone", "")
        ),
    }


@login_required
@require_GET
def cover_letter_pdf(request: HttpRequest, pk: int) -> HttpResponse:
    letter = _owned_cover_letter(request, pk)
    return _pdf_response(
        request,
        "cvs/cover_letter_print.html",
        {
            **_cover_letter_document_context(request, letter),
            "pdf_available": False,
            "pdf_mode": True,
        },
        slugify(letter.title) or f"cover-letter-{letter.pk}",
    )
