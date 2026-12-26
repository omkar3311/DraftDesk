import json
import re
import secrets
import threading
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from agents import (
    build_auth_url,
    edit_post_with_ai,
    exchange_code_for_token,
    publish_to_linkedin,
)
from config import (
    CHAT_HISTORY_JSON_PATH,
    FILTERS_JSON_PATH,
    IMAGES_DIR,
    MAX_SCHEDULES,
    PRESET_FILTERS,
    RUN_STATUS_JSON_PATH,
    SCHEDULES_JSON_PATH,
    STATIC_DIR,
    TEMPLATES_DIR,
)
from run import STAGES, build_graph, load_saved_posts, run_pipeline, save_results
from storage import (
    download_preview_bytes,
    extract_image_filename,
    is_remote_url,
    is_supabase_enabled,
    load_store,
    save_store,
)
from tools import (
    apply_regenerated_image,
    cancel_post_schedule,
    discard_preview_image,
    load_post_schedules,
    post_schedules_lock,
    save_post_schedules,
    schedule_post_publish,
    update_post_in_json,
)

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
workflow = build_graph()
pipeline_lock = threading.Lock()
schedules_lock = threading.Lock()
status_lock = threading.Lock()
posts_lock = threading.Lock()
chat_lock = threading.Lock()
filters_lock = threading.Lock()
publishing_articles = set()
stop_event = threading.Event()
OAUTH_COOKIE_NAME = "draftdesk_oauth_state"
STALE_RUN_SECONDS = 600
DEFAULT_RUN_STATUS = {
    "run_id": 0,
    "running": False,
    "source": "",
    "stage": "",
    "stage_index": 0,
    "stage_message": "",
    "started_at": None,
    "last_result": None,
}
run_status = dict(DEFAULT_RUN_STATUS)


class ScheduleCreate(BaseModel):
    time: str


class ScheduleUpdate(BaseModel):
    enabled: bool


class PostChatRequest(BaseModel):
    message: str


class PostEditRequest(BaseModel):
    linkedin_post: str
    message_id: str = ""


class ImageDecisionRequest(BaseModel):
    preview_filename: str
    image_prompt: str = ""
    message_id: str = ""


class PostScheduleCreate(BaseModel):
    date: str
    time: str


class FilterCreate(BaseModel):
    keyword: str


def load_filters():
    data = load_store("filters", [], FILTERS_JSON_PATH)
    if not isinstance(data, list):
        return []
    return [
        item.strip().lower()
        for item in data
        if isinstance(item, str) and item.strip()
    ]


def save_filters(filters):
    save_store("filters", filters, FILTERS_JSON_PATH)


def load_all_chats():
    data = load_store("chat_history", {}, CHAT_HISTORY_JSON_PATH)
    return data if isinstance(data, dict) else {}


def save_all_chats(chats):
    save_store("chat_history", chats, CHAT_HISTORY_JSON_PATH)


def get_post_chat(article_number):
    with chat_lock:
        chats = load_all_chats()
        items = chats.get(str(article_number), [])
        return items if isinstance(items, list) else []


def append_chat_messages(article_number, new_messages):
    key = str(article_number)
    with chat_lock:
        chats = load_all_chats()
        history = chats.get(key, [])
        if not isinstance(history, list):
            history = []
        history.extend(new_messages)
        chats[key] = history
        save_all_chats(chats)


def update_chat_message(article_number, message_id, **updates):
    if not message_id:
        return
    key = str(article_number)
    with chat_lock:
        chats = load_all_chats()
        history = chats.get(key, [])
        changed = False
        for item in history:
            if item.get("id") == message_id:
                item.update(updates)
                changed = True
                break
        if changed:
            chats[key] = history
            save_all_chats(chats)


def load_schedules():
    data = load_store("schedules", [], SCHEDULES_JSON_PATH)
    return data if isinstance(data, list) else []


def save_schedules(schedules):
    save_store("schedules", schedules, SCHEDULES_JSON_PATH)


def is_valid_time(value):
    return bool(re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value))


def _normalize_run_status(data):
    normalized = dict(DEFAULT_RUN_STATUS)
    if isinstance(data, dict):
        for key in DEFAULT_RUN_STATUS:
            if key in data:
                normalized[key] = data[key]
    return normalized


