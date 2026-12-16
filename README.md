# AgentZero

**A self-learning text-to-SQL agent that gets better from its own mistakes, with no fine-tuning.**

Most LLM agents run the same prompt every time and repeat the same errors. AgentZero keeps a
*lesson memory*: when a query fails, it writes a short rule ("when a question says *per customer*,
GROUP BY customer_id"), checks that the rule actually fixes the failure, and reuses the most
relevant rules on later questions. Every lesson is inspectable in a dashboard.

> Status: baseline SQL agent, grader and eval runner work (no learning yet). Next: new baseline on all 10 databases, then reflection (turn failures into lessons). See the [roadmap](docs/ROADMAP.md).

## Baseline score

First baseline, on the 5 easy databases only (30 test questions, local model qwen2.5-coder:7b via Ollama, 2026-12-14).
It was too high to leave room for learning, so 5 harder databases were added; the new baseline on all 10 is coming next.

| Database | Correct |
| --- | --- |
| car_1 | 4/6 |
| concert_singer | 6/6 |
| employee_hire_evaluation | 6/6 |
| orchestra | 6/6 |
| pets_1 | 5/6 |
| **Total** | **27/30 (90%)** |

Failures: 2 wrong rows, 1 SQL error. Reproduce with `python -m agentzero eval`.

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

_Coming soon: learning curve (baseline vs. with memory)._

## Quick start

```bash
git clone https://github.com/VinayakV06V/AgentZero.git
cd AgentZero
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev,anthropic]"   # or .[dev,openai]; Ollama needs no extra
cp .env.example .env    # pick a provider and add its API key
pytest
python -m agentzero info
python -m agentzero data   # downloads 10 Spider databases, prints the train/test split
python -m agentzero doctor   # checks Python, data and AI provider, tells you how to fix problems
python -m agentzero llm "Say hello in five words"   # checks your model setup
python -m agentzero ask --example concert_singer-0000   # agent's SQL next to the correct SQL
python -m agentzero ask "How many singers are older than 30?" --db concert_singer
python -m agentzero eval   # all 60 test questions: score, per database, why answers failed
python -m agentzero eval --split train   # the 140 training questions (lessons come from these)
python -m agentzero reflect   # each training failure becomes one WHEN/DO lesson
python -m agentzero lessons   # list what the agent has learned
```

### Choosing the AI model

Set `AGENTZERO_PROVIDER` in `.env`:

| Provider | What you need | Default model |
| --- | --- | --- |
| `anthropic` | `ANTHROPIC_API_KEY` (or `ant auth login`) | `claude-opus-5-5` (set `AGENTZERO_MODEL=claude-haiku-5-5` for a much cheaper run) |
| `openai` | `OPENAI_API_KEY` and `AGENTZERO_MODEL` | none, name one |
| `ollama` | [Ollama](https://ollama.com) running locally, free ([setup guide](docs/SETUP_OLLAMA.md)) | `qwen2.5-coder:7b` |

Every answer is cached in `.cache/llm/`, so re-running the same prompt costs nothing.

## Project layout

```
src/agentzero/   the agent package (cli, config; more each day)
tests/           pytest tests, run by CI on every PR
data/            benchmark databases (downloaded, not committed)
runs/            results of each eval run (not committed)
docs/ROADMAP.md  the build plan and progress
DEVLOG.md        dated notes on each change
```

## License

MIT
