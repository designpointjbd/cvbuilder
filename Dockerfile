# Production image: Django + Gunicorn + WeasyPrint system libraries.
#
# Use this where PDF rendering is needed (Vercel's Python runtime does not ship
# Pango/Cairo). The image is otherwise identical to the Vercel deployment.

FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DJANGO_SETTINGS_MODULE=config.settings.prod

WORKDIR /app

# WeasyPrint needs Pango/Cairo; psycopg[binary] needs libpq at runtime.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libpq5 \
        libpango-1.0-0 \
        libpangoft2-1.0-0 \
        libcairo2 \
        libgdk-pixbuf-2.0-0 \
        libffi8 \
        shared-mime-info \
        fonts-dejavu-core \
        curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt requirements-pdf.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-pdf.txt "gunicorn>=23"

COPY . .

# Collect static files with dev settings so the build does not need secrets.
RUN DJANGO_SETTINGS_MODULE=config.settings.dev \
    DJANGO_SECRET_KEY=build-only-key \
    python manage.py collectstatic --noinput

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/healthz || exit 1

CMD ["gunicorn", "config.wsgi:application", \
     "--bind", "0.0.0.0:8000", \
     "--workers", "3", \
     "--threads", "4", \
     "--timeout", "120", \
     "--access-logfile", "-", \
     "--error-logfile", "-"]
