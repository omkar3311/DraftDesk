import re

from agents.llm import build_groq_agent
from config import SELECTOR_MODEL

SYSTEM_PROMPT = """You are an AI news editor choosing the single most valuable story for a LinkedIn audience.

You will receive a list of candidate AI news articles, each with an ID, headline, source, date, and short snippet.

Pick the ONE best story based on:
1. High impact and real news value (major launches, breakthroughs, safety findings, policy, or real-world incidents)
2. Relevance to engineers, AI builders, and tech leaders
3. Concrete facts and clarity (avoid vague opinion pieces, stock clickbait, or generic listicles)
4. Freshness

Return ONLY the exact ID of the selected article — nothing else, no explanation, no quotes, no punctuation.
"""

agent = build_groq_agent(
    model_name=SELECTOR_MODEL,
    temperature=0,
    system_prompt=SYSTEM_PROMPT,
)


def select_best_news(candidates):
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]["news_id"]

    valid_ids = [item["news_id"] for item in candidates]
    lines = []
    for item in candidates:
        snippet = (item.get("content") or "").replace("\n", " ").strip()[:240]
        lines.append(
            f"ID: {item['news_id']}\n"
            f"Headline: {item.get('headline', '')}\n"
            f"Source: {item.get('source', '')}\n"
            f"Published: {item.get('published_at', '')}\n"
            f"Snippet: {snippet}"
        )

    prompt = "Select the single best AI news article ID from these candidates:\n\n" + "\n\n---\n\n".join(lines)

    try:
        response = agent.invoke({
            "messages": [
                {
                    "role": "user",
                    "content": prompt,
                }
            ]
        })
        raw = response["messages"][-1].content.strip()
        cleaned = re.sub(r"^ID:\s*", "", raw, flags=re.IGNORECASE).strip("`\"' \n")

        if cleaned in valid_ids:
            return cleaned

        for candidate_id in valid_ids:
            if candidate_id in raw:
                return candidate_id
    except Exception as error:
        print(f"[Selector] Error selecting article, using fallback: {error}")

    return valid_ids[0]
