from django.utils import timezone

from .models import Subscription


def has_premium_access(user) -> bool:
    if not getattr(user, "is_authenticated", False):
        return False
    return Subscription.objects.filter(
        user=user,
        plan__isnull=False,
        status__in=(Subscription.Status.ACTIVE, Subscription.Status.TRIALING),
        current_period_end__gt=timezone.now(),
    ).exists()
