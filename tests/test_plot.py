import json
import xml.etree.ElementTree as ET

import pytest

from agentzero.cli import main
from agentzero.plot import curve_svg, curve_table, load_curve, y_range


def make_info(passed=(44, 45, 45, 46, 46)):
    curve = []
    for i, p in enumerate(passed):
        curve.append({"round": i, "memory": 35 * i, "practised": 35 if i else 0,
                      "practice_passed": 26 if i else 0, "passed": p, "total": 60})
    return {"model": "qwen2.5-coder:7b", "curve": curve}


def test_svg_is_valid_xml_with_one_dot_per_round():
    svg = curve_svg(make_info())
    root = ET.fromstring(svg)
    ns = {"s": "http://www.w3.org/2000/svg"}
    assert len(root.findall("s:circle", ns)) == 5
    assert "44/60 (73%)" in svg and "46/60 (77%)" in svg
    assert "+2 of 60" in svg
    assert "prefers-color-scheme: dark" in svg


def test_higher_score_is_drawn_higher():
    root = ET.fromstring(curve_svg(make_info()))
    ns = {"s": "http://www.w3.org/2000/svg"}
    ys = [float(c.get("cy")) for c in root.findall("s:circle", ns)]
    assert ys[0] > ys[-1]  # SVG y grows downward
    assert ys[1] == ys[2]


def test_y_range_steps():
    assert y_range([0.73, 0.77]) == (50, 100)
    assert y_range([0.2, 0.3]) == (20, 70)
    assert y_range([0.95, 1.0]) == (50, 100)
    assert y_range([0.0, 0.05]) == (0, 50)


def test_single_round_still_draws():
    svg = curve_svg(make_info(passed=(30,)))
    ET.fromstring(svg)
    assert "30/60 (50%)" in svg


def test_table():
    table = curve_table(make_info())
    assert "| 0 | 0 | - | 44/60 (73%) |" in table
    assert "| 4 | 140 | 26/35 | 46/60 (77%) |" in table


def test_load_curve_rejects_empty(tmp_path):
    p = tmp_path / "curve.json"
    p.write_text(json.dumps({"curve": []}))
    with pytest.raises(ValueError):
        load_curve(p)


def test_plot_command_uses_newest_learn_run(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("AGENTZERO_RUNS_DIR", str(tmp_path / "runs"))
    for name, top in (("2026-01-01_000000_learn", 40), ("2026-01-02_000000_learn", 46)):
        d = tmp_path / "runs" / name
        d.mkdir(parents=True)
        (d / "curve.json").write_text(json.dumps(make_info(passed=(44, top))))
    out = tmp_path / "out" / "curve.svg"
    assert main(["plot", "--out", str(out)]) == 0
    assert "46/60 (77%)" in out.read_text()
    assert "saved:" in capsys.readouterr().out


def test_plot_command_without_runs(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("AGENTZERO_RUNS_DIR", str(tmp_path / "none"))
    assert main(["plot", "--out", str(tmp_path / "x.svg")]) == 1
    assert "learn" in capsys.readouterr().out
