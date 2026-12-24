# The website

Visitors type a question about a made-up shop, and see the SQL and the answer.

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
Page shows the SQL and the rows
```

| Part | Where |
| --- | --- |
| Pages (no build step) | `web/` |
| Question server | `src/agentzero/web.py`, started on Vercel by `api/ask.py` |
| Sample shop | `api/shop.sqlite`, made by `skill/agentzero/scripts/demo_db.py` |
| Hosting settings | `vercel.json` |

`web/vendor/three.min.js` is [three.js](https://threejs.org) 0.186.1 (MIT), cut down to the parts used.

## Try it on your computer

Put `GEMINI_API_KEY` in `.env`, then:

```bash
python -m agentzero web   # http://localhost:8000
```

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

## Rules of the free Gemini key

- Google may use the questions to improve its products, and people may read them. The page says so.
- Google's [terms](https://ai.google.dev/gemini-api/terms) allow only paid keys for visitors from the
  EEA, Switzerland and the UK. The server refuses typed questions from there (`PAID_KEY_ONLY` in
  `web.py`); the sample questions work everywhere. With a paid key, empty that list and change the
  privacy note in `web/index.html`.
- The service is for people aged 18 and over. The page says so.

The website uses the same model and prompt that scored 47/60 (`--rules --samples`). It does not learn
from visitors.
