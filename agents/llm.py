from langchain.agents import create_agent
from langchain_groq import ChatGroq

from config import GROQ_API_KEYS


class GroqFallbackAgent:
    def __init__(self, model_name, temperature, system_prompt, tools=None):
        self.model_name = model_name
        keys = GROQ_API_KEYS or [""]
        self.agents = []

        for key in keys:
            kwargs = {"model": model_name, "temperature": temperature}
            if key:
                kwargs["api_key"] = key
            model = ChatGroq(**kwargs)
            agent_kwargs = {"model": model, "system_prompt": system_prompt}
            if tools:
                agent_kwargs["tools"] = tools
            self.agents.append(create_agent(**agent_kwargs))

    def invoke(self, payload):
        last_error = None
        for index, agent in enumerate(self.agents):
            try:
                return agent.invoke(payload)
            except Exception as error:
                last_error = error
                if index < len(self.agents) - 1:
                    print(
                        f"[Groq] Key #{index + 1} failed for {self.model_name} "
                        f"({error}). Retrying with fallback key #{index + 2}..."
                    )
        raise last_error


def build_groq_agent(model_name, temperature, system_prompt, tools=None):
    return GroqFallbackAgent(
        model_name=model_name,
        temperature=temperature,
        system_prompt=system_prompt,
        tools=tools,
    )
