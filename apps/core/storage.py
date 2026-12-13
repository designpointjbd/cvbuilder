"""Cloudinary-backed Django storage.

Only the operations the app needs are implemented (save/url/delete/exists/size),
which keeps us free of third-party storage packages that lag behind Django
releases. Files are uploaded with a UUID public id so names never collide.
"""

from __future__ import annotations

import io
import logging
from pathlib import PurePosixPath
from urllib.parse import urlparse
from uuid import uuid4

import cloudinary
import cloudinary.api
import cloudinary.uploader
import cloudinary.utils
from django.conf import settings
from django.core.files import File
from django.core.files.storage import Storage
from django.utils.deconstruct import deconstructible

logger = logging.getLogger(__name__)

_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "gif", "webp", "avif", "svg", "bmp", "tiff"}
_VIDEO_EXTENSIONS = {"mp4", "webm", "mov", "avi", "mkv"}
_RAW_EXTENSIONS = {"pdf", "doc", "docx", "odt", "rtf", "txt", "csv", "xls", "xlsx", "zip"}


@deconstructible
class CloudinaryStorage(Storage):
    """Store media on Cloudinary, using the Django 4.2+ STORAGES API."""

    def __init__(self, folder: str | None = None) -> None:
        self.folder = (folder or getattr(settings, "CLOUDINARY_UPLOAD_FOLDER", "cvbuilder")).strip("/")

    # ------------------------------------------------------------------
    # Cloudinary bootstrap
    # ------------------------------------------------------------------
    @staticmethod
    def _configure() -> None:
        if getattr(cloudinary.config(), "cloud_name", None):
            return
        cloudinary.config(
            cloud_name=getattr(settings, "CLOUDINARY_CLOUD_NAME", "") or None,
            api_key=getattr(settings, "CLOUDINARY_API_KEY", "") or None,
            api_secret=getattr(settings, "CLOUDINARY_API_SECRET", "") or None,
            secure=True,
        )

    # ------------------------------------------------------------------
    # Naming helpers
    # ------------------------------------------------------------------
    @staticmethod
    def split_name(name: str) -> tuple[str, str]:
        """Split ``folder/uuid.jpg`` into ``("folder/uuid", "jpg")``."""
        path = PurePosixPath(str(name).replace("\\", "/"))
        ext = path.suffix.lstrip(".").lower()
        return str(path.with_suffix("")), ext

    @staticmethod
    def resource_type_for(ext: str) -> str:
        if ext in _VIDEO_EXTENSIONS:
            return "video"
        if ext in _RAW_EXTENSIONS or ext not in _IMAGE_EXTENSIONS:
            return "raw"
        return "image"

    # ------------------------------------------------------------------
    # Storage API
    # ------------------------------------------------------------------
    def _save(self, name: str, content) -> str:
        self._configure()
        stem, ext = self.split_name(name)
        directory = str(PurePosixPath(stem).parent)
        if directory in (".", ""):
            directory = ""
        public_id = "/".join(part for part in (self.folder, directory, PurePosixPath(stem).name) if part)

        content.seek(0)
        result = cloudinary.uploader.upload(
            content,
            public_id=public_id,
            resource_type=self.resource_type_for(ext),
            unique_filename=False,
            overwrite=False,
            use_filename=False,
            invalidate=True,
        )
        stored = result["public_id"]
        stored_ext = result.get("format") or ext
        return f"{stored}.{stored_ext}" if stored_ext else stored

    def get_available_name(self, name: str, max_length: int | None = None) -> str:
        # Always store under a random name, avoiding an extra API round-trip.
        path = PurePosixPath(str(name).replace("\\", "/"))
        candidate = str(path.with_name(f"{uuid4().hex}{path.suffix.lower()}"))
        if max_length and len(candidate) > max_length:
            suffix_len = len(path.suffix)
            candidate = f"{uuid4().hex[: max(8, max_length - suffix_len)]}{path.suffix.lower()}"
        return candidate

    def url(self, name: str) -> str:
        if not name:
            return ""
        if str(name).startswith(("http://", "https://")):
            return str(name)
        self._configure()
        stem, ext = self.split_name(name)
        url, _ = cloudinary.utils.cloudinary_url(
            stem,
            resource_type=self.resource_type_for(ext),
            type="upload",
            secure=True,
            format=ext or None,
        )
        return url

    def delete(self, name: str) -> None:
        if not name:
            return
        self._configure()
        stem, ext = self.split_name(name)
        try:
            cloudinary.uploader.destroy(
                stem,
                resource_type=self.resource_type_for(ext),
                invalidate=True,
            )
        except Exception:  # pragma: no cover - best effort cleanup
            logger.warning("Could not delete Cloudinary asset %s", name, exc_info=True)

    def exists(self, name: str) -> bool:
        self._configure()
        stem, ext = self.split_name(name)
        try:
            cloudinary.api.resource(stem, resource_type=self.resource_type_for(ext))
            return True
        except Exception:
            return False

    def size(self, name: str) -> int:
        import urllib.request

        try:
            request = urllib.request.Request(self.url(name), method="HEAD")
            with urllib.request.urlopen(request, timeout=10) as response:
                return int(response.headers.get("Content-Length", 0))
        except Exception:
            return 0

    def open(self, name: str, mode: str = "rb") -> File:
        import urllib.request

        with urllib.request.urlopen(self.url(name), timeout=20) as response:
            return File(io.BytesIO(response.read()), name=name)

    def path(self, name: str):
        raise NotImplementedError("Cloudinary storage does not expose local paths.")

    # ------------------------------------------------------------------
    # Small utilities used by tests and templates
    # ------------------------------------------------------------------
    @staticmethod
    def is_cloudinary_url(value: str) -> bool:
        host = urlparse(str(value)).hostname or ""
        return host.endswith("cloudinary.com")
