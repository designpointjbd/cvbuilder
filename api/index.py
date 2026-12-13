"""Vercel Python entrypoint.

Vercel's Python runtime looks for a WSGI/ASGI callable named ``app`` in
``api/index.py``. Everything else (Django) lives at the repository root.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.prod")

from config.wsgi import application as app  # noqa: E402

__all__ = ["app"]
