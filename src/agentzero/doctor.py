"""`python -m agentzero doctor`: check that everything AgentZero needs is set up.

Each check prints a tick or a cross and, when something is wrong, how to fix it.
No paid API call is ever made here: for Anthropic, OpenAI and Gemini we only check that a key is set.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request
from dataclasses import dataclass

from agentzero.config import Settings
from agentzero.data import DEFAULT_DB_IDS, QUESTIONS_FILE, db_file, spider_dir


@dataclass
class Check:
    name: str
    ok: bool
    detail: str = ""  # what we found
    fix: str = ""  # what to do when not ok


def check_python() -> Check:
    v = sys.version_info
    ok = v >= (3, 11)
    return Check(
        "Python 3.11 or newer",
        ok,
        f"found {v.major}.{v.minor}.{v.micro}",
        "Install Python 3.11+ from https://www.python.org/downloads/",
    )


def check_data(s: Settings) -> Check:
    missing = [] if (spider_dir(s.data_dir) / QUESTIONS_FILE).exists() else [QUESTIONS_FILE]
    missing += [db for db in DEFAULT_DB_IDS if not db_file(s.data_dir, db).exists()]
    return Check(
        "Spider data downloaded",
        not missing,
        "all files present" if not missing else f"missing: {', '.join(missing)}",
        "Run: python -m agentzero data",
    )


def ollama_models(url: str, timeout: float = 3.0) -> list[str]:
    """Names of the models Ollama has pulled. Raises OSError if Ollama is not reachable."""
    with urllib.request.urlopen(f"{url.rstrip('/')}/api/tags", timeout=timeout) as resp:
        data = json.loads(resp.read())
    return [m.get("name", "") for m in data.get("models", [])]


def _same_model(wanted: str, have: str) -> bool:
    # Ollama adds ":latest" when no tag is given.
    def norm(name):
        return name if ":" in name else f"{name}:latest"

    return norm(wanted) == norm(have)


def check_provider(s: Settings) -> list[Check]:
    if s.provider == "ollama":
        try:
            models = ollama_models(s.ollama_url)
        except (OSError, ValueError):
            return [
                Check(
                    "Ollama running",
                    False,
                    f"nothing answered at {s.ollama_url}",
                    "Open the Ollama app (or run `ollama serve`). Guide: docs/SETUP_OLLAMA.md",
                )
            ]
        has_model = any(_same_model(s.model, m) for m in models)
        return [
            Check("Ollama running", True, s.ollama_url),
            Check(
                f"Model {s.model} pulled",
                has_model,
                f"pulled: {', '.join(models) or 'none'}",
                f"Run: ollama pull {s.model}   (slow network? see docs/SETUP_OLLAMA.md)",
            ),
        ]

    if s.provider in ("anthropic", "openai"):
        key = "ANTHROPIC_API_KEY" if s.provider == "anthropic" else "OPENAI_API_KEY"
        checks = [
            Check(
                f"{key} set",
                bool(os.getenv(key)),
                "found" if os.getenv(key) else "not set",
                f"Add {key}=... to your .env file"
                + (" (or run `ant auth login`)" if s.provider == "anthropic" else ""),
            )
        ]
        sdk = s.provider
        try:
            __import__(sdk)
            checks.append(Check(f"{sdk} SDK installed", True))
        except ImportError:
            checks.append(
                Check(f"{sdk} SDK installed", False, "", f'Run: pip install -e ".[{sdk}]"')
            )
        checks.append(
            Check(
                "Model name set",
                bool(s.model),
                s.model or "empty",
                "Set AGENTZERO_MODEL in .env",
            )
        )
        return checks

    if s.provider == "gemini":  # no SDK needed
        found = bool(os.getenv("GEMINI_API_KEY"))
        return [
            Check(
                "GEMINI_API_KEY set",
                found,
                "found" if found else "not set",
                "Get a free key at https://aistudio.google.com/apikey and add "
                "GEMINI_API_KEY=... to your .env file",
            ),
            Check("Model name set", bool(s.model), s.model or "empty", "Set AGENTZERO_MODEL in .env"),
        ]

    if s.provider == "fake":
        return [Check("Provider", True, "fake (test mode, no real model)")]

    return [
        Check(
            "Provider",
            False,
            f"unknown provider '{s.provider}'",
            "Set AGENTZERO_PROVIDER to anthropic, openai, gemini or ollama in .env",
        )
    ]


def run_checks(s: Settings) -> list[Check]:
    return [check_python(), check_data(s), *check_provider(s)]


def report(checks: list[Check]) -> str:
    lines = []
    for c in checks:
        mark = "OK  " if c.ok else "FAIL"
        lines.append(f"[{mark}] {c.name}" + (f"  ({c.detail})" if c.detail else ""))
        if not c.ok and c.fix:
            lines.append(f"       fix: {c.fix}")
    failed = sum(not c.ok for c in checks)
    lines.append("")
    lines.append("All good, ready to run." if not failed else f"{failed} problem(s) to fix.")
    return "\n".join(lines)
