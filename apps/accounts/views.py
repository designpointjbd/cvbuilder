from __future__ import annotations

from django.contrib import messages
from django.contrib.auth import login as auth_login
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.decorators import method_decorator
from django.views.decorators.http import require_POST
from django.views.decorators.cache import never_cache
from django.views.generic import FormView, UpdateView

from apps.core.activity import record_user_activity
from apps.core.htmx import htmx_redirect, is_htmx
from apps.core.models import SiteSettings
from apps.cvs.services import dashboard_context

from . import throttle
from .forms import (
    LoginForm,
    MasterProfileForm,
    ProfileForm,
    ProfileAdditionalEntryForm,
    ProfileCertificationForm,
    ProfileEducationForm,
    ProfileLanguageForm,
    ProfileProjectForm,
    ProfileSkillForm,
    ProfileWorkExperienceForm,
    SignUpForm,
    StyledPasswordChangeForm,
    StyledPasswordResetForm,
    StyledSetPasswordForm,
)
from .models import (
    MasterProfile,
    ProfileAdditionalEntry,
    ProfileCertification,
    ProfileEducation,
    ProfileLanguage,
    ProfileProject,
    ProfileSkill,
    ProfileWorkExperience,
    User,
)


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------
class SignUpView(FormView):
    form_class = SignUpForm
    success_url = reverse_lazy("accounts:dashboard")

    @method_decorator(never_cache)
    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect("accounts:dashboard")
        if not SiteSettings.load().registration_open:
            messages.info(request, "New registrations are currently closed. Please check back soon.")
            return redirect("accounts:login")
        return super().dispatch(request, *args, **kwargs)

    def get_template_names(self):
        if is_htmx(self.request):
            return ["accounts/partials/signup_form.html"]
        return ["accounts/signup.html"]

    def form_valid(self, form):
        user = form.save()
        record_user_activity(user, "signup")
        auth_login(self.request, user, backend="django.contrib.auth.backends.ModelBackend")
        messages.success(
            self.request,
            f"Welcome, {user.first_name or user.email}! Your account is ready.",
        )
        if is_htmx(self.request):
            return htmx_redirect(self.get_success_url())
        return HttpResponseRedirect(self.get_success_url())

    def form_invalid(self, form):
        response = self.render_to_response(self.get_context_data(form=form))
        # HTMX swaps on 2xx only; 200 keeps validation errors visible without JS reloads.
        response.status_code = 200
        return response


# ---------------------------------------------------------------------------
# Login / logout
# ---------------------------------------------------------------------------
class LoginView(auth_views.LoginView):
    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def get_template_names(self):
        if is_htmx(self.request):
            return ["accounts/partials/login_form.html"]
        return ["accounts/login.html"]

    def dispatch(self, request, *args, **kwargs):
        if request.method == "POST" and throttle.is_locked(request):
            form = self.get_form()
            context = self.get_context_data(form=form, locked_out=True)
            response = self.render_to_response(context)
            response["Retry-After"] = str(throttle.retry_after(request))
            return response
        return super().dispatch(request, *args, **kwargs)

    def form_invalid(self, form):
        throttle.register_failure(self.request)
        context = self.get_context_data(form=form, locked_out=throttle.is_locked(self.request))
        response = self.render_to_response(context)
        response.status_code = 200
        return response

    def form_valid(self, form):
        throttle.reset(self.request)
        response = super().form_valid(form)
        user = form.get_user()
        record_user_activity(user, "login")
        messages.success(self.request, f"Welcome back, {user.first_name or user.email}!")
        if is_htmx(self.request):
            return htmx_redirect(self.get_success_url())
        return response


# ---------------------------------------------------------------------------
# Dashboard & profile
# ---------------------------------------------------------------------------
@login_required
def dashboard(request):
    user = request.user
    context = {
        "profile_completion": user.profile_completion,
        "missing_fields": user.missing_profile_fields[:3],
        **dashboard_context(user),
    }
    return render(request, "accounts/dashboard.html", context)


class ProfileView(LoginRequiredMixin, UpdateView):
    model = User
    form_class = ProfileForm
    template_name = "accounts/profile.html"
    success_url = reverse_lazy("accounts:profile")

    def get_object(self, queryset=None):
        return self.request.user

    def get_template_names(self):
        if is_htmx(self.request):
            return ["accounts/partials/profile_form.html"]
        return ["accounts/profile.html"]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["profile_completion"] = self.request.user.profile_completion
        context["missing_fields"] = self.request.user.missing_profile_fields
        return context

    def form_valid(self, form):
        messages.success(self.request, "Your profile has been updated.")
        response = super().form_valid(form)
        if is_htmx(self.request):
            return htmx_redirect(self.get_success_url())
        return response


MASTER_PROFILE_SECTIONS = {
    "work": (ProfileWorkExperience, ProfileWorkExperienceForm, "Work experience"),
    "education": (ProfileEducation, ProfileEducationForm, "Education"),
    "skills": (ProfileSkill, ProfileSkillForm, "Skills"),
    "languages": (ProfileLanguage, ProfileLanguageForm, "Languages"),
    "projects": (ProfileProject, ProfileProjectForm, "Projects"),
    "certifications": (ProfileCertification, ProfileCertificationForm, "Certifications"),
    "additional": (
        ProfileAdditionalEntry,
        ProfileAdditionalEntryForm,
        "Publications, conferences, courses & more",
    ),
}


