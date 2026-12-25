// Opens a visitor's file and runs queries on it, in the background of their own browser.
// Nothing here sends anything anywhere.
import { initSqlJs, Papa, readExcel } from './vendor/tables.min.js';
import { cleanName, shape } from './tables.js';

const MAX_ROWS = 200, MAX_CELL = 200, MOST_TABLES = 30, MOST_COLUMNS = 250;
const quote = (name) => `"${name.replaceAll('"', '""')}"`;
class Problem extends Error {}         // a message meant for the visitor
let db = null, SQL = null;

const all = (sql) => { const s = db.prepare(sql), out = []; try { while (s.step()) out.push(s.get()); } finally { s.free(); } return out; };
const kind = (file) => file.name.toLowerCase().split('.').pop();

async function sheets(file, notes) {
  const base = file.name.replace(/\.[^.]+$/, '');
  if (['csv', 'tsv', 'txt'].includes(kind(file))) {
    const bytes = await file.arrayBuffer(); let text;
    try { text = new TextDecoder('utf-8', { fatal: true }).decode(bytes); } catch { text = new TextDecoder('windows-1252').decode(bytes); }   // old Excel exports
    return [[base, Papa.parse(text.replace(/^\uFEFF/, ''), { skipEmptyLines: 'greedy' }).data]];
  }
  if (kind(file) === 'xls') throw new Problem('That is an old .xls file. Open it in Excel, choose Save As, pick "Excel Workbook (.xlsx)", and try again.');
  let book; try { book = await readExcel(await file.arrayBuffer()); } catch { throw new Problem(`${file.name} could not be read. If it has a password, remove it and save the file again.`); }
  const full = book.filter((s) => s.data.length);
  return full.map((s) => [full.length === 1 || /^sheet ?\d*$/i.test(s.sheet) ? (full.length === 1 ? base : `${base} ${s.sheet}`) : s.sheet, s.data]);
}

function put(table) {
  db.run(`CREATE TABLE ${quote(table.name)} (${table.columns.map((c) => `${quote(c.name)} ${c.type}${c.type === 'TEXT' ? ' COLLATE NOCASE' : ''}`).join(', ')})`);   // NOCASE: "paid" also finds "Paid"
  const add = db.prepare(`INSERT INTO ${quote(table.name)} VALUES (${table.columns.map(() => '?').join(',')})`);
  db.run('BEGIN'); for (const r of table.rows) add.run(r); db.run('COMMIT'); add.free();
}

// How a text column is written, never what it says: Yes and No, or lists like "Chinese, Thai".
const PAIRS = { no_yes: 'yes/no', n_y: 'y/n', false_true: 'true/false' };
function habit(table, column) {
  const t = quote(table), c = quote(column), seen = all(`SELECT DISTINCT lower(${c}) FROM ${t} WHERE ${c} IS NOT NULL LIMIT 3`).map((r) => r[0]).sort().join('_');
  if (PAIRS[seen]) return PAIRS[seen]; if (seen === 'yes' || seen === 'no') return 'yes/no';
  return all(`SELECT avg(instr(${c}, ', ') > 0) FROM ${t}`)[0][0] >= .2 ? 'list' : undefined;
}

function describe(notes) {
  const names = all("SELECT name FROM sqlite_master WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%' ORDER BY type, rowid").map((r) => r[0]), tables = []; let columns = 0;
  for (const name of names) {
    const info = all(`PRAGMA table_info(${quote(name)})`); if (!info.length) continue;
    if (tables.length >= MOST_TABLES || columns + info.length > MOST_COLUMNS) { notes.push(`This file is very big, so only the first ${tables.length} tables are used.`); break; }
    columns += info.length;
    const refs = Object.fromEntries(all(`PRAGMA foreign_key_list(${quote(name)})`).map((r) => [r[3], [r[2], r[4]]]));
    tables.push({ name, count: all(`SELECT count(*) FROM ${quote(name)}`)[0][0], columns: info.map((c) => ({ name: c[1], type: c[2] || 'TEXT', key: c[5] > 0, ref: refs[c[1]], hint: /TEXT|CHAR/i.test(c[2]) ? habit(name, c[1]) : undefined })), rows: all(`SELECT * FROM ${quote(name)} LIMIT 5`).map((r) => r.map(cell)) });
  }
  return tables;
}