def _is_stale_run(status):
    if not status.get("running"):
        return False
    started_at = status.get("started_at")
    if not started_at:
        return True
    try:
        started_dt = datetime.fromisoformat(started_at)
        now_dt = datetime.now(started_dt.tzinfo) if started_dt.tzinfo else datetime.now()
        return (now_dt - started_dt).total_seconds() > STALE_RUN_SECONDS
    except ValueError:
        return True


def load_run_status():
    raw = load_store("run_status", DEFAULT_RUN_STATUS, RUN_STATUS_JSON_PATH)
    status = _normalize_run_status(raw)
    if _is_stale_run(status):
        status["running"] = False
        status["stage"] = ""
        status["stage_index"] = 0
        status["stage_message"] = ""
        status["started_at"] = None
        save_store("run_status", status, RUN_STATUS_JSON_PATH)
    return status


def save_run_status(status):
    normalized = _normalize_run_status(status)
    save_store("run_status", normalized, RUN_STATUS_JSON_PATH)
    return normalized


def start_run_status(source):
    started_at = datetime.now().astimezone().isoformat()
    with status_lock:
        current = load_run_status()
        current["run_id"] = int(current.get("run_id") or 0) + 1
        current["running"] = True
        current["source"] = source
        current["stage"] = "fetch"
        current["stage_index"] = 0
        current["stage_message"] = "Fetching AI news from MCP, Web Search, and Google News..."
        current["started_at"] = started_at
        run_status.clear()
        run_status.update(current)
        save_run_status(current)
        return current["run_id"]


def update_run_stage(stage, message):
    with status_lock:
        if not run_status.get("running"):
            current = load_run_status()
            if not current.get("running"):
                return
            run_status.clear()
            run_status.update(current)

        next_index = STAGES.get(stage, run_status["stage_index"])
        if (
            run_status.get("stage") == stage
            and run_status.get("stage_index") == next_index
            and run_status.get("stage_message") == message
        ):
            return

        run_status["stage"] = stage
        run_status["stage_index"] = next_index
        run_status["stage_message"] = message
        save_run_status(run_status)


def finish_run_status(run_id, source, new_count=0, error=""):
    with status_lock:
        current = load_run_status()
        current["running"] = False
        current["source"] = ""
        current["stage"] = ""
        current["stage_index"] = 0
        current["stage_message"] = ""
        current["started_at"] = None
        current["last_result"] = {
            "run_id": run_id,
            "source": source,
            "new_count": new_count,
            "error": error,
            "finished_at": datetime.now().astimezone().isoformat(),
        }
        run_status.clear()
        run_status.update(current)
        save_run_status(current)


def get_run_status():
    return load_run_status()


def run_scheduled_pipeline(schedule_time):
    if not pipeline_lock.acquire(blocking=False):
        print(f"[Scheduler] Skipped {schedule_time}: another run is already active.")
        return

    run_id = start_run_status("schedule")
    try:
        print(f"[Scheduler] Triggering workflow for {schedule_time}...")
        output = run_pipeline(workflow=workflow, on_progress=update_run_stage)
        finish_run_status(run_id, "schedule", new_count=output["new_count"])
    except Exception as error:
        print(f"[Scheduler] Run failed for {schedule_time}: {error}")
        finish_run_status(run_id, "schedule", error=str(error))
    finally:
        pipeline_lock.release()


def execute_linkedin_publish(article_number):
    with posts_lock:
        if article_number in publishing_articles:
            return None, ("This post is already being published.", 409)

        posts = load_saved_posts()
        target = next(
            (item for item in posts if item.get("article_number") == article_number),
            None,
        )
        if not target:
            return None, ("Post not found.", 404)

        if target.get("published"):
            return None, ("This post has already been published to LinkedIn.", 400)

        publishing_articles.add(article_number)
        post_text = target.get("linkedin_post", "")
        headline = target.get("headline", "")
        description = target.get("image_prompt", "") or headline
        raw_image_path = (target.get("image_url") or target.get("image_path") or "").strip()

    if is_remote_url(raw_image_path):
        image_path = raw_image_path
    else:
        filename = extract_image_filename(raw_image_path)
        resolved_image = IMAGES_DIR / filename if filename else None
        image_path = str(resolved_image) if resolved_image and resolved_image.exists() else ""

    try:
        result = publish_to_linkedin(
            text=post_text,
            image_path=image_path,
            title=headline,
            description=description,
        )
    except Exception as error:
        message = str(error)
        status_code = 401 if "token" in message.lower() else 500
        return None, (message, status_code)
    finally:
        with posts_lock:
            publishing_articles.discard(article_number)

    with posts_lock:
        posts = load_saved_posts()
        for item in posts:
            if item.get("article_number") == article_number:
                item["published"] = True
                item["linkedin_post_id"] = result["post_id"]
                item["published_to_linkedin_at"] = datetime.now().astimezone().isoformat()
                target = item
                break
        save_results(posts)

    cancel_post_schedule(article_number)
    return {"target": target, "posts": posts, "with_image": result["with_image"]}, None


