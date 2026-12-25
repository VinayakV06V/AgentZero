# Dev log

## 2026-12-25: ask your own Excel, CSV, Word or SQLite files
- Members can open many files and ask across them; guests use one at a time. Matching columns are found
  from the values and sent as links, because the names alone (`ID`, `Customer ID`) can mislead.
- "My own data" on the Ask page. The file opens in the browser and is never uploaded: only the
  question and the table and column names are sent, plus 3 example rows if the visitor allows it.
- The server returns only SQL. It runs on the visitor's side in SQLite (WebAssembly), read-only, with
  a 10 second limit.
- Messy spreadsheets: titles above the headings, total lines, amounts and dates typed as text.
- The Ask page opens on your own data. The example shop moved to a link beside Privacy and shows its tables first.
- Answers are saved only when you press Save answer, and any answer can be downloaded as CSV.
- Not measured yet: how often the answers are right on people's own files.

## 2026-12-24: website pages, accounts and history
- The answer comes first; the SQL opens with a button (a setting can keep it open).
- New pages, all in one page load so the 3D shape carries over: ask, about, history, profile, log
  in, create account, privacy. Each page has its own shape (question mark, clock, key, person).
- Guests' history stays in their browser. Members' history is in Firebase, where `firestore.rules`
  lets each member open only their own. Accounts stay off until `web/config.js` has a project.
- A new account asks for name, age, SQL level, and optionally phone and work. The profile has avatars,
  photo upload, numbers and a download of your data. A practice account works on localhost.
- Speed: shapes change on the graphics card, the page draws less when frames come late and rests
  when nobody moves, and `GET /api/ask` wakes the server before the first question.

## 2026-12-24: a website people can try
- `web/`: black and gold 3D page (three.js) with a question box. Four sample questions have saved
  answers; anything else goes to `POST /api/ask`.
- `src/agentzero/web.py`: Gemini with `--rules --samples` writes the SQL, which runs read-only on
  the made-up shop with limits on time, rows and text length. If the SQL fails, the page says so.
- `python -m agentzero web` runs the same thing locally; `vercel.json` and `api/ask.py` run it on
  Vercel. Setup steps and the free key's rules are in docs/WEBSITE.md.
- `grader.run_query` now shares its guarded code with the website (`grader.fetch`).

## 2026-12-24: Gemini, to compare a stronger model
- Practice scores with the local 7B model: 98/140 plain, 99 with sample rows, 99 with the answer
  rules, 100 with both. That is within luck, so prompts are not what holds it back.
- Gemini on the 140 practice questions: 104 plain, 109 with `--rules --samples` (114 and 118 with
  column order ignored). So the stronger model gains 6 over the 7B model, and the two switches,
  which did almost nothing for the 7B model, add 5 more. The test questions are not used here.
- Test, run once with the practice winner (Gemini, `--rules --samples`): 47/60, or 51/60 with column
  order ignored. The 7B model has 44/60 and 47/60. One answer was asked for again after the
  connection dropped.
- Checked the 31 mistakes left: 9 have only the columns in another order, in about 8 the reference
  SQL is wrong and the agent's looks right (it sorts numbers stored as text, or takes the oldest dog
  for the youngest), about 8 questions can be read in two ways, and about 6 are real mistakes, mostly
  a JOIN that repeats rows. More prompt rules would mostly teach the test's quirks, so this stops here.
- New provider `gemini` (default `gemini-3.5-flash-lite`, free tier, no SDK). It keeps to the free
  tier's speed, waits when Google is busy and stops when the day's free requests are used up.
- `eval` says so when questions got no answer from the model, since that score is not final.

## 2026-12-24: answer rules and a second score
- Sorted the 41 practice mistakes by cause: 11 had the right data with the columns in another order,
  4 had one or more extra columns, 3 lacked DISTINCT, 3 were SQL errors, 14 used other logic or
  tables, and in 6 the reference SQL itself looks wrong. No test question was looked at.
- `eval --rules` / `ask --rules`: the agent is told to return only the columns asked for, in the
  order the question mentions them. In the system prompt they did almost nothing (practice 98/140 to
  99/140, or 109 to 110 with column order ignored), so they now stand right after the question.
  Off by default.
- `eval --samples` / `ask --samples`: the first 3 rows of each table go into the prompt, so the agent
  sees how values are written. Large databases get fewer rows, to stay inside Ollama's 4,096 tokens.
- Every score now has a second line that ignores column order, as Spider's official scoring does.
  The strict score is unchanged and stays the main one; the two are never compared with each other.

## 2026-12-24: self-repair tried and removed
- The agent ran its query, and on an SQLite error saw its own SQL and the message and tried again, at
  most twice. 7B model: test 44/60 with and without it, practice 98/140 to 99/140.
