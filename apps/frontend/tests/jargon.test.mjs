import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import ts from 'typescript';

function load(path, imports = {}, globals = {}) {
  const exports = {};
  const source = fs.readFileSync(new URL('../app/workspace/' + path, import.meta.url), 'utf8');
  vm.runInNewContext(ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX },
  }).outputText, { exports, Error, AbortController, ...globals, require: name => imports[name] });
  return exports;
}
const plain = value => JSON.parse(JSON.stringify(value));
const reply = (json, status = 200) => ({ ok: status < 400, status, json: async () => json });
const row = (id, term = id) => ({
  jargon_id: id, paper_id: 'p', term, definition: `${term} is explained.`, explanation_origin: 'paper', page_number: 2, quote: 'From the paper.',
});
const entry = id => ({ id, term: id, definition: `${id} is explained.`, origin: 'paper', pageNumber: 2, quote: 'From the paper.' });

/** Runs the hook without React: state changes are visible after the next `use()`. */
function hook(api) {
  const slots = [], refs = [];
  let state = 0, ref = 0;
  const React = {
    useState(initial) {
      const i = state++;
      if (!(i in slots)) slots[i] = initial;
      return [slots[i], value => { slots[i] = typeof value === 'function' ? value(slots[i]) : value; }];
    },
    useRef(initial) { const i = ref++; return refs[i] ?? (refs[i] = { current: initial }); },
    useEffect() {},
  };
  const useJargon = load('useJargon.ts', { react: React, './jargonApi': api }).default;
  return () => { state = 0; ref = 0; return useJargon(); };
}

test('the key terms and a single term use the same endpoint', async () => {
  const calls = [];
  const api = load('jargonApi.ts', {}, { fetch: async (url, options) => { calls.push([url, options.body]); return reply([row('a')]); } });
  assert.deepEqual(plain(await api.explainJargon('p', null)), [entry('a')]);
  await api.explainJargon('p', 'energy score');
  assert.deepEqual(calls, [['/backend/papers/p/jargon/generate', '{}'], ['/backend/papers/p/jargon/generate', '{"term":"energy score"}']]);
});

test('saved terms are loaded page by page and errors are readable', async () => {
  const rows = Array.from({ length: 101 }, (_, i) => row(`t${i}`));
  const api = load('jargonApi.ts', {}, { fetch: async url => { const at = Number(/offset=(\d+)/.exec(url)[1]); return reply(rows.slice(at, at + 100)); } });
  assert.equal((await api.listJargon('p')).length, 101);
  const broken = status => load('jargonApi.ts', {}, { fetch: async () => reply({}, status) });
  await assert.rejects(broken(503).explainJargon('p', null), /model is unavailable/);
  await assert.rejects(broken(502).explainJargon('p', 'GRPO'), /“GRPO” could not be explained/);
  await assert.rejects(broken(422).explainJargon('p', 'a b'), /at most eight words/);
  await broken(404).deleteJargon('p', 'gone');
});

test('new terms come first, a known term is not shown twice and can be removed', async () => {
  const removed = [];
  const use = hook({
    listJargon: async () => [entry('old'), entry('newer')],
    explainJargon: async (_, term) => [entry(term ?? 'key')],
    deleteJargon: async (_, id) => { removed.push(id); },
  });
  await use().open('p');
  assert.deepEqual(plain(use().entries.map(x => x.id)), ['newer', 'old']);
  assert.equal(await use().explain(null), true);
  await use().explain('old');
  assert.deepEqual(plain(use().entries.map(x => x.id)), ['old', 'key', 'newer']);
  await use().remove('key');
  assert.deepEqual([plain(use().entries.map(x => x.id)), removed], [['old', 'newer'], ['key']]);
});

test('only one request runs, and an answer for the previous paper is dropped', async () => {
  let finish;
  const asked = [];
  const use = hook({
    listJargon: async () => [],
    explainJargon: (paper, term) => { asked.push([paper, term]); return new Promise(resolve => { finish = resolve; }); },
  });
  assert.equal(await use().explain('no paper yet'), false);
  await use().open('p');
  const first = use().explain('GRPO');
  assert.deepEqual(plain(use().working), { term: 'GRPO' });
  assert.equal(await use().explain('SFT'), false);
  await use().open('other');
  finish([entry('GRPO')]);
  assert.equal(await first, false);
  assert.deepEqual([use().entries.length, use().working, asked.length], [0, null, 1]);
});

test('nothing new is said in words', async () => {
  const use = hook({ listJargon: async () => [], explainJargon: async () => [] });
  await use().open('p');
  await use().explain(null);
  assert.match(use().notice, /No more key terms/);
});
