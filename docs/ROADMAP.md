# AgentZero roadmap (15 days, one merged PR per day)

Rule for the whole project: the agent **learns only from train questions** and is **scored only on
test questions** it has never seen.

## Week 1: a working agent and a baseline score

| Day | Build | Done when |
| --- | --- | --- |
| 1 | Repo scaffold: package, pytest, ruff, GitHub Actions CI, README | CI passes |
| 2 | Data loader: Spider slice, ~100 questions split into train (70) / test (30) | A test loads one question, its schema and correct SQL |
| 3 | LLM wrapper: `ask(prompt)`, model from `.env`, disk cache | Same prompt twice = one API call |
| 4 | Baseline agent: question + schema in, SQL out | `python -m agentzero ask "..."` prints SQL |
| 5 | Grader: compare result rows (order ignored), catch errors and timeouts | Tests cover pass, wrong rows, error, timeout |

## Week 2: the learning loop

| Day | Build | Done when |
| --- | --- | --- |
| 6 | Eval runner: all test questions, results JSON in `runs/`, success rate | Baseline score in README |
| 7 | Reflection: each failure becomes one "when X, do Y" lesson | Lessons saved in the lessons table |
| 8 | Lesson retrieval: embed question, top 3 lessons into the prompt | A test shows the right lesson is picked |
| 9 | Learning loop: train round, add lessons, score on test, repeat | `python -m agentzero learn --rounds 5` logs a score per round |
| 10 | Lesson quality: keep only lessons that fix their source question; merge duplicates; count wins/losses | Dropped lessons show in logs |

## Week 3: make it visible

| Day | Build | Done when |
| --- | --- | --- |
| 11 | Learning curve PNG: baseline vs. with memory per round | Curve in README |
| 12 | Dashboard page 1: lessons with wins, losses, source; edit/delete | `streamlit run dashboard.py` shows real lessons |
| 13 | Dashboard page 2: question explorer (prompt, lessons used, SQL, pass/fail) | Click a failure, see why |
| 14 | Experiments: 2 models, memory on vs. off | Results table in README |
| 15 | Polish: architecture diagram, demo GIF, deploy dashboard, tag v1.0 | A stranger can try the live demo |

Spare days 16-18: catch-up, or a stretch goal (second domain: fixing failing unit tests).

## Daily workflow

0. Sketch a simple flowchart of the change first
1. `git checkout main && git pull`
2. `git checkout -b feat/what-it-does` (name it after the change, not the day)
3. Build with small, clear commits
4. `pytest` passes locally
5. Push, open a PR whose title says what it adds, wait for green CI
6. Review, then squash-merge (only the repo owner merges), add 2-3 lines to `DEVLOG.md`
