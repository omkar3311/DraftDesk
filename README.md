# DraftDesk

**AI newsroom for LinkedIn.** DraftDesk fetches recent AI news in parallel from three sources, filters and deduplicates stories, selects the top unique articles with an AI Selector agent, runs parallel LangGraph multi-agent workflows to summarize, write, review, and generate editorial artwork, and serves a FastAPI web application with daily generation schedules, a tool-enabled AI Post Editor chat, and human-in-the-loop LinkedIn publishing and scheduling.

---

## Architecture & Workflow

```text
3 Parallel News Fetchers (ThreadPoolExecutor x3):
  - news_fetcher/autonomous_observer.py  (Autonomous Observer MCP)
  - news_fetcher/web_news_fetcher.py     (DuckDuckGo News + Trafilatura, SUCCESS full-text only)
  - news_fetcher/google_news_fetcher.py  (Google News RSS + Decoder + Trafilatura, SUCCESS full-text only)
  -> Hardcoded AI_KEYWORDS (always required) + optional topic filters (data/filters.json)
  -> Strict deduplication by normalized URL & headline under threading.Lock
  -> data/news.json

3 Parallel Selector Threads (agents/selector.py):
  -> Splits unprocessed candidates round-robin into 3 disjoint buckets
  -> Each thread selects 1 unique article by ID (zero duplicate selections)

3 Parallel LangGraph Pipelines (run.py):
  START -> summarizer -> builder -> reviewer --(APPROVED or MAX_REVISIONS=2)--> image_generator -> END
                            ^          |
                            +----------+ (REVISE, up to 2 iterations)
  -> output/linkedin_posts.json + output/images/<article-slug>.png

FastAPI Web App (main.py, http://127.0.0.1:8000):
  - Dashboard (/) with real-time backend stage tracking, topic filters,
    daily generation schedules, and post cards (image + headline + Post + Schedule Post)
  - Post Detail (/posts/{article_number}) with full draft, artwork, Copy, Post,
    Schedule Post, and AI Post Editor chat with persistent history (data/chat_history.json)
  - Human-in-the-loop safeguards:
      * Save / Edit (manual tweak -> Confirm Save) / Cancel for proposed text edits
      * Keep Image / Discard for temporary regenerated preview images (`preview_*.png`)
      * Confirmation modal before publishing to LinkedIn (agents/linkedin_poster.py)
      * Background scheduler polling daily generation (data/schedules.json) and
        scheduled LinkedIn publishes (data/post_schedules.json) every 5 seconds
```

---

## Key Features

- **Triple parallel news fetchers:** Concurrently runs Autonomous Observer MCP, DuckDuckGo + Trafilatura, and Google News RSS + `googlenewsdecoder` + Trafilatura. Web and Google fetchers keep only `SUCCESS` full-text articles, skipping `FAILED` and `PARTIAL` extractions.
- **Strict deduplication:** `news_fetcher/filters.py` normalizes URLs (stripping `www.`, trailing `/`, query strings, and fragments) and headlines, deduplicating across all three fetchers and existing entries in `data/news.json` under a `threading.Lock`.
- **AI + topic filters:** Core `AI_KEYWORDS` always remain required so results stay focused on AI. Toggle **12 preset topic filters** (`india`, `company`, `security`, `startups`, `policy`, `healthcare`, `hardware`, `research`, `open source`, `robotics`, `jobs`, `finance`) or manage custom keywords stored in `data/filters.json`.
- **Groq API key fallback:** `agents/llm.py` (`GroqFallbackAgent`) invokes `GROQ_API_KEY` first across all LLM agents and automatically falls back to `GROQ_API_KEY1` if the primary key fails or hits rate limits.
- **Parallel Selector + LangGraph pipeline:** Splits unprocessed articles into 3 disjoint buckets, picks up to 3 unique stories concurrently, and executes 3 independent LangGraph workflows simultaneously (`MAX_ARTICLES = 3`, `MAX_REVISIONS = 2`).
- **Real-time backend stage tracking:** Manual **Generate Post** and scheduled runs poll `/api/status` every second to surface the active stage (**Fetch news → Select top 3 → Summarize → Write post → Review → Create image**), status message, and elapsed timer.
- **AI Post Editor chat with tools & per-post history:** On `/posts/{article_number}`, `agents/editor.py` stores per-post conversation history in `data/chat_history.json` (with a **Clear** action) and uses 5 LangChain tools from `tools/post_tools.py`:
  - `get_current_post` — inspects the current draft, headline, schedule status, and image prompt
  - `get_article_summary` — reads the source summary to keep edits grounded in facts
  - `regenerate_image_preview` — creates a temporary `preview_*.png` via Cloudflare Flux for **Keep Image / Discard** review
  - `schedule_linkedin_post` — schedules LinkedIn publishing for a future `YYYY-MM-DD` / `HH:MM`
  - `remove_linkedin_post_schedule` — cancels a pending scheduled LinkedIn publish
