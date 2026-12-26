import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import ts from 'typescript';

// Runs the real ConceptsPanel and conceptsApi with a small stand-in for React:
// state, refs and effects work, and the rendered tree can be read and clicked.
const read = path => fs.readFileSync(new URL(`../app/workspace/${path}`, import.meta.url), 'utf8');

function load(path, modules, globals) {
  const context = { exports: {}, AbortController, Error, ...globals, require: name => {
    assert.ok(name in modules, `unexpected import: ${name}`);
    return modules[name];
  } };
  vm.runInNewContext(ts.transpileModule(read(path), {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX,
    },
  }).outputText, context);
  return context.exports;
}

const flush = () => new Promise(resolve => setImmediate(resolve));

// lateReplies: the reply was already on its way, so aborting cannot stop it.
function server({ lateReplies = false } = {}) {
  const requests = [];
  // Like the browser's fetch: an aborted request rejects.
  const fetch = (url, options = {}) => new Promise((resolve, reject) => {
    const abort = () => { if (!lateReplies) reject(new Error('AbortError')); };
    if (options.signal?.aborted) return abort();
    options.signal?.addEventListener('abort', abort);
    requests.push({
      url, method: options.method ?? 'GET', body: options.body, signal: options.signal,
      fail: async message => { reject(new TypeError(message)); await flush(); },
      reply: async (status, body) => {
        resolve({ ok: status < 400, status, json: async () => body });
        await flush();
      },
    });
  });
  return { fetch, requests };
}

function mount(paperId, fetch) {
  const slots = [], effects = [], jsx = (type, props) => ({ type, props });
  let index = 0, mounted = true, lateUpdates = 0;
  const react = {
    useState: initial => {
      const slot = index++;
      if (!(slot in slots)) slots[slot] = initial;
      return [slots[slot], value => {
        if (mounted) slots[slot] = value;
        else lateUpdates++;
      }];
    },
    useRef: initial => (slots[index++] ??= { current: initial }),
    useEffect: effect => { if (effects.length === 0) effects.push(effect); },
  };
  const api = load('conceptsApi.ts', {}, { fetch });
  const Panel = load('components/ConceptsPanel.tsx', {
    react, 'lucide-react': { Network: 'svg' }, '../conceptsApi': api,
    './ConceptFlow': { default: 'concept-flow' },
    'react/jsx-runtime': { jsx, jsxs: jsx, Fragment: 'fragment' },
  }, {}).default;

  const render = () => { index = 0; return Panel({ paperId }); };
  const walk = node => {
    if (Array.isArray(node)) return node.flatMap(child => walk(child));
    if (!node || typeof node !== 'object') return [];
    if (typeof node.type === 'function') return walk(node.type(node.props));
    return [node, ...walk(node.props.children)];
  };
  const nodes = () => walk(render());
  const text = node => {
    if (Array.isArray(node)) return node.map(text).join('');
    if (node === null || node === undefined || typeof node === 'boolean') return '';
    if (typeof node !== 'object') return String(node);
    return typeof node.type === 'function' ? text(node.type(node.props)) : text(node.props.children);
  };
  const button = label => nodes().find(n => n.type === 'button' && text(n).includes(label));
  render();
  const cleanup = effects[0]();
  return {
    text: () => text(render()),
    alert: () => text(nodes().find(n => n.props.role === 'alert')),
    arrows: () => nodes().filter(n => n.type === 'path' && n.props.markerEnd).length,arrows: () => {
  const flow = nodes().find(n => n.type === 'concept-flow');
  return flow?.props.graph.edges.length ?? 0;
},
    items: () => nodes().filter(n => n.type === 'li').map(text),
    button,
    click: async label => {
      const target = button(label);
      assert.ok(target && !target.props.disabled, `button not clickable: ${label}`);
      target.props.onClick();
      await flush();
    },
    unmount: () => { mounted = false; cleanup(); },
    lateUpdates: () => lateUpdates,
  };
}

const concept = (concept_id, label) => ({
  concept_id, label, explanation: `About ${label}.`, explanation_origin: 'paper',
  relevance: `Why ${label}.`, relevance_score: 0.5,
  evidence: [{ paper_id: 'a', passage_id: 'p', page: 3, quote: `Quote on ${label}` }],
});
const graph = (paper_id = 'a') => ({
  schema_version: '1.1', paper_id, model: 'fake',
  // Deliberately not in learning order.
  concepts: [concept('backprop', 'Backpropagation'), concept('gradient', 'Gradient')],
  edges: [{ prerequisite_id: 'gradient', dependent_id: 'backprop' }],
  learning_order: ['gradient', 'backprop'], warnings: [],
});

async function openWithoutSavedGraph(options) {
  const { fetch, requests } = server(options);
  const panel = mount('a', fetch);
  await requests[0].reply(404, { detail: 'No saved concepts for this paper.' });
  return { panel, requests, fetch };
}

test('a saved graph is shown in learning order without calling the model', async () => {
  const { fetch, requests } = server();
  const panel = mount('a/b', fetch);
  assert.match(panel.text(), /Loading the concept map/);
  assert.equal(requests[0].url, '/backend/papers/a%2Fb/saved-concept-graph');
  await requests[0].reply(200, graph());
  assert.deepEqual(panel.items(), ['1. Gradient', '2. Backpropagation']);
  assert.equal(panel.arrows(), 1);
  assert.equal(requests.length, 1);
  await panel.click('Backpropagation');
  assert.match(panel.text(), /Learn first: Gradient/);
  assert.match(panel.text(), /Quote on Backpropagation.*Page 3/);
});

