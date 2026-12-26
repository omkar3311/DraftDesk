import json
import re
import threading
import uuid
from datetime import datetime
from pathlib import Path

from langchain_core.tools import tool

from config import IMAGES_DIR, OUTPUT_JSON_PATH, POST_SCHEDULES_JSON_PATH
from storage import (
    delete_preview_object,
    download_preview_bytes,
    extract_image_filename,
    is_supabase_enabled,
    load_store,
    save_store,
    upload_image_bytes,
    upload_preview_bytes,
)

post_schedules_lock = threading.Lock()


def load_posts_file():
    data = load_store("linkedin_posts", [], OUTPUT_JSON_PATH)
    return data if isinstance(data, list) else []


def save_posts_file(posts):
    save_store("linkedin_posts", posts, OUTPUT_JSON_PATH)


def find_post(posts, article_number):
    return next(
        (item for item in posts if item.get("article_number") == article_number),
        None,
    )


def make_image_filename(slug, headline, article_number):
    raw = slug or headline or f"post-{article_number}"
    cleaned = re.sub(r"[^a-z0-9]+", "-", raw.lower()).strip("-")
    if not cleaned:
        cleaned = f"post-{article_number}"
    return f"{cleaned[:80]}.png"


def sanitize_preview_filename(preview_filename: str) -> str:
    name = Path(preview_filename or "").name
    if not name.startswith("preview_") or not name.endswith(".png"):
        return ""
    return name


def safe_preview_path(preview_filename):
    name = sanitize_preview_filename(preview_filename)
    if not name:
        return None
    path = IMAGES_DIR / name
    return path if path.exists() else None


def load_post_schedules():
    data = load_store("post_schedules", [], POST_SCHEDULES_JSON_PATH)
    return data if isinstance(data, list) else []


def save_post_schedules(items):
    save_store("post_schedules", items, POST_SCHEDULES_JSON_PATH)


def get_post_schedule(article_number):
    with post_schedules_lock:
        for item in load_post_schedules():
            if item.get("article_number") == article_number:
                return item
    return None


def schedule_post_publish(article_number: int, date_str: str, time_str: str):
    date_part = (date_str or "").strip()
    time_part = (time_str or "").strip()

    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_part):
        raise ValueError("Date must be in YYYY-MM-DD format.")
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", time_part):
        raise ValueError("Time must be in 24-hour HH:MM format.")

    scheduled_dt = datetime.strptime(f"{date_part} {time_part}", "%Y-%m-%d %H:%M")
    if scheduled_dt <= datetime.now():
        raise ValueError("Please choose a date and time in the future.")

    posts = load_posts_file()
    target = find_post(posts, article_number)
    if not target:
        raise LookupError("Post not found.")
    if target.get("published"):
        raise ValueError("This post has already been published to LinkedIn.")

    entry = {
        "article_number": article_number,
        "headline": target.get("headline", ""),
        "scheduled_at": scheduled_dt.strftime("%Y-%m-%dT%H:%M"),
        "created_at": datetime.now().astimezone().isoformat(),
    }

    with post_schedules_lock:
        schedules = [
            item
            for item in load_post_schedules()
            if item.get("article_number") != article_number
        ]
        schedules.append(entry)
        schedules.sort(key=lambda item: item.get("scheduled_at", ""))
        save_post_schedules(schedules)

    return entry


def cancel_post_schedule(article_number: int):
    with post_schedules_lock:
        schedules = load_post_schedules()
        updated = [
            item
            for item in schedules
            if item.get("article_number") != article_number
        ]
        removed = len(updated) != len(schedules)
        if removed:
            save_post_schedules(updated)
    return removed


@tool
def get_current_post(article_number: int) -> str:
    """Read the current saved LinkedIn post text, headline, and schedule status for a given article number."""
    posts = load_posts_file()
    target = find_post(posts, article_number)
    if not target:
        return f"Post {article_number} not found."

    schedule = get_post_schedule(article_number)
    scheduled_at = schedule.get("scheduled_at", "") if schedule else "Not scheduled"

    return (
        f"Headline: {target.get('headline', '')}\n"
        f"URL: {target.get('url', '')}\n"
        f"Published on LinkedIn: {bool(target.get('published'))}\n"
        f"Scheduled Publish Time: {scheduled_at}\n"
        f"Current Image Prompt: {target.get('image_prompt', '')}\n\n"
        f"Current LinkedIn Post:\n{target.get('linkedin_post', '')}"
    )