- **Daily generation schedules:** Add, pause, resume, or delete up to **5 daily schedules** (`data/schedules.json`) directly from the dashboard.
- **Scheduled & manual LinkedIn publishing:** Schedule any unpublished draft for a future date and time (editable or removable prior to publish) or publish immediately after confirmation. Published posts record `published`, `linkedin_post_id`, and `published_to_linkedin_at` in `output/linkedin_posts.json` and remain disabled (`Posted`) to prevent duplicate posts. Supports both image+text and text-only posts.
- **Built-in LinkedIn OAuth 2.0:** Visit `/auth/linkedin` (or click **Reconnect LinkedIn** on an expired-token banner) to obtain or refresh `LINKEDIN_ACCESS_TOKEN` in `.env`.
- **Automatic asset cache-busting:** Static CSS/JS assets append `?v=<mtime>` and generated images append `?t=<mtime>` so regenerated artwork loads immediately.

---

## Models & Services

| Component | Module | Model / Service | Provider |
| :--- | :--- | :--- | :--- |
| News Fetch (MCP) | `news_fetcher/autonomous_observer.py` | `https://autonomousobserver.com/mcp` | FastMCP |
| News Fetch (Web) | `news_fetcher/web_news_fetcher.py` | DuckDuckGo News + Trafilatura | DDGS / Trafilatura |
| News Fetch (Google) | `news_fetcher/google_news_fetcher.py` | Google News RSS + `googlenewsdecoder` + Trafilatura | Google News / Trafilatura |
| Selector | `agents/selector.py` | `openai/gpt-oss-20b` (`temp=0`) | Groq |
| Summarizer | `agents/summarizer.py` | `openai/gpt-oss-20b` (`temp=0`) | Groq |
| Builder (post + image prompt) | `agents/builder.py` | `qwen/qwen3.8-27b` (`temp=0.2`) | Groq |
| Reviewer | `agents/reviewer.py` | `openai/gpt-oss-120b` (`temp=0`) | Groq |
| Editor (chat + tools) | `agents/editor.py` | `qwen/qwen3.8-27b` (`temp=0.2`) | Groq |
| Image Generator | `agents/image_generator.py` | `@cf/black-forest-labs/flux-1-schnell` (`steps=4`) | Cloudflare Workers AI |
| LinkedIn Poster | `agents/linkedin_poster.py` | OAuth 2.0 + UGC Posts API | LinkedIn |

---

## Getting Started

### Prerequisites

- **Python 3.10+**
- **Groq API key** (plus an optional fallback key)
- **Cloudflare account ID & API token** with Workers AI access
- **LinkedIn Developer App** *(for OAuth & publishing)* with **Share on LinkedIn** and **Sign In with LinkedIn using OpenID Connect** enabled

### Installation

1. Clone the repository and enter the project directory:

```bash
git clone <your-repo-url>
cd <your-repo-directory>
```

2. Create and activate a virtual environment:

```bash
python -m venv .venv
source .venv/bin/activate
```

3. Install Python dependencies:

```bash
pip install -r requirements.txt
```

4. Create your `.env` file from `.env.example` and add your credentials:

```bash
cp .env.example .env
```

### Environment Variables

| Variable | Required | Description |
| :--- | :--- | :--- |
| `GROQ_API_KEY` | Yes | Primary API key for Groq LLM agents |
| `GROQ_API_KEY1` | No | Optional fallback Groq API key if `GROQ_API_KEY` fails or hits rate limits |
| `ACCOUNT_ID` | Yes | Cloudflare account ID for Workers AI image generation |
| `API_TOKEN` | Yes | Cloudflare API token with Workers AI permissions |
| `LINKEDIN_CLIENT_ID` | For LinkedIn | LinkedIn application client ID |
| `LINKEDIN_CLIENT_SECRET` | For LinkedIn | LinkedIn application client secret |
| `LINKEDIN_REDIRECT_URI` | For LinkedIn | OAuth callback URL (default: `http://localhost:8000/auth/linkedin/callback`) |
| `LINKEDIN_SCOPES` | For LinkedIn | OAuth scopes (default: `openid profile email w_member_social`) |
| `LINKEDIN_ACCESS_TOKEN` | Auto / Optional | Saved to `.env` automatically after completing `/auth/linkedin` |

> **LinkedIn OAuth Note:** Register `http://localhost:8000/auth/linkedin/callback` (matching `LINKEDIN_REDIRECT_URI`) as an authorized redirect URL in your LinkedIn Developer App, then open `http://localhost:8000/auth/linkedin` once while the server is running to authorize.

---

## Usage

### Web App (FastAPI)

```bash
python main.py
```

The app runs on `http://127.0.0.1:8000` (with reload enabled). If `LINKEDIN_ACCESS_TOKEN` is missing or expired, visit `http://localhost:8000/auth/linkedin` once to authorize.

