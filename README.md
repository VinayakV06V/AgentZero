# AgentZero

**A self-learning text-to-SQL agent that gets better from its own mistakes, with no fine-tuning.**

Most LLM agents run the same prompt every time and repeat the same errors. AgentZero keeps a
*lesson memory*: when a query fails, it writes a short rule ("when a question says *per customer*,
GROUP BY customer_id"), checks that the rule actually fixes the failure, and reuses the most
relevant rules on later questions. Every lesson is inspectable in a dashboard.

> Status: the learning loop works. Test score goes from 44/60 (73%) with an empty memory to
> 46/60 (77%) after practising all 140 training questions. Next: a dashboard. See the
> [roadmap](docs/ROADMAP.md).
>
> **Now on Agensi:** AgentZero is also a ready-made skill for AI assistants.
> [Get it on Agensi](https://www.agensi.io/skills/agentzero-ask-your-sqlite-database) ($5, one-time).

## Baseline score

Before any learning: **42/60 (70%)** on the 60 test questions (10 databases, local model
qwen2.5-coder:7b via Ollama, 2026-12-16). With repeatable answers (temperature 0, added later) the
same agent scores 44/60, which is round 0 of the learning curve below.

| Database | Level | Correct |
| --- | --- | --- |
| concert_singer | easy | 6/6 |
| orchestra | easy | 6/6 |
| pets_1 | easy | 5/6 |
| car_1 | easy | 4/6 |
| employee_hire_evaluation | easy | 4/6 |
| flight_2 | hard | 5/6 |
| wta_1 | hard | 4/6 |
| dog_kennels | hard | 3/6 |
| student_transcripts_tracking | hard | 3/6 |
| world_1 | hard | 2/6 |
| **Total** | | **42/60 (70%)** |

Easy databases 25/30 (83%), hard databases 17/30 (57%). Failures: 16 wrong rows, 2 SQL errors.
Reproduce with `python -m agentzero eval`.

(A first run on the 5 easy databases alone scored 27/30. That left too little room to learn,
so the 5 hard databases were added.)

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

![Learning curve: test score rises from 44/60 to 46/60 as the agent remembers more practised questions](docs/learning-curve.svg)

The agent starts with an empty memory and takes the 60-question test (round 0). Then, in each of
4 rounds, it practises 35 new training questions, remembers each one with its correct SQL, and
takes the test again. On every test question it is shown the 3 most similar questions it has
practised.

> **Being re-measured (2026-12-24).** A bug check found that 9 of the 60 test questions had a
> practice question with the same SQL in other words, so in this run the agent could be shown the
> answer to those 9. `learn` now leaves such questions out (131 practice questions instead of 140).
> The round 0 score is not affected by this; the later rounds may change.

| Round | Remembered | Practice right | Test score |
| --- | --- | --- | --- |
| 0 | 0 | - | 44/60 (73%) |
| 1 | 35 | 26/35 | 45/60 (75%) |
| 2 | 70 | 30/35 | 45/60 (75%) |
| 3 | 105 | 21/35 | 46/60 (77%) |
| 4 | 140 | 26/35 | 46/60 (77%) |

qwen2.5-coder:7b via Ollama, temperature 0, 2026-12-22. The score never drops as memory grows.
Numbers: [docs/results/learning-curve.json](docs/results/learning-curve.json). Redraw the chart
from your own run with `python -m agentzero learn` and then `python -m agentzero plot`.

What did not help: short "when X, do Y" rules written from failures. Even after keeping only the
rules that fixed their own question, they scored 43/60, below the 44/60 baseline. Worked examples
transfer better than rules for a 7B model.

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
python -m agentzero verify    # keep only lessons that fix the question they came from
python -m agentzero lessons   # list what the agent has learned, with status
python -m agentzero eval --lessons   # test score when each question gets its best 3 verified lessons
python -m agentzero ask --example world_1-0004 --lessons   # see which lessons were picked
python -m agentzero remember  # store practised training questions + correct SQL in memory
python -m agentzero memory    # what is in the memory
python -m agentzero eval --examples   # test score with 3 similar solved questions per question
python -m agentzero learn --rounds 4   # practise in rounds from an empty memory: the learning curve
python -m agentzero plot   # draw the newest learning curve to docs/learning-curve.svg
```

### Choosing the AI model

Set `AGENTZERO_PROVIDER` in `.env`:

| Provider | What you need | Default model |
| --- | --- | --- |
| `anthropic` | `ANTHROPIC_API_KEY` (or `ant auth login`) | `claude-opus-5-5` (set `AGENTZERO_MODEL=claude-haiku-5-5` for a much cheaper run) |
| `openai` | `OPENAI_API_KEY` and `AGENTZERO_MODEL` | none, name one |
| `ollama` | [Ollama](https://ollama.com) running locally, free ([setup guide](docs/SETUP_OLLAMA.md)) | `qwen2.5-coder:7b` |

Every answer is cached in `.cache/llm/`, so re-running the same prompt costs nothing.

## Use it as an AI assistant skill

`skill/agentzero/` packs the same idea as a skill for AI assistants that read `SKILL.md` files.
There the assistant writes the SQL, and one plain Python script (no installs) gives it the
schema, runs queries read-only and remembers answers the user confirmed, so similar questions get
easier. It works on any SQLite file.

The packaged skill is [on Agensi](https://www.agensi.io/skills/agentzero-ask-your-sqlite-database). To try it from this repo on a demo database:

```bash
python skill/agentzero/scripts/demo_db.py shop.sqlite
python skill/agentzero/scripts/agentzero.py schema shop.sqlite
python skill/build_zip.py   # dist/agentzero-skill.zip, ready to upload
```

## Project layout

```
src/agentzero/   the agent package (cli, config; more each day)
skill/agentzero/ the same agent as an AI assistant skill (SKILL.md + scripts)
tests/           pytest tests, run by CI on every PR
data/            benchmark databases (downloaded, not committed)
runs/            results of each eval run (not committed)
docs/ROADMAP.md  the build plan and progress
DEVLOG.md        dated notes on each change
```

## License

MIT
