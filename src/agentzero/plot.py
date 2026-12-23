"""Draw the learning curve as an SVG picture, with no plotting library.

    curve.json (from `learn`)  ->  curve_svg()  ->  learning-curve.svg

x axis: training questions remembered when the test was taken.
y axis: test score (%). A dashed line marks round 0, the score with an empty memory.
The SVG follows the viewer's light or dark mode, so it reads well in a GitHub README.
"""

from __future__ import annotations

import json
from pathlib import Path
from xml.sax.saxutils import escape

WIDTH, HEIGHT = 720, 400
LEFT, RIGHT, TOP, BOTTOM = 64, 120, 72, 56  # margins around the plot area

STYLE = """
  .bg { fill: #ffffff; }
  .title { fill: #191919; font: 600 17px sans-serif; }
  .sub, .tick, .axis-name { fill: #666666; font: 13px sans-serif; }
  .label { fill: #191919; font: 600 13px sans-serif; }
  .note { fill: #666666; font: 12px sans-serif; }
  .grid { stroke: #e5e5e5; stroke-width: 1; }
  .axis { stroke: #b3b3b3; stroke-width: 1; }
  .base { stroke: #8c8c8c; stroke-width: 1.5; stroke-dasharray: 5 4; fill: none; }
  .line { stroke: #257de0; stroke-width: 2; fill: none; }
  .dot { fill: #257de0; stroke: #ffffff; stroke-width: 2; }
  @media (prefers-color-scheme: dark) {
    .bg { fill: #191919; }
    .title, .label { fill: #efefef; }
    .sub, .tick, .axis-name, .note { fill: #9c9c9c; }
    .grid { stroke: #333333; }
    .axis { stroke: #555555; }
    .base { stroke: #7a7a7a; }
    .line { stroke: #338ced; }
    .dot { fill: #338ced; stroke: #191919; }
  }
"""


def load_curve(path: Path) -> dict:
    """Read a curve.json written by `python -m agentzero learn`."""
    info = json.loads(Path(path).read_text(encoding="utf-8"))
    if not info.get("curve"):
        raise ValueError(f"{path} has no curve in it")
    return info


def y_range(scores: list[float]) -> tuple[int, int]:
    """Axis limits in whole 10% steps, at least 50 points tall, never past 0..100."""
    low = max(0, min(int(min(scores) * 100) // 10 * 10, 50))
    high = min(100, max(-(-int(max(scores) * 100 + 1) // 10) * 10, low + 50))
    return low, high


def curve_svg(info: dict) -> str:
    """The learning curve as a standalone SVG document."""
    curve = info["curve"]
    scores = [r["passed"] / r["total"] for r in curve]
    memory = [r["memory"] for r in curve]
    low, high = y_range(scores)
    plot_w, plot_h = WIDTH - LEFT - RIGHT, HEIGHT - TOP - BOTTOM
    max_mem = max(memory) or 1

    def x(m: int) -> float:
        return LEFT + plot_w * m / max_mem

    def y(score: float) -> float:
        return TOP + plot_h * (1 - (score * 100 - low) / (high - low))

    first, last = curve[0], curve[-1]
    gain = last["passed"] - first["passed"]
    model = info.get("model", "")
    out = [
        (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" '
         f'width="{WIDTH}" height="{HEIGHT}" role="img" aria-labelledby="t d">'),
        f"<style>{STYLE}</style>",
        '<title id="t">AgentZero learning curve</title>',
        '<desc id="d">Test score by round: '
        + ", ".join(f"{r['memory']} remembered: {r['passed']}/{r['total']}" for r in curve)
        + "</desc>",
        f'<rect class="bg" width="{WIDTH}" height="{HEIGHT}" rx="8"/>',
        f'<text class="title" x="{LEFT}" y="30">Test score as the agent practises</text>',
        f'<text class="sub" x="{LEFT}" y="50">{gain:+d} of {last["total"]} test questions '
        f"from round 0 to round {last['round']}"
        + (f" · {escape(model)}" if model else "")
        + "</text>",
    ]
    for pct in range(low, high + 1, 10):
        gy = y(pct / 100)
        out.append(f'<line class="grid" x1="{LEFT}" x2="{LEFT + plot_w}" y1="{gy:.1f}" '
                   f'y2="{gy:.1f}"/>')
        out.append(f'<text class="tick" x="{LEFT - 8}" y="{gy + 4:.1f}" '
                   f'text-anchor="end">{pct}%</text>')
    base_y = TOP + plot_h
    out.append(f'<line class="axis" x1="{LEFT}" x2="{LEFT + plot_w}" y1="{base_y}" '
               f'y2="{base_y}"/>')
    for m in memory:
        out.append(f'<text class="tick" x="{x(m):.1f}" y="{base_y + 20}" '
                   f'text-anchor="middle">{m}</text>')
    out.append(f'<text class="axis-name" x="{LEFT + plot_w / 2:.1f}" y="{HEIGHT - 10}" '
               f'text-anchor="middle">training questions remembered</text>')

    by = y(scores[0])
    out.append(f'<line class="base" x1="{LEFT}" x2="{LEFT + plot_w}" y1="{by:.1f}" '
               f'y2="{by:.1f}"/>')
    out.append(f'<text class="note" x="{LEFT + plot_w + 10}" y="{by + 16:.1f}">'
               f"no memory</text>")

    points = " ".join(f"{x(m):.1f},{y(s):.1f}" for m, s in zip(memory, scores, strict=True))
    out.append(f'<polyline class="line" points="{points}"/>')
    for r, m, s in zip(curve, memory, scores, strict=True):
        out.append(f'<circle class="dot" cx="{x(m):.1f}" cy="{y(s):.1f}" r="5">'
                   f"<title>round {r['round']}: {m} remembered, "
                   f"{r['passed']}/{r['total']} ({s:.0%})</title></circle>")
    # Direct labels on the first point (above it) and the last point (to its right).
    ends = [(last, scores[-1], x(memory[-1]) + 12, y(scores[-1]) + 4)]
    if len(curve) > 1:
        ends.insert(0, (first, scores[0], x(memory[0]) + 10, y(scores[0]) - 12))
    for r, s, lx, ly in ends:
        out.append(f'<text class="label" x="{lx:.1f}" y="{ly:.1f}">'
                   f"{r['passed']}/{r['total']} ({s:.0%})</text>")
    out.append("</svg>")
    return "\n".join(out) + "\n"


def curve_table(info: dict) -> str:
    """The same numbers as a Markdown table, for the README."""
    rows = ["| Round | Remembered | Practice right | Test score |", "| --- | --- | --- | --- |"]
    for r in info["curve"]:
        practice = f"{r['practice_passed']}/{r['practised']}" if r["practised"] else "-"
        score = r["passed"] / r["total"]
        rows.append(f"| {r['round']} | {r['memory']} | {practice} | "
                    f"{r['passed']}/{r['total']} ({score:.0%}) |")
    return "\n".join(rows)
