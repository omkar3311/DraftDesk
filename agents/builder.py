import re

from agents.llm import build_groq_agent
from config import BUILDER_MODEL

SYSTEM_PROMPT = """You are an expert LinkedIn content writer specializing in AI news.
Your job is to create two things from a factual AI news summary:
1. A clear, engaging LinkedIn post.
2. A concise visual prompt for generating an accompanying image with Flux.

LinkedIn post guidelines:
- Start with a strong, scroll-stopping opening line (no clickbait or cringe hype)
- Explain what happened in short, easy-to-read paragraphs or bullet points
- Highlight why it matters to engineers, builders, or businesses
- End with a thoughtful question or short takeaway to invite comments
- Include 3 to 5 relevant hashtags at the end
- Include the source link if it is present in the summary
- Stay strictly faithful to the facts in the summary — do not invent claims or numbers

Image prompt guidelines:
- Describe a clean, modern, eye-catching editorial visual that directly represents the post topic
- Include subject, visual style, lighting, and color mood
- Avoid asking for text, letters, logos, or watermarks inside the image
- Keep it under 60 words

Return your response in this exact format:
POST:
<finished LinkedIn post>

IMAGE_PROMPT:
<single paragraph image generation prompt>
"""

agent = build_groq_agent(
    model_name=BUILDER_MODEL,
    temperature=0.2,
    system_prompt=SYSTEM_PROMPT,
)


def parse_builder_output(content):
    parts = re.split(r"\*{0,2}IMAGE_PROMPT:\*{0,2}", content, maxsplit=1, flags=re.IGNORECASE)
    post_part = parts[0].strip()
    image_prompt = parts[1].strip() if len(parts) > 1 else ""
    post = re.sub(r"^\*{0,2}POST:\*{0,2}\s*", "", post_part, count=1, flags=re.IGNORECASE).strip()

    return {
        "post": post,
        "image_prompt": image_prompt,
    }


def build_linkedin_post(summary, feedback=None, previous_post=None):
    if feedback and previous_post:
        user_content = (
            f"Summary (source of truth):\n{summary}\n\n"
            f"Previous draft:\n{previous_post}\n\n"
            f"Reviewer feedback to fix:\n{feedback}\n\n"
            "Rewrite the LinkedIn post addressing all feedback while staying true to the summary, "
            "and provide a matching image prompt."
        )
    else:
        user_content = (
            "Write a LinkedIn post and an image generation prompt from this AI news summary:\n\n"
            f"{summary}"
        )

    response = agent.invoke({
        "messages": [
            {
                "role": "user",
                "content": user_content,
            }
        ]
    })
    return parse_builder_output(response["messages"][-1].content)
