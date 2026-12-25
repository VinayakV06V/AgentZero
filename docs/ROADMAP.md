# AgentZero roadmap

Rule for the whole project: the agent **learns only from train questions** and is **scored only on
test questions** it has never seen.

## Phase 1: a working agent and a baseline score

| Status | Build | Done when |
| --- | --- | --- |
| Done | Project scaffold: package, pytest, ruff, GitHub Actions CI, README | CI passes |
| Done | Data loader: Spider slice, 10 databases (5 easy, 5 hard), 200 questions split into train (140) / test (60) | A test loads one question, its schema and correct SQL |
| Done | LLM wrapper: `ask(prompt)`, provider and model from `.env`, disk cache | Same prompt twice = one API call |
| Done | Setup checker: `python -m agentzero doctor` | Every problem is shown with its fix |
| Done | Baseline agent: question + schema in, SQL out | `python -m agentzero ask "..."` prints SQL |
| Done | Grader: compare result rows (order ignored), catch errors and timeouts | Tests cover pass, wrong rows, error, timeout |

## Phase 2: the learning loop

| Status | Build | Done when |
| --- | --- | --- |
| Done | Eval runner: all test questions, results JSON in `runs/`, success rate | Baseline score in README |
| Done | Reflection: each failure becomes one "when X, do Y" lesson | Lessons saved in the lessons table |
| Done | Lesson retrieval: BM25 keyword match on the WHEN part, top 3 lessons into the prompt | A test shows the right lesson is picked |
| Done | Lesson quality: keep only lessons that fix their source question (`verify`); repeatable model answers (temperature 0) | Rejected lessons show in `lessons` |
| Done | Experience memory: practised training questions + correct SQL; 3 most similar shown as worked examples (`remember`, `eval --examples`) | Test questions never enter memory |
| Done | Learning loop: practise a chunk of training questions, remember, score on test, repeat | `python -m agentzero learn --rounds 4` logs a score per round |
| Done | Gemini provider with a free tier, to compare a stronger model | Practice 104/140, next to 98/140 for the 7B model; test 47/60 with rules and samples, next to 44/60 |
| Helps Gemini, not the 7B model | Sample rows: the first rows of each table in the prompt (`eval --samples`) | 7B: 98/140 to 99/140. Gemini with the answer rules too: 104 to 109 |
| Helps Gemini, not the 7B model | Answer rules: return only the columns asked for, in the order asked (`eval --rules`); a second score that ignores column order | 7B: 98/140 to 99/140, with sample rows 100/140. Gemini with sample rows: 104 to 109 |
| Tried and removed | Self-repair: when a query fails, the agent reads the error and fixes its SQL, at most twice | 44/60 without and with repair; practice 98/140 to 99/140 |
| | Lesson stats: count wins/losses per lesson on later runs, retire lessons that hurt | Each lesson shows its wins and losses |

## Phase 3: make it visible

| Status | Build | Done when |
| --- | --- | --- |
| Done | Learning curve: baseline vs. with memory per round (`plot` draws it as SVG) | Curve in README |
| Done | Skill version: `skill/agentzero/` (SKILL.md + one script, read-only queries, memory of confirmed answers) and a zip builder | `python skill/build_zip.py` packs it |
| Built | Website: ask a sample shop in plain English, see the answer, open the SQL, with guest and member history, or ask your own Excel, CSV, Word or SQLite files ([how](WEBSITE.md)) | Live at <https://ask-agentzero.vercel.app/> |
| Next | Dashboard: lessons with wins, losses, source; edit/delete | Shows real lessons |
| | Question explorer: prompt, lessons used, SQL, pass/fail | Click a failure, see why |
| | Experiments: 2 models, memory on vs. off | Results table in README |
| | Polish: architecture diagram, demo GIF, deploy, tag v1.0 | A stranger can try the live demo |

Stretch goal: a second domain (fixing failing unit tests).

## Workflow for every change

0. Sketch a simple flowchart of the change first
1. `git checkout main && git pull`
2. `git checkout -b feat/what-it-does` (name it after the change)
3. Build with small, clear commits
4. `pytest` and `ruff check .` pass locally
5. Push, open a PR whose title says what it adds, wait for green CI
6. Review, then squash-merge (only the repo owner merges), add an entry to `DEVLOG.md`