def publish_due_posts():
    now = datetime.now()
    due_article_numbers = []

    with post_schedules_lock:
        schedules = load_post_schedules()
        remaining = []
        for item in schedules:
            raw_time = item.get("scheduled_at", "")
            try:
                scheduled_dt = datetime.fromisoformat(raw_time)
            except ValueError:
                continue

            if scheduled_dt <= now:
                due_article_numbers.append(item.get("article_number"))
            else:
                remaining.append(item)

        if len(remaining) != len(schedules):
            save_post_schedules(remaining)

    for article_number in due_article_numbers:
        if article_number is None:
            continue
        print(f"[PostScheduler] Publishing article #{article_number} to LinkedIn...")
        _, error = execute_linkedin_publish(article_number)
        if error:
            print(f"[PostScheduler] Failed article #{article_number}: {error[0]}")
        else:
            print(f"[PostScheduler] Published article #{article_number} successfully.")


def scheduler_loop():
    while not stop_event.is_set():
        now = datetime.now()
        current_time = now.strftime("%H:%M")
        today = now.strftime("%Y-%m-%d")
        due_times = []

        with schedules_lock:
            schedules = load_schedules()
            changed = False
            for item in schedules:
                if (
                    item.get("enabled", True)
                    and item.get("time") == current_time
                    and item.get("last_run_date") != today
                ):
                    item["last_run_date"] = today
                    changed = True
                    due_times.append(item["time"])

            if changed:
                save_schedules(schedules)

        for schedule_time in due_times:
            run_scheduled_pipeline(schedule_time)

        publish_due_posts()
        stop_event.wait(5)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Background 5-second scheduler loop disabled for serverless deployment;
    # scheduler_loop(), run_scheduled_pipeline(), and publish_due_posts() remain
    # intact for future HTTP cron endpoints.
    yield


app = FastAPI(title="DraftDesk", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/images/{filename}")
def serve_image(filename: str):
    clean_name = Path(filename).name
    if clean_name.startswith("preview_") and is_supabase_enabled():
        preview_bytes = download_preview_bytes(clean_name)
        if preview_bytes is not None:
            return Response(
                content=preview_bytes,
                media_type="image/png",
                headers={"Cache-Control": "no-store"},
            )
        return JSONResponse(status_code=404, content={"error": "Image not found."})

    local_path = IMAGES_DIR / clean_name
    if local_path.is_file():
        return FileResponse(local_path)

    return JSONResponse(status_code=404, content={"error": "Image not found."})


def get_post_schedule_map():
    with post_schedules_lock:
        return {
            item.get("article_number"): item.get("scheduled_at", "")
            for item in load_post_schedules()
            if item.get("article_number") is not None
        }


def format_post_for_ui(post, schedule_map=None):
    item = dict(post)
    raw_image = (item.get("image_url") or item.get("image_path") or "").strip()
    filename = extract_image_filename(raw_image)

    if is_remote_url(raw_image):
        display_url = raw_image
        updated_at = item.get("image_updated_at")
        if updated_at:
            try:
                version = int(datetime.fromisoformat(updated_at).timestamp())
            except ValueError:
                version = re.sub(r"[^0-9]", "", str(updated_at))[:14]
            if version:
                sep = "&" if "?" in display_url else "?"
                display_url = f"{display_url}{sep}t={version}"
        item["image_url"] = display_url
        item["image_filename"] = filename
    elif filename and (IMAGES_DIR / filename).exists():
        mtime = int((IMAGES_DIR / filename).stat().st_mtime)
        item["image_url"] = f"/images/{filename}?t={mtime}"
        item["image_filename"] = filename
    else:
        item["image_url"] = ""
        item["image_filename"] = ""

    if schedule_map is None:
        schedule_map = get_post_schedule_map()

    item["scheduled_at"] = (
        ""
        if item.get("published")
        else schedule_map.get(item.get("article_number"), "")
    )
    return item


def get_all_posts():
    posts = load_saved_posts()
    schedule_map = get_post_schedule_map()
    return [format_post_for_ui(post, schedule_map) for post in reversed(posts)]


def get_asset_version():
    versions = []
    for name in ("style.css", "app.js", "post.js"):
        path = STATIC_DIR / name
        if path.exists():
            versions.append(str(int(path.stat().st_mtime)))
    return "-".join(versions) or "1"


def get_post_by_number(article_number):
    posts = load_saved_posts()
    target = next(
        (item for item in posts if item.get("article_number") == article_number),
        None,
    )
    return format_post_for_ui(target) if target else None


@app.get("/")
def home(request: Request):
    with schedules_lock:
        schedules = load_schedules()
    with filters_lock:
        filters = load_filters()
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "posts": get_all_posts(),
            "schedules": schedules,
            "max_schedules": MAX_SCHEDULES,
            "filters": filters,
            "preset_filters": PRESET_FILTERS,
            "asset_version": get_asset_version(),
        },
    )


