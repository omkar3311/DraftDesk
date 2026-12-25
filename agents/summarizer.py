from agents.llm import build_groq_agent
from config import SUMMARIZER_MODEL

SYSTEM_PROMPT = """You are a helpful assistant that summarizes AI news articles into concise, factual summaries.
You will be given the content of a news article. Extract the key points and present them clearly:
- What happened (main announcement or news)
- Key details, numbers, or facts mentioned
- Why it matters for the AI industry or developers
- Source name or link (if provided in the input)

Keep the summary accurate, informative, and easy to understand.
Do not invent facts or add personal opinions.
"""

agent = build_groq_agent(
    model_name=SUMMARIZER_MODEL,
    temperature=0,
    system_prompt=SYSTEM_PROMPT,
)


def summarize_news(article_text):
    response = agent.invoke({
        "messages": [
            {
                "role": "user",
                "content": f"Summarize this AI news article:\n\n{article_text}",
            }
        ]
    })
    return response["messages"][-1].content
