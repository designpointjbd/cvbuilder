from __future__ import annotations

from datetime import timedelta

from django.utils import timezone

from .models import UserActivity

EDIT_EVENTS = {
    UserActivity.Event.CV_UPDATED,
    UserActivity.Event.SECTION_ADDED,
    UserActivity.Event.SECTION_UPDATED,
    UserActivity.Event.SECTION_DELETED,
}


def record_user_activity(user, event: str, *, cv=None) -> UserActivity | None:
    if not getattr(user, "is_authenticated", False):
        return None

    if event in EDIT_EVENTS:
        recent_event = UserActivity.objects.filter(
            user=user,
            cv=cv,
            event=event,
            created_at__gte=timezone.now() - timedelta(minutes=5),
        ).exists()
        if recent_event:
            return None

    return UserActivity.objects.create(user=user, cv=cv, event=event)
