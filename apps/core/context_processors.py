from __future__ import annotations

from .models import SiteSettings


def site_settings(request):
    """Expose the editable site configuration to every template as ``brand``.

    The name deliberately avoids ``site``: Django's auth views inject their own
    ``site`` (a RequestSite) into the template context.
    """
    site = getattr(request, "site_settings", None)
    if site is None:
        site = SiteSettings.load()
    return {"brand": site}
