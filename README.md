# DraftDesk

### AI-Powered Newsroom for LinkedIn

DraftDesk is an AI-powered newsroom that transforms the latest AI industry news into polished, editorial-quality LinkedIn posts.

It combines parallel news aggregation, intelligent article selection, multi-agent content generation, editorial review, AI image generation, and human-in-the-loop publishing into one unified FastAPI application.

Instead of manually searching for news, researching articles, writing posts, and creating visuals, DraftDesk automates the entire editorial workflow while keeping the final publishing decisions under human control.

---
# Product Demo :


https://github.com/user-attachments/assets/db8868a9-6bb3-470f-a07b-e8e14e3423f9



## Overview

**DraftDesk automates the journey from breaking news to publication-ready LinkedIn content.**

- Aggregates AI news from three independent sources.
- Filters and deduplicates articles.
- Uses an AI Selector agent to identify relevant stories.
- Runs parallel LangGraph workflows for content creation.
- Summarizes source material and generates LinkedIn posts.
- Reviews generated content and requests revisions when necessary.
- Creates editorial artwork using Cloudflare Workers AI.
- Provides an AI-powered editor for refining posts.
- Stores application data and generated images in Supabase.
- Supports manual and scheduled LinkedIn publishing.

---

## Architecture

DraftDesk is built around three major processing stages: news ingestion, multi-agent content generation, and human-controlled publishing.

### 1. News Ingestion

Three independent news fetchers execute concurrently using `ThreadPoolExecutor`.

| Fetcher | Implementation | Source |
|---|---|---|
| Autonomous Observer | `news_fetcher/autonomous_observer.py` | Autonomous Observer MCP |
| Web News Fetcher | `news_fetcher/web_news_fetcher.py` | DuckDuckGo News + Trafilatura |
| Google News Fetcher | `news_fetcher/google_news_fetcher.py` | Google News RSS + Decoder + Trafilatura |

Processing steps:

1. Fetch news concurrently from all three sources.
2. Apply mandatory `AI_KEYWORDS` and optional topic filters.
3. Normalize article URLs and headlines.
4. Remove duplicate articles using a `threading.Lock`.
5. Store collected news in the Supabase `news_fetcher` table under the `news` key.

The DuckDuckGo and Google News fetchers retain only articles with successful full-text extraction. Failed and partial extractions are skipped.

### 2. AI Article Selection

**Module:** `agents/selector.py`

Three selector threads process articles concurrently.

- Splits unprocessed candidates into three disjoint round-robin buckets.
- Each selector chooses one unique article.
- Uses article IDs to prevent duplicate selections.
- Selects up to three unique stories per generation run.

### 3. Multi-Agent Content Generation

**Orchestration:** LangGraph  
**Implementation:** `run.py`

Each selected article enters an independent LangGraph workflow.

```text
                  START
                    |
                    v
               SUMMARIZER
                    |
                    v
                 BUILDER
                    |
                    v
                 REVIEWER
                    |
             +------+------+
             |             |
          APPROVED       REVISE
             |             |
             |       Return to Builder
             |             |
             |       Max 2 Revisions
             |             |
             +------+------+
                    |
                    v
             IMAGE GENERATOR
                    |
                    v
                   END
                    |
                    v
             Supabase Storage
```

Each workflow consists of four agents:

| Agent | Responsibility |
|---|---|
| Summarizer | Extracts the important information from the source article. |
| Builder | Creates the LinkedIn post and image-generation prompt. |
| Reviewer | Evaluates content quality and requests revisions when necessary. |
| Image Generator | Generates editorial artwork for the approved post. |

Three independent LangGraph pipelines can execute simultaneously.

**Pipeline configuration:**
- Maximum articles per run: `3`
- Maximum reviewer-driven revisions: `2`
- Image generation: Cloudflare Flux Schnell

Generated images are uploaded to:

`filestore/news_fetcher/<article-slug>.png`

The corresponding public image URL is stored in Supabase.

### 4. FastAPI Web Application

**Entry point:** `main.py`

The web application provides the interface for reviewing, editing, managing, and publishing generated content.

| Page | Route | Purpose |
|---|---|---|
| Dashboard | `/` | View generated posts, pipeline progress, filters, and schedules. |
| Post Detail | `/posts/{article_number}` | View and edit individual LinkedIn posts. |

The dashboard includes:

- Post cards with generated images and headlines.
- Real-time pipeline stage tracking.
- Topic filter management.
- Daily generation schedules.
- Post publishing and scheduling controls.

The post detail page includes:

