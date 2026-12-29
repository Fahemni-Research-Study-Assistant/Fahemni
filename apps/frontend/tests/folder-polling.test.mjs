import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import ts from 'typescript';

// Exercise the actual component effect with controlled hooks, fetches and timers.
function harness() {
  const effects = [], timers = new Map(), requests = [], updates = [];
  let stateIndex = 0;
  const react = {
    useRef: () => ({ current: null }),
    useEffect: effect => effects.push(effect),
    useState: initial => {
      const index = stateIndex++;
      return [index === 1 ? 'session' : initial, value => updates.push([index, value])];
    },
  };
  const context = {
    exports: {}, AbortController, console: { error() {} },
    require: name => name === 'react' ? react : { jsx() {}, jsxs() {} },
    fetch: (url, options) => new Promise(resolve => requests.push({ url, options, resolve })),
    setTimeout: callback => { const id = timers.size + 1; timers.set(id, callback); return id; },
    clearTimeout: id => timers.delete(id),
  };
  const source = fs.readFileSync(new URL('../components/FolderImport.tsx', import.meta.url), 'utf8');
  vm.runInNewContext(ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX },
  }).outputText, context);
  context.exports.default();
  const cleanup = effects[1]();
  return { requests, timers, updates, cleanup };
}
const flush = () => new Promise(resolve => setImmediate(resolve));
async function respond(request, body, ok = true) {
  request.resolve({ ok, json: async () => body });
  await flush();
}

test('serial polling waits for final file results and then stops', async () => {
  const h = harness();
  assert.equal(h.requests.length, 1);
  assert.equal(h.timers.size, 0);
  await respond(h.requests[0], { total: 1, processed: 1 });
  assert.equal(h.requests.length, 2);
  assert.equal(h.timers.size, 0);
  assert.equal(h.updates.some(([i, value]) => i === 5 && value === false), false);
  await respond(h.requests[1], { files: [{ file_id: 'one', status: 'imported', paper_id: 'paper' }] });
  assert.equal(h.updates.find(([i]) => i === 3)[1][0].paper_id, 'paper');
  assert.equal(h.updates.some(([i, value]) => i === 5 && value === false), true);
  assert.equal(h.timers.size, 0);
  h.cleanup();
});

test('failed final details are retried without overlapping requests', async () => {
  const h = harness();
  await respond(h.requests[0], { total: 1, processed: 1 });
  await respond(h.requests[1], {}, false);
  assert.equal(h.timers.size, 1);
  const callback = [...h.timers.values()][0];
  h.timers.clear();
  callback();
  assert.equal(h.requests.length, 3);
  assert.equal(h.timers.size, 0);
  h.cleanup();
  assert.equal(h.requests[2].options.signal.aborted, true);
  await respond(h.requests[2], { total: 1, processed: 1 });
  // A mocked fetch ignores cancellation; real fetch rejects on this signal.
  if (h.requests[3]) await respond(h.requests[3], { files: [] });
  assert.equal(h.timers.size, 0);
});

test('nonterminal file details keep polling and unmount clears the timer', async () => {
  const h = harness();
  await respond(h.requests[0], { total: 1, processed: 1 });
  await respond(h.requests[1], { files: [{ status: 'processing' }] });
  assert.equal(h.timers.size, 1);
  h.cleanup();
  assert.equal(h.timers.size, 0);
  assert.equal(h.requests[1].options.signal.aborted, true);
});

test('unregistered submissions stop polling after registered files finish', async () => {
  const h = harness();
  await respond(h.requests[0], { total: 2, processed: 1 });
  await respond(h.requests[1], { files: [{ file_id: 'one', status: 'imported' }] });
  assert.equal(h.timers.size, 0);
  assert.equal(h.updates.some(([i, value]) => i === 5 && value === false), true);
  h.cleanup();
});
