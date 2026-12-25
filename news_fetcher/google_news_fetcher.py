import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone

import feedparser
import requests
import trafilatura
from dateutil import parser
from googlenewsdecoder import gnewsdecoder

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

MAX_WORKERS = 3
MAX_ARTICLES = 20
MIN_WORD_COUNT = 100
NEWS_AGE_HOURS = 24
GOOGLE_RSS_URL = "https://news.google.com/rss/search"

QUERIES = [
    '"Artificial Intelligence"',
    '"Generative AI"',
    '"Large Language Models"',
    '"OpenAI" OR "Anthropic"',
    '"Google DeepMind" OR "Gemini AI"',
    '"AI Agents" OR "Autonomous Agents"',
    '"Machine Learning Research"',
    '"AI Chips" OR "AI Infrastructure"',
    '"AI Robotics"',
    '"AI Safety" OR "AI Regulation"',
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) "
        "AppleWebKit/537.36 Chrome/120.0 Safari/537.36"
    )
}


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


def is_recent(value):
    published = parse_date(value)
    if not published:
        return False

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=NEWS_AGE_HOURS)
    return cutoff <= published <= now


def discover_news(seen_headlines):
    articles = {}
    local_headlines = set(seen_headlines)

    for query in QUERIES:
        try:
            print(f"[Google] [SEARCH] {query}")
            response = requests.get(
                GOOGLE_RSS_URL,
                params={
                    "q": f"{query} when:1d",
                    "hl": "en-IN",
                    "gl": "IN",
                    "ceid": "IN:en",
                },
                headers=HEADERS,
                timeout=30,
            )
            response.raise_for_status()
            feed = feedparser.parse(response.content)

            for item in feed.entries:
                rss_url = item.get("link", "")
                title = item.get("title", "")
                description = item.get("summary", "")
                published = item.get("published", "")

                if not rss_url or rss_url in articles:
                    continue
                if not is_recent(published):
                    continue
                if not is_ai_related(f"{title} {description}"):
                    continue

                source = ""
                if item.get("source"):
                    source = item.source.get("title", "")
                if not source and " - " in title:
                    title, source = title.rsplit(" - ", 1)

                title = title.strip()
                headline_key = normalize_headline(title)
                if headline_key and headline_key in local_headlines:
                    continue
                if headline_key:
                    local_headlines.add(headline_key)

                articles[rss_url] = {
                    "headline": title,
                    "description": description,
                    "source": source,
                    "published_at": published,
                    "google_news_url": rss_url,
                    "url": "",
                }

        except Exception as error:
            print(f"[Google] [DISCOVERY ERROR] {error}")

    results = list(articles.values())[:MAX_ARTICLES]
    print(f"[Google] Discovered {len(results)} candidate articles.")
    return results


def decode_article_url(article):
    try:
        result = gnewsdecoder(
            article["google_news_url"],
            interval=1,
            timeout=20,
        )
        if result.get("success") and result.get("decoded_url"):
            article["url"] = result["decoded_url"]
            return article
        return None
    except Exception as error:
        print(f"[Google] [DECODER ERROR] {error}")
        return None


def extract_article(article):
    url = article["url"]

    try:
        response = requests.get(
            url,
            headers=HEADERS,
            timeout=30,
            allow_redirects=True,
        )
        if response.status_code != 200:
            return None
        if "text/html" not in response.headers.get("Content-Type", "").lower():
            return None

        extracted = trafilatura.extract(
            response.text,
            output_format="json",
            include_comments=False,
            include_tables=True,
            include_links=False,
            favor_recall=True,
            with_metadata=True,
        )
        if not extracted:
            return None

        data = json.loads(extracted)
        article_text = (data.get("text") or "").strip()
        word_count = len(article_text.split())
        if word_count < MIN_WORD_COUNT:
            return None

        article["headline"] = data.get("title") or article["headline"]
        article["article_text"] = article_text
        article["source"] = data.get("sitename") or article.get("source", "")
        article["url"] = response.url or url
        article["word_count"] = word_count
        article["extraction_status"] = "SUCCESS"
        return article

    except Exception as error:
        print(f"[Google] [EXTRACTION ERROR] {error}")
        return None


def collect_articles(existing_urls=None, existing_headlines=None):
    if existing_urls is None or existing_headlines is None:
        existing_urls, existing_headlines = get_existing_keys()

    seen_urls = set(existing_urls)
    seen_headlines = set(existing_headlines)

    extra_filters = load_extra_filters()
    print(f"[Google] Extra filters: {', '.join(extra_filters) if extra_filters else 'none (all AI news)'}")

    discovered = discover_news(seen_headlines)
    if not discovered:
        return []

    decoded_articles = []
    for article in discovered:
        decoded = decode_article_url(article)
        if decoded:
            url_key = normalize_url(decoded["url"])
            if url_key and url_key not in seen_urls:
                decoded_articles.append(decoded)
        time.sleep(1)

    print(f"[Google] Decoded {len(decoded_articles)}/{len(discovered)} URLs.")
    if not decoded_articles:
        return []

    saved_records = []
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = [
            executor.submit(extract_article, article)
            for article in decoded_articles
        ]

        for future in as_completed(futures):
            result = future.result()
            if not result or result.get("extraction_status") != "SUCCESS":
                continue

            headline = result["headline"]
            article_text = result["article_text"]
            full_text = f"{headline}\n{article_text}"

            if not is_ai_related(full_text):
                continue
            if not matches_extra_filters(full_text, extra_filters):
                continue

            url = result["url"]
            url_key = normalize_url(url)
            headline_key = normalize_headline(headline)
            if url_key in seen_urls or (headline_key and headline_key in seen_headlines):
                continue

            seen_urls.add(url_key)
            if headline_key:
                seen_headlines.add(headline_key)

            saved_records.append({
                "headline": headline,
                "slug": make_slug(headline),
                "published_at": result.get("published_at", ""),
                "url": url,
                "source": result.get("source", "") or "Google News",
                "content": article_text,
                "collected_at": datetime.now(timezone.utc).isoformat(),
            })
            print(f"[Google] [SUCCESS: {result['word_count']} words] {headline[:65]}")

    saved_records.sort(
        key=lambda item: (
            parse_date(item.get("published_at"))
            or datetime.min.replace(tzinfo=timezone.utc)
        ),
        reverse=True,
    )

    print(f"[Google] Collected {len(saved_records)} new story(s).")
    return saved_records


def main():
    records = collect_articles()
    added, combined = merge_and_save_news(records)
    print(f"[Google] Added: {len(added)} | Total stored: {len(combined)} | Output: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
