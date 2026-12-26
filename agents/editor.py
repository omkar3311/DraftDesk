import json
import re
from datetime import datetime

from agents.llm import build_groq_agent
from config import EDITOR_MODEL
from tools import (
    get_article_summary,
    get_current_post,
    regenerate_image_preview,
    remove_linkedin_post_schedule,
    schedule_linkedin_post,
)

SYSTEM_PROMPT = """You are a precise AI LinkedIn post editor helping a user refine a specific existing post, regenerate its image, and schedule it for LinkedIn.

You have five tools:
- get_current_post(article_number): read the exact current LinkedIn post, headline, schedule status, and current image prompt.
- get_article_summary(article_number): read the factual summary to avoid inventing facts.
- regenerate_image_preview(article_number, image_prompt): generate a temporary preview image using Flux. The user decides whether to keep or discard it.
- schedule_linkedin_post(article_number, date, time): schedule this post to publish on LinkedIn at a future local date (YYYY-MM-DD) and 24-hour time (HH:MM).
- remove_linkedin_post_schedule(article_number): cancel/remove the scheduled publish time for this post.

Rules:
- Always call get_current_post before editing the post or regenerating its image.
- When checking or adding details, call get_article_summary so you never invent stats, quotes, or claims.
- When the user asks to schedule publishing this post on LinkedIn at a date/time, convert relative dates (like today or tomorrow) using the current local time provided in the conversation, then call schedule_linkedin_post(article_number, date, time) and confirm clearly in REPLY.
- When the user asks to remove or cancel the scheduled publish time, call remove_linkedin_post_schedule(article_number) and confirm clearly in REPLY.
- When the user asks to regenerate, recreate, change, or improve the image:
  1. First call get_current_post(article_number) to read the post content.
  2. Write a clean, modern Flux image prompt (under 60 words) based on the post and the user's request — describe subject, visual style, lighting, and color mood, and avoid text, letters, logos, or watermarks inside the image.
  3. Call regenerate_image_preview(article_number, image_prompt).
  4. Return a short REPLY explaining the new visual and asking the user if they want to keep it. Do not include PROPOSED_POST unless they also asked to edit the text.
- When the user asks to edit, rewrite, shorten, expand, change tone, tweak the hook, or modify hashtags:
  - Edit the EXISTING post directly based on what the user asked.
  - Do NOT write a generic new post from scratch; preserve the existing wording, structure, facts, source link, and hashtags except where changes are needed.
  - Return BOTH sections in this exact format:

REPLY:
<brief explanation of the edits you made>

PROPOSED_POST:
<the complete updated LinkedIn post>

- When the user is only asking a question or chatting:
  - Return ONLY:

REPLY:
<helpful answer>
"""

agent = build_groq_agent(
    model_name=EDITOR_MODEL,
    temperature=0.2,
    tools=[
        get_current_post,
        get_article_summary,
        regenerate_image_preview,
        schedule_linkedin_post,
        remove_linkedin_post_schedule,
    ],
    system_prompt=SYSTEM_PROMPT,
)


def parse_editor_output(content):
    parts = re.split(r"\*{0,2}PROPOSED_POST:\*{0,2}", content, maxsplit=1, flags=re.IGNORECASE)
    reply_part = parts[0].strip()
    proposed_post = parts[1].strip() if len(parts) > 1 else ""
    reply = re.sub(r"^\*{0,2}REPLY:\*{0,2}\s*", "", reply_part, count=1, flags=re.IGNORECASE).strip()

    return {
        "reply": reply or content.strip(),
        "proposed_post": proposed_post,
    }


def extract_proposed_image(messages):
    for msg in reversed(messages):
        if getattr(msg, "type", "") == "tool" and getattr(msg, "name", "") == "regenerate_image_preview":
            try:
                data = json.loads(msg.content)
            except (TypeError, json.JSONDecodeError):
                return None

            preview_filename = data.get("preview_filename")
            if preview_filename:
                return {
                    "preview_filename": preview_filename,
                    "image_url": data.get("image_url") or f"/images/{preview_filename}",
                    "image_prompt": data.get("image_prompt", ""),
                }
            return None
    return None


def extract_schedule_update(messages):
    for msg in reversed(messages):
        name = getattr(msg, "name", "")
        if getattr(msg, "type", "") == "tool" and name in (
            "schedule_linkedin_post",
            "remove_linkedin_post_schedule",
        ):
            try:
                data = json.loads(msg.content)
            except (TypeError, json.JSONDecodeError):
                return None
            if data.get("action") in ("scheduled", "removed"):
                return {
                    "action": data["action"],
                    "scheduled_at": data.get("scheduled_at", ""),
                }
    return None


def edit_post_with_ai(article_number, user_message, history=None):
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    messages = [
        {
            "role": "user",
            "content": (
                f"We are working on article_number={article_number}. "
                f"Current local date and time is {now_str}."
            ),
        }
    ]

    for item in (history or [])[-8:]:
        role = item.get("role")
        content = (item.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content})

    messages.append({"role": "user", "content": user_message})

    response = agent.invoke({"messages": messages})
    parsed = parse_editor_output(response["messages"][-1].content)
    parsed["proposed_image"] = extract_proposed_image(response["messages"])
    parsed["schedule_update"] = extract_schedule_update(response["messages"])
    return parsed
