"""Production settings for the Django backend (Vercel / Docker / any WSGI host)."""

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F401,F403
from .base import env, env_bool, env_int

DEBUG = False

if SECRET_KEY == "django-insecure-dev-only-change-me":  # noqa: F405
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY must be set to a unique value in production."
    )

# Keep the configured public deployment hosts available even if the Vercel
# environment variable still contains only local development hosts.
_DEPLOYMENT_HOSTS = (
    "cvbuilder-coral.vercel.app",
    "cvbuilder-frontend.designpointjbd.workers.dev",
)
ALLOWED_HOSTS = list(
    dict.fromkeys([*ALLOWED_HOSTS, *_DEPLOYMENT_HOSTS])  # noqa: F405
)
CSRF_TRUSTED_ORIGINS = list(  # noqa: F405
    dict.fromkeys(
        [
            *CSRF_TRUSTED_ORIGINS,  # noqa: F405
            *(f"https://{host}" for host in _DEPLOYMENT_HOSTS),
        ]
    )
)

# Behind the Cloudflare Worker / Vercel proxy.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = env_bool("DJANGO_USE_X_FORWARDED_HOST", True)

SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", True)
SESSION_COOKIE_SECURE = env_bool("DJANGO_SESSION_COOKIE_SECURE", True)
CSRF_COOKIE_SECURE = env_bool("DJANGO_CSRF_COOKIE_SECURE", True)
SECURE_HSTS_SECONDS = env_int("DJANGO_SECURE_HSTS_SECONDS", 60 * 60 * 24 * 365)
SECURE_HSTS_INCLUDE_SUBDOMAINS = SECURE_HSTS_SECONDS > 0
SECURE_HSTS_PRELOAD = env_bool("DJANGO_SECURE_HSTS_PRELOAD", False)

# Health checks must stay reachable over plain HTTP inside the platform network.
SECURE_REDIRECT_EXEMPT = [r"^healthz$"]

# Serve deployed static files with WhiteNoise as a fallback; the Cloudflare
# Worker normally handles /static/* from the edge.
WHITENOISE_MAX_AGE = 60 * 60
