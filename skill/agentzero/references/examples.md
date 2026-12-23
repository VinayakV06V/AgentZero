# Example session

Database: the demo shop (`python scripts/demo_db.py shop.sqlite`).

**User:** Which city has the most active customers?

1. `python scripts/agentzero.py schema shop.sqlite` shows `customers(id, name, city, status,
   joined)` with sample status values `A` and `X`.
2. `python scripts/agentzero.py similar shop.sqlite "Which city has the most active customers?"`
   prints `no similar solved questions yet`.
3. The assistant guesses that `A` means active, writes the SQL and runs it:
   ```
   python scripts/agentzero.py query shop.sqlite "SELECT city, COUNT(*) AS customers FROM customers WHERE status = 'A' GROUP BY city ORDER BY customers DESC LIMIT 1"
   ```
4. **Assistant:** Pune has the most active customers. (Shows the SQL and the row, and says it
   assumed status `A` means active.)

**User:** Yes, A is active and X is a closed account.

5. `python scripts/agentzero.py remember shop.sqlite "Which city has the most active customers?" "SELECT city, COUNT(*) AS customers FROM customers WHERE status = 'A' GROUP BY city ORDER BY customers DESC LIMIT 1"`
6. `python scripts/agentzero.py note shop.sqlite "status 'A' = active customer, 'X' = closed account"`

**Later, user:** How many orders did active customers place in each city?

- `similar` now returns the saved question and the note, so the assistant filters on
  `status = 'A'` without asking, and reuses the GROUP BY city pattern:
  ```
  SELECT c.city, COUNT(*) AS orders
  FROM orders o JOIN customers c ON c.id = o.customer_id
  WHERE c.status = 'A'
  GROUP BY c.city ORDER BY orders DESC
  ```

## What gets refused
```
python scripts/agentzero.py query shop.sqlite "DELETE FROM orders"
error: only SELECT or WITH queries are allowed
python scripts/agentzero.py query shop.sqlite "WITH x AS (SELECT 1) DELETE FROM orders"
error: not authorized
```

## Next chat (temporary workspace)

At the end of the first chat the assistant ran
`python scripts/agentzero.py export agentzero-memory.json` and gave the user the file.

**New chat, user attaches** `shop.sqlite` **and** `agentzero-memory.json`**:** Which city's active
customers ordered the most?

1. `python scripts/agentzero.py import agentzero-memory.json` prints
   `loaded 1 new or changed solved question(s) and 1 new note(s)`.
2. `similar` finds the saved city question and the note about status `A`, so the assistant
   answers without asking what `A` means again.
