import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import ts from 'typescript';

const source = fs.readFileSync(new URL('../app/collections/liveApi.ts', import.meta.url), 'utf8');
const context = { exports: {}, Error, TypeError };
vm.runInNewContext(ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText, context);
const {
  api, ApiError, batchSummary, dispatchError, extractionHint, NetworkError, retainBatchRequest,
} = context.exports;
const counts = (queued, started, finished, failed) => ({ queued, started, finished, failed });

const queueDown = new ApiError(503, 'The job queue is unavailable; nothing was lost, run again.');
const databaseDown = new ApiError(503, 'Study records could not be read or saved.');
const unreachable = new NetworkError('Failed to fetch');
const bug = new TypeError("Cannot read properties of undefined (reading 'length')");

test('only a queue outage is called an offline service', () => {
  assert.match(dispatchError(queueDown, 'start', true), /offline.*batch is saved.*Resume extraction/);
  assert.match(dispatchError(queueDown, 'retry', true), /offline.*saved as waiting.*Resume extraction/);
  for (const action of ['start', 'retry']) {
    assert.doesNotMatch(dispatchError(queueDown, action, true), /job queue/);
    for (const error of [databaseDown, new ApiError(500, 'Request failed (HTTP 500).'), unreachable, bug, 'text']) {
      assert.doesNotMatch(dispatchError(error, action, true), /offline/);
    }
  }
});

test('the API still sends the message that marks a queue outage', () => {
  const route = fs.readFileSync(
    new URL('../../../services/api/app/routers/extraction_runs.py', import.meta.url), 'utf8');
  assert.match(route, /HTTPException\(503, "The job queue is unavailable/);
});

test('unexpected errors keep their own reason', () => {
  assert.match(dispatchError(databaseDown, 'start', true), /server had a problem: Study records/);
  assert.match(dispatchError(unreachable, 'start', true), /did not answer/);
  assert.match(dispatchError(bug, 'start', true), /unexpected went wrong: Cannot read/);
});

test('saving is only confirmed when the server has confirmed it', () => {
  for (const error of [databaseDown, unreachable, bug]) {
    assert.match(dispatchError(error, 'start', true), /batch is saved, but we could not confirm/);
    assert.doesNotMatch(dispatchError(error, 'start', false), /saved,|is saved/);
  }
  assert.match(dispatchError(new ApiError(422, 'Too many fields.'), 'start', true), /is saved, but.*Too many fields\./);
  assert.doesNotMatch(dispatchError(new ApiError(404, 'Record not found.'), 'start', true), /saved/);
});

test('an uncertain retry never claims that the papers were saved or lost', () => {
  for (const error of [databaseDown, unreachable, bug]) {
    const text = dispatchError(error, 'retry', true);
    assert.match(text, /could not confirm whether.*Resume extraction.*Retry failed papers/);
    assert.doesNotMatch(text, /is saved|are saved|nothing was lost/);
  }
  assert.match(dispatchError(new ApiError(409, 'No fields.'), 'retry', true), /were not retried: No fields\./);
});

test('requests without an answer are network errors, cancelled ones are not', async () => {
  context.fetch = async () => { throw new TypeError('Failed to fetch'); };
  await assert.rejects(api('/x'), error => error instanceof NetworkError && error instanceof TypeError);
  assert.equal(retainBatchRequest(unreachable), true);
  const cancelled = new Error('cancelled');
  context.fetch = async () => { throw cancelled; };
  await assert.rejects(api('/x'), error => error === cancelled);
});

test('the batch summary describes waiting, running, done and failed', () => {
  assert.match(batchSummary(counts(3, 0, 0, 0), 3), /^0 of 3 .*waiting to start.*Resume extraction/);
  assert.match(batchSummary(counts(1, 1, 1, 0), 3), /^1 of 3 .*updates by itself/);
  assert.match(batchSummary(counts(0, 0, 3, 0), 3), /^All 3 /);
  assert.match(batchSummary(counts(0, 0, 2, 1), 3), /2 of 3 .*1 failed/);
});

test('the start hint explains why papers with results are not read again', () => {
  assert.equal(extractionHint(0, 0), null);
  assert.equal(extractionHint(3, 3), null);
  assert.match(extractionHint(3, 0), /only once per collection.*new collection/);
  assert.match(extractionHint(3, 1), /^Only the 1 paper/);
});