- Almost every mistake is a query that runs but returns the wrong rows. With Gemini, only 1 of the 31
  practice mistakes is an SQL error, so the extra code was not worth keeping.

## 2026-12-24: bug check
Skill (version 1.1.1, needs a new zip):
- Files are safe: `demo_db.py` and `export` refuse to replace a file that is not theirs, and
  `--memory` refuses a normal database. Before, the demo deleted any existing `shop.sqlite`.
- `import` keeps the newer answer when a file and the memory disagree. Exports now hold a date per answer.
- Output is always UTF-8 (Hindi or emoji crashed it on Windows) and `similar` works in every language.
- `schema` shows views and the real target of short foreign keys. Damaged files give a clear error.
- `query` accepts a leading comment and `SELECT(`.

Core agent:
- `extract_sql` keeps text in quotes exactly and removes comments. Before, a comment or a `;` inside
  quotes cut the query short.
- The grader refuses everything except reading (ATTACH and VACUUM INTO could create files), reads
  text that is not UTF-8, and only checks row order when the whole query has an ORDER BY.
- Fair test: Spider asks many questions twice in other words with the same SQL. `learn`,
  `eval --examples` and `ask --example ... --examples` no longer show the agent a remembered question
  that has the same SQL as the question being tested. `data` prints how many there are: 9 of the 140
  practice questions, touching 9 of the 60 test questions, so the old 46/60 was not a fair score.
- Fair rerun on the laptop: 44 -> 44 -> 45 -> 43 -> 44 out of 60. Memory gives no gain yet. README and
  graph corrected.
- One broken question, a rate limit or a missing API key no longer stops a whole run.

## 2026-12-24: live on Agensi
- The skill passed Agensi's review and is listed: [AgentZero: Ask Your SQLite Database](https://www.agensi.io/skills/agentzero-ask-your-sqlite-database).
  The README links to it.

## 2026-12-23: skill memory that survives a new chat
- A real test in a chat app showed the skill's memory is wiped when the chat ends (the workspace
  is temporary). New `export` / `import` commands save the memory to one JSON file
  (`agentzero-memory.json`) and load it back without duplicates.
- SKILL.md: load an attached memory file first; in a temporary workspace, offer the file once
  after the first save. `references/setup.md` says where memory lasts by itself.

## 2026-12-23: skill version
- `skill/agentzero/`: AgentZero as a skill for AI assistants. `SKILL.md` gives the steps (schema,
  similar solved questions, write SQL, run read-only, answer, remember when confirmed).
- `scripts/agentzero.py`: one standard-library script. `query` opens the file read-only and a
  SQLite authorizer allows only reading, with a time and row limit. Memory of confirmed answers
  and notes in `~/.agentzero/memory.sqlite`, found again with BM25 (same database ranks first).
- `scripts/demo_db.py` makes a small shop database to try it on. `skill/build_zip.py` checks
  SKILL.md and that no file links to a website, then writes `dist/agentzero-skill.zip`.

## 2026-12-23: learning curve graph
- New command `python -m agentzero plot`: draws the newest `runs/*_learn/curve.json` as an SVG
  (`docs/learning-curve.svg`) and prints the numbers as a table. Plain Python, no plotting library.
  The SVG follows light or dark mode.
- README Results section: the chart from the laptop run (44 -> 45 -> 45 -> 46 -> 46 out of 60),
  the table, and what did not help (rule lessons). Raw numbers in `docs/results/learning-curve.json`.

## 2026-12-22: learning loop
- New command `python -m agentzero learn --rounds 4`: starts from an empty memory, tests (round 0),
  then each round practises the next chunk of training questions (with what it has remembered so
  far), remembers them and tests again. Memory size vs test score is the learning curve.
- Saves `runs/<date_time>_learn/` with `curve.json`, one `round_N.json` per round and the run's own
  `memory.db` (the main memory is not touched). Prints a text chart.
- Test questions are only answered, never practised or remembered.
- Worked examples on their own: 46/60 (77%) vs a fair baseline of 44/60.

## 2026-12-22: experience memory (worked examples)
- WHEN/DO lessons didn't transfer: with 15 verified lessons the test score was 43/60 vs a fair
  baseline of 44/60 (temperature 0). A small model learns more from worked examples than rules.
- New command `python -m agentzero remember`: stores every practised training question with its
  correct SQL, what the agent wrote and whether it was right, in `data/memory.db`. Running it
  again on a new training run updates attempts. Test runs are refused.
- `eval --examples` / `ask --examples`: each question is shown its 3 most similar remembered
  questions (BM25 on the question, same database first) with their correct SQL.
  A question is never shown its own answer. `results.json` records `examples_used`.
- `python -m agentzero memory` shows what is remembered, per database.