### CLI Pipeline Only

Run a single fetch → select → summarize → write → review → image generation pass without starting the web UI:

```bash
python run.py
```

---

## Runtime Data & `.gitignore`

The `data/` and `output/` directories are intentionally ignored in `.gitignore` so local scraped articles, filters, schedules, chat logs, generated drafts, and artwork are not pushed to GitHub. Both directories (along with `output/images/`) are created automatically on startup and during pipeline runs.

---

## Project Structure

```text
.
├── .env.example
├── .gitignore
├── README.md
├── requirements.txt
├── config.py
├── main.py
├── run.py
├── news_fetcher/
│   ├── __init__.py
│   ├── autonomous_observer.py
│   ├── filters.py
│   ├── google_news_fetcher.py
│   └── web_news_fetcher.py
├── agents/
│   ├── __init__.py
│   ├── builder.py
│   ├── editor.py
│   ├── image_generator.py
│   ├── linkedin_poster.py
│   ├── llm.py
│   ├── reviewer.py
│   ├── selector.py
│   └── summarizer.py
├── tools/
│   ├── __init__.py
│   └── post_tools.py
├── templates/
│   ├── index.html
│   └── post.html
└── static/
    ├── app.js
    ├── post.js
    └── style.css
```

*Runtime-generated directories (gitignored): `data/` (`news.json`, `filters.json`, `schedules.json`, `post_schedules.json`, `chat_history.json`) and `output/` (`linkedin_posts.json`, `images/`).*

---

## API Routes

| Method | Route | Description |
| :--- | :--- | :--- |
| `GET` | `/` | Renders the DraftDesk dashboard |
| `GET` | `/posts/{article_number}` | Renders the post detail page with AI Post Editor chat |
| `GET` | `/api/posts` | Returns saved posts with `image_url` and `scheduled_at` (`no-store`) |
| `GET` | `/api/status` | Returns real-time pipeline status (`run_id`, `running`, `source`, `stage`, `stage_index`, `stage_message`, `started_at`, `last_result`) |
| `POST` | `/api/generate` | Runs the parallel fetch → select → LangGraph pipeline |
| `POST` | `/api/posts/{article_number}/chat` | Sends a message to the AI Editor agent, persists per-post history, returns reply + text/image proposals + schedule updates |
| `DELETE` | `/api/posts/{article_number}/chat` | Clears saved chat history for a single post |
| `POST` | `/api/posts/{article_number}/chat/{message_id}/cancel` | Marks a proposed text edit as cancelled |
| `POST` | `/api/posts/{article_number}/edit` | Saves a confirmed AI or manual edit into `output/linkedin_posts.json` |
| `POST` | `/api/posts/{article_number}/image/apply` | Replaces the post image with the approved preview PNG and updates JSON |
| `POST` | `/api/posts/{article_number}/image/discard` | Deletes a discarded preview PNG |
| `POST` | `/api/posts/{article_number}/schedule` | Schedules LinkedIn publishing (`{"date": "YYYY-MM-DD", "time": "HH:MM"}`) |
| `DELETE` | `/api/posts/{article_number}/schedule` | Removes a pending scheduled LinkedIn publish |
| `POST` | `/api/posts/{article_number}/publish` | Publishes a post (and image if present) to LinkedIn and marks it posted |
| `GET` | `/api/filters` | Lists active topic filters and 12 presets |
| `POST` | `/api/filters` | Adds a topic filter keyword saved to `data/filters.json` |
| `DELETE` | `/api/filters?keyword=...` | Removes a topic filter keyword |
| `GET` | `/api/schedules` | Lists daily generation schedules |
| `POST` | `/api/schedules` | Adds a daily generation schedule (`{"time": "HH:MM"}`, max 5) |
| `PATCH` | `/api/schedules/{schedule_id}` | Pauses or resumes a daily generation schedule |
| `DELETE` | `/api/schedules/{schedule_id}` | Removes a daily generation schedule |
| `GET` | `/auth/linkedin` | Starts the LinkedIn OAuth authorization flow |
| `GET` | `/auth/linkedin/callback` | Handles OAuth callback and saves `LINKEDIN_ACCESS_TOKEN` to `.env` |

---

## Configuration

Edit `config.py` to customize:

- **LLM & image models:** `SELECTOR_MODEL`, `SUMMARIZER_MODEL`, `BUILDER_MODEL`, `REVIEWER_MODEL`, `EDITOR_MODEL`, `IMAGE_MODEL`
- **Image generation:** `IMAGE_STEPS` (default: `4`)
- **Pipeline limits:** `MAX_ARTICLES` per run (default: `3`; set to `None` to process all new articles) and `MAX_REVISIONS` after reviewer feedback (default: `2`)
- **Scheduler limit:** `MAX_SCHEDULES` allowed in `data/schedules.json` (default: `5`)
- **Dashboard filters:** `PRESET_FILTERS` (12 built-in topic presets)
