// Turns the rows of a spreadsheet into a clean table: finds the heading, names the columns, and reads
// numbers and dates that were typed as text. No browser functions here, so it can be tested alone.
const RESERVED = new Set('all alter and as asc between by case check create cross default delete desc distinct drop else end except exists for foreign from full group having in index inner insert intersect into is join key left like limit natural not null on or order outer primary references right select set table then to transaction union unique update using values view when where with'.split(' '));
const NOTHING = /^(-+|n\/?a|null|none|nil|#n\/a)$/i;
const NUMBER = /^[-+]?\s?(?:₹|rs\.?|inr|\$|€|£)?\s?[-+]?(?:\d+|\d{1,3}(?:,\d{2,3})+)(?:\.\d+)?\s?%?$/i;
const MONTHS = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'];
const TOTAL = /^(grand |sub ?)?totals?\b/i;

export const isEmpty = (v) => v === null || v === undefined || (typeof v === 'string' && (v.trim() === '' || NOTHING.test(v.trim())));

export function cleanName(text, i, used, fallback = 'column') {
  let name = String(text ?? '').normalize('NFKC').trim().replace(/(\p{Ll}|\d)(\p{Lu}\p{Ll}|\p{Lu}+$)/gu, '$1_$2').toLowerCase().replace(/%/g, ' percent ').replace(/[^\p{L}\p{M}\p{N}]+/gu, '_').replace(/^_+|_+$/g, '').slice(0, 48);
  if (!name) name = `${fallback}_${i + 1}`;
  if (/^\d/.test(name)) name = `${fallback === 'column' ? 'col' : fallback}_${name}`;
  if (RESERVED.has(name)) name += '_';
  let one = name, n = 2; while (used.has(one)) one = `${name}_${n++}`;
  used.add(one); return one;
}

export function toNumber(v) {
  if (typeof v === 'number') return Number.isFinite(v) ? v : null;
  let s = String(v).trim(); const minus = /^\(.*\)$/.test(s); if (minus) s = s.slice(1, -1).trim();
  if (!NUMBER.test(s) || /^\+\d{7,}/.test(s) || /^0\d/.test(s)) return undefined;          // +91... and 00123 are codes, not amounts
  const digits = s.replace(/rs\./i, '').replace(/[^\d.]/g, ''); if (digits.replace('.', '').length > 15) return undefined;
  const n = Number(digits); return Number.isNaN(n) ? undefined : minus || /^[^\d]*-/.test(s) ? -Math.abs(n) : n;
}

const pad = (n) => String(n).padStart(2, '0');
const day = (y, m, d) => { if (y < 100) y += y < 50 ? 2000 : 1900; const t = new Date(Date.UTC(y, m - 1, d)); return t.getUTCMonth() === m - 1 && t.getUTCDate() === d && y > 1000 && y < 3000 ? `${y}-${pad(m)}-${pad(d)}` : undefined; };
// "order" says how 05/06/2026 is meant: 'dm' is 5 June, 'md' is 6 May.
export function toDate(v, order = 'dm') {
  if (v instanceof Date) { if (Number.isNaN(+v)) return undefined; const s = v.toISOString(); return s.slice(11, 19) === '00:00:00' ? s.slice(0, 10) : `${s.slice(0, 10)} ${s.slice(11, 16)}`; }
  const s = String(v).trim(); let m;
  if ((m = s.match(/^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?:[T ](\d{1,2}:\d{2}).*)?$/))) { const d = day(+m[1], +m[2], +m[3]); return d && (m[4] ? `${d} ${m[4].padStart(5, '0')}` : d); }
  if ((m = s.match(/^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d{2})(?:,? (\d{1,2}:\d{2}).*)?$/))) return order === 'dm' ? day(+m[3], +m[2], +m[1]) : day(+m[3], +m[1], +m[2]);
  if ((m = s.match(/^(\d{1,2})[- ]([a-z]{3})[a-z]*[-, ]+(\d{4}|\d{2})$/i)) && MONTHS.includes(m[2].toLowerCase())) return day(+m[3], MONTHS.indexOf(m[2].toLowerCase()) + 1, +m[1]);
  if ((m = s.match(/^([a-z]{3})[a-z]* (\d{1,2}),? (\d{4})$/i)) && MONTHS.includes(m[1].toLowerCase())) return day(+m[3], MONTHS.indexOf(m[1].toLowerCase()) + 1, +m[2]);
  return undefined;
}

