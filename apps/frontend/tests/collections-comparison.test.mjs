import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import ts from 'typescript';

const source = fs.readFileSync(new URL('../app/collections/comparison.ts', import.meta.url), 'utf8');
const context = { exports: {} };
vm.runInNewContext(ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText, context);
const { comparisonTable, comparisonExportRows } = context.exports;
const plain = value => JSON.parse(JSON.stringify(value));

const found = (field_id, value, quote) => ({
  field_id, value, status: 'reported', reason: null, review_state: 'unreviewed',
  evidence: [{ paper_id: 'p', passage_id: 'uuid', page: 2, quote }],
});
const missing = (field_id, status, reason) => ({
  field_id, value: null, status, reason, review_state: 'unreviewed', evidence: [],
});
const exported = (papers, results) => {
  const { columns, rows } = comparisonTable(papers, results);
  return plain(comparisonExportRows(columns, rows, id => `${id}.pdf`));
};

test('each experiment is one row with its own values', () => {
  const fields = [
    found('exp10.model', 'Ten', 'q10'), found('exp2.model', 'B', 'qB'),
    found('exp1.model', 'A', 'qA'), found('exp1.accuracy', '90%', 'q90'),
  ];
  assert.deepEqual(exported(['one'], [{ paper_id: 'one', fields }]), [
    ['Paper', 'Experiment', 'accuracy', 'accuracy status', 'accuracy evidence',
      'model', 'model status', 'model evidence'],
    ['one.pdf', '1', '90%', 'Found, not checked', 'Page 2: q90', 'A', 'Found, not checked', 'Page 2: qA'],
    ['one.pdf', '2', '', '', '', 'B', 'Found, not checked', 'Page 2: qB'],
    ['one.pdf', '10', '', '', '', 'Ten', 'Found, not checked', 'Page 2: q10'],
  ]);
});

test('an answer for the whole paper is repeated and labelled', () => {
  const fields = [found('optimizer', 'AdamW', 'q'), found('exp1.model', 'A', 'a'), found('exp2.model', 'B', 'b')];
  const rows = exported(['one'], [{ paper_id: 'one', fields }]).slice(1);
  assert.deepEqual(rows.map(row => row.slice(5, 7)), [
    ['AdamW', 'Found, not checked, whole paper'], ['AdamW', 'Found, not checked, whole paper'],
  ]);
});

test('papers without experiments or without results keep one row', () => {
  const fields = [missing('dataset', 'not_applicable', 'No dataset.')];
  assert.deepEqual(exported(['survey', 'new'], [{ paper_id: 'survey', fields }]).slice(1), [
    ['survey.pdf', '', 'Not applicable', 'Not applicable, not checked', 'No dataset.'],
    ['new.pdf', '', '', 'No results yet', ''],
  ]);
});