@login_required
@require_POST
def sync_master_profile(request):
    """Copy reusable profile data into CVs that do not yet contain that section."""
    from apps.cvs.models import CV
    from apps.cvs.services import sync_profile_to_cv

    profile = MasterProfile.objects.filter(user=request.user).first()
    if profile is None:
        messages.warning(request, "Create your master profile before importing it.")
        return redirect("accounts:master_profile")

    cv_id = (request.POST.get("cv") or "").strip()
    if cv_id:
        cv = get_object_or_404(CV, pk=cv_id, owner=request.user)
        sync_profile_to_cv(profile, cv)
        messages.success(request, f'Master profile imported into “{cv.title}”.')
    else:
        cvs = CV.objects.filter(owner=request.user)
        count = 0
        for cv in cvs:
            sync_profile_to_cv(profile, cv)
            count += 1
        if count:
            messages.success(
                request,
                f"Master profile imported into {count} CV{'' if count == 1 else 's'}.",
            )
        else:
            messages.info(request, "Create a CV before importing your master profile.")
    return redirect("accounts:master_profile")


@login_required
def master_profile(request):
    profile, _ = MasterProfile.objects.get_or_create(user=request.user)
    profile_form = MasterProfileForm(
        request.POST if request.POST.get("action") == "save_profile" else None,
        instance=profile,
    )

    if (
        request.method == "POST"
        and request.POST.get("action") == "save_profile"
        and profile_form.is_valid()
    ):
        profile_form.save()
        messages.success(request, "Master profile saved.")
        return redirect("accounts:master_profile")

    entry_form = None
    section = (request.POST.get("section") or request.GET.get("section") or "").strip()
    if request.method == "POST" and section:
        spec = MASTER_PROFILE_SECTIONS.get(section)
        if spec is not None:
            model, form_class, _label = spec
            if request.POST.get("action") == "delete":
                item = get_object_or_404(model, pk=request.POST.get("item"), profile=profile)
                item.delete()
                messages.success(request, "Master profile entry removed.")
                return redirect(f"{reverse('accounts:master_profile')}?section={section}")
            entry_form = form_class(request.POST)
            if entry_form.is_valid():
                item = entry_form.save(commit=False)
                item.profile = profile
                item.save()
                messages.success(request, "Master profile entry added.")
                return redirect(f"{reverse('accounts:master_profile')}?section={section}")

    if section not in MASTER_PROFILE_SECTIONS:
        section = "work"
    model, form_class, section_label = MASTER_PROFILE_SECTIONS[section]
    if entry_form is None:
        entry_form = form_class()

    from apps.cvs.models import CV

    context = {
        "profile": profile,
        "profile_form": profile_form,
        "section": section,
        "section_label": section_label,
        "entry_form": entry_form,
        "section_items": model.objects.filter(profile=profile),
        "sections": [
            {
                "slug": slug,
                "label": label,
                "count": section_model.objects.filter(profile=profile).count(),
            }
            for slug, (section_model, _form, label) in MASTER_PROFILE_SECTIONS.items()
        ],
        "user_cvs": CV.objects.filter(owner=request.user).order_by("-updated_at"),
    }
    return render(request, "accounts/master_profile.html", context)


# ---------------------------------------------------------------------------
# Password change
# ---------------------------------------------------------------------------
class PasswordChangeView(LoginRequiredMixin, auth_views.PasswordChangeView):
    template_name = "accounts/password_change.html"
    form_class = StyledPasswordChangeForm
    success_url = reverse_lazy("accounts:profile")

    def get_template_names(self):
        if is_htmx(self.request):
            return ["accounts/partials/password_change_form.html"]
        return ["accounts/password_change.html"]

    def form_valid(self, form):
        messages.success(self.request, "Your password has been changed.")
        response = super().form_valid(form)
        if is_htmx(self.request):
            return htmx_redirect(self.get_success_url())
        return response


# ---------------------------------------------------------------------------
# Password reset
# ---------------------------------------------------------------------------
class PasswordResetView(auth_views.PasswordResetView):
    template_name = "accounts/password_reset.html"
    email_template_name = "accounts/emails/password_reset.txt"
    html_email_template_name = "accounts/emails/password_reset.html"
    subject_template_name = "accounts/emails/password_reset_subject.txt"
    form_class = StyledPasswordResetForm
    success_url = reverse_lazy("accounts:password_reset_done")

    def get_template_names(self):
        if is_htmx(self.request):
            return ["accounts/partials/password_reset_form.html"]
        return ["accounts/password_reset.html"]

    def form_valid(self, form):
        site = SiteSettings.load()
        if site.contact_email:
            self.from_email = f"{site.site_name} <{site.contact_email}>"
        self.extra_email_context = {"brand": site}
        response = super().form_valid(form)
        if is_htmx(self.request):
            return render(
                self.request,
                "accounts/partials/password_reset_sent.html",
                {"brand": site, "email": form.cleaned_data.get("email")},
            )
        return response


class PasswordResetConfirmView(auth_views.PasswordResetConfirmView):
    template_name = "accounts/password_reset_confirm.html"
    form_class = StyledSetPasswordForm
    success_url = reverse_lazy("accounts:password_reset_complete")

    def get_template_names(self):
        if is_htmx(self.request) and self.validlink:
            return ["accounts/partials/password_reset_confirm_form.html"]
        return ["accounts/password_reset_confirm.html"]

    def form_invalid(self, form):
        response = self.render_to_response(self.get_context_data(form=form))
        response.status_code = 200
        return response

    def form_valid(self, form):
        response = super().form_valid(form)
        if is_htmx(self.request):
            return htmx_redirect(self.get_success_url())
        return response


# ---------------------------------------------------------------------------
# Small helpers used by templates through context
# ---------------------------------------------------------------------------
def login_help_url() -> str:
    return reverse("accounts:password_reset")
