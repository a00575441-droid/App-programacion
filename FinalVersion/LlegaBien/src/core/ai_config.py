"""Configuración local. Las credenciales nunca forman parte de repr ni errores."""
from dataclasses import dataclass, field
from pathlib import Path
import os

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class AIConfig:
    api_key: str = field(default="", repr=False)
    model: str = "gpt-5.4-mini"
    provider: str = "openai"
    max_output_tokens: int = 1800
    max_requests_per_query: int = 6
    max_requests_per_session: int = 30
    max_tool_calls: int = 6
    timeout_seconds: int = 35
    history_turns: int = 6
    reasoning_effort: str = "none"


def load_config(env_path=None):
    from dotenv import load_dotenv
    load_dotenv(env_path or ROOT / ".env", override=False)

    def integer(name, default, lower, upper):
        try:
            value = int(os.getenv(name, str(default)))
        except ValueError:
            raise ValueError(f"{name} debe ser un entero.") from None
        if not lower <= value <= upper:
            raise ValueError(f"{name} debe estar entre {lower} y {upper}.")
        return value

    provider = os.getenv("AI_PROVIDER", "openai").strip().lower()
    if provider != "openai":
        raise ValueError("AI_PROVIDER debe ser openai. Las consultas locales siguen disponibles.")
    model = os.getenv("OPENAI_MODEL", "gpt-5.4-mini").strip()
    if not model or len(model) > 100:
        raise ValueError("OPENAI_MODEL no es válido.")
    effort = os.getenv("AI_REASONING_EFFORT", "none").strip()
    if effort not in ("none", "minimal", "low", "medium", "high", "xhigh"):
        raise ValueError("AI_REASONING_EFFORT no es válido para Responses API.")
    return AIConfig(
        api_key=os.getenv("OPENAI_API_KEY", "").strip(), model=model, provider=provider,
        max_output_tokens=integer("AI_MAX_OUTPUT_TOKENS", 1800, 32, 8000),
        max_requests_per_query=integer("AI_MAX_REQUESTS_PER_QUERY", 6, 1, 8),
        max_requests_per_session=integer("AI_MAX_REQUESTS_PER_SESSION", 30, 1, 200),
        max_tool_calls=integer("AI_MAX_TOOL_CALLS", 6, 1, 20),
        timeout_seconds=integer("AI_TIMEOUT_SECONDS", 35, 5, 120),
        history_turns=integer("AI_HISTORY_TURNS", 6, 1, 12), reasoning_effort=effort)