@tool
def get_article_summary(article_number: int) -> str:
    """Read the factual news summary for a given article number to keep edits accurate."""
    posts = load_posts_file()
    target = find_post(posts, article_number)
    if not target:
        return f"Summary for post {article_number} not found."

    return target.get("summary", "")


@tool
def regenerate_image_preview(article_number: int, image_prompt: str) -> str:
    """Generate a temporary preview image and persist it in Supabase Storage (or local fallback)."""
    from agents.image_generator import generate_image_bytes

    prompt = image_prompt.strip()
    if not prompt:
        return json.dumps({"error": "Image prompt cannot be empty."})

    preview_filename = f"preview_{article_number}_{uuid.uuid4().hex[:8]}.png"

    try:
        image_bytes = generate_image_bytes(prompt)
        if is_supabase_enabled():
            image_url = upload_preview_bytes(
                preview_filename,
                image_bytes,
                content_type="image/png",
            )
        else:
            output_path = IMAGES_DIR / preview_filename
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_bytes(image_bytes)
            image_url = f"/images/{preview_filename}"
    except Exception as error:
        return json.dumps({"error": str(error)})

    return json.dumps({
        "preview_filename": preview_filename,
        "image_url": image_url,
        "image_prompt": prompt,
    })


@tool
def schedule_linkedin_post(article_number: int, date: str, time: str) -> str:
    """Schedule a post to be published on LinkedIn at a future local date (YYYY-MM-DD) and 24-hour time (HH:MM)."""
    try:
        entry = schedule_post_publish(article_number, date, time)
        return json.dumps({
            "action": "scheduled",
            "article_number": article_number,
            "scheduled_at": entry["scheduled_at"],
        })
    except Exception as error:
        return json.dumps({"error": str(error)})


@tool
def remove_linkedin_post_schedule(article_number: int) -> str:
    """Cancel and remove a scheduled LinkedIn publish time for a given article number."""
    removed = cancel_post_schedule(article_number)
    return json.dumps({
        "action": "removed" if removed else "none",
        "article_number": article_number,
        "scheduled_at": "",
    })


def update_post_in_json(article_number: int, new_text: str):
    cleaned = new_text.strip()
    if not cleaned:
        raise ValueError("Post text cannot be empty.")

    posts = load_posts_file()
    target = find_post(posts, article_number)
    if not target:
        return None

    target["linkedin_post"] = cleaned
    target["updated_at"] = datetime.now().astimezone().isoformat()
    save_posts_file(posts)

    return target


def apply_regenerated_image(article_number: int, preview_filename: str, image_prompt: str = ""):
    clean_preview = sanitize_preview_filename(preview_filename)
    if not clean_preview:
        raise FileNotFoundError("Preview image not found or expired.")

    posts = load_posts_file()
    target = find_post(posts, article_number)
    if not target:
        return None

    image_bytes = None
    local_preview_path = None
    if is_supabase_enabled():
        image_bytes = download_preview_bytes(clean_preview)

    if image_bytes is None:
        local_preview_path = safe_preview_path(clean_preview)
        if local_preview_path:
            image_bytes = local_preview_path.read_bytes()

    if image_bytes is None:
        raise FileNotFoundError("Preview image not found or expired.")

    existing_name = extract_image_filename(target.get("image_url") or target.get("image_path") or "")
    if existing_name and not existing_name.startswith("preview_"):
        final_name = existing_name
    else:
        final_name = make_image_filename(
            target.get("slug", ""),
            target.get("headline", ""),
            article_number,
        )

    if is_supabase_enabled():
        public_url = upload_image_bytes(final_name, image_bytes, content_type="image/png")
        target["image_path"] = public_url
        target["image_url"] = public_url
        if local_preview_path:
            local_preview_path.unlink(missing_ok=True)
    else:
        final_path = IMAGES_DIR / final_name
        final_path.parent.mkdir(parents=True, exist_ok=True)
        final_path.write_bytes(image_bytes)
        if local_preview_path:
            local_preview_path.unlink(missing_ok=True)
        target["image_path"] = str(final_path)

    if image_prompt.strip():
        target["image_prompt"] = image_prompt.strip()
    target["image_updated_at"] = datetime.now().astimezone().isoformat()
    save_posts_file(posts)

    if is_supabase_enabled():
        delete_preview_object(clean_preview)

    return target


def discard_preview_image(preview_filename: str):
    clean_preview = sanitize_preview_filename(preview_filename)
    if not clean_preview:
        return False

    removed_remote = delete_preview_object(clean_preview) if is_supabase_enabled() else False
    preview_path = safe_preview_path(clean_preview)
    if preview_path:
        preview_path.unlink(missing_ok=True)
        return True
    return removed_remote