## 2026-12-17: lesson quality control
- New command `python -m agentzero verify`: each new lesson is tried on the training question it
  came from, with only that lesson in the prompt. If the agent now gets it right the lesson is
  `verified`, otherwise `rejected`. Only verified lessons are used on new questions.
- `lessons` shows each lesson's status; old `lessons.db` files get the new column automatically.
- Ollama answers are now repeatable (temperature 0, fixed seed), so a score change between runs
  comes from the lessons and not from random sampling. Cached answers from before are not reused.
- Unfiltered lessons gave 43/60 (72%) vs 42/60 without, under random sampling.

## 2026-12-17: lesson retrieval
- Before each question the agent now gets its 3 best-matching lessons. Matching uses BM25
  (search-engine ranking) on the WHEN part, with a small stemmer and SQL synonyms
  ("unique" finds "distinct", "youngest" finds "min"). No download, no model call.
- `eval --lessons` (and `--top-k N`) runs the test with lessons; `ask --lessons` shows which were picked.
- Each result in `results.json` records the lessons it was shown, so we can tell later which
  lessons help and which hurt. The prompt tells the model to follow a lesson only if it fits.

## 2026-12-16: reflection
- New command `python -m agentzero reflect`: reads the newest training run, and for each failed
  question asks the model for one general lesson, `WHEN <situation> DO <fix>`, given the question,
  the table layout, its wrong SQL, the correct SQL and why it failed.
- Lessons are saved in a `lessons` table (`data/lessons.db`); repeated lessons are skipped, and
  questions that already gave a lesson are not reflected on again.
- It refuses test runs: lessons may only come from training questions.
- New command `python -m agentzero lessons` lists every lesson and the question it came from.

## 2026-12-16: harder databases
- The first baseline was 27/30 (90%): too easy to show learning. Added 5 harder Spider databases
  (world_1, dog_kennels, student_transcripts_tracking, wta_1, flight_2) with more tables, joins,
  grouping and nested queries. Now 10 databases, 200 questions, 140 train / 60 test.
- Each database is now shuffled with its own seed, so adding a database never moves another
  database's questions between train and test.
- New baseline on all 60 test questions: 42/60 (70%). Easy 25/30, hard 17/30; world_1 is the weakest (2/6).

## 2026-12-14: eval runner
- New command `python -m agentzero eval`: asks the agent all 30 test questions, grades each one
  and prints the score, the score per database and why the failed answers failed.
- Every run is saved to `runs/<date_time>_test/results.json` (question, agent SQL, grade, time),
  so later runs with lessons can be compared against this baseline.
- `--split train` runs the 70 training questions instead; `--limit N` does a quick check.
- Baseline on the local model (qwen2.5-coder:7b): 27/30 (90%). Failures: 2 wrong rows, 1 SQL error.

## 2026-12-14: grader
- `grade(agent_sql, correct_sql, db)` runs both queries and compares the result rows, so a
  differently worded query still passes if it returns the same answer.
- Row order only matters when the correct query has ORDER BY; 2.0 and 2 count as equal.
- Every failure gets a reason: wrong rows (with a sample of both), SQL error, timeout, or empty.
- Queries run read-only with a time limit, so a bad query can't change or hang the database.
- `ask --example ID` now prints PASS or FAIL.

## 2026-12-13: baseline SQL agent
- `SQLAgent.answer(question, db)`: reads the table layout, builds the prompt, asks the model,
  and pulls a clean query out of the reply (code fences, chatty text, extra statements).
- New command: `python -m agentzero ask "..." --db DB` or `--example ID` (shows the correct SQL too).
- The prompt already has a slot for lessons, used later by the learning loop.

## 2026-12-12: setup checker
- New command `python -m agentzero doctor`: checks Python, the Spider data and the AI provider
  (Ollama running and model pulled, or API key set) and prints how to fix each problem.
- `docs/SETUP_OLLAMA.md`: free local setup, including the fix for download timeouts.

## 2026-12-11: LLM wrapper
- `LLM.ask(prompt)` with a disk cache (same prompt + model = no second API call) and token counting.
  Providers: Anthropic, OpenAI, Ollama, and a fake one for tests.
- New command: `python -m agentzero llm "..."` to check the model setup.

## 2026-12-10: data loader
- Downloads 5 Spider databases + questions, loads them, and splits 100 questions into
  70 train / 30 test (stratified by database, fixed seed). New command: `python -m agentzero data`.
- Tests build a tiny fake Spider folder on the fly, so CI never needs the internet.
- CI job `real-data` downloads the real databases and checks all 100 correct SQL queries run.

## 2026-12-09: project scaffold
- Package layout, CLI with `info` command, pytest, ruff, GitHub Actions CI.