test('no saved graph is not an error and offers a build', async () => {
  const { panel } = await openWithoutSavedGraph();
  assert.equal(panel.alert(), '');
  assert.ok(panel.button('Build concept map'));
});

test('a failed load shows the API message', async () => {
  const { fetch, requests } = server();
  const panel = mount('a', fetch);
  await requests[0].reply(503, { detail: 'The database could not be read.' });
  assert.equal(panel.alert(), 'The database could not be read.');
});

test('building shows the graph and then saves exactly that graph', async () => {
  const { panel, requests } = await openWithoutSavedGraph();
  await panel.click('Build concept map');
  assert.equal(requests[1].method, 'POST');
  assert.equal(requests[1].url, '/backend/papers/a/concept-graph');
  assert.equal(panel.button('Building...').props.disabled, true);
  await requests[1].reply(200, graph());
  assert.equal(panel.items().length, 2);
  assert.equal(panel.button('Saving...').props.disabled, true);
  assert.equal(panel.button('Cancel'), undefined);
  assert.equal(requests[2].method, 'PUT');
  assert.equal(requests[2].url, '/backend/papers/a/saved-concept-graph');
  assert.deepEqual(JSON.parse(requests[2].body), graph());
  await requests[2].reply(200, graph());
  assert.ok(panel.button('Build again'));
  assert.equal(panel.alert(), '');
});

test('a failed save keeps the graph and says it was not saved', async () => {
  const { panel, requests } = await openWithoutSavedGraph();
  await panel.click('Build concept map');
  await requests[1].reply(200, graph());
  await requests[2].reply(422, { detail: [{ msg: 'invalid' }] });
  assert.equal(panel.items().length, 2);
  assert.match(panel.alert(), /built but not saved.*HTTP 422/);
  assert.ok(panel.button('Build again'));
});

test('build errors are shown, nothing is saved, and the build can be retried', async () => {
  const { panel, requests } = await openWithoutSavedGraph();
  await panel.click('Build concept map');
  await requests[1].reply(503, { detail: 'Could not reach Ollama.' });
  assert.equal(panel.alert(), 'Could not reach Ollama.');
  await panel.click('Build concept map');
  assert.equal(panel.alert(), '');
  await requests[2].fail('Failed to fetch');
  assert.equal(panel.alert(), 'Failed to fetch');
  assert.equal(requests.some(request => request.method === 'PUT'), false);
});

test('a failed rebuild keeps the saved graph on screen', async () => {
  const { fetch, requests } = server();
  const panel = mount('a', fetch);
  await requests[0].reply(200, graph());
  await panel.click('Build again');
  await requests[1].reply(502, { detail: 'No grounded concepts.' });
  assert.equal(panel.items().length, 2);
  assert.equal(panel.alert(), 'No grounded concepts.');
});

for (const lateReplies of [false, true]) test(`cancel saves nothing and allows a new build (late reply: ${lateReplies})`, async () => {
  const { panel, requests } = await openWithoutSavedGraph({ lateReplies });
  await panel.click('Build concept map');
  await panel.click('Cancel');
  assert.equal(requests[1].signal.aborted, true);
  assert.equal(panel.alert(), '');
  assert.match(panel.text(), /Cancelled.*may still be finishing/);
  assert.equal(panel.button('Cancel'), undefined);

  // The cancelled build must not disturb the new one.
  await panel.click('Build concept map');
  assert.doesNotMatch(panel.text(), /Cancelled/);
  await requests[1].reply(200, graph());
  assert.ok(panel.button('Building...'));
  assert.equal(requests.length, 3);
  await requests[2].reply(200, graph());
  assert.equal(requests[3].method, 'PUT');
});

test('switching papers while loading ignores the old paper', async () => {
  const { fetch, requests } = server({ lateReplies: true });
  const first = mount('a', fetch);
  first.unmount();
  const second = mount('b', fetch);
  assert.equal(requests[0].signal.aborted, true);
  await requests[0].reply(200, graph('a'));
  await requests[1].reply(404, {});
  assert.equal(first.lateUpdates(), 0);
  assert.equal(second.items().length, 0);
  assert.ok(second.button('Build concept map'));
});

test('switching papers during a build never saves or shows the old graph', async () => {
  const { panel: first, requests, fetch } = await openWithoutSavedGraph({ lateReplies: true });
  await first.click('Build concept map');
  first.unmount();
  const second = mount('b', fetch);
  assert.equal(requests[1].signal.aborted, true);
  await requests[1].reply(200, graph('a'));
  await requests[2].reply(200, { ...graph('b'), edges: [] });
  assert.equal(first.lateUpdates(), 0);
  assert.equal(requests.some(request => request.method === 'PUT'), false);
  assert.equal(second.items().length, 2);
  assert.equal(second.arrows(), 0);
});

test('switching papers during a save causes no late update', async () => {
  const { panel, requests } = await openWithoutSavedGraph();
  await panel.click('Build concept map');
  await requests[1].reply(200, graph('a'));
  panel.unmount();
  await flush();
  assert.equal(requests[2].signal.aborted, true);
  assert.equal(panel.lateUpdates(), 0);
});

test('the workspace remounts the panel for each paper', () => {
  assert.match(read('page.tsx'), /<ConceptsPanel key=\{paperId\} paperId=\{paperId\} \/>/);
});

test('the help text explains the arrow direction', async () => {
  const { fetch, requests } = server();
  const panel = mount('a', fetch);
  await requests[0].reply(200, graph());
  assert.match(panel.text(), /from a concept to learn first to a concept that builds on it/);
});