- Full generated LinkedIn content.
- Editorial artwork.
- Copy and publishing actions.
- Scheduled publishing controls.
- AI Post Editor chat with per-post conversation history.

---

## Key Features

### Parallel News Aggregation

Three independent fetchers collect AI-related news concurrently:

- Autonomous Observer MCP.
- DuckDuckGo News with Trafilatura.
- Google News RSS with `googlenewsdecoder` and Trafilatura.

Web and Google fetchers retain only successfully extracted full-text articles.

### Intelligent Filtering and Deduplication

Implemented in `news_fetcher/filters.py`.

- Mandatory `AI_KEYWORDS` keep news focused on artificial intelligence.
- URL normalization removes `www.`, trailing slashes, query strings, and fragments.
- Headline normalization identifies equivalent article titles.
- Duplicate detection works across all three fetchers and previously stored articles.
- Thread synchronization prevents concurrent duplicate insertion.

### Topic-Based News Filtering

DraftDesk includes 12 built-in topic filters:

1. India
2. Company
3. Security
4. Startups
5. Policy
6. Healthcare
7. Hardware
8. Research
9. Open Source
10. Robotics
11. Jobs
12. Finance

Users can enable, disable, and manage custom keywords through the dashboard.

Filter data is stored in Supabase under the `filters` key.

### Groq API Key Failover

Implemented in `agents/llm.py`.

The `GroqFallbackAgent` supports automatic API key fallback:

1. Attempts the primary `GROQ_API_KEY`.
2. Falls back to `GROQ_API_KEY1` when the primary key fails or encounters rate limits.

This provides an additional layer of reliability across LLM-powered agents.

### Parallel Multi-Agent Execution

DraftDesk processes up to three selected articles concurrently.

Each article receives an independent LangGraph workflow, allowing summarization, content generation, editorial review, and image generation to run independently.

### Real-Time Pipeline Tracking

The dashboard polls `/api/status` every second.

It displays the active processing stage:

`Fetch News → Select Top 3 → Summarize → Write Post → Review → Create Image`

The status response includes the current run ID, execution state, stage information, status message, start time, and last result.

### AI Post Editor

**Implementation:**
- `agents/editor.py`
- `tools/post_tools.py`

Every post has its own persistent AI conversation history.

The AI Editor can inspect the current draft, understand its source article, propose content changes, regenerate artwork, and manage scheduled publishing.

It uses five LangChain tools:

| Tool | Function |
|---|---|
| `get_current_post` | Retrieves the current draft, headline, schedule status, and image prompt. |
| `get_article_summary` | Retrieves the source article summary to keep edits grounded in facts. |
| `regenerate_image_preview` | Generates a temporary image preview using Cloudflare Flux. |
| `schedule_linkedin_post` | Schedules LinkedIn publishing for a future date and time. |
| `remove_linkedin_post_schedule` | Cancels a pending LinkedIn publishing schedule. |

Conversation history is stored in Supabase under `chat_history`.

A Clear action is available for individual post conversations.

### Human-in-the-Loop Editing

DraftDesk does not automatically apply every AI-generated change.

It includes explicit approval controls:

- Proposed text edits are saved only after clicking **Save / Confirm Save**.
- Regenerated images remain temporary until clicking **Keep Image**.
- Accepted images are uploaded to Supabase Storage.
- Discarded previews are removed.
- LinkedIn publishing requires confirmation.

This keeps users in control of the final content.

### Image Generation

**Provider:** Cloudflare Workers AI  
**Model:** `@cf/black-forest-labs/flux-1-schnell`

DraftDesk generates editorial artwork for LinkedIn posts.

The AI Editor can also regenerate images through temporary previews.

Temporary previews remain in runtime memory until accepted. Clicking **Keep Image** uploads the approved image and updates its stored URL.

### Daily Generation Scheduling

Users can create, pause, resume, and delete daily generation schedules from the dashboard.

- Maximum allowed schedules: `5`
- Schedule data is stored under the Supabase `schedules` key.
- The application scheduler checks daily generation schedules every five seconds.

### LinkedIn Publishing

Implemented in `agents/linkedin_poster.py`.

DraftDesk supports:

- Manual publishing.
- Scheduled publishing.
- Image and text posts.
- Text-only posts.
- LinkedIn OAuth 2.0 authorization.

Published posts record:

- `published`
- `linkedin_post_id`
- `published_to_linkedin_at`

Published posts are marked as **Posted** to prevent accidental duplicate publishing.

Pending publishing schedules can be edited or removed before execution.

### LinkedIn OAuth 2.0

