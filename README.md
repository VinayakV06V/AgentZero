# AgentZero

**A text-to-SQL agent built to learn from its own mistakes, with no fine-tuning.**

Most LLM agents run the same prompt every time and repeat the same errors. AgentZero keeps a
*lesson memory*: when a query fails, it writes a short rule ("when a question says *per customer*,
GROUP BY customer_id"), checks that the rule actually fixes the failure, and reuses the most
relevant rules on later questions. Every lesson is inspectable in a dashboard.

> Status: best test score **47/60 (78%)** with Gemini 3.5 Flash-Lite; the free local model
> (qwen2.5-coder:7b) scores 44/60 (73%). The learning loop runs, but memory does not raise the score
> yet: still 44/60 after practising 131 questions. Next: make memory help, then a dashboard. See the
> [roadmap](docs/ROADMAP.md).
>
> **Try it live:** [ask-agentzero.vercel.app](https://ask-agentzero.vercel.app/). Ask questions about your own Excel,
> CSV, Word or SQLite files in plain English.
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

### Model and prompt

| Model | Prompt | Practice (140) | Test (60) | Test, column order ignored |
| --- | --- | --- | --- | --- |
| qwen2.5-coder:7b (local, free) | plain | 98 (70%) | 44 (73%) | 47 (78%) |
| gemini-3.5-flash-lite | plain | 104 (74%) | not run | not run |
| gemini-3.5-flash-lite | `--rules --samples` | 109 (78%) | **47 (78%)** | 51 (85%) |

`--samples` shows the agent the first rows of each table; `--rules` tells it to return only the
columns asked for, in the order asked. The setup was chosen on the practice questions, and the test
questions were then used once. Both the model and the prompt differ from the first row, and 3 more
right out of 60 is a small gain, so read it together with the practice scores. The last column scores
like Spider's official evaluation, which accepts the columns in any order; compare it only with itself.
No memory is used here. Measured 2026-12-24.

### Learning curve

![Learning curve: the test score stays between 43/60 and 45/60 as the agent remembers more practised questions](docs/learning-curve.svg)

**So far, memory makes no real difference.** The agent starts with an empty memory and takes the
60-question test (round 0). Then, in each of 4 rounds, it practises about 33 new training questions,
remembers each one with its correct SQL, and takes the test again. On every test question it is
shown the 3 most similar questions it has practised.

| Round | Remembered | Practice right | Test score |
| --- | --- | --- | --- |
| 0 | 0 | - | 44/60 (73%) |
| 1 | 33 | 23/33 | 44/60 (73%) |
| 2 | 66 | 25/33 | 45/60 (75%) |
| 3 | 99 | 19/33 | 43/60 (72%) |
| 4 | 131 | 25/32 | 44/60 (73%) |

qwen2.5-coder:7b via Ollama, temperature 0, 2026-12-24. Numbers:
[docs/results/learning-curve.json](docs/results/learning-curve.json). Redraw the chart from your own
run with `python -m agentzero learn` and then `python -m agentzero plot`.

**Correction:** an earlier version of this page showed 44/60 rising to 46/60. In that run, 9 of the 60
test questions had a practice question with the same SQL in other words, so the agent could be shown
their answers. `learn` now leaves such questions out, and the gain is gone.

Short "when X, do Y" rules written from failures did not help either: 43/60, even after keeping only
the rules that fixed their own question.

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
python -m agentzero eval --samples   # test score when the agent sees the first rows of each table
python -m agentzero eval --rules   # test score when the agent is told which columns to return
python -m agentzero learn --rounds 4   # practise in rounds from an empty memory: the learning curve
python -m agentzero plot   # draw the newest learning curve to docs/learning-curve.svg
python -m agentzero web   # the website on your own computer (needs GEMINI_API_KEY)
```

### Choosing the AI model

Set `AGENTZERO_PROVIDER` in `.env`:

| Provider | What you need | Default model |
| --- | --- | --- |
| `anthropic` | `ANTHROPIC_API_KEY` (or `ant auth login`) | `claude-opus-5-5` (set `AGENTZERO_MODEL=claude-haiku-5-5` for a much cheaper run) |
| `openai` | `OPENAI_API_KEY` and `AGENTZERO_MODEL` | none, name one |
| `gemini` | `GEMINI_API_KEY` (free tier; Google may use what you send, so no private data) | `gemini-3.5-flash-lite` |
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

## Website

Live at **[ask-agentzero.vercel.app](https://ask-agentzero.vercel.app/)**. `web/` is a website where visitors ask a made-up sample shop questions in plain English. They see the
answer first and can open the SQL to check it. They can also open their own Excel, CSV, Word
or SQLite file, which stays in their browser. Guests keep their history in the browser; members keep
it in an account (Firebase, optional). It runs on Vercel's free plan with a free Gemini key. How it
works and how to put it online: [docs/WEBSITE.md](docs/WEBSITE.md).

## Project layout

```
src/agentzero/   the agent package (cli, config; more each day)
skill/agentzero/ the same agent as an AI assistant skill (SKILL.md + scripts)
web/             the website's pages
api/             the website's question server on Vercel, and the sample shop
tests/           pytest tests, run by CI on every PR
data/            benchmark databases (downloaded, not committed)
runs/            results of each eval run (not committed)
docs/ROADMAP.md  the build plan and progress
DEVLOG.md        dated notes on each change
```

## License

MIT
