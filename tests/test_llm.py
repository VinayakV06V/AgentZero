import io
import json
import threading
import urllib.error
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace as NS

import pytest

from agentzero.cli import main
from agentzero.llm import (
    LLM,
    AnthropicProvider,
    FakeProvider,
    LLMError,
    OllamaProvider,
    OpenAIProvider,
    make_provider,
)

# ---------------------------------------------------------------- cache behaviour


def test_same_prompt_twice_makes_one_call(tmp_path):
    fake = FakeProvider(answers={"hi": "hello"})
    llm = LLM(fake, "fake-model", cache_dir=tmp_path)
    assert llm.ask("hi") == "hello"
    assert llm.ask("hi") == "hello"
    assert len(fake.calls) == 1
    assert llm.usage.calls == 1 and llm.usage.cache_hits == 1


def test_cache_survives_a_new_llm_object(tmp_path):
    LLM(FakeProvider(answers={"q": "a"}), "m", cache_dir=tmp_path).ask("q")
    fake = FakeProvider()
    assert LLM(fake, "m", cache_dir=tmp_path).ask("q") == "a"
    assert fake.calls == []


def test_different_model_or_system_is_a_new_call(tmp_path):
    fake = FakeProvider()
    LLM(fake, "model-a", cache_dir=tmp_path).ask("q")
    LLM(fake, "model-b", cache_dir=tmp_path).ask("q")
    LLM(fake, "model-a", cache_dir=tmp_path).ask("q", system="be brief")
    assert len(fake.calls) == 3


def test_no_cache_flag_always_calls(tmp_path):
    fake = FakeProvider()
    llm = LLM(fake, "m", cache_dir=tmp_path)
    llm.ask("q")
    llm.ask("q", use_cache=False)
    assert len(fake.calls) == 2


def test_without_cache_dir_nothing_is_saved(tmp_path):
    fake = FakeProvider()
    llm = LLM(fake, "m")
    llm.ask("q")
    llm.ask("q")
    assert len(fake.calls) == 2


def test_tokens_are_counted(tmp_path):
    llm = LLM(FakeProvider(answers={"one two three": "four five"}), "m")
    llm.ask("one two three")
    assert (llm.usage.input_tokens, llm.usage.output_tokens) == (3, 2)


def test_missing_model_is_a_clear_error():
    with pytest.raises(LLMError, match="AGENTZERO_MODEL"):
        LLM(FakeProvider(), "")


def test_unknown_provider_is_a_clear_error():
    with pytest.raises(LLMError, match="Unknown provider"):
        make_provider("nope")


# ---------------------------------------------------------------- providers (no network)


class FakeAnthropicClient:
    """Stands in for anthropic.Anthropic(), records what was sent."""

    def __init__(self, stop_reason="end_turn"):
        self.sent = []
        reply = NS(
            stop_reason=stop_reason,
            content=[NS(type="thinking", thinking=""), NS(type="text", text="SELECT 1")],
            usage=NS(input_tokens=10, output_tokens=3),
        )

        def create(**kwargs):
            self.sent.append(kwargs)
            return reply

        self.messages = NS(create=create)
        self.beta = NS(messages=NS(create=create))


def test_anthropic_provider_reads_text_blocks_and_usage():
    client = FakeAnthropicClient()
    out = AnthropicProvider(client).complete("claude-haiku-5-5", "sys", "hi", 100)
    assert (out.text, out.input_tokens, out.output_tokens) == ("SELECT 1", 10, 3)
    sent = client.sent[0]
    assert sent["system"] == "sys" and sent["messages"][0]["content"] == "hi"
    assert "fallbacks" not in sent


def test_anthropic_provider_turns_on_fallbacks_for_opus():
    client = FakeAnthropicClient()
    AnthropicProvider(client).complete("claude-opus-5-5", "", "hi", 100)
    sent = client.sent[0]
    assert sent["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in sent["betas"]
    assert "system" not in sent


def test_anthropic_refusal_raises():
    with pytest.raises(LLMError, match="declined"):
        AnthropicProvider(FakeAnthropicClient("refusal")).complete("claude-haiku-5-5", "", "x", 10)


def test_openai_provider():
    sent = {}

    def create(**kwargs):
        sent.update(kwargs)
        return NS(
            choices=[NS(message=NS(content="SELECT 2"))],
            usage=NS(prompt_tokens=7, completion_tokens=2),
        )

    client = NS(chat=NS(completions=NS(create=create)))
    out = OpenAIProvider(client).complete("gpt-x", "sys", "hi", 50)
    assert (out.text, out.input_tokens, out.output_tokens) == ("SELECT 2", 7, 2)
    assert sent["messages"][0] == {"role": "system", "content": "sys"}
    assert sent["max_completion_tokens"] == 50


def test_ollama_provider_against_a_local_test_server():
    received = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            received.update(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            body = json.dumps(
                {"message": {"content": "SELECT 3"}, "prompt_eval_count": 5, "eval_count": 2}
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_port}"
        out = OllamaProvider(url).complete("qwen", "", "hi", 64)
    finally:
        server.shutdown()
    assert (out.text, out.input_tokens, out.output_tokens) == ("SELECT 3", 5, 2)
    assert received["stream"] is False and received["options"]["num_predict"] == 64
    assert received["options"]["temperature"] == 0  # repeatable answers


def test_ollama_not_running_is_a_clear_error():
    with pytest.raises(LLMError, match="Is it running"):
        OllamaProvider("http://127.0.0.1:9").complete("m", "", "hi", 5)


# ---------------------------------------------------------------- CLI


def test_llm_command_with_fake_provider(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("AGENTZERO_PROVIDER", "fake")
    monkeypatch.delenv("AGENTZERO_MODEL", raising=False)
    monkeypatch.setenv("AGENTZERO_CACHE_DIR", str(tmp_path))
    assert main(["llm", "hello"]) == 0
    first = capsys.readouterr().out
    assert "SELECT 1" in first and "fake API" in first
    assert main(["llm", "hello"]) == 0
    assert "cache (free)" in capsys.readouterr().out


def test_provider_errors_become_llm_errors():
    """A rate limit or a missing key must fail one question, not crash a whole run."""
    class RateLimit(Exception):
        pass

    def fail(**kwargs):
        raise RateLimit("slow down")

    anthropic = AnthropicProvider(NS(messages=NS(create=fail), beta=NS(messages=NS(create=fail))))
    openai = OpenAIProvider(NS(chat=NS(completions=NS(create=fail))))
    anthropic.errors = openai.errors = (RateLimit,)
    for provider in (anthropic, openai):
        with pytest.raises(LLMError, match="slow down"):
            provider.complete("some-model", "", "hi", 100)


def test_ollama_missing_model_says_so(monkeypatch):
    def missing(*args, **kwargs):
        raise urllib.error.HTTPError("u", 404, "Not Found", {}, io.BytesIO(
            b'{"error": "model \'x\' not found"}'))

    monkeypatch.setattr("urllib.request.urlopen", missing)
    with pytest.raises(LLMError, match="model 'x' not found"):
        OllamaProvider().complete("x", "", "hi", 100)
