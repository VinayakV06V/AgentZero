// The question box: the answer first, the SQL when you ask for it.
import { history, settings } from './accounts.js';

const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];

// Sample answers. The numbers come from running each query on AgentZero's made-up demo shop.
export const SAMPLES = [
  { q: 'How much did we sell in each city?', columns: ['city', 'revenue'], rows: [['Pune', 135548], ['Bengaluru', 65094], ['Chennai', 61380], ['Delhi', 51668], ['Mumbai', 9614]],
    sql: 'SELECT c.city,\n       SUM(oi.quantity * p.price) AS revenue\nFROM order_items oi\nJOIN products p ON p.id = oi.product_id\nJOIN orders o ON o.id = oi.order_id\nJOIN customers c ON c.id = o.customer_id\nGROUP BY c.city\nORDER BY revenue DESC' },
  { q: 'Which categories earn the most?', columns: ['category', 'revenue'], rows: [['electronics', 144604], ['bags', 130000], ['kitchen', 41100], ['stationery', 7600]],
    sql: 'SELECT p.category,\n       SUM(oi.quantity * p.price) AS revenue\nFROM order_items oi\nJOIN products p ON p.id = oi.product_id\nGROUP BY p.category\nORDER BY revenue DESC' },
  { q: 'How many active customers are in each city?', columns: ['city', 'customers'], rows: [['Pune', 6], ['Delhi', 4], ['Bengaluru', 3], ['Chennai', 2], ['Mumbai', 1]],
    sql: "SELECT city,\n       COUNT(*) AS customers\nFROM customers\nWHERE status = 'A'\nGROUP BY city\nORDER BY customers DESC" },
  { q: 'Which 5 products sell the most?', columns: ['name', 'sold'], rows: [['Laptop sleeve', 83], ['Gel pen', 80], ['Notebook', 68], ['Water bottle', 57], ['Desk lamp', 57]],
    sql: 'SELECT p.name,\n       SUM(oi.quantity) AS sold\nFROM order_items oi\nJOIN products p ON p.id = oi.product_id\nGROUP BY p.name\nORDER BY sold DESC\nLIMIT 5' },
];

const KEYWORDS = /\s+(?=(?:FROM|(?:LEFT |INNER |CROSS |FULL |RIGHT )?(?:OUTER )?JOIN|WHERE|GROUP BY|HAVING|ORDER BY|LIMIT|UNION|EXCEPT|INTERSECT)\b)/gi;
// The server sends SQL on one line. Break it before each part, but never inside quotes.
const layOut = (sql) => sql.split(/('(?:[^']|'')*'|"(?:[^"]|"")*")/).map((s, i) => (i % 2 ? s : s.replace(KEYWORDS, '\n'))).join('');
const isNumber = (v) => typeof v === 'number';
const big = (v) => isNumber(v) && Math.abs(v) >= 1e4;   // commas only from 10,000 up, so that a year stays 2026
const cellText = (v, commas = big(v)) => (v === null ? 'empty' : isNumber(v) ? v.toLocaleString('en-US', { maximumFractionDigits: 2, useGrouping: commas }) : String(v));
const words = (name) => name.replace(/_/g, ' ');
const comparable = (x) => x.columns.length === 2 && x.rows.length > 1 && x.rows.every((r) => !isNumber(r[0]) && isNumber(r[1]) && r[1] >= 0) && x.rows.some((r) => r[1] > 0);

// One line that says the answer, taken only from the rows on the page.
export function headline(x) {
  if (!x.rows.length) return 'Nothing matches';
  if (x.rows.length === 1 && x.columns.length === 1) return cellText(x.rows[0][0]);
  if (comparable(x) && !x.more) { const top = Math.max(...x.rows.map((r) => r[1])), who = x.rows.filter((r) => r[1] === top); if (who.length === 1) return `${cellText(who[0][0])}: ${cellText(top)}`; }
  if (x.columns.length === 1 && x.rows.length <= 3) return x.rows.map((r) => cellText(r[0])).join(', ');
  return x.more ? `The first ${x.rows.length} rows` : `${x.rows.length} rows`;
}
const under = (x) => (x.rows.length === 1 && x.columns.length === 1 ? words(x.columns[0]) : comparable(x) && !x.more && !/^\d+ rows$/.test(headline(x)) ? `highest ${words(x.columns[1])}, of ${x.rows.length}` : '');

