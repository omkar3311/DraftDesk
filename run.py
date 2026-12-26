import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable, Optional, TypedDict

from langgraph.graph import END, START, StateGraph

from agents import (
    build_linkedin_post,
    generate_image,
    generate_image_bytes,
    review_post,
    select_best_news,
    summarize_news,
)
from config import (
    IMAGES_DIR,
    MAX_ARTICLES,
    MAX_REVISIONS,
    OUTPUT_JSON_PATH,
)
from news_fetcher import (
    autonomous_observer,
    google_news_fetcher,
    web_news_fetcher,
)
from news_fetcher.filters import (
    dedupe_records,
    get_existing_keys,
    load_existing_news,
    merge_and_save_news,
    normalize_headline,
    normalize_url,
)
from storage import (
    is_remote_url,
    is_supabase_enabled,
    load_store,
    save_store,
    upload_image_bytes,
)

STAGES = {
    "fetch": 0,
    "select": 1,
    "summarize": 2,
    "build": 3,
    "review": 4,
    "image": 5,
}

FETCHERS = [
    ("MCP", autonomous_observer.collect_articles),
    ("Web Search", web_news_fetcher.collect_articles),
    ("Google News", google_news_fetcher.collect_articles),
]

progress_callback_local = threading.local()


class PostState(TypedDict):
    article_number: int
    slug: str
    headline: str
    article_text: str
    summary: str
    post: str
    image_prompt: str
    review: str
    approved: bool
    revisions: int
    image_path: str


def emit_progress(stage, message):
    callback = getattr(progress_callback_local, "fn", None)
    if callback:
        callback(stage, message)


def make_image_filename(slug, headline, article_number):
    raw = slug or headline or f"post-{article_number}"
    cleaned = re.sub(r"[^a-z0-9]+", "-", raw.lower()).strip("-")
    if not cleaned:
        cleaned = f"post-{article_number}"
    return f"{cleaned[:80]}.png"


def fetch_news(on_progress=None):
    if on_progress:
        on_progress("fetch", "Fetching AI news from MCP, Web Search, and Google News...")

    existing_urls, existing_headlines = get_existing_keys()
    collected = []
    done_count = 0
    total = len(FETCHERS)

    with ThreadPoolExecutor(max_workers=total) as executor:
        futures = {
            executor.submit(fn, existing_urls, existing_headlines): name
            for name, fn in FETCHERS
        }

        for future in as_completed(futures):
            name = futures[future]
            done_count += 1
            try:
                records = future.result() or []
                collected.extend(records)
                print(f"[Fetch] {name} returned {len(records)} new story(s).")
            except Exception as error:
                print(f"[Fetch] {name} failed: {error}")

            if on_progress:
                on_progress(
                    "fetch",
                    f"Fetching AI news ({done_count}/{total} sources done — {name} finished)...",
                )

    added, combined = merge_and_save_news(collected)
    print(f"[Fetch] Total unique new stories added: {len(added)} | Stored in news.json: {len(combined)}")
    return combined


def load_saved_posts():
    data = load_store("linkedin_posts", [], OUTPUT_JSON_PATH)
    return data if isinstance(data, list) else []


def load_articles():
    data = load_existing_news()
    if isinstance(data, list):
        return dedupe_records(data)
    if isinstance(data, dict):
        for key in ("articles", "news", "results", "items", "data"):
            if isinstance(data.get(key), list):
                return dedupe_records(data[key])
        return [data]
    return [data]


def select_articles(candidates, count, on_progress=None):
    if not candidates:
        return []

    if count is None or count <= 0:
        count = len(candidates)

    if len(candidates) <= count:
        return candidates

    id_map = {}
    indexed = []
    for i, article in enumerate(candidates, start=1):
        news_id = f"news-{i}"
        item = dict(article)
        item["news_id"] = news_id
        id_map[news_id] = article
        indexed.append(item)

    buckets = [indexed[i::count] for i in range(count) if indexed[i::count]]
    if on_progress:
        on_progress("select", f"Selector agent picking top {len(buckets)} unique stories in parallel...")

    selected_ids = []
    done_count = 0
    with ThreadPoolExecutor(max_workers=len(buckets)) as executor:
        futures = [executor.submit(select_best_news, bucket) for bucket in buckets]
        for future in as_completed(futures):
            done_count += 1
            try:
                chosen_id = future.result()
                if chosen_id and chosen_id in id_map:
                    selected_ids.append(chosen_id)
            except Exception as error:
                print(f"[Selector] Thread failed: {error}")

            if on_progress:
                on_progress(
                    "select",
                    f"Selector agent picked {done_count}/{len(buckets)} stories...",
                )

    selected = []
    seen_urls = set()
    seen_headlines = set()
    for news_id in selected_ids:
        article = id_map[news_id]
        url_key = normalize_url(article.get("url", ""))
        headline_key = normalize_headline(article.get("headline", ""))
        if url_key in seen_urls or (headline_key and headline_key in seen_headlines):
            continue
        seen_urls.add(url_key)
        if headline_key:
            seen_headlines.add(headline_key)
        selected.append(article)
        print(f"[Selector] Picked ({news_id}): {article.get('headline', '')[:70]}")

    return selected


