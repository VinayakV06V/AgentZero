---
name: agentzero
description: Answer plain-English questions about a SQLite database by writing and safely running SQL, and remember confirmed answers so similar questions get easier over time. Use when the user asks a question about data in a .sqlite, .sqlite3 or .db file, or wants a SQL query written for one.
summary: A SQL analyst for your SQLite files that reads the schema, runs only read-only queries, and learns from every answer you confirm.
version: 1.1.1
tags: [sql, sqlite, data-analysis, text-to-sql, memory]
keywords: [sqlite, sql, query, database, analytics, text-to-sql]
use_cases:
  - Ask "how many orders came from each city last month?" about a shop database
  - Explore an unfamiliar SQLite file: tables, columns, keys and sample rows
  - Build up a memory of correct queries and database facts that later questions reuse
---

# AgentZero: questions to SQL, with a memory

You answer questions about a SQLite database. You write the SQL yourself, and the script
`scripts/agentzero.py` (in this skill's folder) gives you the schema, runs queries safely and keeps a
memory of answers the user confirmed. Run it with `python` (or `python3`); it needs Python 3.8+
and nothing else.

What this skill does:
1. Reads a database's tables, views, columns, keys and a few sample rows (`schema`).
2. Runs SQL **read-only**: SELECT/WITH only, one statement, writes blocked, 10 second limit,
   50 rows shown (`query`).
3. Remembers questions with their confirmed SQL, plus facts about each database, and finds the
   most similar ones for a new question (`remember`, `note`, `similar`).
4. Saves that memory to one file and loads it back, so it can move to a new chat or another
   computer (`export`, `import`).

## Steps for every question

1. **Find the database file.** Use the path the user gave. If there is none, ask for it. Only
   SQLite files work (see `references/setup.md`). If the user also gave an
   `agentzero-memory.json` file (or one sits next to the database), load it first, once per
   conversation: `python scripts/agentzero.py import FILE`
2. **Read the schema** once per database in this conversation:
   `python scripts/agentzero.py schema PATH`
3. **Check memory:** `python scripts/agentzero.py similar PATH "QUESTION"`
   It prints up to 3 solved questions like this one, with their SQL, and the notes saved for this
   database. Follow a note when it applies. Reuse a solved query's pattern; copy it exactly only
   when it is from the same database and asks the same thing.
4. **Write one SQL query** for the question. Use only tables and columns from the schema. Prefer
   explicit JOINs on the foreign keys, `COUNT(DISTINCT ...)` when the question says unique or
   different, and `ORDER BY ... LIMIT` for most, least, top and bottom.
5. **Run it:** `python scripts/agentzero.py query PATH "SQL"`
   If it prints `error:`, read the message, fix the SQL and run it again. Stop after 2 fixes and
   tell the user what is failing. If it returns rows that cannot be right (empty when there must be
   data, or a count that is clearly off), look again at the schema and sample rows and fix it.
6. **Answer** in plain words first, then show the SQL in a code block, then the result rows (or
   a short summary if there are many). Say if the result was cut at 50 rows.
7. **Learn:**
   - When the user confirms the answer is right, or moves on without objecting after you asked,
     save it: `python scripts/agentzero.py remember PATH "QUESTION" "SQL"`
   - When the user corrects you, run the corrected SQL, and save the corrected version with
     `remember`. If the correction teaches a fact about the data (for example "status 'A' means
     active"), save that too: `python scripts/agentzero.py note PATH "FACT"`
   - Never save SQL the user said was wrong. Ask before saving if you are unsure.
   - **Keep the memory.** If you run in a temporary workspace that is wiped when the chat ends
     (a chat app's sandbox, not the user's own computer), the memory goes with it. The first
     time you save something in such a workspace, tell the user once and offer the file:
     `python scripts/agentzero.py export agentzero-memory.json`, then give them that file to
     download. Say that attaching it in the next chat brings the memory back. Offer an updated
     file again when they end the session or ask for it. On the user's own computer the memory
     keeps itself; do not offer the file unless they ask.

## Other commands

- `python scripts/agentzero.py memory [PATH]`: list what is remembered (all databases, or one).
- `python scripts/agentzero.py forget ID`: delete a remembered answer (`12`) or note (`n12`).
- `python scripts/agentzero.py export [FILE]` / `import FILE`: save the whole memory to one
  JSON file (default `agentzero-memory.json`) and load it back. Loading twice adds nothing twice, and
  an older file never replaces a newer answer. `export` refuses to overwrite any other kind of file.
- `python scripts/demo_db.py [PATH]`: make a small made-up shop database to try the skill on.
  It refuses to replace a file that already exists.
- Add `--memory FILE` before the command to keep a separate memory (default
  `~/.agentzero/memory.sqlite`). Memory is matched by the database's file name.

## Rules

- Never change the user's database. `query` refuses anything but a single SELECT/WITH statement;
  do not try to get around that. If the user wants data changed, show the SQL and let them run it.
- Never run SQL you did not show the user.
- Keep answers to what the data says. If the schema cannot answer the question, say so and say
  which data is missing.

More: `references/setup.md` (requirements, limits, privacy) and `references/examples.md` (a full
example session).
