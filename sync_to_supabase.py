import json
import os
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

from config import (
    CHAT_HISTORY_JSON_PATH,
    ENV_PATH,
    FILTERS_JSON_PATH,
    IMAGES_DIR,
    NEWS_JSON_PATH,
    OUTPUT_JSON_PATH,
    POST_SCHEDULES_JSON_PATH,
    SCHEDULES_JSON_PATH,
    SUPABASE_BUCKET,
    SUPABASE_IMAGE_FOLDER,
    SUPABASE_TABLE,
)
from storage import (
    extract_image_filename,
    is_supabase_enabled,
    save_store,
    upload_image_bytes,
)


def _read_local_json(path: Path, default):
    if not path.exists():
        return default
    with open(path, "r", encoding="utf-8") as file:
        data = json.load(file)
    return data if isinstance(data, type(default)) else default


def sync_all():
    if not is_supabase_enabled():
        raise RuntimeError("SUPABASE_URL and SUPABASE_KEY must be set in .env before syncing.")

    uploaded_urls = {}
    if IMAGES_DIR.exists():
        for img_path in sorted(IMAGES_DIR.iterdir()):
            if not img_path.is_file():
                continue
            if img_path.name.startswith("preview_"):
                continue
            suffix = img_path.suffix.lower()
            content_type = {
                ".png": "image/png",
                ".jpg": "image/jpeg",
                ".jpeg": "image/jpeg",
                ".webp": "image/webp",
            }.get(suffix)
            if not content_type:
                continue

            public_url = upload_image_bytes(
                img_path.name,
                img_path.read_bytes(),
                content_type=content_type,
            )
            uploaded_urls[img_path.name] = public_url
            print(f"[Storage] Uploaded {SUPABASE_BUCKET}/{SUPABASE_IMAGE_FOLDER}/{img_path.name} -> {public_url}")

    posts = _read_local_json(OUTPUT_JSON_PATH, [])
    synced_posts = []
    for post in posts:
        item = dict(post)
        filename = extract_image_filename(item.get("image_url") or item.get("image_path") or "")
        if filename and filename in uploaded_urls:
            item["image_path"] = uploaded_urls[filename]
            item["image_url"] = uploaded_urls[filename]
        synced_posts.append(item)

    stores = [
        ("news", _read_local_json(NEWS_JSON_PATH, [])),
        ("filters", _read_local_json(FILTERS_JSON_PATH, [])),
        ("schedules", _read_local_json(SCHEDULES_JSON_PATH, [])),
        ("post_schedules", _read_local_json(POST_SCHEDULES_JSON_PATH, [])),
        ("chat_history", _read_local_json(CHAT_HISTORY_JSON_PATH, {})),
        ("linkedin_posts", synced_posts),
    ]

    if ENV_PATH.exists():
        load_dotenv(ENV_PATH, override=True)
    token = os.getenv("LINKEDIN_ACCESS_TOKEN", "").strip()
    if token:
        stores.append(
            (
                "linkedin_auth",
                {
                    "access_token": token,
                    "updated_at": datetime.now().astimezone().isoformat(),
                },
            )
        )

    for key, payload in stores:
        save_store(key, payload)
        summary = f"{len(payload)} item(s)" if isinstance(payload, (list, dict)) else type(payload).__name__
        print(f"[DB] Upserted {SUPABASE_TABLE} key='{key}' ({summary})")


if __name__ == "__main__":
    sync_all()
