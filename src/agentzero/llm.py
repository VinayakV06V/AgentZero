"""One place to talk to the AI model.

The rest of AgentZero only calls `llm.ask(prompt)`. This module:

1. checks a disk cache, so the same prompt is never paid for twice,
2. otherwise sends the prompt to the chosen provider (Anthropic, OpenAI, Gemini, Ollama, or a fake),
3. saves the answer and counts the tokens used.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Protocol

# Bump this if the cache format or the way prompts are sent changes,
# so old cached answers are not reused by mistake.
CACHE_VERSION = 2  # 2: Ollama answers are now repeatable (temperature 0)


class LLMError(RuntimeError):
    """The model could not give a usable answer."""


@dataclass
class Completion:
    """What a provider returns for one prompt."""

    text: str
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class Usage:
    """Running totals for one LLM object, handy for cost reports."""

    calls: int = 0  # real API calls
    cache_hits: int = 0  # answers served from disk
    input_tokens: int = 0
    output_tokens: int = 0


class Provider(Protocol):
    name: str

    def complete(self, model: str, system: str, prompt: str, max_tokens: int) -> Completion: ...


# --------------------------------------------------------------------------- providers


class AnthropicProvider:
    """Claude, through the official `anthropic` SDK (pip install -e ".[anthropic]")."""

    name = "anthropic"
    errors: tuple = ()  # what the SDK raises (bad key, rate limit, no network)

    # Models that accept server-side refusal fallbacks: if the model declines,
    # the API retries the same request on a fallback model inside the same call.
    FALLBACK_MODELS = frozenset(
        {"claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5", "claude-fable-5-1", "claude-fable-5-2"}
    )

    def __init__(self, client=None):
        if client is None:
            try:
                import anthropic
            except ImportError as err:  # pragma: no cover - depends on install
                raise LLMError('Install the SDK first: pip install -e ".[anthropic]"') from err
            # the SDK reports a missing key as a TypeError, on the first call
            self.errors = (anthropic.AnthropicError, TypeError)
            try:
                # Reads ANTHROPIC_API_KEY (or an `ant auth login` profile) from the environment.
                client = anthropic.Anthropic()
            except self.errors as err:  # no API key
                raise LLMError(str(err)) from err
        self.client = client

    def complete(self, model: str, system: str, prompt: str, max_tokens: int) -> Completion:
        kwargs = {
            "model": model,
            "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": prompt}],
        }
        if system:
            kwargs["system"] = system

        try:
            if model in self.FALLBACK_MODELS:
                response = self.client.beta.messages.create(
                    betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs
                )
            else:
                response = self.client.messages.create(**kwargs)
        except self.errors as err:
            raise LLMError(f"Anthropic: {err}") from err

        if response.stop_reason == "refusal":
            raise LLMError("The model declined to answer this prompt.")
        text = "".join(b.text for b in response.content if b.type == "text")
        return Completion(text, response.usage.input_tokens, response.usage.output_tokens)


class OpenAIProvider:
    """GPT models, through the official `openai` SDK (pip install -e ".[openai]")."""

    name = "openai"
    errors: tuple = ()  # what the SDK raises

    def __init__(self, client=None):
        if client is None:
            try:
                import openai
            except ImportError as err:  # pragma: no cover - depends on install
                raise LLMError('Install the SDK first: pip install -e ".[openai]"') from err
            self.errors = (openai.OpenAIError,)
            try:
                client = openai.OpenAI()  # reads OPENAI_API_KEY
            except self.errors as err:  # no API key
                raise LLMError(str(err)) from err
        self.client = client

    def complete(self, model: str, system: str, prompt: str, max_tokens: int) -> Completion:
        messages = [{"role": "system", "content": system}] if system else []
        messages.append({"role": "user", "content": prompt})
        try:
            response = self.client.chat.completions.create(
                model=model, messages=messages, max_completion_tokens=max_tokens
            )
        except self.errors as err:
            raise LLMError(f"OpenAI: {err}") from err
        usage = response.usage
        return Completion(
            response.choices[0].message.content or "",
            usage.prompt_tokens if usage else 0,
            usage.completion_tokens if usage else 0,
        )


class GeminiProvider:
    """Google's Gemini models over plain HTTPS. The Flash-Lite models have a free tier.

    Google may use what is sent on the free tier to improve its products, and people may read
    it: fine for the public Spider questions, not for private data.
    """

    name = "gemini"
    URL = "https://generativelanguage.googleapis.com/v1beta/models"
    TRIES = 5

    def __init__(
        self,
        api_key: str | None = None,
        min_gap_s: float = 4.2,
        sleep=time.sleep,
        tries: int = TRIES,
        timeout_s: float = 120,
        max_wait_s: float = float("inf"),
    ):
        self.api_key = api_key or os.getenv("GEMINI_API_KEY", "").strip()
        if not self.api_key:
            raise LLMError("GEMINI_API_KEY is not set. Add it to your .env file.")
        self.min_gap_s = min_gap_s  # the free tier allows about 15 requests a minute
        self.sleep = sleep
        self.tries = tries
        self.timeout_s = timeout_s  # for one request
        self.max_wait_s = max_wait_s  # give up instead of waiting longer than this
        self.last_call = float("-inf")
        self.out_of_quota = False  # today's free requests are used up: stop asking

    def complete(self, model: str, system: str, prompt: str, max_tokens: int) -> Completion:
        # No temperature: Google advises leaving it out for Gemini 3 models. Repeated
        # runs still agree, because answers come from the disk cache.
        body = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": max_tokens},
        }
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        data = self._send(model, json.dumps(body).encode())

        candidate = (data.get("candidates") or [{}])[0]
        parts = candidate.get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        if not text:
            blocked = data.get("promptFeedback", {}).get("blockReason")
            reason = blocked or candidate.get("finishReason", "no reason given")
            raise LLMError(f"Gemini gave no answer ({reason}).")
        usage = data.get("usageMetadata", {})
        return Completion(
            text,
            usage.get("promptTokenCount", 0),
            usage.get("candidatesTokenCount", 0) + usage.get("thoughtsTokenCount", 0),
        )

    def _send(self, model: str, body: bytes) -> dict:
        """POST the request; wait and try again when Google is busy or we ask too fast."""
        for attempt in range(1, self.tries + 1):
            if self.out_of_quota:
                raise LLMError("Gemini: today's free requests are used up. Try again tomorrow.")
            wait = self.last_call + self.min_gap_s - time.monotonic()
            if wait > 0:
                self.sleep(wait)
            self.last_call = time.monotonic()
            req = urllib.request.Request(
                f"{self.URL}/{model}:generateContent",
                data=body,
                headers={"Content-Type": "application/json", "x-goog-api-key": self.api_key},
            )
            try:
                with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                    return json.loads(resp.read())
            except urllib.error.HTTPError as err:
                text = err.read().decode("utf-8", errors="replace")
                if err.code == 429 and "PerDay" in text:
                    self.out_of_quota = True
                    continue
                if err.code not in (429, 500, 503) or attempt == self.tries:
                    raise LLMError(f"Gemini error {err.code}: {_google_message(text)}") from err
                asked = re.search(r'"retryDelay":\s*"([\d.]+)s"', text)
                wait = max(float(asked[1]) if asked else 0, 5 * attempt)
                if wait > self.max_wait_s:
                    raise LLMError(f"Gemini error {err.code}: {_google_message(text)}") from err
                self.sleep(wait)
            except OSError as err:  # the connection dropped or timed out
                if attempt == self.tries:
                    raise LLMError(f"Could not reach Gemini: {err}") from err
                self.sleep(5 * attempt)
        raise LLMError("Gemini: today's free requests are used up. Try again tomorrow.")


def _google_message(text: str) -> str:
    """The readable part of a Google error reply."""
    try:
        return json.loads(text)["error"]["message"]
    except (ValueError, KeyError, TypeError):
        return text.strip()[:300] or "no details"


class OllamaProvider:
    """A free model running on your own computer (https://ollama.com). No key needed."""

    name = "ollama"

    def __init__(self, url: str = "http://localhost:11434"):
        self.url = url.rstrip("/")

    def complete(self, model: str, system: str, prompt: str, max_tokens: int) -> Completion:
        messages = [{"role": "system", "content": system}] if system else []
        messages.append({"role": "user", "content": prompt})
        body = json.dumps(
            {
                "model": model,
                "messages": messages,
                "stream": False,
                # temperature 0 + fixed seed: the same prompt gives the same answer,
                # so a score change between runs comes from lessons, not from luck
                "options": {"num_predict": max_tokens, "temperature": 0, "seed": 42},
            }
        ).encode()
        req = urllib.request.Request(
            f"{self.url}/api/chat", data=body, headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(req, timeout=600) as resp:
                data = json.loads(resp.read())
        except urllib.error.HTTPError as err:  # Ollama answered, but with an error
            reason = err.read().decode("utf-8", errors="replace").strip() or err.reason
            raise LLMError(f"Ollama error {err.code}: {reason}") from err
        except OSError as err:
            raise LLMError(f"Could not reach Ollama at {self.url}. Is it running?") from err
        return Completion(
            data["message"]["content"],
            data.get("prompt_eval_count", 0),
            data.get("eval_count", 0),
        )


@dataclass
class FakeProvider:
    """For tests: answers from a fixed table, never uses the internet, costs nothing."""

    answers: dict[str, str] = field(default_factory=dict)
    default: str = "SELECT 1"
    name: str = "fake"
    calls: list[str] = field(default_factory=list)

    def complete(self, model: str, system: str, prompt: str, max_tokens: int) -> Completion:
        self.calls.append(prompt)
        text = self.answers.get(prompt, self.default)
        return Completion(text, input_tokens=len(prompt.split()), output_tokens=len(text.split()))


# --------------------------------------------------------------------------- the wrapper


class LLM:
    """Ask the model a question; answers are cached on disk by (provider, model, prompt)."""

    def __init__(
        self,
        provider: Provider,
        model: str,
        cache_dir: Path | None = None,
        max_tokens: int = 16000,
    ):
        if not model:
            raise LLMError(f"No model set for provider '{provider.name}'. Set AGENTZERO_MODEL.")
        self.provider = provider
        self.model = model
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.max_tokens = max_tokens
        self.usage = Usage()

    def _key(self, system: str, prompt: str) -> str:
        payload = json.dumps(
            {
                "v": CACHE_VERSION,
                "provider": self.provider.name,
                "model": self.model,
                "max_tokens": self.max_tokens,
                "system": system,
                "prompt": prompt,
            },
            sort_keys=True,
        )
        return hashlib.sha256(payload.encode()).hexdigest()

    def ask(self, prompt: str, system: str = "", use_cache: bool = True) -> str:
        """Return the model's answer to `prompt` as plain text."""
        key = self._key(system, prompt)
        path = self.cache_dir / f"{key}.json" if self.cache_dir else None

        if use_cache and path and path.exists():
            self.usage.cache_hits += 1
            return json.loads(path.read_text(encoding="utf-8"))["text"]

        result = self.provider.complete(self.model, system, prompt, self.max_tokens)
        self.usage.calls += 1
        self.usage.input_tokens += result.input_tokens
        self.usage.output_tokens += result.output_tokens

        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            record = {"provider": self.provider.name, "model": self.model, **asdict(result)}
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
            tmp.replace(path)
        return result.text


def make_provider(name: str, ollama_url: str = "http://localhost:11434") -> Provider:
    if name == "anthropic":
        return AnthropicProvider()
    if name == "openai":
        return OpenAIProvider()
    if name == "gemini":
        return GeminiProvider()
    if name == "ollama":
        return OllamaProvider(ollama_url)
    if name == "fake":
        return FakeProvider()
    raise LLMError(f"Unknown provider '{name}'. Use anthropic, openai, gemini or ollama.")


def make_llm(settings) -> LLM:
    """Build the LLM described by the settings in .env."""
    provider = make_provider(settings.provider, settings.ollama_url)
    return LLM(provider, settings.model, cache_dir=settings.cache_dir)