def format_article(article):
    if isinstance(article, str):
        return article

    if isinstance(article, dict) and "content" in article:
        return (
            f"Headline: {article.get('headline', '')}\n"
            f"Source: {article.get('source', '')}\n"
            f"Published at: {article.get('published_at', '')}\n"
            f"URL: {article.get('url', '')}\n\n"
            f"{article.get('content', '')}"
        )

    return json.dumps(article, indent=2, ensure_ascii=False)


def summarizer_node(state: PostState):
    emit_progress("summarize", "Summarizing selected articles in parallel...")
    print(f"[Summarizer #{state['article_number']}] Creating summary...")
    summary = summarize_news(state["article_text"])
    return {"summary": summary}


def builder_node(state: PostState):
    emit_progress("build", "Writing LinkedIn posts and image prompts...")
    if state["review"] and state["post"]:
        print(f"[Builder #{state['article_number']}] Revising draft and image prompt...")
        result = build_linkedin_post(
            state["summary"],
            feedback=state["review"],
            previous_post=state["post"],
        )
        return {
            "post": result["post"],
            "image_prompt": result["image_prompt"],
            "revisions": state["revisions"] + 1,
        }

    print(f"[Builder #{state['article_number']}] Writing LinkedIn post and image prompt...")
    result = build_linkedin_post(state["summary"])
    return {
        "post": result["post"],
        "image_prompt": result["image_prompt"],
    }


def reviewer_node(state: PostState):
    attempt = state["revisions"] + 1
    emit_progress("review", "Reviewing drafts for accuracy and tone...")
    print(f"[Reviewer #{state['article_number']}] Reviewing draft (attempt {attempt})...")
    review = review_post(state["summary"], state["post"])
    approved = review.strip().upper().startswith("APPROVED")

    if approved:
        print(f"[Reviewer #{state['article_number']}] Approved!")

    return {"review": review, "approved": approved}


def should_revise(state: PostState):
    if state["approved"]:
        return "image_generator"
    if state["revisions"] >= MAX_REVISIONS:
        print(f"[Reviewer #{state['article_number']}] Max revisions reached. Moving to image generation.")
        return "image_generator"
    return "builder"


def image_generator_node(state: PostState):
    prompt = state["image_prompt"].strip()
    if not prompt:
        print(f"[Image #{state['article_number']}] No image prompt found. Skipping.")
        return {"image_path": ""}

    emit_progress("image", "Generating editorial images...")
    filename = make_image_filename(
        state["slug"],
        state["headline"],
        state["article_number"],
    )
    print(f"[Image #{state['article_number']}] Generating image: {filename}...")

    try:
        if is_supabase_enabled():
            image_bytes = generate_image_bytes(prompt)
            public_url = upload_image_bytes(filename, image_bytes, content_type="image/png")
            print(f"[Image #{state['article_number']}] Uploaded to Supabase Storage: {public_url}")
            return {"image_path": public_url}

        output_path = IMAGES_DIR / filename
        saved_path = generate_image(prompt, output_path)
        print(f"[Image #{state['article_number']}] Saved to {saved_path}")
        return {"image_path": str(saved_path)}
    except Exception as error:
        print(f"[Image #{state['article_number']}] Generation failed: {error}")
        return {"image_path": ""}


def build_graph():
    graph = StateGraph(PostState)

    graph.add_node("summarizer", summarizer_node)
    graph.add_node("builder", builder_node)
    graph.add_node("reviewer", reviewer_node)
    graph.add_node("image_generator", image_generator_node)

    graph.add_edge(START, "summarizer")
    graph.add_edge("summarizer", "builder")
    graph.add_edge("builder", "reviewer")
    graph.add_conditional_edges(
        "reviewer",
        should_revise,
        ["builder", "image_generator"],
    )
    graph.add_edge("image_generator", END)

    return graph.compile()


