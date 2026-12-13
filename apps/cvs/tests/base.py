"""Shared fixtures for the CV test suite."""

from __future__ import annotations

from django.contrib.auth import get_user_model

from apps.cvs.models import CV

User = get_user_model()

PASSWORD = "S3curePass!2026"


class CVTestMixin:
    def create_user(self, email: str = "owner@example.com", **overrides):
        data = {"email": email, "password": PASSWORD}
        data.update(overrides)
        return User.objects.create_user(**data)

    def create_cv(self, owner=None, **overrides):
        data = {"owner": owner or self.create_user(), "title": "My CV"}
        data.update(overrides)
        return CV.objects.create(**data)

    def htmx_headers(self) -> dict:
        return {"HTTP_HX_REQUEST": "true"}