@app.get("/favicon.ico")
def favicon():
    return FileResponse(
        path=str(STATIC_DIR / "favicon.svg"),
        media_type="image/svg+xml",
    )


@app.get("/posts/{article_number}")
def post_detail(request: Request, article_number: int):
    post = get_post_by_number(article_number)
    if not post:
        return JSONResponse(status_code=404, content={"error": "Post not found."})

    return templates.TemplateResponse(
        request=request,
        name="post.html",
        context={
            "post": post,
            "chat_history": get_post_chat(article_number),
            "asset_version": get_asset_version(),
        },
    )


@app.post("/api/posts/{article_number}/chat")
def chat_with_editor(article_number: int, payload: PostChatRequest):
    message = payload.message.strip()
    if not message:
        return JSONResponse(status_code=400, content={"error": "Message cannot be empty."})

    if not get_post_by_number(article_number):
        return JSONResponse(status_code=404, content={"error": "Post not found."})

    prior_history = get_post_chat(article_number)
    llm_history = [
        {"role": item.get("role"), "content": item.get("content", "")}
        for item in prior_history
    ]

    try:
        result = edit_post_with_ai(article_number, message, llm_history)
    except Exception as error:
        return JSONResponse(status_code=500, content={"error": str(error)})

    user_entry = {
        "id": uuid.uuid4().hex[:8],
        "role": "user",
        "content": message,
        "created_at": datetime.now().astimezone().isoformat(),
    }

    assistant_entry = {
        "id": uuid.uuid4().hex[:8],
        "role": "assistant",
        "content": result["reply"],
        "proposed_post": result.get("proposed_post", ""),
        "proposed_post_status": "pending" if result.get("proposed_post") else "",
        "proposed_image": result.get("proposed_image"),
        "proposed_image_status": "pending" if result.get("proposed_image") else "",
        "created_at": datetime.now().astimezone().isoformat(),
    }

    append_chat_messages(article_number, [user_entry, assistant_entry])
    response_payload = dict(assistant_entry)
    response_payload["schedule_update"] = result.get("schedule_update")
    return response_payload


@app.delete("/api/posts/{article_number}/chat")
def clear_post_chat(article_number: int):
    key = str(article_number)
    pending_previews = []
    with chat_lock:
        chats = load_all_chats()
        if key in chats:
            for item in chats[key]:
                if item.get("proposed_image_status") == "pending":
                    proposed_img = item.get("proposed_image") or {}
                    fname = proposed_img.get("preview_filename")
                    if fname:
                        pending_previews.append(fname)
            del chats[key]
            save_all_chats(chats)

    for fname in pending_previews:
        discard_preview_image(fname)
    return {"ok": True}


@app.post("/api/posts/{article_number}/chat/{message_id}/cancel")
def cancel_proposed_edit(article_number: int, message_id: str):
    update_chat_message(article_number, message_id, proposed_post_status="cancelled")
    return {"ok": True}


