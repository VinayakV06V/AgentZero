# Dev log

## Day 1
- Repo scaffold: package layout, CLI with `info` command, pytest, ruff, GitHub Actions CI.

## Day 2
- Data loader: downloads 5 Spider databases + questions, loads them, and splits 100 questions
  into 70 train / 30 test (stratified by database, fixed seed). New command: `python -m agentzero data`.
- Tests build a tiny fake Spider folder on the fly, so CI never needs the internet.