DraftDesk includes a built-in LinkedIn authorization flow.

- `/auth/linkedin` starts authorization.
- `/auth/linkedin/callback` handles the OAuth callback.
- The access token is stored in Supabase under `linkedin_auth` or in `.env` when using local fallback storage.

The application supports reconnecting LinkedIn when the token expires.

### Automatic Asset Cache-Busting

Static CSS and JavaScript assets append modification timestamps:

`?v=<mtime>`

Generated images append:

`?t=<mtime>`

This ensures regenerated assets load without being affected by stale browser caches.

---

## Technology Stack

| Category | Technologies |
|---|---|
| Backend | Python, FastAPI |
| Frontend | HTML5, CSS3, Vanilla JavaScript, Jinja2 |
| Agent Framework | LangChain |
| Workflow Orchestration | LangGraph |
| LLM Provider | Groq |
| News Aggregation | Autonomous Observer MCP, DuckDuckGo News, Google News RSS |
| Article Extraction | Trafilatura |
| RSS Decoding | googlenewsdecoder |
| Image Generation | Cloudflare Workers AI |
| Image Model | FLUX.1 Schnell |
| Database | Supabase PostgreSQL |
| Data Storage | Supabase JSONB |
| Image Storage | Supabase Storage |
| Publishing | LinkedIn OAuth 2.0, LinkedIn UGC Posts API |
| Concurrency | Python ThreadPoolExecutor, threading.Lock |

---

## Models & Services

| Component | Module | Model / Service | Provider |
|---|---|---|---|
| News Fetch (MCP) | `news_fetcher/autonomous_observer.py` | `https://autonomousobserver.com/mcp` | FastMCP |
| News Fetch (Web) | `news_fetcher/web_news_fetcher.py` | DuckDuckGo News + Trafilatura | DDGS / Trafilatura |
| News Fetch (Google) | `news_fetcher/google_news_fetcher.py` | Google News RSS + Decoder + Trafilatura | Google News |
| Selector | `agents/selector.py` | `openai/gpt-oss-20b` | Groq |
| Summarizer | `agents/summarizer.py` | `openai/gpt-oss-20b` | Groq |
| Builder | `agents/builder.py` | `qwen/qwen3.8-27b` | Groq |
| Reviewer | `agents/reviewer.py` | `openai/gpt-oss-120b` | Groq |
| Editor | `agents/editor.py` | `qwen/qwen3.8-27b` | Groq |
| Image Generator | `agents/image_generator.py` | `@cf/black-forest-labs/flux-1-schnell` | Cloudflare Workers AI |
| LinkedIn Poster | `agents/linkedin_poster.py` | OAuth 2.0 + UGC Posts API | LinkedIn |

**Model parameters:**

| Model | Temperature | Additional Configuration |
|---|---:|---|
| Selector | `0` | Deterministic selection |
| Summarizer | `0` | Deterministic summarization |
| Builder | `0.2` | Content and image prompt generation |
| Reviewer | `0` | Editorial evaluation |
| Editor | `0.2` | Interactive content editing |
| Image Generator | — | `IMAGE_STEPS = 4` |

---

## Getting Started

### Prerequisites

Before running DraftDesk, make sure you have:

- Python 3.10 or newer.
- A Groq API key.
- A Cloudflare account with Workers AI access.
- A Supabase project.
- A LinkedIn Developer App if you want to use LinkedIn publishing.

**Supabase requirements:**

Create a table named `news_fetcher` with the following columns:

| Column | Type | Configuration |
|---|---|---|
| `key` | `TEXT` | Primary Key |
| `data` | `JSONB` | Stores application data |

Also create a public Supabase Storage bucket named `filestore`.

Supabase is optional for local execution. If credentials are not configured, DraftDesk falls back to local JSON storage in `data/` and `output/`.

### Installation

**1. Clone the repository**

```bash
git clone <your-repo-url>
cd <your-repo-directory>
```

**2. Create a virtual environment**

```bash
python -m venv .venv
```

**3. Activate the environment**

```bash
source .venv/bin/activate
```

**4. Install dependencies**

```bash
pip install -r requirements.txt
```

**5. Configure environment variables**

```bash
cp .env.example .env
```

Add your API credentials and configuration to `.env`.

---

## Environment Variables

Create a `.env` file in the project root.

