// Checks web/tables.js and web/word.js. Run by tests/test_web.py, or alone: node tests/tables_check.mjs
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const load = (name) => import(`data:text/javascript,${encodeURIComponent(readFileSync(new URL(`../web/${name}`, import.meta.url), 'utf8'))}`);
const { shape, toDate, toNumber } = await load('tables.js'), { wordTables } = await load('word.js');

const numbers = { '1,20,000': 120000, '(500)': -500, '₹ 1,000.50': 1000.5, 'Rs. 500': 500, 'Rs.1.5': 1.5, '45%': 45, '-₹3': -3, ' $5 ': 5 };
for (const [text, n] of Object.entries(numbers)) assert.equal(toNumber(text), n, text);
for (const text of ['+919800000000', '0012', '12abc', '1,2', '12345678901234567890']) assert.equal(toNumber(text), undefined, text);

assert.equal(toDate('31/12/2026'), '2026-12-31');
assert.equal(toDate('5-Jan-26'), '2026-01-05');
assert.equal(toDate('31/02/2026'), undefined);

// titles above, an empty row and a total below
const notes = [];
const sales = shape([['Sharma Traders'], [], ['Sr. No.', 'Date', 'Amount (₹)', 'Paid', 'Amount'], [1, '05/06/2026', '₹ 10', true, 'x'], [], [2, '07/08/2026', '20', false, 'N/A'], ['Total', null, 30]], 'sales', notes);
assert.deepEqual(sales.columns, [{ name: 'sr_no', type: 'INTEGER' }, { name: 'date', type: 'DATE' }, { name: 'amount', type: 'INTEGER' }, { name: 'paid', type: 'BOOLEAN' }, { name: 'amount_2', type: 'TEXT' }]);
assert.deepEqual(sales.rows, [[1, '2026-06-05', 10, 1, 'x'], [2, '2026-08-07', 20, 0, null]]);
assert.equal(notes.length, 3);

// a date that can only be month first turns the whole column
assert.deepEqual(shape([['A', 'B'], ['x', '12/31/2026'], ['y', '01/02/2026']], 't').rows, [['x', '2026-12-31'], ['y', '2026-01-02']]);
// one odd cell keeps the column as written
assert.deepEqual(shape([['a', 'b'], ['x', '5'], ['y', 'about 6']], 't').rows, [['x', '5'], ['y', 'about 6']]);
// TotalCharges, customerID
assert.deepEqual(shape([['customerID', 'TotalCharges', 'GST', 'City2'], ['a', ' ', 1, 'x'], ['b', '5.5', 2, 'y']], 't').columns.map((c) => c.name), ['customer_id', 'total_charges', 'gst', 'city2']);
// years as headings, no headings, reserved words, nothing at all
assert.deepEqual(shape([['City', 2024, 2025], ['Pune', 1, 2]], 't').columns.map((c) => c.name), ['city', 'col_2024', 'col_2025']);
assert.deepEqual(shape([[1, 2], [3, 4]], 't').rows, [[1, 2], [3, 4]]);
assert.equal(shape([['order', 'b'], ['x', 'y']], 't').columns[0].name, 'order_');
assert.equal(shape([[], [null, '']], 't'), null);

// Word: a merged heading, split text, a table inside a cell, and text outside tables
const cell = (inside) => `<w:tc>${inside}</w:tc>`, text = (t) => `<w:p w:id="1"><w:pPr/><w:r><w:t xml:space="preserve">${t}</w:t></w:r></w:p>`;
const inner = `<w:tbl><w:tr>${cell(text('in'))}</w:tr></w:tbl>`;
assert.deepEqual(wordTables(`<w:body>${text('Prices')}<w:tbl><w:tblPr/><w:tr>${cell(`<w:tcPr><w:gridSpan w:val="2"/></w:tcPr>${text('Item')}`)}</w:tr><w:tr>${cell('<w:p><w:r><w:t>Tea &amp;</w:t></w:r><w:r><w:t> more</w:t></w:r></w:p>')}${cell(text('5') + inner)}</w:tr></w:tbl></w:body>`),
  [[['Item', ''], ['Tea & more', '5 in']]]);
assert.deepEqual(wordTables(`<w:body>${text('only text')}</w:body>`), []);
