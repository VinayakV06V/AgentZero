import { createStage } from './scene.js';

const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const root = document.documentElement, body = document.body;
const still = matchMedia('(prefers-reduced-motion: reduce)').matches;

// Sample answers. The numbers come from running each query on AgentZero's made-up demo shop.
const QS = [
  { q: 'How much did we sell in each city?', columns: ['city', 'revenue'], rows: [['Pune', 135548], ['Bengaluru', 65094], ['Chennai', 61380], ['Delhi', 51668], ['Mumbai', 9614]],
    sql: 'SELECT c.city,\n       SUM(oi.quantity * p.price) AS revenue\nFROM order_items oi\nJOIN products p ON p.id = oi.product_id\nJOIN orders o ON o.id = oi.order_id\nJOIN customers c ON c.id = o.customer_id\nGROUP BY c.city\nORDER BY revenue DESC' },
  { q: 'Which categories earn the most?', columns: ['category', 'revenue'], rows: [['electronics', 144604], ['bags', 130000], ['kitchen', 41100], ['stationery', 7600]],
    sql: 'SELECT p.category,\n       SUM(oi.quantity * p.price) AS revenue\nFROM order_items oi\nJOIN products p ON p.id = oi.product_id\nGROUP BY p.category\nORDER BY revenue DESC' },
  { q: 'How many active customers are in each city?', columns: ['city', 'customers'], rows: [['Pune', 6], ['Delhi', 4], ['Bengaluru', 3], ['Chennai', 2], ['Mumbai', 1]],
    sql: "SELECT city,\n       COUNT(*) AS customers\nFROM customers\nWHERE status = 'A'\nGROUP BY city\nORDER BY customers DESC" },
  { q: 'Which 5 products sell the most?', columns: ['name', 'sold'], rows: [['Laptop sleeve', 83], ['Gel pen', 80], ['Notebook', 68], ['Water bottle', 57], ['Desk lamp', 57]],
    sql: 'SELECT p.name,\n       SUM(oi.quantity) AS sold\nFROM order_items oi\nJOIN products p ON p.id = oi.product_id\nGROUP BY p.name\nORDER BY sold DESC\nLIMIT 5' },
];
let stage = null, open = true;
try { stage = createStage($('#stage'), { still }); } catch (e) { root.classList.add('no3d'); console.warn('3D is not available here', e); }

/* the question box: saved answers for the samples, the server for everything else */
const KEYWORDS = /\s+(?=(?:FROM|(?:LEFT |INNER |CROSS |FULL |RIGHT )?(?:OUTER )?JOIN|WHERE|GROUP BY|HAVING|ORDER BY|LIMIT|UNION|EXCEPT|INTERSECT)\b)/gi;
// The server sends SQL on one line. Break it before each part, but never inside quotes.
const layOut = (sql) => sql.split(/('(?:[^']|'')*'|"(?:[^"]|"")*")/).map((s, i) => (i % 2 ? s : s.replace(KEYWORDS, '\n'))).join('');
const isNumber = (v) => typeof v === 'number';
const cellText = (v) => (v === null ? 'empty' : isNumber(v) ? v.toLocaleString('en-US', { maximumFractionDigits: 2, useGrouping: Math.abs(v) >= 1e4 }) : String(v));

$$('.tool').forEach((box) => {
  const input = $('input', box), note = $('.note', box), table = $('table', box), pre = $('pre', box), send = $('form button', box);
  let turn = 0;   // a late answer to an older question is thrown away
  const busy = (on) => { send.disabled = on; box.setAttribute('aria-busy', on); };
  const say = (text) => { note.textContent = text; };
  const mark = (x) => $$('.asks button', box).forEach((b, i) => b.setAttribute('aria-pressed', QS[i] === x));
  const pick = (x) => { turn++; busy(false); input.value = x.q; show(x); };
  QS.forEach((x) => { const b = document.createElement('button'); b.type = 'button'; b.textContent = x.q; b.onclick = () => pick(x); $('.asks', box).append(b); });

  function fill(x, first) {
    const nums = x.columns.map((_, i) => x.rows.every((r) => r[i] === null || isNumber(r[i])));
    const line = (tag, values) => {
      const tr = document.createElement('tr');
      values.forEach((v, i) => { const c = document.createElement(tag); if (tag === 'th') c.scope = 'col'; c.textContent = tag === 'th' ? v : cellText(v); c.classList.toggle('num', nums[i]); tr.append(c); });
      return tr;
    };
    $('thead', box).replaceChildren(line('th', x.columns));
    $('tbody', box).replaceChildren(...x.rows.map((r, i) => { const tr = line('td', r); tr.style.setProperty('--i', Math.min(i, 12)); return tr; }));
    if (first) return;
    const bars = nums.length === 2 && !nums[0] && nums[1] ? x.rows.slice(0, 5).map((r) => Math.max(0, r[1] || 0)) : [];   // a name and a number: easy to compare
    stage?.answer(bars.length > 1 && Math.max(...bars) > 0 ? bars : 'data');
  }

  function show(x, first) {
    const rows = x.rows || [];
    mark(x);
    pre.hidden = !x.sql; pre.textContent = x.sql ? layOut(x.sql) : '';
    table.hidden = !rows.length;
    if (rows.length) fill(x, first); else stage?.answer('ask');
    if (x.error) say(x.error);
    else if (first) say('');
    else if (!rows.length) say('The SQL ran, but no rows match.');
    else if (x.more) say(`Showing the first ${rows.length} rows.`);
    else say(rows.length === 1 ? '1 row.' : `${rows.length} rows.`);
  }

  async function ask(q) {
    const mine = ++turn; busy(true); mark(null); say('AgentZero is writing the SQL...');
    let reply;
    try {
      const res = await fetch('/api/ask', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ question: q }), signal: AbortSignal.timeout(65000) });
      const json = res.headers.get('content-type')?.includes('json');   // the firewall's "too many" page is not JSON
      if (res.status === 429 && !json) reply = { error: 'That was a lot of questions. Please wait a few minutes. The sample questions still work.' };
      else reply = await res.json();
    } catch { reply = { error: 'AgentZero could not be reached. Please try again. The sample questions still work.' }; }
    if (mine !== turn) return;
    busy(false); show(reply);
  }

  $('form', box).onsubmit = (e) => {
    e.preventDefault();
    const q = input.value.trim();
    if (send.disabled) return;
    if (!q) { say('Please type a question first.'); input.focus(); return; }
    const x = QS.find((y) => y.q.toLowerCase() === q.toLowerCase());
    if (x) pick(x); else ask(q);
  };
  input.value = QS[0].q; show(QS[0], true);
});
stage?.answer(QS[0].rows.map((r) => r[1]));
$$('.sixty').forEach((b) => { b.innerHTML = Array.from({ length: 60 }, (_, i) => `<i class="${i < 47 ? 'y' : ''}" style="transition-delay:${i * 14}ms"></i>`).join(''); });

