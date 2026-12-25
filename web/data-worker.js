// Opens a visitor's file and runs queries on it, in the background of their own browser.
// Nothing here sends anything anywhere.
import { initSqlJs, Papa, readExcel, unzipSync } from './vendor/tables.min.js';
import { cleanName, shape } from './tables.js';
import { wordTables } from './word.js';

const MAX_ROWS = 200, MAX_CELL = 200, MOST_TABLES = 30, MOST_COLUMNS = 250;
const quote = (name) => `"${name.replaceAll('"', '""')}"`;
class Problem extends Error {}         // a message meant for the visitor
let db = null, SQL = null;

const all = (sql) => { const s = db.prepare(sql), out = []; try { while (s.step()) out.push(s.get()); } finally { s.free(); } return out; };
const kind = (file) => file.name.toLowerCase().split('.').pop();

// [title, rows] for every sheet or table in one file
async function sheets(file, alone) {
  const base = file.name.replace(/\.[^.]+$/, '').replace(/ ?\(\d+\)$/, ''), ext = kind(file);
  if (['csv', 'tsv', 'txt'].includes(ext)) {
    const bytes = await file.arrayBuffer(); let text;
    try { text = new TextDecoder('utf-8', { fatal: true }).decode(bytes); } catch { text = new TextDecoder('windows-1252').decode(bytes); }   // old Excel exports
    return [[base, Papa.parse(text.replace(/^\uFEFF/, ''), { skipEmptyLines: 'greedy' }).data]];
  }
  if (ext === 'xls') throw new Problem('that is an old .xls file. Open it in Excel, choose Save As, pick "Excel Workbook (.xlsx)", and try again.');
  if (ext === 'doc') throw new Problem('that is an old .doc file. Open it in Word, choose Save As, pick "Word Document (.docx)", and try again.');
  if (ext === 'docx') {
    let xml; try { xml = unzipSync(new Uint8Array(await file.arrayBuffer()), { filter: (f) => f.name === 'word/document.xml' && f.originalSize < 2e8 })['word/document.xml']; } catch { /* told below */ }
    if (!xml) throw new Problem('it could not be read. If it has a password, remove it and save the file again.');
    const found = wordTables(new TextDecoder().decode(xml)); if (!found.length) throw new Problem('there is no table in this Word file. AgentZero answers from tables, not from ordinary text.');
    return found.map((rows, i) => [found.length === 1 ? base : `${base} ${i + 1}`, rows]);
  }
  let book; try { book = await readExcel(await file.arrayBuffer()); } catch { throw new Problem('it could not be read. If it has a password, remove it and save the file again.'); }
  const full = book.filter((s) => s.data.length);
  return full.map((s) => [full.length === 1 ? base : alone && !/^sheet ?\d*$/i.test(s.sheet) ? s.sheet : `${base} ${s.sheet}`, s.data]);
}

async function database(file) {
  let one = null; try { one = new SQL.Database(new Uint8Array(await file.arrayBuffer())); one.exec('SELECT count(*) FROM sqlite_master'); return one; } catch { one?.close(); throw new Problem('it is not a SQLite database, or it is damaged.'); }
}

