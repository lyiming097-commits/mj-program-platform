from __future__ import annotations

import hashlib
from datetime import date
from pathlib import Path
from uuid import uuid4

from django.core.files.storage import default_storage


class StorageAdapter:
    """Application boundary for platform-compatible file storage."""

    @staticmethod
    def key_for(uploaded_file):
        suffix = Path(uploaded_file.name or "").suffix.lower()
        return f"dev-management/{date.today():%Y/%m/%d}/{uuid4().hex}{suffix}"

    @staticmethod
    def save(uploaded_file):
        storage_key = default_storage.save(StorageAdapter.key_for(uploaded_file), uploaded_file)
        return storage_key, default_storage.url(storage_key)

    @staticmethod
    def delete(storage_key):
        if storage_key and default_storage.exists(storage_key):
            default_storage.delete(storage_key)

    @staticmethod
    def open(storage_key):
        return default_storage.open(storage_key, "rb")

    @staticmethod
    def checksum(uploaded_file):
        digest = hashlib.sha256()
        for chunk in uploaded_file.chunks():
            digest.update(chunk)
        uploaded_file.seek(0)
        return digest.hexdigest()
