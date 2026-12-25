import asyncio
import json
from datetime import datetime, timedelta, timezone

from fastmcp import Client

from news_fetcher.filters import (
    OUTPUT_FILE,
    get_existing_keys,
    is_ai_related,
    load_extra_filters,
    matches_extra_filters,
    merge_and_save_news,
    normalize_headline,
    normalize_url,
)

MCP_SERVER_URL = "https://autonomousobserver.com/mcp"
HOURS_LOOKBACK = 24


def get_text(result):
    if result.is_error:
        raise RuntimeError(f"MCP tool error: {result.content}")

    return "\n".join(
        item.text
        for item in result.content
        if hasattr(item, "text")
    )


async def collect_articles_async(existing_urls=None, existing_headlines=None):
    if existing_urls is None or existing_headlines is None:
        existing_urls, existing_headlines = get_existing_keys()

    seen_urls = set(existing_urls)
    seen_headlines = set(existing_headlines)

    now = datetime.now(timezone.utc)
    since = (
        (now - timedelta(hours=HOURS_LOOKBACK))
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )

    extra_filters = load_extra_filters()
    print(f"[MCP] Looking back {HOURS_LOOKBACK}h since {since}")
    print(f"[MCP] Extra filters: {', '.join(extra_filters) if extra_filters else 'none (all AI news)'}")

    new_news = []

    async with Client(MCP_SERVER_URL) as client:
        result = await client.call_tool("get_changes", {"since": since})
        changes = json.loads(get_text(result))
        published_stories = changes.get("published", [])
        print(f"[MCP] Stories published: {len(published_stories)}")

        for index, story in enumerate(published_stories, start=1):
            slug = story.get("slug")
            headline = story.get("headline", "")
            url = story.get("url")
            published_at = story.get("publish_at")

            if not slug or not url:
                continue

            url_key = normalize_url(url)
            headline_key = normalize_headline(headline)

            if url_key in seen_urls or (headline_key and headline_key in seen_headlines):
                print(f"[MCP] [{index}] SKIPPED (duplicate): {headline}")
                continue

            try:
                story_result = await client.call_tool("get_story", {"slug": slug})
                article_text = get_text(story_result)

                seen_urls.add(url_key)
                if headline_key:
                    seen_headlines.add(headline_key)

                full_text = f"{headline}\n{article_text}"
                if not is_ai_related(full_text):
                    continue
                if not matches_extra_filters(full_text, extra_filters):
                    continue

                record = {
                    "headline": headline,
                    "slug": slug,
                    "published_at": published_at,
                    "url": url,
                    "source": "Autonomous Observer",
                    "content": article_text,
                    "collected_at": datetime.now(timezone.utc).isoformat(),
                }
                new_news.append(record)
                print(f"[MCP] [SAVED] {headline[:70]}")

            except Exception as error:
                print(f"[MCP] [ERROR] {error}")

    print(f"[MCP] Collected {len(new_news)} new story(s).")
    return new_news


def collect_articles(existing_urls=None, existing_headlines=None):
    return asyncio.run(collect_articles_async(existing_urls, existing_headlines))


def main():
    records = collect_articles()
    added, combined = merge_and_save_news(records)
    print(f"[MCP] Added: {len(added)} | Total stored: {len(combined)} | Output: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
