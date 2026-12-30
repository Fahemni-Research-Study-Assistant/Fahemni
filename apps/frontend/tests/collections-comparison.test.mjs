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
const { comparisonTable, comparisonExportRows, possibleAnswer, cellStatus, cellValue } = context.exports;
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

// The answer and its status for one column, row by row.
const shownCells = (papers, results, column) => plain(comparisonTable(papers, results).rows
  .map(({ cells }) => [cellValue(cells[column]), cellStatus(cells[column])]));

test('each experiment is one row with its own values', () => {
  const fields = [
    found('exp10.model', 'Ten', 'q10'), found('exp2.model', 'B', 'qB'),
    found('exp1.model', 'A', 'qA'), found('exp1.accuracy', '90%', 'q90'),
  ];
  assert.deepEqual(exported(['one'], [{ paper_id: 'one', fields }]), [
    ['Paper', 'Experiment', 'accuracy', 'model'],
    ['one.pdf', '1', '90%', 'A'],
    ['one.pdf', '2', '', 'B'],
    ['one.pdf', '10', '', 'Ten'],
  ]);
});

test('an answer for the whole paper is repeated and labelled', () => {
  const fields = [found('optimizer', 'AdamW', 'q'), found('exp1.model', 'A', 'a'), found('exp2.model', 'B', 'b')];
  assert.deepEqual(shownCells(['one'], [{ paper_id: 'one', fields }], 'optimizer'), [
    ['AdamW', 'Found, not checked, whole paper'], ['AdamW', 'Found, not checked, whole paper'],
  ]);
});

test('a proven whole-paper answer replaces an unproven one when there is one experiment', () => {
  const unproven = missing('exp1.model', 'needs_review', 'No quote.');
  const proven = found('model', 'CP-Mobile', 'q');
  const cells = fields => shownCells(['one'], [{ paper_id: 'one', fields }], 'model');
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
  assert.deepEqual(shownCells(['one'], [{ paper_id: 'one', fields }], 'model'), [
    ['LSTM', 'Found, not checked'], ['Needs review', 'Needs review, not checked'],
  ]);
});

test('papers without experiments or without results keep one row', () => {
  const fields = [missing('dataset', 'not_applicable', 'No dataset.')];
  assert.deepEqual(exported(['survey', 'new'], [{ paper_id: 'survey', fields }]).slice(1), [
    ['survey.pdf', 'Not applicable'],
    ['new.pdf', 'No results yet'],
  ]);
});

test('the files have only the answers, like the table', () => {
  const fields = [found('model', 'A', 'a quote'), missing('dataset', 'needs_review', 'Possible answer: "B".')];
  assert.deepEqual(exported(['one'], [{ paper_id: 'one', fields }]), [
    ['Paper', 'dataset', 'model'], ['one.pdf', 'Needs review', 'A'],
  ]);
});

test('a doubtful answer is offered to the reviewer but never shown as a value', () => {
  const field = missing('model', 'needs_review',
    'Possible answer: "The "small" net". Please check it: it may not be what this column asks for.');
  assert.equal(possibleAnswer(field), 'The "small" net');
  assert.equal(cellValue({ field }), 'Needs review');
  assert.equal(possibleAnswer(missing('model', 'needs_review', 'Unclear.')), '');
  assert.equal(possibleAnswer(found('model', 'Net', 'Net wins.')), '');
  assert.equal(cellValue({ field: missing('model', 'not_reported', 'Not found.') }), 'Not found in the paper');
});