| Variable | Required | Description |
|---|---|---|
| `GROQ_API_KEY` | Yes | Primary Groq API key for LLM agents. |
| `GROQ_API_KEY1` | No | Fallback Groq API key. |
| `ACCOUNT_ID` | Yes | Cloudflare account ID for Workers AI. |
| `API_TOKEN` | Yes | Cloudflare API token with Workers AI permissions. |
| `LINKEDIN_CLIENT_ID` | For LinkedIn | LinkedIn application client ID. |
| `LINKEDIN_CLIENT_SECRET` | For LinkedIn | LinkedIn application client secret. |
| `LINKEDIN_REDIRECT_URI` | For LinkedIn | OAuth callback URL. |
| `LINKEDIN_SCOPES` | For LinkedIn | OAuth permissions. |
| `LINKEDIN_ACCESS_TOKEN` | Auto / Optional | LinkedIn access token stored after authorization. |
| `SUPABASE_URL` | For deployment | Supabase project URL. |
| `SUPABASE_KEY` | For deployment | Supabase API key. |
| `SUPABASE_TABLE` | No | JSONB table name. Default: `news_fetcher`. |
| `SUPABASE_BUCKET` | No | Storage bucket name. Default: `filestore`. |
| `SUPABASE_IMAGE_FOLDER` | No | Storage folder prefix. Default: `news_fetcher`. |

**Default LinkedIn OAuth configuration:**

```env
LINKEDIN_REDIRECT_URI=http://localhost:8000/auth/linkedin/callback
LINKEDIN_SCOPES=openid profile email w_member_social
```

Register the callback URL in your LinkedIn Developer App.

Enable these LinkedIn products:

- Share on LinkedIn
- Sign In with LinkedIn using OpenID Connect

Once the application is running, visit:

`http://localhost:8000/auth/linkedin`

Complete the authorization process to obtain an access token.

---

## Running the Application

### Start the Web Application

```bash
python main.py
```

The FastAPI application runs at:

`http://127.0.0.1:8000`

Open the URL in your browser to access the DraftDesk dashboard.

If your LinkedIn access token is missing or expired, visit:

`http://localhost:8000/auth/linkedin`

### Run the CLI Pipeline

To execute a complete news-fetching and content-generation cycle without starting the web interface:

```bash
python run.py
```

This runs:

`Fetch → Select → Summarize → Build → Review → Generate Image`

### Sync Existing Local Data to Supabase

If you already have local data in `data/` and `output/`, use:

```bash
python sync_to_supabase.py
```

The synchronization script transfers existing application data to the Supabase `news_fetcher` table and generated images to:

`filestore/news_fetcher/`

---

## Supabase Data Architecture

DraftDesk uses a single PostgreSQL JSONB table for its application state.

**Table:** `news_fetcher`

| Key | Stored Data |
|---|---|
| `news` | Collected news articles |
| `filters` | Active topic filters and custom keywords |
| `schedules` | Daily generation schedules |
| `post_schedules` | Scheduled LinkedIn publishing |
| `chat_history` | AI Editor conversation history |
| `linkedin_posts` | Generated LinkedIn posts and image URLs |
| `linkedin_auth` | LinkedIn authentication information |

### Image Storage

Generated images are stored in Supabase Storage.

```text
filestore/
└── news_fetcher/
    ├── article-slug-1.png
    ├── article-slug-2.png
    └── article-slug-3.png
```

Image URLs are stored alongside their corresponding LinkedIn posts.

Regenerated previews remain temporary until the user approves them through **Keep Image**.

### Local Fallback

When `SUPABASE_URL` and `SUPABASE_KEY` are not configured, DraftDesk uses local JSON storage.

The local runtime directories are:

```text
data/
├── news.json
├── filters.json
├── schedules.json
├── post_schedules.json
└── chat_history.json

output/
├── linkedin_posts.json
└── images/
```

These runtime-generated files are excluded from Git through `.gitignore`.

---

## Project Structure

```text
DraftDesk/
│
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
│
├── news_fetcher/
│   ├── __init__.py
│   ├── autonomous_observer.py
│   ├── filters.py
│   ├── google_news_fetcher.py
│   └── web_news_fetcher.py
│
├── tools/
│   ├── __init__.py
│   └── post_tools.py
│
├── templates/
│   ├── index.html
│   └── post.html
│
├── static/
│   ├── app.js
│   ├── post.js
│   └── style.css
│
├── data/                     # Runtime data (gitignored)
│
├── output/                   # Generated posts and images (gitignored)
│
├── .env.example
├── .gitignore
├── README.md
├── requirements.txt
├── config.py
├── storage.py
├── sync_to_supabase.py
├── main.py
└── run.py
```

### Important Modules

