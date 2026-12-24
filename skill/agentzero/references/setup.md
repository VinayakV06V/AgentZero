# Setup and limits

## Requirements
- Python 3.8 or newer (`python --version`). No packages to install: only the standard library.
- A SQLite database file (`.sqlite`, `.sqlite3`, `.db`).

## Try it
```
python scripts/demo_db.py shop.sqlite
python scripts/agentzero.py schema shop.sqlite
python scripts/agentzero.py query shop.sqlite "SELECT city, COUNT(*) FROM customers GROUP BY city"
```

## Safety
- The database is opened read-only, and a SQLite authorizer allows only reading. INSERT, UPDATE,
  DELETE, DROP, ATTACH, PRAGMA and extension loading are all refused, even inside a WITH query.
- Your files are never overwritten: `export` and the demo script refuse to replace a file that is
  not theirs, and `--memory` refuses a normal database.
- One statement per call. A query running longer than 10 seconds is stopped (`--timeout`).
- At most 50 rows are printed (`--limit`).

## Memory and privacy
- Memory is one SQLite file: `~/.agentzero/memory.sqlite`. It holds the questions you confirmed,
  their SQL and your notes. It never holds rows from your data.

### Where memory lasts by itself
| Where the skill runs | Memory between sessions |
| --- | --- |
| Your own computer (a coding assistant or desktop agent with access to your files) | Kept automatically |
| A chat app that runs code in a temporary workspace | Wiped when the chat ends. Keep it with a memory file (below) |

### Moving memory with a file
- `python scripts/agentzero.py export agentzero-memory.json` saves everything to one small JSON file.
  In a chat app the assistant offers this file for you to download.
- Next time, attach `agentzero-memory.json` together with your database. The assistant runs
  `import` and the memory is back. Importing the same file twice adds nothing twice,
  and an older file never replaces an answer you corrected later.
- The same file moves memory to another computer or shares it with a teammate. It contains your
  questions, SQL and notes, so share it only with people who may see those.
- Nothing is sent anywhere by the scripts. They make no network connections.
- Delete one entry with `forget ID`, or delete the file to start fresh. Use `--memory FILE` to keep
  separate memories, for example one per project.
- Memory is matched by database file name, so `sales.db` in two folders shares one memory. Use
  `--memory` if they are different databases.

## Limits
- SQLite only. PostgreSQL, MySQL and others are not supported; export to SQLite first.
- The SQL is written by your AI assistant, so it can be wrong. Check answers that matter. Every
  answer shows its SQL so you can.
- Similar-question search matches words, not meaning: "revenue" will not find "sales" unless a
  saved question uses that word. Save a note such as "revenue = SUM(quantity * price)" to help.
