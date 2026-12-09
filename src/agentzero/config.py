"""Settings read from environment variables (and a local .env file)."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    model: str
    data_dir: Path
    runs_dir: Path


def load_settings() -> Settings:
    load_dotenv(ROOT / ".env")
    return Settings(
        model=os.getenv("AGENTZERO_MODEL", "claude-haiku-5-5"),
        data_dir=Path(os.getenv("AGENTZERO_DATA_DIR", ROOT / "data")),
        runs_dir=Path(os.getenv("AGENTZERO_RUNS_DIR", ROOT / "runs")),
    )
