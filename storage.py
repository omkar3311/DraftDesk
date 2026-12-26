import copy
import json
import threading
from pathlib import Path
from urllib.parse import urlparse

from supabase import create_client

from config import (
    SUPABASE_BUCKET,
    SUPABASE_IMAGE_FOLDER,
    SUPABASE_KEY,
    SUPABASE_TABLE,
    SUPABASE_URL,
)

_client_lock = threading.Lock()
_supabase_client = None


def is_supabase_enabled() -> bool:
    """Return True when Supabase URL and key are configured."""
    return bool(SUPABASE_URL and SUPABASE_KEY)


def get_supabase_client():
    """Return a lazily initialized thread-safe Supabase client, or None if unconfigured."""
    global _supabase_client
    if not is_supabase_enabled():
        return None
    if _supabase_client is None:
        with _client_lock:
            if _supabase_client is None:
                _supabase_client = create_client(SUPABASE_URL, SUPABASE_KEY)
    return _supabase_client


def _load_local_json(local_path: Path | None, default):
    if not local_path or not local_path.exists():
        return copy.deepcopy(default)
    try:
        with open(local_path, "r", encoding="utf-8") as file:
            data = json.load(file)
            return data if isinstance(data, type(default)) else copy.deepcopy(default)
    except (json.JSONDecodeError, OSError):
        return copy.deepcopy(default)


def _save_local_json(local_path: Path | None, data) -> None:
    if not local_path:
        return
    local_path.parent.mkdir(parents=True, exist_ok=True)
    with open(local_path, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=2, ensure_ascii=False)


def load_store(key: str, default, local_path: Path | None = None):
    """Load a JSON document by key from Supabase `news_fetcher`, or local JSON fallback."""
    client = get_supabase_client()
    if client is None:
        return _load_local_json(local_path, default)

    response = (
        client.table(SUPABASE_TABLE)
        .select("data")
        .eq("key", key)
        .limit(1)
        .execute()
    )
    rows = response.data or []
    if not rows:
        return copy.deepcopy(default)

    value = rows[0].get("data")
    if value is None or not isinstance(value, type(default)):
        return copy.deepcopy(default)
    return value


def save_store(key: str, data, local_path: Path | None = None) -> None:
    """Upsert a JSON document by key in Supabase `news_fetcher`, or save locally if disabled."""
    client = get_supabase_client()
    if client is None:
        _save_local_json(local_path, data)
        return

    (
        client.table(SUPABASE_TABLE)
        .upsert({"key": key, "data": data}, on_conflict="key")
        .execute()
    )


def build_image_object_path(filename: str) -> str:
    """Build object key inside the storage bucket, e.g. `news_fetcher/<slug>.png`."""
    clean_name = Path(filename).name
    return f"{SUPABASE_IMAGE_FOLDER}/{clean_name}"


def build_preview_object_path(filename: str) -> str:
    """Build object key for temporary AI previews inside Supabase Storage."""
    clean_name = Path(filename).name
    return f"{SUPABASE_IMAGE_FOLDER}/previews/{clean_name}"


def upload_image_bytes(
    filename: str,
    image_bytes: bytes,
    content_type: str = "image/png",
) -> str:
    """Upload committed image bytes to `filestore/news_fetcher/<filename>` and return its public URL."""
    client = get_supabase_client()
    if client is None:
        raise RuntimeError("Supabase is not configured for image upload.")

    path = build_image_object_path(filename)
    bucket = client.storage.from_(SUPABASE_BUCKET)
    bucket.upload(
        path,
        image_bytes,
        {"content-type": content_type, "cache-control": "0", "upsert": "true"},
    )
    return str(bucket.get_public_url(path)).rstrip("?")


def upload_preview_bytes(
    filename: str,
    image_bytes: bytes,
    content_type: str = "image/png",
) -> str:
    """Upload temporary preview image bytes to Supabase Storage and return its public URL."""
    client = get_supabase_client()
    if client is None:
        raise RuntimeError("Supabase is not configured for preview image upload.")

    path = build_preview_object_path(filename)
    bucket = client.storage.from_(SUPABASE_BUCKET)
    bucket.upload(
        path,
        image_bytes,
        {"content-type": content_type, "cache-control": "0", "upsert": "true"},
    )
    return str(bucket.get_public_url(path)).rstrip("?")


def get_preview_public_url(filename: str) -> str:
    """Return the public URL for a temporary preview image in Supabase Storage."""
    client = get_supabase_client()
    if client is None:
        return ""
    path = build_preview_object_path(filename)
    return str(client.storage.from_(SUPABASE_BUCKET).get_public_url(path)).rstrip("?")


def download_preview_bytes(filename: str) -> bytes | None:
    """Download temporary preview image bytes from Supabase Storage, or None if missing."""
    client = get_supabase_client()
    if client is None:
        return None
    path = build_preview_object_path(filename)
    try:
        data = client.storage.from_(SUPABASE_BUCKET).download(path)
        return bytes(data) if data else None
    except Exception:
        return None


def delete_preview_object(filename: str) -> bool:
    """Delete a temporary preview image from Supabase Storage."""
    client = get_supabase_client()
    if client is None:
        return False
    path = build_preview_object_path(filename)
    try:
        client.storage.from_(SUPABASE_BUCKET).remove([path])
        return True
    except Exception:
        return False


def is_remote_url(value: str) -> bool:
    """Return True if value looks like an HTTP(S) URL."""
    return isinstance(value, str) and value.strip().startswith(("http://", "https://"))


def extract_image_filename(image_value: str) -> str:
    """Extract the image filename from a public URL or local filesystem path."""
    if not image_value or not isinstance(image_value, str):
        return ""
    raw = image_value.strip()
    if is_remote_url(raw):
        return Path(urlparse(raw).path).name
    return Path(raw).name
