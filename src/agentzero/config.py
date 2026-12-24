"""Settings read from environment variables (and a local .env file)."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]

# Model used when AGENTZERO_MODEL is not set. OpenAI has no default: name the model yourself.
DEFAULT_MODELS = {
    "anthropic": "claude-opus-5-5",
    "gemini": "gemini-3.5-flash-lite",
    "ollama": "qwen2.5-coder:7b",
    "fake": "fake-model",
}


@dataclass(frozen=True)
class Settings:
    provider: str
    model: str
    data_dir: Path
    runs_dir: Path
    cache_dir: Path
    ollama_url: str


def load_settings() -> Settings:
    load_dotenv(ROOT / ".env")
    provider = os.getenv("AGENTZERO_PROVIDER", "anthropic").strip().lower()
    return Settings(
        provider=provider,
        model=os.getenv("AGENTZERO_MODEL") or DEFAULT_MODELS.get(provider, ""),
        data_dir=Path(os.getenv("AGENTZERO_DATA_DIR", ROOT / "data")),
        runs_dir=Path(os.getenv("AGENTZERO_RUNS_DIR", ROOT / "runs")),
        cache_dir=Path(os.getenv("AGENTZERO_CACHE_DIR", ROOT / ".cache" / "llm")),
        ollama_url=os.getenv("OLLAMA_URL", "http://localhost:11434"),
    )