@app.post("/api/posts/{article_number}/edit")
def save_post_edit(article_number: int, payload: PostEditRequest):
    new_text = payload.linkedin_post.strip()
    if not new_text:
        return JSONResponse(status_code=400, content={"error": "Post text cannot be empty."})

    with posts_lock:
        updated = update_post_in_json(article_number, new_text)

    if not updated:
        return JSONResponse(status_code=404, content={"error": "Post not found."})

    update_chat_message(
        article_number,
        payload.message_id,
        proposed_post=new_text,
        proposed_post_status="saved",
    )

    return {"post": format_post_for_ui(updated)}


@app.post("/api/posts/{article_number}/image/apply")
def keep_regenerated_image(article_number: int, payload: ImageDecisionRequest):
    try:
        with posts_lock:
            updated = apply_regenerated_image(
                article_number,
                payload.preview_filename,
                payload.image_prompt,
            )
    except FileNotFoundError as error:
        return JSONResponse(status_code=404, content={"error": str(error)})
    except Exception as error:
        return JSONResponse(status_code=500, content={"error": str(error)})

    if not updated:
        return JSONResponse(status_code=404, content={"error": "Post not found."})

    update_chat_message(article_number, payload.message_id, proposed_image_status="kept")
    return {"post": format_post_for_ui(updated)}


@app.post("/api/posts/{article_number}/image/discard")
def discard_regenerated_image(article_number: int, payload: ImageDecisionRequest):
    discard_preview_image(payload.preview_filename)
    update_chat_message(article_number, payload.message_id, proposed_image_status="discarded")
    return {"ok": True}


