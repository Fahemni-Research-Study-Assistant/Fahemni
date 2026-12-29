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
  evidence: [{ paper_id: 'p', passage_id: `passage-${quote}`, page: 2, quote }],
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
    ['Paper', 'Paper ID', 'Experiment',
      'accuracy', 'accuracy status', 'accuracy evidence', 'accuracy passage ID',
      'model', 'model status', 'model evidence', 'model passage ID'],
    ['one.pdf', 'one', '1', '90%', 'Found, not checked', 'Page 2: q90', 'passage-q90',
      'A', 'Found, not checked', 'Page 2: qA', 'passage-qA'],
    ['one.pdf', 'one', '2', '', '', '', '', 'B', 'Found, not checked', 'Page 2: qB', 'passage-qB'],
    ['one.pdf', 'one', '10', '', '', '', '', 'Ten', 'Found, not checked', 'Page 2: q10', 'passage-q10'],
  ]);
});

test('an answer for the whole paper is repeated and labelled', () => {
  const fields = [found('optimizer', 'AdamW', 'q'), found('exp1.model', 'A', 'a'), found('exp2.model', 'B', 'b')];
  const rows = exported(['one'], [{ paper_id: 'one', fields }]).slice(1);
  assert.deepEqual(rows.map(row => row.slice(7, 9)), [
    ['AdamW', 'Found, not checked, whole paper'], ['AdamW', 'Found, not checked, whole paper'],
  ]);
});

test('a proven whole-paper answer replaces an unproven one when there is one experiment', () => {
  const unproven = missing('exp1.model', 'needs_review', 'No quote.');
  const proven = found('model', 'CP-Mobile', 'q');
  const cells = fields => exported(['one'], [{ paper_id: 'one', fields }]).slice(1).map(row => row.slice(3, 5));
  const shown = [['CP-Mobile', 'Found, not checked, whole paper']];
  assert.deepEqual(cells([unproven, proven]), shown);
  assert.deepEqual(cells([proven, unproven]), shown);

  // An answer a person has reviewed, or one the model proved, is never replaced.
  assert.deepEqual(cells([{ ...unproven, review_state: 'accepted' }, proven]),
    [['Needs review', 'Needs review, accepted']]);
  assert.deepEqual(cells([found('exp1.model', 'A', 'a'), proven]), [['A', 'Found, not checked']]);
  // Nothing proven for the whole paper: the experiment keeps its own reason.
  assert.deepEqual(cells([unproven, missing('model', 'needs_review', 'Unclear.')]),
    [['Needs review', 'Needs review, not checked']]);
});

test('with several experiments an unproven answer is not filled in from the whole paper', () => {
  const fields = [
    found('model', 'LSTM', 'q'), found('exp1.model', 'LSTM', 'a'),
    missing('exp2.model', 'needs_review', "The value 'LSTM with regularization' is not in its quotes."),
  ];
  assert.deepEqual(exported(['one'], [{ paper_id: 'one', fields }]).slice(1).map(row => row.slice(3, 5)), [
    ['LSTM', 'Found, not checked'], ['Needs review', 'Needs review, not checked'],
  ]);
});

test('papers without experiments or without results keep one row', () => {
  const fields = [missing('dataset', 'not_applicable', 'No dataset.')];
  assert.deepEqual(exported(['survey', 'new'], [{ paper_id: 'survey', fields }]).slice(1), [
    ['survey.pdf', 'survey', '', 'Not applicable', 'Not applicable, not checked', 'No dataset.', ''],
    ['new.pdf', 'new', '', '', 'No results yet', '', ''],
  ]);
});

test('every exported value can be traced to its paper and passages', () => {
  const field = {
    ...found('model', 'A', 'first'),
    evidence: [
      { paper_id: 'one', passage_id: 'passage-1', page: 1, quote: 'first' },
      { paper_id: 'one', passage_id: 'passage-2', page: 4, quote: 'second' },
    ],
  };
  const [header, row] = exported(['one'], [{ paper_id: 'one', fields: [field] }]);
  const cell = name => row[header.indexOf(name)];
  assert.equal(cell('Paper ID'), 'one');
  assert.equal(cell('model evidence'), 'Page 1: first\nPage 4: second');
  assert.equal(cell('model passage ID'), 'passage-1\npassage-2');
});