/* cards lean towards the pointer */
if (!still) $$('.deck li').forEach((c) => { c.addEventListener('pointermove', (e) => { const r = c.getBoundingClientRect(); c.style.setProperty('--ry', ((e.clientX - r.left) / r.width - .5) * 16 + 'deg'); c.style.setProperty('--rx', (.5 - (e.clientY - r.top) / r.height) * 14 + 'deg'); }); c.addEventListener('pointerleave', () => { c.style.removeProperty('--rx'); c.style.removeProperty('--ry'); }); });

/* things that arrive as you scroll */
const rise = $$('.herofoot,.how h2,.tool,.score>div');
rise.forEach((e) => e.classList.add('rise'));
const seen = new IntersectionObserver((list) => list.forEach((e) => { if (e.isIntersecting) { e.target.classList.add('in'); seen.unobserve(e.target); } }), { threshold: .12 });
rise.forEach((e) => seen.observe(e));

/* scrolling decides what the 3D shape is and where it sits */
function follow() {
  const main = $('#site'), vh = innerHeight, phone = innerWidth <= 820, wide = Math.min(1, innerWidth / innerHeight / 1.6);
  const mid = (el) => { const r = el.getBoundingClientRect(); return Math.min(1, Math.max(0, (vh * .75 - r.top) / (vh * .6))); };   // 0 before it arrives, 1 once it is here
  const side = phone ? { x: 0, y: 1.25, size: .56 } : { x: -2.35 * wide, y: 0, size: .92 };
  const mix = (a, b, t) => a + (b - a) * t;
  const place = (a, b, t) => ({ x: mix(a.x, b.x, t), y: mix(a.y, b.y, t), size: mix(a.size, b.size, t) });
    const how = $('.how', main), pin = Math.max(0, Math.min(1, -how.getBoundingClientRect().top / (how.offsetHeight - vh))), a = mid(how), t = mid($('.try', main)), s = mid($('.score', main));
    const step = Math.min(2, pin * 3 - .0001), at = Math.max(0, Math.floor(step)), part = Math.min(1, Math.max(0, (step - at - .55) / .45));
    const shape = s > 0 ? 3 + s : t > 0 ? 3 : a < 1 ? a : at >= 2 ? 3 : 1 + at + part;
    const active = Math.min(2, Math.round(at + part));
    $$('.deck li', main).forEach((li, i) => { li.classList.toggle('on', i === active); li.classList.toggle('past', i < active); li.classList.toggle('gone', i < active - (phone ? 0 : 1)); });
    $('.deck', main).style.setProperty('--p', (phone ? active : Math.max(0, active - 1)) * (Math.min(320, innerWidth * .74) + 18) / 292); $('.deck', main).style.transition = 'transform .8s cubic-bezier(.2,.8,.2,1)';
    let p = place(phone ? { x: 0, y: .06, size: .5 } : { x: 0, y: .22, size: 1.02 }, side, a);
    if (!phone) p = place(p, { x: 2.3 * wide, y: 0, size: 1 }, s);
    stage?.set({ shape, ...p });
}
addEventListener('scroll', follow, { passive: true }); addEventListener('resize', follow);

/* the opening page */
function enter(fast) { if (!open) return; open = false; body.classList.add('leaving'); follow();
  const done = () => { body.classList.remove('opening', 'leaving', 'formed'); follow(); }; if (stage) stage.enter(done, fast); else done(); }
function start() { open = true; scrollTo({ top: 0, behavior: 'instant' }); body.classList.add('opening'); body.classList.remove('leaving', 'formed'); const ready = () => open && body.classList.add('formed'); if (stage) stage.play(ready); else ready(); }

$('#enter').onclick = () => enter();
$('#replay').onclick = start;
addEventListener('wheel', (e) => { if (open && e.deltaY > 4) enter(); }, { passive: true });
let y0 = 0; addEventListener('touchstart', (e) => { y0 = e.touches[0].clientY; }, { passive: true }); addEventListener('touchmove', (e) => { if (open && y0 - e.touches[0].clientY > 40) enter(); }, { passive: true });
follow(); start();
window.preview = { stage, enter };
