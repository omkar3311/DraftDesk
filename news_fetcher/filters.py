import json
import re
import threading
from pathlib import Path
from urllib.parse import urlparse, urlunparse

BASE_DIR = Path(__file__).resolve().parent.parent
OUTPUT_FILE = BASE_DIR / "data" / "news.json"
FILTERS_FILE = BASE_DIR / "data" / "filters.json"
news_file_lock = threading.Lock()

AI_KEYWORDS = [
    "artificial intelligence",
    "machine learning",
    "deep learning",
    "large language model",
    "llm",
    "generative ai",
    "ai model",
    "ai models",
    "ai agent",
    "ai agents",
    "agentic ai",
    "anthropic",
    "openai",
    "chatgpt",
    "claude",
    "gemini",
    "llama",
    "mistral",
    "copilot",
    "neural network",
    "foundation model",
    "computer vision",
    "natural language processing",
    "robotics",
    "ai-generated",
]

EXTRA_FILTER_SYNONYMS = {
    "india": [
        "india",
        "indian",
        "bengaluru",
        "bangalore",
        "mumbai",
        "delhi",
        "new delhi",
        "hyderabad",
        "pune",
        "chennai",
        "noida",
        "gurugram",
        "bharat",
    ],
    "company": [
        "company",
        "companies",
        "enterprise",
        "enterprises",
        "corporate",
        "business",
        "revenue",
        "earnings",
        "acquisition",
        "acquired",
        "merger",
        "partnership",
        "product launch",
        "layoff",
    ],
    "security": [
        "security",
        "cybersecurity",
        "cyberattack",
        "cyberattacks",
        "hack",
        "hacker",
        "hackers",
        "breach",
        "data breach",
        "vulnerability",
        "malware",
        "ransomware",
        "privacy",
        "exploit",
        "phishing",
        "scam",
    ],
    "startups": [
        "startup",
        "startups",
        "funding",
        "raised",
        "venture capital",
        "seed round",
        "series a",
        "series b",
        "series c",
        "valuation",
        "unicorn",
        "founder",
        "founders",
        "investor",
        "investors",
        "ipo",
    ],
    "policy": [
        "policy",
        "regulation",
        "regulations",
        "regulatory",
        "law",
        "laws",
        "bill",
        "legislation",
        "congress",
        "senate",
        "government",
        "federal",
        "ban",
        "compliance",
        "governance",
        "lawsuit",
        "court",
        "copyright",
        "ai safety",
        "eu ai act",
    ],
    "healthcare": [
        "healthcare",
        "health",
        "medical",
        "medicine",
        "hospital",
        "hospitals",
        "medicare",
        "patient",
        "patients",
        "clinical",
        "diagnosis",
        "biotech",
        "pharma",
        "drug",
        "fda",
    ],
    "hardware": [
        "hardware",
        "chip",
        "chips",
        "gpu",
        "gpus",
        "nvidia",
        "amd",
        "intel",
        "tsmc",
        "tpu",
        "semiconductor",
        "semiconductors",
        "silicon",
        "data center",
        "data centers",
        "datacenter",
        "server",
        "compute",
    ],
    "research": [
        "research",
        "researcher",
        "researchers",
        "paper",
        "study",
        "studies",
        "benchmark",
        "benchmarks",
        "breakthrough",
        "arxiv",
        "scientist",
        "scientists",
        "alignment",
        "evaluation",
        "reasoning",
        "model weights",
    ],
    "open source": [
        "open source",
        "open-source",
        "open weight",
        "open-weight",
        "open weights",
        "hugging face",
        "huggingface",
        "github",
        "apache 2.0",
        "mit license",
        "local llm",
        "self-hosted",
    ],
    "robotics": [
        "robot",
        "robots",
        "robotics",
        "humanoid",
        "autonomous",
        "self-driving",
        "robotaxi",
        "drone",
        "drones",
        "embodied ai",
        "factory automation",
    ],
    "jobs": [
        "job",
        "jobs",
        "layoff",
        "layoffs",
        "hiring",
        "workforce",
        "worker",
        "workers",
        "career",
        "careers",
        "employment",
        "unemployment",
        "labor",
        "salary",
        "remote work",
    ],
    "finance": [
        "finance",
        "financial",
        "bank",
        "banking",
        "fintech",
        "trading",
        "wall street",
        "stock",
        "stocks",
        "market",
        "markets",
        "insurance",
        "economy",
        "payments",
        "fraud",
    ],
}