// Copies the tables of one SQLite file next to the tables of the other files.
function copyIn(one, base, used) {
  const read = (sql) => one.exec(sql)[0]?.values ?? [], names = [];
  for (const [table] of read("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY rowid")) {
    const columns = read(`PRAGMA table_info(${quote(table)})`).map((c) => ({ name: c[1], type: /^[\w (),]*$/.test(c[2]) && c[2] ? c[2] : 'TEXT' })); if (!columns.length) continue;
    const name = used.has(table) ? cleanName(`${base} ${table}`, 0, used, 'table') : table; used.add(name); names.push(name);
    put({ name, columns, rows: read(`SELECT * FROM ${quote(table)}`) });
  }
  return names;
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

// Which column of one table points to which column of another, found from the values:
// sales.customer_id holds the ids of customers. This is how one question can use many files.
const VAGUE = /^(id|no|number|code|key|index|row|serial|sr|sl|sr_no|sl_no|s_no|serial_no|serial_number|sno|column_\d+)$/;
function connect(tables, notes) {
  const one = (sql) => all(sql)[0], group = (type) => (/INT/i.test(type) ? 'number' : /TEXT|CHAR/i.test(type) ? 'text' : ''), root = (s) => s.toLowerCase().replace(/ies$/, 'y').replace(/s$/, '');
  const look = (t) => t.columns.map((c) => c.name).join('|');       // January and February: the same table twice, not linked ones
  const parents = tables.flatMap((t) => t.columns.filter((c) => group(c.type) && !(c.hint in HAS_TWO)).filter((c) => { const [n, distinct] = one(`SELECT count(${quote(c.name)}), count(DISTINCT ${quote(c.name)}) FROM ${quote(t.name)}`); return n > 1 && n === distinct && n >= t.count * .9; }).map((c) => ({ t, c })));
  let tries = 0;
  for (const t of tables) for (const c of t.columns) {
    if (!group(c.type) || c.ref || c.hint in HAS_TWO) continue; let best = null;
    for (const p of parents) {
      if (p.t === t || look(p.t) === look(t) || group(p.c.type) !== group(c.type) || (p.c.ref && p.c.ref[0] === t.name)) continue;
      const a = c.name.toLowerCase(), b = p.c.name.toLowerCase(), same = a === b && !VAGUE.test(a) && (group(c.type) === 'text' || CODE.test(a)), points = VAGUE.test(b) && a !== b && a.replace(/_?(id|no|number|code|key)$/, '') === root(p.t.name) && a !== root(p.t.name);
      if (group(c.type) === 'number' && !same && !points) continue;          // 1, 2, 3 would match any list of ids
      if (++tries > 400) break;
      const [n, hit] = one(`SELECT count(*), sum(v IN (SELECT ${quote(p.c.name)} FROM ${quote(p.t.name)})) FROM (SELECT DISTINCT ${quote(c.name)} AS v FROM ${quote(t.name)} WHERE ${quote(c.name)} IS NOT NULL LIMIT 2000)`);
      const score = n > 1 ? hit / n + (same || points ? .5 : 0) : 0; if (n > 1 && hit / n >= (same || points ? .3 : .6) && score > (best?.score ?? 0)) best = { score, p };
    }
    if (best) { c.ref = [best.p.t.name, best.p.c.name]; notes.push(`Connected: "${c.name}" in ${t.name} with "${best.p.c.name}" in ${best.p.t.name}.`); }
  }
  const alike = tables.length > 1 && tables.every((t) => look(t) === look(tables[0]));
  if (alike) notes.push('These tables have the same columns, so one question can add them together.');
  else if (tables.length > 1 && !tables.some((t) => t.columns.some((c) => c.ref))) notes.push('No matching column was found between these tables. Questions about one table work, but questions that mix them may not. A shared column, such as a customer ID in both, connects them.');
}
const HAS_TWO = Object.fromEntries(Object.values(PAIRS).map((p) => [p, true]));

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

const say = (name) => name.replace(/_+/g, ' ').trim(), sum = (name) => (/^total /.test(say(name)) ? say(name) : `total ${say(name)}`);
const CODE = /(^|_)(id|no|number|code|phone|mobile|pin|pincode|zip|year|sr|serial|roll|key)$/i;
// Questions this file can really answer, made here from its columns.
function suggest(tables) {
  const joined = tables.find((x) => x.columns.some((c) => c.ref)), t = joined || [...tables].sort((a, b) => b.count - a.count)[0]; if (!t || !t.count) return [];
  const numbers = t.columns.filter((c) => /INT|REAL|NUM|DEC|FLOAT|DOUBLE/i.test(c.type) && !c.key && !c.ref && !CODE.test(c.name)), dates = t.columns.filter((c) => /DATE/i.test(c.type));
  const groupsOf = (t) => t.columns.filter((c) => /TEXT|CHAR/i.test(c.type) && !c.key && !CODE.test(c.name)).filter((c) => { const n = all(`SELECT count(DISTINCT ${quote(c.name)}) FROM ${quote(t.name)}`)[0][0]; return n > 1 && n <= 40 && n < t.count; }), groups = groupsOf(t);
  const out = [`How many rows are in ${say(t.name)}?`], n = numbers.at(-1), g = groups[0];
  if (n && g) out.unshift(`What is the ${sum(n.name)} for each ${say(g.name)}?`);
  if (n && dates[0]) out.push(`What is the ${sum(n.name)} in each month of ${say(dates[0].name)}?`);
  if (groups[1]) out.push(`How many rows are there for each ${say(groups[1].name)}?`); else if (g) out.push(`How many rows are there for each ${say(g.name)}?`);
  if (n) out.push(`What is the average ${say(n.name)}?`);
  const other = joined && tables.find((x) => x.name === t.columns.find((c) => c.ref).ref[0]), far = other && groupsOf(other)[0];   // a question that needs two tables
  if (far) out.unshift(n ? `What is the ${sum(n.name)} in ${say(t.name)} for each ${say(far.name)} in ${say(other.name)}?` : `How many ${say(t.name)} rows are there for each ${say(far.name)} in ${say(other.name)}?`);
  return out.slice(0, 4);
}

const cell = (v) => (v instanceof Uint8Array ? '(binary)' : typeof v === 'string' && v.length > MAX_CELL ? `${v.slice(0, MAX_CELL)}...` : v);

const jobs = {
  async open({ files }) {
    SQL ??= await initSqlJs({ locateFile: () => new URL('./vendor/sqlite.wasm', import.meta.url).href });
    const before = db, notes = [], parts = [], used = new Set(); let first = '';
    try {
      const lite = (f) => ['sqlite', 'sqlite3', 'db'].includes(kind(f)), whole = files.length === 1 && lite(files[0]); db = whole ? null : new SQL.Database();
      for (const f of files) {
        try {
          const names = [];
          if (whole) db = await database(f);
          else if (lite(f)) { const one = await database(f); try { names.push(...copyIn(one, f.name.replace(/\.[^.]+$/, ''), used)); } finally { one.close(); } }
          else for (const [title, rows] of await sheets(f, files.length === 1)) { const t = shape(rows, title, notes); if (t) { t.name = cleanName(title, used.size, used, 'table'); put(t); names.push(t.name); } }
          if (!whole && !names.length) throw new Problem('there are no filled tables in it.');
          parts.push(names);
        } catch (e) { if (!(e instanceof Problem)) throw e; parts.push(null); first ||= `${f.name}: ${e.message}`; notes.unshift(`Left out ${f.name}: ${e.message}`); }   // the other files still open
      }
      if (parts.every((p) => !p)) throw new Problem(first);
    } catch (e) { db?.close(); db = before; throw e; }          // keep what was open before
    before?.close();
    db.run('PRAGMA query_only = ON');
    const tables = describe(notes); if (!tables.length) throw new Problem('There are no filled tables in that file.');
    if (tables.length > 1) connect(tables, notes);
    return { parts, tables, notes: [...new Set(notes)], ideas: suggest(tables) };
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