def save_results(results):
    save_store("linkedin_posts", results, OUTPUT_JSON_PATH)
    print(f"\n[Done] Saved {len(results)} post(s) to linkedin_posts store.")


def process_single_article(workflow, index, article, report_progress):
    progress_callback_local.fn = report_progress
    slug = article.get("slug", "") if isinstance(article, dict) else ""
    headline = article.get("headline", "") if isinstance(article, dict) else ""
    url = article.get("url", "") if isinstance(article, dict) else ""
    published_at = article.get("published_at", "") if isinstance(article, dict) else ""

    print(f"\n--- Article {index}: {headline} ---")
    final_state = workflow.invoke({
        "article_number": index,
        "slug": slug,
        "headline": headline,
        "article_text": format_article(article),
        "summary": "",
        "post": "",
        "image_prompt": "",
        "review": "",
        "approved": False,
        "revisions": 0,
        "image_path": "",
    })

    return {
        "article_number": index,
        "slug": slug,
        "headline": headline,
        "url": url,
        "published_at": published_at,
        "source": article.get("source", "") if isinstance(article, dict) else "",
        "summary": final_state["summary"],
        "linkedin_post": final_state["post"],
        "image_prompt": final_state["image_prompt"],
        "image_path": final_state["image_path"],
        "image_url": final_state["image_path"] if is_remote_url(final_state["image_path"]) else "",
        "review": final_state["review"],
        "approved": final_state["approved"],
        "revisions": final_state["revisions"],
    }


def run_pipeline(workflow=None, on_progress: Optional[Callable[[str, str], None]] = None):
    progress_lock = threading.Lock()
    highest_stage = {"index": -1}

    def report_progress(stage, message, force=False):
        if not on_progress:
            return
        idx = STAGES.get(stage, 0)
        with progress_lock:
            if force or idx >= highest_stage["index"]:
                highest_stage["index"] = max(highest_stage["index"], idx)
                on_progress(stage, message)

    fetch_news(on_progress=lambda s, m: report_progress(s, m, force=True))
    articles = load_articles()
    existing_posts = load_saved_posts()

    if not articles:
        return {"new_count": 0, "posts": existing_posts}

    existing_urls, existing_headlines = get_existing_keys(existing_posts)

    unprocessed = []
    for article in articles:
        if not isinstance(article, dict):
            continue
        url_key = normalize_url(article.get("url", ""))
        headline_key = normalize_headline(article.get("headline", ""))
        if url_key and url_key in existing_urls:
            continue
        if headline_key and headline_key in existing_headlines:
            continue
        unprocessed.append(article)

    if not unprocessed:
        print("[Info] No new articles to generate posts for.")
        return {"new_count": 0, "posts": existing_posts}

    target_count = MAX_ARTICLES if MAX_ARTICLES is not None else len(unprocessed)
    selected_articles = select_articles(
        unprocessed,
        target_count,
        on_progress=lambda s, m: report_progress(s, m, force=True),
    )

    if not selected_articles:
        print("[Info] Selector did not return any new articles.")
        return {"new_count": 0, "posts": existing_posts}

    if workflow is None:
        workflow = build_graph()

    start_index = max(
        (item.get("article_number", 0) for item in existing_posts if isinstance(item, dict)),
        default=0,
    ) + 1

    new_results = []
    total_selected = len(selected_articles)
    completed_count = 0

    report_progress("summarize", f"Summarizing {total_selected} selected article(s) in parallel...", force=True)

    with ThreadPoolExecutor(max_workers=total_selected) as executor:
        futures = {
            executor.submit(
                process_single_article,
                workflow,
                start_index + offset,
                article,
                report_progress,
            ): start_index + offset
            for offset, article in enumerate(selected_articles)
        }

        for future in as_completed(futures):
            index = futures[future]
            try:
                result = future.result()
                new_results.append(result)
                completed_count += 1
                report_progress(
                    "image",
                    f"Completed {completed_count}/{total_selected} post(s)...",
                )
            except Exception as error:
                print(f"[Pipeline] Article {index} failed: {error}")

    new_results.sort(key=lambda item: item["article_number"])

    for result in new_results:
        print(f"\n--- Final Post #{result['article_number']}: {result['headline']} ---")
        print(result["linkedin_post"])
        if result["image_path"]:
            print(f"Image saved: {result['image_path']}")
        print("-" * 50)

    all_posts = existing_posts + new_results
    save_results(all_posts)
    return {"new_count": len(new_results), "posts": all_posts}


def main():
    run_pipeline()


if __name__ == "__main__":
    main()