def matches_any_keyword(text, keywords):
    text = text.lower()
    for keyword in keywords:
        pattern = r"(?<!\w)" + re.escape(keyword.lower()) + r"(?!\w)"
        if re.search(pattern, text):
            return True
    return False


def is_ai_related(text):
    return matches_any_keyword(text, AI_KEYWORDS)


def load_extra_filters():
    if not FILTERS_FILE.exists():
        return []

    try:
        with open(FILTERS_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)
            if not isinstance(data, list):
                return []
            return [
                item.strip().lower()
                for item in data
                if isinstance(item, str) and item.strip()
            ]
    except (json.JSONDecodeError, OSError):
        return []


def matches_extra_filters(text, extra_filters):
    if not extra_filters:
        return True

    expanded_terms = []
    for item in extra_filters:
        expanded_terms.extend(EXTRA_FILTER_SYNONYMS.get(item, [item]))

    return matches_any_keyword(text, expanded_terms)


def normalize_url(url):
    if not url or not isinstance(url, str):
        return ""
    parsed = urlparse(url.strip())
    host = parsed.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    path = parsed.path.rstrip("/")
    return urlunparse(("", host, path, "", "", ""))


def normalize_headline(headline):
    if not headline or not isinstance(headline, str):
        return ""
    return re.sub(r"[^a-z0-9]+", " ", headline.lower()).strip()


def load_existing_news():
    if not OUTPUT_FILE.exists():
        return []

    try:
        with open(OUTPUT_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)
            return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def save_news(news):
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_FILE, "w", encoding="utf-8") as file:
        json.dump(news, file, indent=2, ensure_ascii=False)


def dedupe_records(records, existing_records=None):
    seen_urls = set()
    seen_headlines = set()

    for item in (existing_records or []):
        if not isinstance(item, dict):
            continue
        url_key = normalize_url(item.get("url", ""))
        headline_key = normalize_headline(item.get("headline", ""))
        if url_key:
            seen_urls.add(url_key)
        if headline_key:
            seen_headlines.add(headline_key)

    unique = []
    for item in records:
        if not isinstance(item, dict):
            continue
        url_key = normalize_url(item.get("url", ""))
        headline_key = normalize_headline(item.get("headline", ""))
        if not url_key:
            continue
        if url_key in seen_urls:
            continue
        if headline_key and headline_key in seen_headlines:
            continue
        seen_urls.add(url_key)
        if headline_key:
            seen_headlines.add(headline_key)
        unique.append(item)

    return unique


def merge_and_save_news(new_records):
    with news_file_lock:
        raw_existing = load_existing_news()
        existing = dedupe_records(raw_existing)
        added = dedupe_records(new_records, existing)
        combined = existing + added
        save_news(combined)
        return added, combined


def get_existing_keys(existing_records=None):
    records = existing_records if existing_records is not None else load_existing_news()
    urls = set()
    headlines = set()
    for item in records:
        if not isinstance(item, dict):
            continue
        url_key = normalize_url(item.get("url", ""))
        headline_key = normalize_headline(item.get("headline", ""))
        if url_key:
            urls.add(url_key)
        if headline_key:
            headlines.add(headline_key)
    return urls, headlines


def make_slug(headline, fallback="ai-news"):
    cleaned = re.sub(r"[^a-z0-9]+", "-", (headline or "").lower()).strip("-")
    if not cleaned:
        return fallback
    return cleaned[:80]