const say = (name) => name.replace(/_+/g, ' ').trim();
const CODE = /(^|_)(id|no|number|code|phone|mobile|pin|pincode|zip|year|sr|serial|roll|key)$/i;
// Questions this file can really answer, made here from its columns.
function suggest(tables) {
  const t = [...tables].sort((a, b) => b.count - a.count)[0]; if (!t || !t.count) return [];
  const numbers = t.columns.filter((c) => /INT|REAL|NUM|DEC|FLOAT|DOUBLE/i.test(c.type) && !c.key && !c.ref && !CODE.test(c.name)), dates = t.columns.filter((c) => /DATE/i.test(c.type));
  const groups = t.columns.filter((c) => /TEXT|CHAR/i.test(c.type) && !c.key && !CODE.test(c.name)).filter((c) => { const n = all(`SELECT count(DISTINCT ${quote(c.name)}) FROM ${quote(t.name)}`)[0][0]; return n > 1 && n <= 40 && n < t.count; });
  const out = [`How many rows are in ${say(t.name)}?`], n = numbers.at(-1), g = groups[0];
  if (n && g) out.unshift(`What is the total ${say(n.name)} for each ${say(g.name)}?`);
  if (n && dates[0]) out.push(`What is the total ${say(n.name)} in each month of ${say(dates[0].name)}?`);
  if (groups[1]) out.push(`How many rows are there for each ${say(groups[1].name)}?`); else if (g) out.push(`How many rows are there for each ${say(g.name)}?`);
  if (n) out.push(`What is the average ${say(n.name)}?`);
  return out.slice(0, 4);
}

const cell = (v) => (v instanceof Uint8Array ? '(binary)' : typeof v === 'string' && v.length > MAX_CELL ? `${v.slice(0, MAX_CELL)}...` : v);

const jobs = {
  async open({ files }) {
    SQL ??= await initSqlJs({ locateFile: () => new URL('./vendor/sqlite.wasm', import.meta.url).href });
    db?.close(); db = null; const notes = [], saved = files.find((f) => ['sqlite', 'sqlite3', 'db'].includes(kind(f)));
    if (saved) {
      if (files.length > 1) notes.push(`Only ${saved.name} is used: a database is opened on its own.`);
      try { db = new SQL.Database(new Uint8Array(await saved.arrayBuffer())); all('SELECT count(*) FROM sqlite_master'); } catch { db = null; throw new Problem(`${saved.name} is not a SQLite database, or it is damaged.`); }
    } else {
      db = new SQL.Database(); const used = new Set();
      for (const f of files) for (const [title, rows] of await sheets(f, notes)) { const t = shape(rows, title, notes); if (t) { t.name = cleanName(title, used.size, used, 'table'); put(t); } }
    }
    db.run('PRAGMA query_only = ON');
    const tables = describe(notes); if (!tables.length) throw new Problem('There are no filled tables in that file.');
    return { tables, notes: [...new Set(notes)], ideas: suggest(tables) };
  },
  async run({ sql }) {
    if (!/^\s*(select|with)\b/i.test(sql)) throw new Problem('no query');
    const s = db.prepare(sql), rows = [];
    try { while (rows.length <= MAX_ROWS && s.step()) rows.push(s.get().map(cell)); return { columns: s.getColumnNames(), rows: rows.slice(0, MAX_ROWS), more: rows.length > MAX_ROWS }; } finally { s.free(); }
  },
};

self.onmessage = async ({ data }) => {
  try { postMessage({ id: data.id, ok: await jobs[data.job](data) }); } catch (e) { postMessage({ id: data.id, error: e instanceof Problem ? e.message : '', detail: String(e?.message || e) }); }
};