export function createAsk(view, stage) {
  const box = $('.tool', view), input = $('input', box), note = $('.note', box), send = $('form button', box), answer = $('.answer', box);
  const sqlBtn = $('.sqlbtn', box), fold = $('.fold', box), pre = $('pre', box), copy = $('.copy', box);
  const known = new Map();   // answers from this visit: asking again is instant
  let turn = 0;              // a late answer to an older question is thrown away
  const say = (text) => { note.textContent = text; };
  const busy = (on) => { send.disabled = on; box.setAttribute('aria-busy', on); box.classList.toggle('thinking', on); };
  const mark = (q) => $$('.asks button', box).forEach((b) => b.setAttribute('aria-pressed', b.textContent === q));
  const showSql = (on) => { fold.hidden = !on; sqlBtn.setAttribute('aria-expanded', on); sqlBtn.textContent = on ? 'Hide the SQL' : 'Show the SQL'; };
  sqlBtn.onclick = () => { showSql(fold.hidden); if (!fold.hidden) fold.scrollIntoView({ behavior: settings.calm ? 'auto' : 'smooth', block: 'nearest' }); };
  copy.onclick = async () => { try { await navigator.clipboard.writeText(pre.textContent); copy.textContent = 'Copied'; } catch { copy.textContent = 'Select the text to copy it'; } setTimeout(() => { copy.textContent = 'Copy the SQL'; }, 1800); };

  function table(x) {
    const nums = x.columns.map((_, i) => x.rows.every((r) => r[i] === null || isNumber(r[i]))), commas = x.columns.map((_, i) => x.rows.some((r) => big(r[i]))), bars = comparable(x), top = bars ? Math.max(...x.rows.map((r) => r[1])) : 1;
    const line = (tag, values) => {
      const tr = document.createElement('tr');
      values.forEach((v, i) => { const c = document.createElement(tag); if (tag === 'th') c.scope = 'col'; c.textContent = tag === 'th' ? words(v) : cellText(v, commas[i]); c.classList.toggle('num', nums[i]); c.classList.toggle('date', /^\d{4}-\d\d/.test(v)); tr.append(c); });
      return tr;
    };
    $('thead', box).replaceChildren(line('th', x.columns));
    $('tbody', box).replaceChildren(...x.rows.map((r, i) => { const tr = line('td', r); tr.style.setProperty('--i', Math.min(i, 10)); if (bars) { tr.className = 'bar'; tr.style.setProperty('--w', r[1] / top); } return tr; }));
  }

  function show(x, status = '') {
    const rows = x.rows || [], good = !x.error;
    busy(false); mark(x.q); say(x.error || status);
    answer.hidden = !good && !x.sql;
    pre.textContent = x.sql ? layOut(x.sql) : ''; sqlBtn.hidden = !x.sql; showSql(settings.sql && !!x.sql);
    const said = $('.said', box); said.hidden = !good; $('.rows', box).hidden = !rows.length || (rows.length === 1 && x.columns.length === 1);
    if (good) {
      const small = document.createElement('small'); small.textContent = under(x); said.replaceChildren(headline(x), small);
      if (rows.length) table(x);
    }
    answer.classList.remove('fresh'); void answer.offsetWidth; answer.classList.add('fresh');
    if (!rows.length) stage?.show('ask');
    else if (comparable(x)) stage?.show('bars', x.rows.slice(0, 6).map((r) => r[1]));
    else stage?.show('data');
    if (good) said.scrollIntoView({ behavior: settings.calm ? 'auto' : 'smooth', block: 'nearest' });
  }

  const keep = (x) => history.add({ id: crypto.randomUUID(), at: Date.now(), q: x.q, sql: x.sql, columns: x.columns, rows: x.rows, more: !!x.more }).catch(() => say('This answer could not be saved to your history.'));

  // The address stops naming a sample once you ask something else.
  const plain = () => { if (/^#\/ask\/./.test(location.hash)) window.history.replaceState(window.history.state, '', '#/ask'); };

  function ready(x) { turn++; input.value = x.q; show(x); keep(x); }

  async function ask(q) {
    plain();
    const same = SAMPLES.find((s) => s.q.toLowerCase() === q.toLowerCase()) || known.get(q.toLowerCase());
    if (same) return ready(same);
    const mine = ++turn, t0 = performance.now(); busy(true); mark(null); answer.hidden = true; say('Reading the tables and writing the query...'); stage?.show('sphere', null, { fast: true });
    let x;
    try {
      const res = await fetch('/api/ask', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ question: q }), signal: AbortSignal.timeout(65000) });
      const json = res.headers.get('content-type')?.includes('json');   // the firewall's "too many" page is not JSON
      x = res.status === 429 && !json ? { error: 'That was a lot of questions. Please wait a few minutes. The sample questions still work.' } : await res.json();
    } catch { x = { error: 'AgentZero could not be reached. Please try again. The sample questions still work.' }; }
    if (mine !== turn) return;
    x.q = q; show(x, x.error ? '' : `Answered in ${((performance.now() - t0) / 1000).toFixed(1)} seconds`);
    if (!x.error) { known.set(q.toLowerCase(), x); keep(x); }
  }

  SAMPLES.forEach((x) => { const b = document.createElement('button'); b.type = 'button'; b.textContent = x.q; b.setAttribute('aria-pressed', 'false'); b.onclick = () => { plain(); ready(x); }; $('.asks', box).append(b); });
  $('form', box).onsubmit = (e) => { e.preventDefault(); const q = input.value.trim(); if (send.disabled) return; if (!q) { say('Please type a question first.'); input.focus(); return; } ask(q); };

  let warm = false;
  return {
    open([kind, id]) {
      if (!warm) { warm = true; fetch('/api/ask').catch(() => {}); }   // wakes the server, so the first question does not wait for it
      if (kind === 'sample' && SAMPLES[id - 1]) ready(SAMPLES[id - 1]);
      else if (kind === 'saved') history.list().then((all) => { const x = all.find((e) => e.id === id); if (x) { turn++; input.value = x.q; show(x, `Saved on ${new Date(x.at).toLocaleDateString('en-GB', { day: 'numeric', month: 'long' })}`); } else say('That saved answer is gone.'); }).catch(() => say('Your history could not be opened.'));
      else if (!box.classList.contains('thinking') && answer.hidden) stage?.show('ask');
    },
    clear() { turn++; known.clear(); busy(false); mark(null); say(''); input.value = ''; answer.hidden = true; },
  };
}
