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
const { ApiError, batchSummary, dispatchError, extractionHint } = context.exports;
const counts = (queued, started, finished, failed) => ({ queued, started, finished, failed });

test('an offline queue or API is explained without technical words', () => {
  for (const error of [new ApiError(503, 'The job queue is unavailable.'), new TypeError('Failed to fetch')]) {
    assert.match(dispatchError(error), /offline.*saved.*Resume extraction/);
    assert.doesNotMatch(dispatchError(error), /queue|dispatch|Failed to fetch/);
  }
});

test('other start errors keep the reason from the API', () => {
  assert.match(dispatchError(new ApiError(422, 'Too many fields.')), /saved.*Too many fields\./);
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
