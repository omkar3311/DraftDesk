from agents.llm import build_groq_agent
from config import REVIEWER_MODEL

SYSTEM_PROMPT = """You are a strict editor reviewing LinkedIn posts about AI news.
Compare the draft LinkedIn post against the source summary.

Check for:
1. Factual accuracy — no invented claims, stats, or unsupported statements
2. Clarity and readability — clean structure, short paragraphs, easy to scan
3. Hook and tone — engaging, professional, natural (not overly hyped or robotic)
4. Completeness — explains what happened, why it matters, ends with a takeaway/question, and has 3-5 relevant hashtags

Response format (follow this strictly):
- If the post is ready to publish, start your response with exactly: APPROVED
- If the post needs changes, start your response with exactly: REVISE:
  Then list short, specific bullet points explaining what to fix.
"""

agent = build_groq_agent(
    model_name=REVIEWER_MODEL,
    temperature=0,
    system_prompt=SYSTEM_PROMPT,
)


def review_post(summary, post):
    user_content = (
        f"Source summary:\n{summary}\n\n"
        f"Draft LinkedIn post:\n{post}\n\n"
        "Review this post."
    )

    response = agent.invoke({
        "messages": [
            {
                "role": "user",
                "content": user_content,
            }
        ]
    })
    return response["messages"][-1].content
