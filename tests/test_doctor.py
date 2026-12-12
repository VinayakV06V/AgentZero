import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from agentzero.cli import main
from agentzero.config import Settings
from agentzero.data import download_spider
from agentzero.doctor import check_data, check_provider, report, run_checks


def settings(tmp_path, provider="ollama", model="qwen2.5-coder:7b", url="http://127.0.0.1:9"):
    return Settings(
        provider=provider,
        model=model,
        data_dir=tmp_path / "data",
        runs_dir=tmp_path / "runs",
        cache_dir=tmp_path / "cache",
        ollama_url=url,
    )


@pytest.fixture
def ollama_server():
    """A tiny stand-in for Ollama that says it has one model pulled."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps({"models": [{"name": "qwen2.5-coder:7b"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def by_name(checks):
    return {c.name: c for c in checks}


def test_data_missing_then_present(tmp_path, fake_spider, monkeypatch):
    s = settings(tmp_path)
    assert not check_data(s).ok
    monkeypatch.setattr("agentzero.doctor.DEFAULT_DB_IDS", ("shop", "zoo"))
    download_spider(s.data_dir, ("shop", "zoo"), base_url=fake_spider.as_uri())
    assert check_data(s).ok


def test_ollama_not_running(tmp_path):
    checks = check_provider(settings(tmp_path))
    assert len(checks) == 1 and not checks[0].ok
    assert "SETUP_OLLAMA" in checks[0].fix


def test_ollama_running_with_model(tmp_path, ollama_server):
    checks = by_name(check_provider(settings(tmp_path, url=ollama_server)))
    assert checks["Ollama running"].ok
    assert checks["Model qwen2.5-coder:7b pulled"].ok


def test_ollama_running_without_model(tmp_path, ollama_server):
    checks = by_name(check_provider(settings(tmp_path, model="llama3", url=ollama_server)))
    model = checks["Model llama3 pulled"]
    assert not model.ok and "ollama pull llama3" in model.fix


def test_anthropic_key_missing_and_present(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    s = settings(tmp_path, provider="anthropic", model="claude-opus-5-5")
    assert not by_name(check_provider(s))["ANTHROPIC_API_KEY set"].ok
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    assert by_name(check_provider(s))["ANTHROPIC_API_KEY set"].ok


def test_openai_needs_model_name(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    s = settings(tmp_path, provider="openai", model="")
    assert not by_name(check_provider(s))["Model name set"].ok


def test_unknown_provider(tmp_path):
    [check] = check_provider(settings(tmp_path, provider="nope"))
    assert not check.ok


def test_report_lists_fixes_only_for_failures(tmp_path):
    text = report(run_checks(settings(tmp_path)))
    assert "[FAIL] Spider data downloaded" in text
    assert "fix: Run: python -m agentzero data" in text
    assert "problem(s) to fix" in text


def test_doctor_command_exit_code(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("AGENTZERO_PROVIDER", "fake")
    monkeypatch.setenv("AGENTZERO_DATA_DIR", str(tmp_path / "empty"))
    assert main(["doctor"]) == 1  # data is missing
    assert "Spider data downloaded" in capsys.readouterr().out
