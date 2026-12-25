import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone

import trafilatura
from dateutil import parser
from ddgs import DDGS

from news_fetcher.filters import (
    OUTPUT_FILE,
    get_existing_keys,
    is_ai_related,
    load_extra_filters,
    make_slug,
    matches_extra_filters,
    merge_and_save_news,
    normalize_headline,
    normalize_url,
)

MAX_RESULTS_PER_QUERY = 15
MAX_WORKERS = 5
NEWS_AGE_HOURS = 24
MIN_WORD_COUNT = 100

QUERIES = [
    "Artificial Intelligence latest developments",
    "Generative AI and LLM latest news",
    "OpenAI Anthropic Google DeepMind news",
    "Machine Learning research breakthroughs",
    "AI agents and autonomous agents news",
    "AI chips and infrastructure news",
    "Robotics and AI research news",
    "AI regulation and safety news",
]


def parse_date(value):
    if not value:
        return None

    try:
        dt = parser.parse(str(value))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def is_recent(date_string):
    published = parse_date(date_string)
    if not published:
        return False

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=NEWS_AGE_HOURS)
    return cutoff <= published <= now


def discover_news(seen_urls, seen_headlines):
    articles = {}
    ddgs = DDGS()

    for query in QUERIES:
        try:
            print(f"[Web] [SEARCH] {query}")
            results = ddgs.news(
                query=query,
                region="wt-wt",
                safesearch="moderate",
                timelimit="d",
                max_results=MAX_RESULTS_PER_QUERY,
            )

            for item in results:
                url = item.get("url")
                if not url:
                    continue

                title = item.get("title", "")
                description = item.get("body", "")
                published = item.get("date", "")
                url_key = normalize_url(url)
                headline_key = normalize_headline(title)

                if url_key in seen_urls or url_key in articles:
                    continue
                if headline_key and headline_key in seen_headlines:
                    continue
                if not is_ai_related(f"{title} {description}"):
                    continue
                if not is_recent(published):
                    continue

                articles[url_key] = {
                    "headline": title,
                    "description": description,
                    "source": item.get("source", ""),
                    "published_at": published,
                    "url": url,
                }

            time.sleep(1)

        except Exception as error:
            print(f"[Web] [ERROR] Search failed: {error}")

    print(f"[Web] Discovered {len(articles)} candidate articles.")
    return list(articles.values())


def extract_article(article):
    url = article["url"]

    try:
        downloaded = trafilatura.fetch_url(url)
        if not downloaded:
            article["extraction_status"] = "FAILED"
            article["article_text"] = ""
            return article

        extracted = trafilatura.extract(
            downloaded,
            output_format="json",
            include_comments=False,
            include_tables=True,
            include_links=False,
            favor_recall=True,
            with_metadata=True,
        )

        if not extracted:
            article["extraction_status"] = "FAILED"
            article["article_text"] = ""
            return article

        data = json.loads(extracted)
        article_text = (data.get("text") or "").strip()
        word_count = len(article_text.split())

        article["headline"] = data.get("title") or article["headline"]
        article["article_text"] = article_text
        article["source"] = data.get("sitename") or article.get("source", "")
        article["word_count"] = word_count
        article["extraction_status"] = (
            "SUCCESS" if word_count > MIN_WORD_COUNT else "PARTIAL"
        )
        return article

    except Exception as error:
        article["extraction_status"] = "FAILED"
        article["extraction_error"] = str(error)
        article["article_text"] = ""
        return article


def collect_articles(existing_urls=None, existing_headlines=None):
    if existing_urls is None or existing_headlines is None:
        existing_urls, existing_headlines = get_existing_keys()

    seen_urls = set(existing_urls)
    seen_headlines = set(existing_headlines)

    extra_filters = load_extra_filters()
    print(f"[Web] Extra filters: {', '.join(extra_filters) if extra_filters else 'none (all AI news)'}")

    discovered = discover_news(seen_urls, seen_headlines)
    if not discovered:
        return []

    saved_records = []
    skipped_count = 0

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = [
            executor.submit(extract_article, article)
            for article in discovered
        ]

        for future in as_completed(futures):
            result = future.result()
            status = result.get("extraction_status", "FAILED")
            headline = result.get("headline", "")

            if status != "SUCCESS" or not result.get("article_text"):
                skipped_count += 1
                continue

            full_text = f"{headline}\n{result['article_text']}"
            if not is_ai_related(full_text):
                skipped_count += 1
                continue
            if not matches_extra_filters(full_text, extra_filters):
                skipped_count += 1
                continue

            url = result["url"]
            url_key = normalize_url(url)
            headline_key = normalize_headline(headline)
            if url_key in seen_urls or (headline_key and headline_key in seen_headlines):
                skipped_count += 1
                continue

            seen_urls.add(url_key)
            if headline_key:
                seen_headlines.add(headline_key)

            saved_records.append({
                "headline": headline,
                "slug": make_slug(headline),
                "published_at": result.get("published_at", ""),
                "url": url,
                "source": result.get("source", ""),
                "content": result["article_text"],
                "collected_at": datetime.now(timezone.utc).isoformat(),
            })
            print(f"[Web] [SUCCESS] {headline[:70]}")

    saved_records.sort(
        key=lambda item: (
            parse_date(item.get("published_at"))
            or datetime.min.replace(tzinfo=timezone.utc)
        ),
        reverse=True,
    )

    print(f"[Web] Collected {len(saved_records)} (skipped {skipped_count}).")
    return saved_records


def main():
    records = collect_articles()
    added, combined = merge_and_save_news(records)
    print(f"[Web] Added: {len(added)} | Total stored: {len(combined)} | Output: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