@app.get("/api/posts")
def list_posts():
    return JSONResponse(
        content={"posts": get_all_posts()},
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/status")
def pipeline_status():
    return JSONResponse(
        content=get_run_status(),
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/generate")
def generate_posts():
    if not pipeline_lock.acquire(blocking=False):
        return JSONResponse(
            status_code=409,
            content={"error": "A post generation run is already in progress."},
        )

    current_status = load_run_status()
    if current_status.get("running"):
        pipeline_lock.release()
        return JSONResponse(
            status_code=409,
            content={"error": "A post generation run is already in progress."},
        )

    run_id = start_run_status("manual")
    try:
        output = run_pipeline(workflow=workflow, on_progress=update_run_stage)
        posts = [format_post_for_ui(post) for post in reversed(output["posts"])]
        finish_run_status(run_id, "manual", new_count=output["new_count"])
        return {
            "new_count": output["new_count"],
            "posts": posts,
        }
    except Exception as error:
        finish_run_status(run_id, "manual", error=str(error))
        return JSONResponse(
            status_code=500,
            content={"error": str(error)},
        )
    finally:
        pipeline_lock.release()


@app.get("/auth/linkedin")
def linkedin_auth():
    try:
        state_token = secrets.token_urlsafe(24)
        response = RedirectResponse(url=build_auth_url(state_token))
        response.set_cookie(
            key=OAUTH_COOKIE_NAME,
            value=state_token,
            max_age=600,
            httponly=True,
            samesite="lax",
        )
        return response
    except Exception as error:
        return JSONResponse(status_code=500, content={"error": str(error)})


@app.get("/auth/linkedin/callback")
def linkedin_callback(request: Request, code: str = "", state: str = "", error: str = ""):
    expected_state = request.cookies.get(OAUTH_COOKIE_NAME, "")
    if error:
        resp = RedirectResponse(url=f"/?linkedin_error={error}")
        resp.delete_cookie(OAUTH_COOKIE_NAME)
        return resp
    if not code or not state or not expected_state or state != expected_state:
        resp = RedirectResponse(url="/?linkedin_error=invalid_state")
        resp.delete_cookie(OAUTH_COOKIE_NAME)
        return resp

    try:
        exchange_code_for_token(code)
        resp = RedirectResponse(url="/?linkedin=connected")
        resp.delete_cookie(OAUTH_COOKIE_NAME)
        return resp
    except Exception as exc:
        return JSONResponse(status_code=500, content={"error": str(exc)})


@app.post("/api/posts/{article_number}/schedule")
def create_post_schedule(article_number: int, payload: PostScheduleCreate):
    try:
        entry = schedule_post_publish(article_number, payload.date, payload.time)
    except LookupError as error:
        return JSONResponse(status_code=404, content={"error": str(error)})
    except ValueError as error:
        return JSONResponse(status_code=400, content={"error": str(error)})
    except Exception as error:
        return JSONResponse(status_code=500, content={"error": str(error)})

    return {
        "schedule": entry,
        "posts": get_all_posts(),
    }


@app.delete("/api/posts/{article_number}/schedule")
def delete_post_schedule(article_number: int):
    cancel_post_schedule(article_number)
    return {
        "ok": True,
        "posts": get_all_posts(),
    }


@app.post("/api/posts/{article_number}/publish")
def publish_post_to_linkedin(article_number: int):
    outcome, error = execute_linkedin_publish(article_number)
    if error:
        message, status_code = error
        return JSONResponse(
            status_code=status_code,
            content={"error": message, "needs_auth": status_code == 401},
        )

    schedule_map = get_post_schedule_map()
    return {
        "post": format_post_for_ui(outcome["target"], schedule_map),
        "posts": [format_post_for_ui(item, schedule_map) for item in reversed(outcome["posts"])],
        "with_image": outcome["with_image"],
    }


@app.get("/api/filters")
def list_filters():
    with filters_lock:
        filters = load_filters()
    return {
        "filters": filters,
        "presets": PRESET_FILTERS,
    }


@app.post("/api/filters")
def add_filter(payload: FilterCreate):
    keyword = re.sub(r"\s+", " ", payload.keyword.strip().lower())
    if not keyword:
        return JSONResponse(status_code=400, content={"error": "Keyword cannot be empty."})
    if len(keyword) > 40:
        return JSONResponse(status_code=400, content={"error": "Keyword must be 40 characters or fewer."})

    with filters_lock:
        filters = load_filters()
        if keyword not in filters:
            filters.append(keyword)
            save_filters(filters)

    return {
        "filters": filters,
        "presets": PRESET_FILTERS,
    }


@app.delete("/api/filters")
def remove_filter(keyword: str = ""):
    target = re.sub(r"\s+", " ", keyword.strip().lower())
    with filters_lock:
        filters = load_filters()
        updated = [item for item in filters if item != target]
        if len(updated) != len(filters):
            save_filters(updated)

    return {
        "filters": updated,
        "presets": PRESET_FILTERS,
    }


@app.get("/api/schedules")
def list_schedules():
    with schedules_lock:
        schedules = load_schedules()
    return {
        "schedules": schedules,
        "max_schedules": MAX_SCHEDULES,
    }


@app.post("/api/schedules")
def create_schedule(payload: ScheduleCreate):
    schedule_time = payload.time.strip()
    if not is_valid_time(schedule_time):
        return JSONResponse(
            status_code=400,
            content={"error": "Please enter a valid time in HH:MM format."},
        )

    with schedules_lock:
        schedules = load_schedules()
        if len(schedules) >= MAX_SCHEDULES:
            return JSONResponse(
                status_code=400,
                content={"error": f"You can add up to {MAX_SCHEDULES} schedules."},
            )
        if any(item.get("time") == schedule_time for item in schedules):
            return JSONResponse(
                status_code=400,
                content={"error": f"A schedule for {schedule_time} already exists."},
            )

        schedules.append({
            "id": uuid.uuid4().hex[:8],
            "time": schedule_time,
            "enabled": True,
            "last_run_date": "",
        })
        schedules.sort(key=lambda item: item["time"])
        save_schedules(schedules)

    return {
        "schedules": schedules,
        "max_schedules": MAX_SCHEDULES,
    }


@app.patch("/api/schedules/{schedule_id}")
def update_schedule(schedule_id: str, payload: ScheduleUpdate):
    with schedules_lock:
        schedules = load_schedules()
        found = False
        for item in schedules:
            if item.get("id") == schedule_id:
                item["enabled"] = payload.enabled
                found = True
                break

        if not found:
            return JSONResponse(
                status_code=404,
                content={"error": "Schedule not found."},
            )

        save_schedules(schedules)

    return {
        "schedules": schedules,
        "max_schedules": MAX_SCHEDULES,
    }


@app.delete("/api/schedules/{schedule_id}")
def delete_schedule(schedule_id: str):
    with schedules_lock:
        schedules = load_schedules()
        updated = [item for item in schedules if item.get("id") != schedule_id]
        if len(updated) == len(schedules):
            return JSONResponse(
                status_code=404,
                content={"error": "Schedule not found."},
            )

        save_schedules(updated)

    return {
        "schedules": updated,
        "max_schedules": MAX_SCHEDULES,
    }


if __name__ == "__main__":
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
