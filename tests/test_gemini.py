"""The Gemini provider, with a fake web connection."""

import http.client
import io
import json
import urllib.error

import pytest

from agentzero.cli import main
from agentzero.config import load_settings
from agentzero.data import download_spider
from agentzero.doctor import check_provider
from agentzero.llm import GeminiProvider, LLMError, make_provider

OK = {
    "candidates": [{"content": {"parts": [{"text": "hmm", "thought": True}, {"text": "SELECT 1"}]},
                    "finishReason": "STOP"}],
    "usageMetadata": {"promptTokenCount": 7, "candidatesTokenCount": 3, "thoughtsTokenCount": 2},
}
TOO_FAST = '{"error": {"message": "slow down", "details": [{"retryDelay": "31s"}]}}'
DAY_USED_UP = ('{"error": {"message": "quota", "details": [{"violations": [{"quotaId": '
               '"GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}, {"retryDelay": "1s"}]}}')


@pytest.fixture
def web(monkeypatch):
    """Queue replies: a dict is an answer, (code, body) is an error. Returns (queue, requests)."""
    queue, requests = [], []

    def urlopen(req, timeout):
        requests.append(req)
        reply = queue.pop(0)
        if isinstance(reply, OSError):
            raise reply
        if isinstance(reply, tuple):
            raise urllib.error.HTTPError(req.full_url, reply[0], "", {}, io.BytesIO(reply[1].encode()))
        return io.BytesIO(json.dumps(reply).encode())

    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    return queue, requests


def provider(waits=None, gap=0.0):
    return GeminiProvider("secret", min_gap_s=gap, sleep=(waits if waits is not None else []).append)


def test_sends_the_prompt_and_reads_the_answer_without_thoughts(web):
    queue, requests = web
    queue.append(OK)
    out = provider().complete("gemini-x", "sys", "hi", 50)
    assert (out.text, out.input_tokens, out.output_tokens) == ("SELECT 1", 7, 5)
    req, body = requests[0], json.loads(requests[0].data)
    assert req.full_url.endswith("/models/gemini-x:generateContent")
    assert "secret" not in req.full_url and req.get_header("X-goog-api-key") == "secret"
    assert body["systemInstruction"]["parts"][0]["text"] == "sys"
    assert body["contents"][0]["parts"][0]["text"] == "hi"


def test_waits_as_long_as_google_asks_then_tries_again(web):
    web[0].extend([(429, TOO_FAST), (503, "busy"), OK])
    waits = []
    assert provider(waits).complete("m", "", "hi", 50).text == "SELECT 1"
    assert waits == [31.0, 10]


def test_tries_again_when_the_connection_drops(web):
    dropped = http.client.RemoteDisconnected("Remote end closed connection without response")
    web[0].extend([dropped, OK])
    waits = []
    assert provider(waits).complete("m", "", "hi", 50).text == "SELECT 1"
    assert waits == [5]
    web[0].extend([dropped] * GeminiProvider.TRIES)
    with pytest.raises(LLMError, match="Could not reach Gemini"):
        provider().complete("m", "", "hi", 50)


def test_keeps_a_gap_between_calls(web):
    web[0].extend([OK, OK])
    waits = []
    p = provider(waits, gap=100)
    p.complete("m", "", "a", 50)
    assert waits == []
    p.complete("m", "", "b", 50)
    assert len(waits) == 1 and 99 < waits[0] <= 100


def test_stops_asking_when_the_day_is_used_up(web):
    queue, requests = web
    queue.append((429, DAY_USED_UP))
    p = provider()
    for _ in range(2):
        with pytest.raises(LLMError, match="used up"):
            p.complete("m", "", "hi", 50)
    assert len(requests) == 1


def test_errors_are_readable_and_never_show_the_key(web):
    web[0].extend([(400, '{"error": {"message": "API key not valid."}}'), {"candidates": []}])
    with pytest.raises(LLMError, match="Gemini error 400: API key not valid") as err:
        provider().complete("m", "", "hi", 50)
    assert "secret" not in str(err.value)
    with pytest.raises(LLMError, match="no answer"):
        provider().complete("m", "", "hi", 50)


def test_missing_key_and_defaults(monkeypatch):
    monkeypatch.setenv("AGENTZERO_PROVIDER", "gemini")
    monkeypatch.setenv("AGENTZERO_MODEL", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    s = load_settings()
    assert s.model == "gemini-3.5-flash-lite"
    assert not check_provider(s)[0].ok
    with pytest.raises(LLMError, match="GEMINI_API_KEY"):
        make_provider("gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    assert all(c.ok for c in check_provider(s))


@pytest.fixture
def data(fake_spider, tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    download_spider(data_dir, ("shop", "zoo"), base_url=fake_spider.as_uri())
    monkeypatch.setenv("AGENTZERO_PROVIDER", "gemini")
    monkeypatch.setenv("AGENTZERO_MODEL", "m")
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setenv("AGENTZERO_DATA_DIR", str(data_dir))
    monkeypatch.setenv("AGENTZERO_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("AGENTZERO_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr("agentzero.data.DEFAULT_DB_IDS", ("shop", "zoo"))


def test_eval_says_when_the_score_is_not_final(data, web, capsys):
    web[0].append((429, DAY_USED_UP))
    assert main(["eval"]) == 0
    out = capsys.readouterr().out
    assert "no answer from the model for" in out and "used up" in out


def test_gives_up_when_the_wait_is_too_long_for_a_visitor(web):
    web[0].append((429, TOO_FAST))
    waits = []
    quick = GeminiProvider("secret", min_gap_s=0, sleep=waits.append, tries=2, max_wait_s=5)
    with pytest.raises(LLMError, match="slow down"):
        quick.complete("m", "", "hi", 50)
    assert waits == [] and len(web[1]) == 1
