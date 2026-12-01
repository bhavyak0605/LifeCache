"""Private media storage abstraction (local filesystem & Supabase Storage)."""

from pathlib import Path
import logging

from app.config import get_settings

logger = logging.getLogger("lifecache.storage")


class StorageService:
    """Stores, retrieves, and deletes private memory media files."""

    def __init__(self):
        self.settings = get_settings()
        self._supabase = None

    def _get_supabase(self):
        if self._supabase is None and self.settings.USE_SUPABASE:
            from supabase import create_client

            key = self.settings.SUPABASE_SERVICE_ROLE_KEY or self.settings.SUPABASE_ANON_KEY
            self._supabase = create_client(self.settings.SUPABASE_URL, key)
        return self._supabase

    def _local_path(self, object_key: str) -> Path:
        root = self.settings.upload_path.resolve()
        candidate = (root / object_key).resolve()
        if root != candidate and root not in candidate.parents:
            raise ValueError("Invalid storage object path.")
        return candidate

    def save_bytes(self, user_id: str, memory_id: str, safe_filename: str, content: bytes, mime_type: str) -> str:
        """Persist raw bytes privately and return the storage object key."""
        object_key = f"{user_id}/{memory_id}_{safe_filename}"

        if self.settings.USE_SUPABASE and self.settings.SUPABASE_URL:
            client = self._get_supabase()
            client.storage.from_(self.settings.SUPABASE_STORAGE_BUCKET).upload(
                path=object_key,
                file=content,
                file_options={"content-type": mime_type, "upsert": "true"},
            )
            return object_key

        dest = self._local_path(object_key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(content)
        return object_key

    def read_bytes(self, object_key: str) -> bytes:
        """Read private file bytes from storage."""
        if self.settings.USE_SUPABASE and self.settings.SUPABASE_URL:
            client = self._get_supabase()
            return client.storage.from_(self.settings.SUPABASE_STORAGE_BUCKET).download(object_key)

        path = self._local_path(object_key)
        if not path.exists():
            raise FileNotFoundError(f"Stored media not found: {object_key}")
        return path.read_bytes()

    def get_local_file_path(self, object_key: str) -> Path | None:
        """Return local Path if stored on local disk."""
        if self.settings.USE_SUPABASE and self.settings.SUPABASE_URL:
            return None
        path = self._local_path(object_key)
        return path if path.exists() else None

    def delete_object(self, object_key: str) -> None:
        """Delete stored media safely without failing if already absent."""
        try:
            if self.settings.USE_SUPABASE and self.settings.SUPABASE_URL:
                client = self._get_supabase()
                client.storage.from_(self.settings.SUPABASE_STORAGE_BUCKET).remove([object_key])
                return

            path = self._local_path(object_key)
            if path.exists():
                path.unlink()
        except Exception as exc:
            logger.warning("Failed to delete stored media %s: %s", object_key, exc)
