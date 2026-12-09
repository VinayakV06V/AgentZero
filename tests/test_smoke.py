from agentzero import __version__
from agentzero.cli import main
from agentzero.config import load_settings


def test_version():
    assert __version__ == "0.1.0"


def test_settings_default_model(monkeypatch):
    monkeypatch.delenv("AGENTZERO_MODEL", raising=False)
    assert load_settings().model


def test_info_command(capsys):
    assert main(["info"]) == 0
    assert "model:" in capsys.readouterr().out