| File | Responsibility |
|---|---|
| `main.py` | FastAPI application, routes, dashboard, and application orchestration. |
| `run.py` | News ingestion, article selection, and parallel LangGraph execution. |
| `config.py` | Model configuration, pipeline limits, filters, and Supabase settings. |
| `storage.py` | Supabase integration and application data storage. |
| `sync_to_supabase.py` | Synchronizes existing local data and images to Supabase. |
| `agents/llm.py` | LLM configuration and Groq API key fallback. |
| `news_fetcher/filters.py` | News filtering, URL normalization, and deduplication. |
| `tools/post_tools.py` | Tools used by the AI Post Editor. |

---

## API Reference

DraftDesk exposes REST API endpoints through FastAPI.

### Dashboard & Posts

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/` | Renders the DraftDesk dashboard. |
| `GET` | `/posts/{article_number}` | Renders an individual post detail page. |
| `GET` | `/api/posts` | Returns saved posts with image URLs and scheduled times. |
| `GET` | `/api/status` | Returns pipeline execution status. |
| `POST` | `/api/generate` | Starts the news-fetching and content-generation pipeline. |

### AI Post Editor

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/posts/{article_number}/chat` | Sends a message to the AI Editor. |
| `DELETE` | `/api/posts/{article_number}/chat` | Clears conversation history for a post. |
| `POST` | `/api/posts/{article_number}/chat/{message_id}/cancel` | Cancels a proposed text edit. |
| `POST` | `/api/posts/{article_number}/edit` | Saves a confirmed manual or AI-generated edit. |

### Image Management

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/posts/{article_number}/image/apply` | Applies an approved image preview. |
| `POST` | `/api/posts/{article_number}/image/discard` | Discards an image preview. |

### LinkedIn Publishing

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/posts/{article_number}/schedule` | Schedules LinkedIn publishing. |
| `DELETE` | `/api/posts/{article_number}/schedule` | Removes a pending publishing schedule. |
| `POST` | `/api/posts/{article_number}/publish` | Publishes a post to LinkedIn. |

### Topic Filters

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/filters` | Returns active filters and built-in presets. |
| `POST` | `/api/filters` | Adds a custom topic filter. |
| `DELETE` | `/api/filters?keyword=...` | Removes a topic filter. |

### Daily Generation Schedules

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/schedules` | Lists daily generation schedules. |
| `POST` | `/api/schedules` | Creates a daily generation schedule. |
| `PATCH` | `/api/schedules/{schedule_id}` | Pauses or resumes a schedule. |
| `DELETE` | `/api/schedules/{schedule_id}` | Deletes a schedule. |

### LinkedIn OAuth

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/auth/linkedin` | Starts LinkedIn OAuth authorization. |
| `GET` | `/auth/linkedin/callback` | Handles the OAuth callback and saves the access token. |

---

## Configuration

The main configuration is maintained in `config.py`.

The following settings can be customized:

| Setting | Purpose |
|---|---|
| `SELECTOR_MODEL` | Model used by the Selector agent. |
| `SUMMARIZER_MODEL` | Model used by the Summarizer agent. |
| `BUILDER_MODEL` | Model used by the Builder agent. |
| `REVIEWER_MODEL` | Model used by the Reviewer agent. |
| `EDITOR_MODEL` | Model used by the AI Editor. |
| `IMAGE_MODEL` | Cloudflare image-generation model. |
| `IMAGE_STEPS` | Number of image-generation steps. Default: `4`. |
| `MAX_ARTICLES` | Maximum articles processed per run. Default: `3`. |
| `MAX_REVISIONS` | Maximum reviewer-driven revisions. Default: `2`. |
| `MAX_SCHEDULES` | Maximum daily generation schedules. Default: `5`. |
| `PRESET_FILTERS` | Built-in dashboard topic filters. |

Set `MAX_ARTICLES` to `None` to process all new articles.

---

## Design Principles

DraftDesk follows a few important engineering principles:

**Parallelism:** Independent news sources, selectors, and article workflows execute concurrently to reduce processing time.

**Modularity:** News fetching, AI agents, publishing, storage, and web application logic are separated into dedicated modules.

**Reliability:** Groq API key fallback, strict deduplication, and persistent storage help improve application reliability.

**Human Control:** AI-generated content and artwork require explicit approval before being applied or published.

**Persistent Data:** Supabase stores application state and generated images independently of the application runtime.

**Extensibility:** The modular agent architecture makes it easier to introduce additional fetchers, agents, models, and integrations.

---


<p align="center">
  **DraftDesk — From AI News to LinkedIn Content.**
</p>
