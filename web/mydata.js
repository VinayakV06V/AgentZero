// "My own data": the visitor's files stay in this browser. Only the question and the names of the
// tables and columns leave it, plus a few example rows if the visitor allows that.
const MOST = 40 * 1024 * 1024, OPEN_MS = 60000, RUN_MS = 10000;

export function createMyData() {
  let worker = null, files = [], opened = null, count = 0; const waiting = new Map();
  function start() {
    worker = new Worker(new URL('./data-worker.js', import.meta.url), { type: 'module' });
    worker.onmessage = ({ data }) => { const w = waiting.get(data.id); if (!w) return; waiting.delete(data.id); clearTimeout(w.timer); if (data.ok) w.ok(data.ok); else w.no(Object.assign(new Error(data.error), { detail: data.detail })); };
    worker.onerror = () => stop('Your browser could not open the file reader. Please update your browser and try again.');
  }
  function stop(why) { worker?.terminate(); worker = null; waiting.forEach((w) => { clearTimeout(w.timer); w.no(new Error(why)); }); waiting.clear(); }
  const send = (job, more, ms, slow) => new Promise((ok, no) => { if (!worker) start(); const id = ++count; waiting.set(id, { ok, no, timer: setTimeout(() => stop(slow), ms) }); worker.postMessage({ id, job, ...more }); });

  return {
    get data() { return opened; },
    get files() { return files; },
    async open(list) {
      const next = [...list]; if (!next.length) return null;
      if (next.reduce((n, f) => n + f.size, 0) > MOST) throw new Error('That is over 40 MB, which is too big for a browser. Try a smaller part of it.');
      if (!next.every((f) => /\.(xlsx|xlsm|xls|docx?|csv|tsv|txt|sqlite3?|db)$/i.test(f.name))) throw new Error('AgentZero can open Excel (.xlsx), Word (.docx, its tables), CSV and SQLite files. It cannot read PDFs or pictures.');
      const got = await send('open', { files: next }, OPEN_MS, 'Those files took too long to open. Try fewer files, or a smaller part of them.');
      files = next.filter((_, i) => got.parts[i]); opened = { ...got, parts: got.parts.filter(Boolean) }; return opened;
    },
    async run(sql) {
      if (!worker) await send('open', { files }, OPEN_MS, 'Your files could not be opened again.');   // after a query that had to be stopped
      return send('run', { sql }, RUN_MS, 'This query took too long, so it was stopped.');
    },
    // What goes to the server. Example rows only with the visitor's permission.
    outline: (examples) => opened.tables.map((t) => ({ name: t.name, columns: t.columns.map((c) => ({ name: c.name, type: c.type, key: c.key, ref: c.ref, hint: c.hint })), ...(examples && { rows: t.rows.slice(0, 3).map((r) => r.map((v) => (typeof v === 'string' ? v.slice(0, 30) : v))) }) })),
    close() { stop(''); files = []; opened = null; },
  };
}