// A column keeps one kind of value, and only if every filled cell fits: one odd cell leaves it as text.
function readColumn(cells) {
  const full = cells.filter((v) => !isEmpty(v));
  if (!full.length) return { type: 'TEXT', read: () => null };
  if (full.every((v) => typeof v === 'boolean')) return { type: 'BOOLEAN', read: Number };   // 1 or 0, as in SQL
  const text = (v) => (v instanceof Date ? toDate(v) : typeof v === 'boolean' ? (v ? 'yes' : 'no') : String(v).trim());
  if (full.every((v) => typeof v !== 'boolean' && !(v instanceof Date) && toNumber(v) !== undefined)) return { type: full.every((v) => Number.isInteger(toNumber(v))) ? 'INTEGER' : 'REAL', read: toNumber };
  for (const order of ['dm', 'md']) if (full.every((v) => (v instanceof Date || typeof v === 'string') && toDate(v, order) !== undefined)) {
    const unsure = order === 'dm' && full.some((v) => typeof v === 'string' && /^\d{1,2}[-/.]\d/.test(v.trim())) && full.every((v) => toDate(v, 'md') !== undefined);
    return { type: 'DATE', read: (v) => toDate(v, order), unsure };
  }
  return { type: 'TEXT', read: text };
}

export function shape(rows, name, notes = []) {
  const filled = (r) => r.reduce((n, v) => n + !isEmpty(v), 0);
  let data = rows.filter((r) => filled(r));
  if (!data.length) return null;
  // The heading is the first row that is about as wide as the table; titles above it are narrower.
  const widest = Math.max(...data.slice(0, 30).map(filled)), start = Math.max(0, data.findIndex((r) => filled(r) >= Math.max(1, widest * .6))), top = data[start];
  const isWord = (v) => typeof v === 'string' && !isEmpty(v) && toNumber(v) === undefined && toDate(v) === undefined, isYear = (v) => /^(19|20)\d\d$/.test(v);
  const headed = top.some(isWord) && top.filter((v) => isWord(v) || isYear(v)).length >= filled(top) / 2;   // "City, 2024, 2025" is a heading too
  if (start) notes.push(`${name}: skipped ${start} ${start === 1 ? 'line' : 'lines'} above the headings.`);
  data = data.slice(start + (headed ? 1 : 0));
  // A "Total" line at the bottom would be counted twice in every sum.
  let cut = 0; while (cut < 3 && data.length > 1 && TOTAL.test(String(data.at(-1).find((v) => !isEmpty(v)) ?? '').trim())) { data.pop(); cut++; }
  if (cut) notes.push(`${name}: left out the total line at the bottom, so sums are not counted twice.`);
  if (!data.length) return null;
  const width = data.reduce((n, r) => Math.max(n, r.length), headed ? top.length : 0), used = new Set(), columns = [], readers = [];
  for (let i = 0; i < width; i++) {
    const cells = data.map((r) => r[i]); if (cells.every(isEmpty) && (!headed || isEmpty(top[i]))) continue;   // an empty column between two others
    const c = readColumn(cells), title = headed ? top[i] : ''; if (c.unsure) notes.push(`${name}: read the dates in "${title || i + 1}" as day/month/year.`);
    columns.push({ name: cleanName(title instanceof Date ? toDate(title) : title, i, used), type: c.type }); readers.push([i, c.read]);
  }
  return { name, columns, rows: data.map((r) => readers.map(([i, read]) => (isEmpty(r[i]) ? null : read(r[i])))) };
}
