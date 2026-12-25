# The website

Live at <https://ask-agentzero.vercel.app/>. Every merge to `main` puts the new version online.

Visitors type a question about their own files, or a made-up shop, and see the answer. The SQL behind it opens with one click.

```
Visitor types a question
   │
   ├─ one of the 4 samples? ──► saved answer, no AI used
   ▼
Too many questions? ──► "please wait"
   ▼
Prompt: tables + first rows + answer rules
   ▼
Gemini writes the SQL (the key stays on the server)
   ▼
SQL runs: read only, 5 seconds, 50 rows ──► fails? The page says so, no made-up answer
   ▼
Page shows the answer, with the SQL behind a button, and saves it in the visitor's history
```

| Part | Where |
| --- | --- |
| Pages (no build step) | `web/index.html`, `web/site.css` |
| Moving between pages | `web/site.js` |
| 3D shapes | `web/scene.js` |
| Question box | `web/ask.js` |
| History, profile, log in | `web/pages.js`, `web/accounts.js`, `web/firebase-backend.js` |
| Avatars and photos | `web/avatars.js` |
| Practice account on your computer | `web/practice-backend.js` |
| Accounts on or off | `web/config.js` |
| Who may read which history | `firestore.rules` |
| Question server | `src/agentzero/web.py`, started on Vercel by `api/ask.py` |
| Sample shop | `api/shop.sqlite`, made by `skill/agentzero/scripts/demo_db.py` |
| Hosting settings | `vercel.json` |

`web/vendor/three.min.js` is [three.js](https://threejs.org) 0.186.1 (MIT), cut down to the parts used.
`web/vendor/firebase.min.js` is the [Firebase](https://firebase.google.com) 13.5.1 web library
(Apache 2.0), cut down the same way. It loads only when accounts are on.

`web/vendor/tables.min.js` holds [sql.js](https://sql.js.org) 1.17.0, [read-excel-file](https://gitlab.com/catamphetamine/read-excel-file)
9.3.32 and [Papa Parse](https://www.papaparse.com) 5.7.2 and [fflate](https://github.com/101arrowz/fflate) 0.8.4 (all MIT); `web/vendor/sqlite.wasm` is sql.js's SQLite.

## A visitor's own data

The Ask page opens Excel (.xlsx), CSV, Word (.docx, tables only) and
SQLite files, up to 40 MB together. Guests use one file at a time; members open many and ask one question
about all of them.

| What | Where it goes |
|---|---|
| The file and the rows of the answer | Nowhere. SQLite runs inside the visitor's browser (`web/data-worker.js`) |
| The question, table and column names, and how columns are written (dates, Yes/No, lists), and which columns match between files | Our server, then Google Gemini, which writes the SQL |
| 3 example rows of each table | The same way, only if the visitor switches it on |

- `web/tables.js` tidies spreadsheets: it finds the heading row, leaves out a total line at the bottom,
  and reads amounts like "₹ 1,20,000" and dates like 05/06/2026 (day first). The page says what it changed.
- `web/data-worker.js` connects files by their values: it links `customer_id` in one file to `id` in another
  when the values match, and points out files with the same columns (January, February). The page lists the
  links it found. Files with no column in common cannot be mixed in one question.
- The one-file limit for guests is only in the page. It protects nothing, since files never reach the server.
- The database is read-only while questions run, and a query is stopped after 10 seconds.
- An answer goes into the history only when the visitor presses Save answer. Download gives its rows as CSV.
- The 47/60 score was measured on the Spider test with example rows, not on visitors' files. Expect
  weaker answers with unclear column names or with example rows switched off.

## Try it on your computer

Put `GEMINI_API_KEY` in `.env`, then:

```bash
python -m agentzero web   # http://localhost:8000
```

With a Firebase project in `web/config.js`, log in is real on your computer too; use `localhost`, not
`127.0.0.1`, for Google login. With `firebase = null` you get a practice account that asks for no password
and keeps everything in that browser. The online website never offers it. The sample
questions work without a Gemini key too.

## Put it online (Vercel, free plan)

1. Make a **new** Gemini key at <https://aistudio.google.com/apikey>, only for the website, in a
   Google project **without billing**. Then the worst a flood of visitors can do is use up the day's
   free questions. It can never cost money.
2. On Vercel: **Add New > Project**, import `AgentZero`, and leave the build settings as they are.
3. Under **Environment Variables** add `GEMINI_API_KEY` with the new key. Then press **Deploy**.
4. In the project, open **Firewall > Configure > New Rule**: if *Request Path* equals `/api/ask`, then
   *Rate Limit*, fixed window, 600 seconds, 20 requests, key *IP*, action *429*. Save and publish.
   The server also limits each visitor to 6 questions a minute, but every copy of it counts alone,
   so this rule is the real fence.
5. Open the site and ask something that is not a sample question.

The key goes into Vercel and nowhere else: never in the code, a chat or a screenshot. After changing
it, redeploy.

## Switch on accounts (Firebase, free plan)

Without this step the website works for guests, and their history stays in their browser. You need no
payment card: stay on the **Spark** plan.

1. At <https://console.firebase.google.com> press **Create a project**. Name it `agentzero-site` and
   turn Google Analytics off.
2. Open **Authentication > Get started**. Under **Sign-in method** enable **Email/Password** (leave
   "email link" off) and **Google**.
3. In **Authentication > Settings > Authorized domains** add your website's address, for example
   `agentzero.vercel.app`. In **Password policy** require at least 8 characters.
4. Open **Firestore Database > Create database**, pick `asia-south1 (Mumbai)` and **production mode**.
5. In its **Rules** tab replace everything with the text of `firestore.rules`, then **Publish**. These
   rules let each member open only their own history. Do not skip this step.
6. In **Project settings > General > Your apps** press the web icon `</>`, name it, and copy the
   values. Put them in `web/config.js`:

   ```js
   export const firebase = { apiKey: '...', authDomain: '...', projectId: '...', appId: '...' };
   ```

   These values are public by design; the rules protect the data. The Gemini key is different: it
   never goes in this file.
7. Merge the change and wait for Vercel. Then create an account on the live site, ask a sample, and
   log in on your phone: the question should be in its history.

A new account has two steps: email and password (or Google), then name, date of birth, how well they
know SQL, and optionally phone and work. Only the year of birth is kept, and people under 18 are
refused. The phone number is not checked by SMS, because Firebase needs a paid plan for that. Photos are
made small in the browser and kept in the profile, because Firebase's file storage needs a paid plan.

Members do not see the guest and create account buttons; they get their history and profile instead.

The free plan allows 20,000 saved and 50,000 read entries a day. After that, history stops until the
next day, and asking still works.

## Rules of the free Gemini key

- Google may use the questions to improve its products, and people may read them. The page says so.
- Google's [terms](https://ai.google.dev/gemini-api/terms) allow only paid keys for visitors from the
  EEA, Switzerland and the UK. The server refuses typed questions from there (`PAID_KEY_ONLY` in
  `web.py`); the sample questions work everywhere. With a paid key, empty that list and change the
  privacy note in `web/index.html`.
- The service is for people aged 18 and over. The page says so.

The website uses the same model and prompt that scored 47/60 (`--rules --samples`). It does not learn
from visitors.
