// Reads the tables of a Word file (word/document.xml): a list of tables, each a list of rows.
const ENTITY = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'" };
const plain = (s) => s.replace(/&(#x[\da-f]+|#\d+|\w+);/gi, (all, e) => (e[0] === '#' ? String.fromCodePoint(e[1].toLowerCase() === 'x' ? parseInt(e.slice(2), 16) : +e.slice(1)) : ENTITY[e] ?? all));

export function wordTables(xml) {
  const tables = []; let depth = 0, row = null, cell = null, wide = 1, text = false;
  for (const [, close, tag, inside, self, words] of xml.matchAll(/<(\/?)w:(tbl|tr|tc|p|t|tab|br|gridSpan)(?=[\s/>])([^>]*?)(\/?)>|([^<]+)/g)) {
    if (words) { if (text && cell !== null) cell += plain(words); continue; }
    if (tag === 'tbl') { if (!close && ++depth === 1) tables.push([]); if (close) depth--; continue; }
    if (tag === 't') { text = !close && !self; continue; }
    if (cell !== null && (tag === 'tab' || tag === 'br' || (tag === 'p' && close))) { cell += ' '; continue; }
    if (depth !== 1) continue;                    // a table inside a cell stays text of that cell
    if (tag === 'tr') { if (close && row) { tables.at(-1).push(row); row = null; } else if (!self) row = []; }
    if (tag === 'tc') { if (close && row) { row.push(cell.replace(/\s+/g, ' ').trim(), ...Array(wide - 1).fill('')); cell = null; } else if (!self) { cell = ''; wide = 1; } }
    if (tag === 'gridSpan' && cell !== null) wide = Math.min(50, Number(inside.match(/w:val="(\d+)"/)?.[1]) || 1);
  }
  return tables.filter((t) => t.length > 1);
}
