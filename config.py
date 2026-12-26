import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).parent
ENV_PATH = BASE_DIR / ".env"
load_dotenv(ENV_PATH)

FETCHER_DIR = BASE_DIR / "news_fetcher"
DATA_DIR = BASE_DIR / "data"
OUTPUT_DIR = BASE_DIR / "output"
IMAGES_DIR = OUTPUT_DIR / "images"
TEMPLATES_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"

BUCKET = "filestore"

FETCH_SCRIPTS = [
    FETCHER_DIR / "autonomous_observer.py",
    FETCHER_DIR / "web_news_fetcher.py",
    FETCHER_DIR / "google_news_fetcher.py",
]
NEWS_JSON_PATH = DATA_DIR / "news.json"
SCHEDULES_JSON_PATH = DATA_DIR / "schedules.json"
POST_SCHEDULES_JSON_PATH = DATA_DIR / "post_schedules.json"
FILTERS_JSON_PATH = DATA_DIR / "filters.json"
CHAT_HISTORY_JSON_PATH = DATA_DIR / "chat_history.json"
RUN_STATUS_JSON_PATH = DATA_DIR / "run_status.json"
OUTPUT_JSON_PATH = OUTPUT_DIR / "linkedin_posts.json"

GROQ_API_KEYS = [
    key
    for key in (
        os.getenv("GROQ_API_KEY", "").strip(),
        os.getenv("GROQ_API_KEY1", "").strip(),
    )
    if key
]

SELECTOR_MODEL = "openai/gpt-oss-20b"
SUMMARIZER_MODEL = "openai/gpt-oss-20b"
BUILDER_MODEL = "qwen/qwen3.8-27b"
REVIEWER_MODEL = "openai/gpt-oss-120b"
EDITOR_MODEL = "qwen/qwen3.8-27b"

CLOUDFLARE_ACCOUNT_ID = os.getenv("ACCOUNT_ID", "").strip()
CLOUDFLARE_API_TOKEN = os.getenv("API_TOKEN", "").strip()
IMAGE_MODEL = "@cf/black-forest-labs/flux-1-schnell"
IMAGE_STEPS = 4

LINKEDIN_CLIENT_ID = os.getenv("LINKEDIN_CLIENT_ID", "").strip()
LINKEDIN_CLIENT_SECRET = os.getenv("LINKEDIN_CLIENT_SECRET", "").strip()
LINKEDIN_REDIRECT_URI = os.getenv(
    "LINKEDIN_REDIRECT_URI",
    "http://localhost:8000/auth/linkedin/callback",
).strip()
LINKEDIN_SCOPES = os.getenv(
    "LINKEDIN_SCOPES",
    "openid profile email w_member_social",
).strip()

SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip()
SUPABASE_KEY = os.getenv("SUPABASE_KEY", "").strip()
SUPABASE_TABLE = os.getenv("SUPABASE_TABLE", "news_fetcher").strip() or "news_fetcher"
SUPABASE_BUCKET = os.getenv("SUPABASE_BUCKET", "filestore").strip() or "filestore"
SUPABASE_IMAGE_FOLDER = (
    os.getenv("SUPABASE_IMAGE_FOLDER", "news_fetcher").strip().strip("/")
    or "news_fetcher"
)

MAX_ARTICLES = 3
MAX_REVISIONS = 2
MAX_SCHEDULES = 5
PRESET_FILTERS = [
    "india",
    "company",
    "security",
    "startups",
    "policy",
    "healthcare",
    "hardware",
    "research",
    "open source",
    "robotics",
    "jobs",
    "finance",
]
