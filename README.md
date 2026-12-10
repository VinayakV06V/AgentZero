# AgentZero

**A self-learning text-to-SQL agent that gets better from its own mistakes, with no fine-tuning.**

Most LLM agents run the same prompt every time and repeat the same errors. AgentZero keeps a
*lesson memory*: when a query fails, it writes a short rule ("when a question says *per customer*,
GROUP BY customer_id"), checks that the rule actually fixes the failure, and reuses the most
relevant rules on later questions. Every lesson is inspectable in a dashboard.

> Status: scaffold and data loader done. Next: LLM wrapper. See the [roadmap](docs/ROADMAP.md).

## How it works

```
Question ──► Agent writes SQL ──► Grader ──► Run log ──► Dashboard
                ▲   (schema + lessons)  │ fail                ▲
                │ top 3 lessons         ▼                     │
           Lesson memory ◄──── Reflect on failure             │
                └──────────── inspect, edit, delete ──────────┘
```

- **Grader:** runs the agent's SQL and the correct SQL on the same SQLite database; same rows = pass.
- **Learning:** the agent learns only from *train* questions and is scored only on unseen *test* questions.

## Results

_Coming on Day 11: learning curve (baseline vs. with memory)._

## Quick start

```bash
git clone https://github.com/VinayakV06V/AgentZero.git
cd AgentZero
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cp .env.example .env    # add your API key
pytest
python -m agentzero info
python -m agentzero data   # downloads 5 small databases, prints the train/test split
```

## Project layout

```
src/agentzero/   the agent package (cli, config; more each day)
tests/           pytest tests, run by CI on every PR
data/            benchmark databases (downloaded, not committed)
runs/            results of each eval run (not committed)
docs/ROADMAP.md  the 15-day plan
DEVLOG.md        one short entry per day
```

## License

MIT
