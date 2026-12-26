"""LangChain chat models for the graph engine, with the weather tools bound."""

from functools import lru_cache

from langchain_core.language_models import LanguageModelInput
from langchain_core.messages import AIMessage
from langchain_core.runnables import Runnable

from app.agent.tools import SPECS
from app.config import get_settings


@lru_cache
def build_model() -> Runnable[LanguageModelInput, AIMessage]:
    s = get_settings()
    if s.llm_provider == "anthropic":
        from langchain_anthropic import ChatAnthropic

        key = {"api_key": s.anthropic_api_key} if s.anthropic_api_key else {}
        model = ChatAnthropic(
            model=s.anthropic_model,
            max_tokens=16000,
            output_config={"effort": s.anthropic_effort},
            betas=["server-side-fallback-2026-07-01"],
            model_kwargs={"fallbacks": "default"},
            timeout=s.llm_timeout_s,
            max_retries=1,
            **key,
        )
        # Inputs are validated in tools.run(), so they can stream without server-side buffering.
        return model.bind_tools(
            [
                {
                    "name": t["name"],
                    "description": t["description"],
                    "input_schema": t["schema"],
                    "eager_input_streaming": True,
                }
                for t in SPECS
            ]
        )

    from langchain_ollama import ChatOllama

    model = ChatOllama(
        model=s.ollama_model,
        base_url=s.ollama_url,
        reasoning=s.ollama_think,
        temperature=0,
        num_ctx=8192,
        num_predict=2000,
        client_kwargs={"timeout": s.llm_timeout_s},
    )
    return model.bind_tools(
        [
            {
                "type": "function",
                "function": {"name": t["name"], "description": t["description"], "parameters": t["schema"]},
            }
            for t in SPECS
        ]
    )
