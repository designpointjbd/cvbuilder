from __future__ import annotations

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpRequest, HttpResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core.htmx import htmx_redirect, is_htmx

from .forms import (
    CVCreateForm,
    CVForm,
    CVSettingsForm,
    CVSummaryForm,
    PersonalDetailsForm,
)
from .models import CV
from .sections import editor_sections, get_section, section_items
from .services import cv_queryset, duplicate_cv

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
    ("extras", "Extras", "Projects, certificates, references"),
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
    }


def _render_editor(
    request: HttpRequest, cv: CV, form: CVForm, personal_form: PersonalDetailsForm
) -> HttpResponse:
    return render(request, "cvs/editor.html", _editor_context(cv, form, personal_form))


def _reset_section_cache(cv: CV) -> None:
    """Drop prefetched section lists so a fresh save/delete shows up."""
    cv._prefetched_objects_cache = {}


def _section_response(request: HttpRequest, cv: CV, spec) -> HttpResponse:
    """Render one section card and ask the page to refresh its preview."""
    _reset_section_cache(cv)
    response = render(
        request,
        "cvs/partials/section.html",
        {"cv": cv, "spec": spec, "items": section_items(cv, spec)},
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

    form = CVCreateForm(request.POST or None)

    if request.method == "POST" and form.is_valid():
        cv = form.save(commit=False)
        cv.owner = request.user
        cv.prefill_from_owner()
        cv.save()
        messages.success(request, f"“{cv.title}” is ready to edit.")
        if is_htmx(request):
            return htmx_redirect(cv.get_absolute_url())
        return redirect(cv)

    context = {"form": form, "count": current, "cv_max": limit}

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
        form = CVForm(request.POST, request.FILES, instance=cv)
        if form.is_valid():
            form.save()
            messages.success(request, "Your changes have been saved.")
            return redirect("cvs:editor", pk=cv.pk)
        messages.error(request, "Please check the highlighted fields.")
        return _render_editor(request, cv, form, PersonalDetailsForm(instance=cv))

    return _render_editor(request, cv, CVForm(instance=cv), PersonalDetailsForm(instance=cv))


@login_required
@require_http_methods(["GET", "POST"])
def personal_details(request: HttpRequest, pk: int) -> HttpResponse:
    cv = _owned_cv(request, pk)

    if request.method == "GET":
        return redirect(f"{cv.get_absolute_url()}#section-personal")

    form = PersonalDetailsForm(request.POST, request.FILES, instance=cv)
    if form.is_valid():
        form.save()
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
    return _render_editor(request, cv, CVForm(instance=cv), form)


# ---------------------------------------------------------------------------
# Live builder (Module 5)
# ---------------------------------------------------------------------------


def _builder_step(value: str | None) -> str:
    value = (value or "").strip()
    return value if value in BUILDER_STEP_SLUGS else "basics"


def _builder_context(cv: CV, active_step: str = "basics") -> dict:
    sections = {section["spec"].slug: section for section in editor_sections(cv)}
    return {
        "cv": cv,
        "active_step": active_step,
        "steps": [
            {"slug": slug, "label": label, "hint": hint, "number": number}
            for number, (slug, label, hint) in enumerate(BUILDER_STEPS, start=1)
        ],
        "sections_by_slug": sections,
        "settings_form": CVSettingsForm(instance=cv),
        "summary_form": CVSummaryForm(instance=cv),
        "personal_form": PersonalDetailsForm(instance=cv),
        "cv_completion": cv.completion,
        "missing_items": cv.missing_items,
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

    form = CVCreateForm(request.POST or None)

    if request.method == "POST" and form.is_valid():
        cv = form.save(commit=False)
        cv.owner = request.user
        cv.prefill_from_owner()
        cv.save()
        messages.success(
            request, f"“{cv.title}” is ready — the builder saves your changes automatically."
        )
        return redirect(f"{reverse('cvs:builder', args=[cv.pk])}?step=personal")

    context = {
        "form": form,
        "count": current,
        "cv_max": limit,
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
def autosave(request: HttpRequest, pk: int) -> HttpResponse:
    """Validate and save one builder scope, returning only the status chip."""
    cv = _owned_cv(request, pk)
    scope = (request.POST.get("scope") or "").strip()
    entry = AUTOSAVE_SCOPES.get(scope)
    if entry is None:
        raise Http404("Unknown autosave scope")

    form_class, step = entry
    form = form_class(request.POST, request.FILES, instance=cv)
    saved = False
    error = ""

    if form.is_valid():
        form.save()
        saved = True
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
    return render(
        request,
        "cvs/partials/section.html",
        {"cv": cv, "spec": spec, "items": section_items(cv, spec)},
    )


@login_required
def cv_preview(request: HttpRequest, pk: int) -> HttpResponse:
    """Server-rendered preview, refreshed after section/personal edits."""
    return render(
        request,
        "cvs/partials/preview.html",
        {"cv": _owned_cv(request, pk)},
    )


@login_required
@require_http_methods(["GET", "POST"])
def section_form(
    request: HttpRequest, pk: int, section: str, item_id: int | None = None
) -> HttpResponse:
    cv = _owned_cv(request, pk)
    spec = _section_or_404(section)
    instance = None

    if item_id is not None:
        instance = get_object_or_404(spec.model, pk=item_id, cv=cv)

    if request.method == "POST":
        form = spec.form(request.POST, request.FILES, instance=instance)
        if form.is_valid():
            item = form.save(commit=False)
            item.cv = cv
            item.save()
            action = "updated" if instance else "added"
            messages.success(request, f"{spec.title} {action}.")
            if is_htmx(request):
                return _section_response(request, cv, spec)
            return redirect(f"{cv.get_absolute_url()}#section-{spec.slug}")
    else:
        form = spec.form(instance=instance)

    context = {
        "cv": cv,
        "spec": spec,
        "items": section_items(cv, spec),
        "form": form,
        "editing": instance,
    }

    if is_htmx(request):
        return render(request, "cvs/partials/section_body.html", context)
    return render(request, "cvs/section_form.html", context)


@login_required
@require_POST
def section_delete(request: HttpRequest, pk: int, section: str, item_id: int) -> HttpResponse:
    cv = _owned_cv(request, pk)
    spec = _section_or_404(section)
    item = get_object_or_404(spec.model, pk=item_id, cv=cv)
    item.delete()
    messages.success(request, f"{spec.title} entry removed.")

    if is_htmx(request):
        return _section_response(request, cv, spec)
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
        cv.delete()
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
    messages.success(request, f"“{copy.title}” was created from “{original.title}”.")

    if is_htmx(request):
        return htmx_redirect(reverse("cvs:list"))
    return redirect("cvs:list")
