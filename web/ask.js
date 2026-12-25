// The question box: the answer first, the SQL when you ask for it.
import { history, settings } from './accounts.js';
import { createMyData } from './mydata.js';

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

// The first rows of the example shop (api/shop.sqlite), so that visitors see what they ask about.
const SHOP = [
  { name: 'customers', count: 20, columns: ['id', 'name', 'city', 'status', 'joined'], rows: [[1, 'Asha', 'Bengaluru', 'A', '2026-02-08'], [2, 'Ben', 'Chennai', 'A', '2026-01-19'], [4, 'Dana', 'Pune', 'X', '2026-02-24']], note: 'Status A is an active customer, X is a closed account.' },
  { name: 'products', count: 10, columns: ['id', 'name', 'category', 'price'], rows: [[1, 'Notebook', 'stationery', 60], [3, 'Backpack', 'bags', 1200], [5, 'Water bottle', 'kitchen', 350]] },
  { name: 'orders', count: 120, columns: ['id', 'customer_id', 'ordered'], rows: [[1, 3, '2026-10-22'], [2, 10, '2026-11-08'], [3, 6, '2026-06-25']] },
  { name: 'order_items', count: 227, columns: ['order_id', 'product_id', 'quantity'], rows: [[1, 9, 3], [1, 8, 4], [2, 2, 4]] },
].map((t) => ({ ...t, columns: t.columns.map((name) => ({ name })) }));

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
  const box = $('.tool', view), input = $('form input', box), note = $('.note', box), send = $('form button', box), answer = $('.answer', box);
  const sqlBtn = $('.sqlbtn', box), fold = $('.fold', box), pre = $('pre', box), copy = $('.copy', box);
  const known = new Map();   // answers from this visit: asking again is instant
  let turn = 0;              // a late answer to an older question is thrown away

  /* the sample shop, or the visitor's own file */
  const own = createMyData(), mine = $('.mine', box), drop = $('.drop', mine), loaded = $('.loaded', mine), file = $('[type=file]', mine), form = $('form', box), examples = $('[data-examples]', mine);
  let source = 'mine';
  const chips = (list, tap) => $('.asks', box).replaceChildren(...list.map((q) => { const b = document.createElement('button'); b.type = 'button'; b.textContent = q; b.setAttribute('aria-pressed', 'false'); b.onclick = () => tap(q); return b; }));
  function use(next) {
    source = next; const yours = next === 'mine', old = next === 'saved', d = own.data;
    $('h1', box).textContent = yours ? 'Ask your own data' : old ? 'Saved answer' : 'Ask the example shop';
    mine.hidden = !yours; drop.hidden = !!d; loaded.hidden = !d; form.hidden = old || (yours && !d); $$('[data-shop]', box).forEach((e) => { e.hidden = yours; }); if (old) $('.shop', box).parentElement.hidden = true; $$('[data-mine]', box).forEach((e) => { e.hidden = !yours; });
    input.placeholder = yours ? 'Ask in plain English' : 'For example: orders in each month';
    if (yours) chips(d ? d.ideas : [], (q) => { input.value = q; ask(q); }); else chips(old ? [] : SAMPLES.map((x) => x.q), (q) => { plain(); ready(SAMPLES.find((x) => x.q === q)); });
    turn++; busy(false); say(''); input.value = ''; answer.hidden = true;
  }
  function preview(t) {
    const h = document.createElement('h3'), grid = document.createElement('table'), wrap = document.createElement('div'); h.textContent = `${t.name}, ${t.count.toLocaleString('en-US')} rows`;
    const line = (tag, cells) => { const tr = document.createElement('tr'); cells.forEach((v) => { const c = document.createElement(tag); c.textContent = tag === 'th' ? v : cellText(v, false); tr.append(c); }); return tr; };
    grid.append(line('th', t.columns.map((c) => c.name)), ...t.rows.map((r) => line('td', r))); wrap.append(h, grid); if (t.note) { const p = document.createElement('p'); p.textContent = t.note; wrap.append(p); } return wrap;
  }
  function details() {                       // what is open, and what was done to it
    const d = own.data, rows = d.tables.reduce((n, t) => n + t.count, 0), parts = own.files.map((f, i) => {
      const li = document.createElement('li'), name = document.createElement('b'), n = d.parts[i].length, off = document.createElement('button'); name.textContent = f.name; li.append(name);
      if (n > 1) li.append(` ${n} tables`);
      off.type = 'button'; off.className = 'quiet'; off.textContent = 'Remove'; off.setAttribute('aria-label', `Remove ${f.name}`); off.onclick = () => remove(f); li.append(off);
      return li;
    });
    $('.files', mine).replaceChildren(...parts); $('[data-size]', mine).textContent = `${own.files.length > 1 ? `${own.files.length} files, ` : ''}${d.tables.length} ${d.tables.length === 1 ? 'table' : 'tables'}, ${rows.toLocaleString('en-US')} rows`;
    $('.notes', mine).replaceChildren(...d.notes.map((n) => { const li = document.createElement('li'); li.textContent = n; return li; })); $('.tables', mine).replaceChildren(...d.tables.map(preview));
  }
  function remove(f) {
    const left = own.files.filter((x) => x !== f); if (left.length) return load(left);
    own.close(); known.clear(); use('mine'); say('File removed.'); stage?.show('ask'); $$('[data-choose]', drop).find((b) => !b.hidden)?.focus({ preventScroll: true });
  }
  // Guests use one file at a time. Members add as many as they like to the ones already open.
  function take(files) {
    if (!files.length) return;
    if ($('[data-member]', mine).hidden) return load(files.slice(0, 1), files.length > 1 ? `Guests can use 1 file at a time, so only ${files[0].name} was opened. Log in to use many files together.` : '');
    const same = (a, b) => a.name === b.name && a.size === b.size; return load([...own.files.filter((a) => !files.some((b) => same(a, b))), ...files]);
  }
  async function load(files, tip = '') {
    if (drop.getAttribute('aria-busy') === 'true') return;
    drop.setAttribute('aria-busy', true); $$('[data-choose]', mine).forEach((b) => { b.disabled = true; }); say(files.length > 1 ? 'Opening your files...' : 'Opening your file...'); stage?.show('sphere', null, { fast: true });
    let problem = ''; try { await own.open(files); } catch (e) { problem = e.message || 'That could not be opened.'; }
    drop.removeAttribute('aria-busy'); $$('[data-choose]', mine).forEach((b) => { b.disabled = false; }); known.clear();
    if (source !== 'mine') return;
    use('mine'); say(problem || tip); const d = own.data; stage?.show(d ? 'data' : 'ask'); if (!d) return;
    details(); input.focus({ preventScroll: true });
  }
  $$('[data-choose]', mine).forEach((b) => { b.onclick = () => file.click(); });
  file.onchange = () => { const list = [...file.files]; file.value = ''; take(list); };
  view.addEventListener('dragover', (e) => { e.preventDefault(); drop.classList.add('over'); }); view.addEventListener('dragleave', () => drop.classList.remove('over'));
  view.addEventListener('drop', (e) => { e.preventDefault(); drop.classList.remove('over'); const list = [...e.dataTransfer.files]; if (list.length) { if (source !== 'mine') { use('mine'); window.history.replaceState(window.history.state, '', '#/ask'); } take(list); } });
  examples.onchange = () => known.clear();      // the next answer may be a better one

  const say = (text) => { note.textContent = text; };
  const busy = (on) => { send.disabled = on; box.setAttribute('aria-busy', on); box.classList.toggle('thinking', on); };
  const mark = (q) => $$('.asks button', box).forEach((b) => b.setAttribute('aria-pressed', b.textContent === q));
  const showSql = (on) => { fold.hidden = !on; sqlBtn.setAttribute('aria-expanded', on); sqlBtn.textContent = on ? 'Hide the SQL' : 'Show the SQL'; };
  sqlBtn.onclick = () => { showSql(fold.hidden); if (!fold.hidden) fold.scrollIntoView({ behavior: settings.calm ? 'auto' : 'smooth', block: 'nearest' }); };
  copy.onclick = async () => { try { await navigator.clipboard.writeText(pre.textContent); copy.textContent = 'Copied'; } catch { copy.textContent = 'Select the text to copy it'; } setTimeout(() => { copy.textContent = 'Copy the SQL'; }, 1800); };

  /* save or download the answer on the page */
  const save = $('.savebtn', box), down = $('.filebtn', box); let current = null;
  const saved = (yes) => { save.disabled = yes; save.textContent = yes ? 'Saved' : 'Save answer'; };
  save.onclick = async () => {
    const x = current; saved(true);
    try {
      await history.add({ id: crypto.randomUUID(), at: Date.now(), q: x.q, sql: x.sql, columns: x.columns, rows: x.rows, more: !!x.more, ...(x.from && { from: x.from }) }); x.saved = true;
      if (current === x) say('Saved. You can find it in History.');
    } catch { if (current === x) { saved(false); say('This answer could not be saved. Please try again.'); } }
  };
  down.onclick = () => {                     // a CSV file, which Excel opens
    const x = current, safe = (v) => (typeof v === 'string' && /^[=@\t\r]|^[+-](?![\d ]*$)/.test(v) ? `'${v}` : v ?? ''), cellOf = (v) => { const s = String(safe(v)); return /[",\r\n]/.test(s) ? `"${s.replaceAll('"', '""')}"` : s; };   // a cell starting with = could run as a formula
    const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([`\uFEFF${[x.columns, ...x.rows].map((r) => r.map(cellOf).join(',')).join('\r\n')}`], { type: 'text/csv' }));
    a.download = `${x.q.replace(/[^\p{L}\p{N}]+/gu, ' ').trim().slice(0, 60) || 'answer'}.csv`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    say(x.more ? `Downloaded the first ${x.rows.length} rows.` : 'Downloaded. The file opens in Excel.');
  };

  function table(x) {
    const nums = x.columns.map((_, i) => x.rows.every((r) => r[i] === null || isNumber(r[i]))), commas = x.columns.map((c, i) => !/(^|[ _])(id|code|year|no|number|phone|pin|pincode|zip)$/i.test(c) && x.rows.some((r) => big(r[i]))), bars = comparable(x), top = bars ? Math.max(...x.rows.map((r) => r[1])) : 1;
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
    current = x; save.hidden = !good; down.hidden = !rows.length; saved(!!x.saved);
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

  // The address stops naming a sample once you ask something else.
  const plain = () => { if (/^#\/ask\/(sample|saved)/.test(location.hash)) window.history.replaceState(window.history.state, '', '#/ask/example'); };

  function ready(x) { turn++; input.value = x.q; show(x); }

  async function ask(q) {
    plain();
    const mineToo = source === 'mine', key = source + q.toLowerCase(), same = (!mineToo && SAMPLES.find((s) => s.q.toLowerCase() === q.toLowerCase())) || known.get(key);
    if (same && !mineToo) return ready(same);
    if (same) { turn++; busy(false); return show(same); }
    const now = ++turn, t0 = performance.now(), names = own.files.map((f) => f.name).join(', ').slice(0, 120); busy(true); mark(null); answer.hidden = true; say('Reading the tables and writing the query...'); stage?.show('sphere', null, { fast: true });
    let x;
    try {
      const res = await fetch('/api/ask', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(mineToo ? { question: q, tables: own.outline(examples.checked) } : { question: q }), signal: AbortSignal.timeout(65000) });
      const json = res.headers.get('content-type')?.includes('json');   // the firewall's "too many" page is not JSON
      x = res.status === 429 && !json ? { error: 'That was a lot of questions. Please wait a few minutes. The sample questions still work.' } : await res.json();
    } catch { x = { error: 'AgentZero could not be reached. Please try again. The sample questions still work.' }; }
    if (now !== turn) return;
    if (mineToo && x.sql && !x.error) {      // the query runs here, on the visitor's own computer
      try { x = { ...x, ...await own.run(x.sql) }; } catch (e) { x.error = e.message || 'This SQL did not run on your data, so there is no answer. Try asking in another way, with the column names from your tables.'; }
      if (now !== turn) return;
    }
    x.q = q; if (mineToo) x.from = names;
    show(x, x.error ? '' : mineToo && !examples.checked && x.rows.every((r) => r.every((v) => v === null || v === 0)) ? 'If that looks wrong, let Gemini see 3 example rows (the switch above) and ask again.' : `Answered in ${((performance.now() - t0) / 1000).toFixed(1)} seconds`);
    if (!x.error) known.set(key, x);
  }

  $('.shop', box).replaceChildren(...SHOP.map(preview)); use('mine');
  $('form', box).onsubmit = (e) => { e.preventDefault(); const q = input.value.trim(); if (send.disabled) return; if (!q) { say('Please type a question first.'); input.focus(); return; } ask(q); };

  let warm = false;
  return {
    open([kind, id]) {
      if (!warm) { warm = true; fetch('/api/ask').catch(() => {}); }   // wakes the server, so the first question does not wait for it
      const next = kind === 'saved' ? 'saved' : ['example', 'sample'].includes(kind) ? 'shop' : 'mine', now = next === 'saved' ? turn + 1 : turn; if (next !== source || next === 'saved') use(next);
      if (kind === 'sample' && SAMPLES[id - 1]) ready(SAMPLES[id - 1]);
      else if (kind === 'saved') history.list().then((all) => { if (now !== turn) return; const x = all.find((e) => e.id === id); if (x) { x.saved = true; show(x, `“${x.q}”${x.from ? ` from ${x.from}` : ''}. Saved on ${new Date(x.at).toLocaleDateString('en-GB', { day: 'numeric', month: 'long' })}`); } else say('That saved answer is gone.'); }).catch(() => say('Your history could not be opened.'));
      else if (!box.classList.contains('thinking') && answer.hidden) stage?.show(next === 'shop' || own.data ? 'data' : 'ask');
    },
    // someone logged in or out: a guest who logs in keeps the open file
    clear(keep) { turn++; known.clear(); if (!keep) own.close(); use(source); if (keep && own.data) details(); },
  };
}
