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
  }).outputText, { exports, Error, AbortController, ...globals, require(name) {
    assert.ok(name in imports, `Unexpected import: ${name}`);
    return imports[name];
  } });
  return exports;
}
const plain = value => JSON.parse(JSON.stringify(value));
const script = mode => ({
  paper_id: 'paper', mode, title: 'Example', transcript: 'Example script',
  sources: [{ position: 0, passage_id: 'passage', page_number: 1, source_id: 'page', start_offset: 1, end_offset: 3 }],
  segments: [{ speaker_role: 'narrator', text: 'Example script', source_positions: [0], evidence: [{ quote: 'Source quote', source_position: 0, page_number: 1 }] }],
  warnings: [], generation: { generation_strategy: 'llm', estimated_duration_minutes: 3 },
});
const passages = [{ page_number: 1, source_id: 'page', text: 'A𝛼 B' }];

for (const mode of ['two_host', 'interview', 'lecture']) {
  test(`script request for ${mode} preserves offsets and exact source slices`, async () => {
    const calls = [];
    const audioApi = { AudioApiError: Error, loadPaperPassages: async () => passages };
    const api = load('podcastApi.ts', { './audioApi': audioApi }, { fetch: async (url, options) => {
      calls.push({ url, body: JSON.parse(options.body) });
      return { ok: true, json: async () => script(mode) };
    } });
    const result = await api.generatePodcastScript('paper', mode, 3);
    assert.deepEqual(plain(calls), [{url: '/backend/papers/paper/podcast-script', body: { mode, duration_minutes: 3 }}]);
    const request = await api.preparePodcastRequest('paper', result, 'stable-key');
    assert.equal(request.text, '𝛼 ');
    assert.equal(request.kind, 'podcast');
    assert.equal(request.podcast_mode, mode);
    assert.equal(request.request_key, 'stable-key');
    assert.deepEqual(plain(request.sources), [{ page_number: 1, source_id: 'page', start_offset: 1, end_offset: 3 }]);
    assert.deepEqual(plain(request.generation.podcast_script), script(mode));
  });
}

test('rejects cross-paper scripts and changed or invalid source offsets', async () => {
  const api = load('podcastApi.ts', { './audioApi': { loadPaperPassages: async () => passages } });
  await assert.rejects(() => api.preparePodcastRequest('another', script('lecture'), 'key'), /another paper/);
  assert.throws(() => api.makePodcastRequest(script('lecture'), [], 'key'), /no longer matches/);
  const bad = script('lecture');
  bad.sources[0].end_offset = 20;
  assert.throws(() => api.makePodcastRequest(bad, passages, 'key'), /offsets/);
});

test('backend errors surface without generating or saving fake output', async () => {
  class ApiError extends Error { constructor(message, status) { super(message); this.status = status; } }
  const api = load('podcastApi.ts', { './audioApi': { AudioApiError: ApiError } }, {
    fetch: async () => ({ ok: false, status: 503, json: async () => ({ detail: 'Model unavailable' }) })
  });
  await assert.rejects(() => api.generatePodcastScript('paper', 'lecture', 3), /Model unavailable/);
});

test('one click creates the whole podcast, and a failed save does not write the script again', async () => {
  const slots = [], effects = [], refs = [];
  let stateIndex = 0, effectIndex = 0, refIndex = 0;
  const React = {
    useState(initial) {
      const i = stateIndex++;
      if (!(i in slots)) slots[i] = initial;
      return [slots[i], value => { slots[i] = typeof value === 'function' ? value(slots[i]) : value; }];
    },
    useRef(initial) { const i = refIndex++; return refs[i] ?? (refs[i] = { current: initial }); },
    useEffect(fn, deps) {
      const i = effectIndex++;
      const old = effects[i];
      if (!old || deps.some((value, n) => value !== old.deps[n])) {
        old?.cleanup?.();
        effects[i] = { deps, fn, pending: true };
      }
    },
  };
  const calls = [];
  let failures = 1;
  const finished = { audio_id: 'audio', paper_id: 'paper', kind: 'podcast', podcast_mode: 'lecture', created_at: '2026-01-01', source_kind: 'paper', job: { status: 'finished' }, generation: {}, content_url: '/audio-records/audio/content' };
  const imports = {
    react: React,
    'lucide-react': { Headphones: 'svg' },
    'react/jsx-runtime': { jsx: (type, props) => ({ type, props }), jsxs: (type, props) => ({ type, props }), Fragment: 'fragment' },
    './AudioPlayer': { default: 'audio-player' },
    './SectionPicker': { default: 'section-picker' },
    '../audioSelection': {},
    '../audioApi': {
      listAudioRecords: async () => [],
      loadPaperSections: async () => [{ title: '2 Methods', page_number: 3, heading_offset: 7 }],
      resolveAudioSource: async (_, request) => ({ text: 'Methods text', sources: [{ page_number: request.page_number, start_offset: request.heading_offset }] }),
      newAudioRequestKey: () => 'key',
      createAudioRecord: async (_, request) => { calls.push(['create', request]); if (failures-- > 0) throw new Error('Save failed'); return finished; },
      getAudioRecord: async () => finished,
      AudioApiError: class extends Error {},
    },
    '../podcastApi': {
      podcastModes: { two_host: 'Two hosts', interview: 'Interview', lecture: 'Lecture' },
      describeScript: () => 'Explained by AI',
      generatePodcastScript: async (_, mode, duration, signal, part) => { calls.push(['script', mode, ...(part ? [part] : [])]); return script(mode); },
      preparePodcastRequest: async (_, selected, key, signal, sourceKind) => ({ ...(sourceKind ? { source_kind: sourceKind } : {}), kind: 'podcast', podcast_mode: selected.mode, request_key: key, generation: { podcast_script: selected } }),
    },
  };
  const Panel = load('components/AudioPanel.tsx', imports, { setTimeout, clearTimeout }).default;
  const walk = node => Array.isArray(node) ? node.flatMap(walk) :
    node && typeof node === 'object' ? [node, ...walk(node.props.children)] : [];
  const text = node => Array.isArray(node) ? node.map(text).join('') :
    node && typeof node === 'object' ? text(node.props.children) : String(node ?? '');
  const render = () => {
    stateIndex = refIndex = effectIndex = 0;
    const tree = Panel({ paperId: 'paper', selection: null, onClearSelection() {} });
    for (const effect of effects) if (effect.pending) { effect.pending = false; effect.cleanup = effect.fn(); }
    return walk(tree);
  };
  const flush = async () => { await new Promise(resolve => setImmediate(resolve)); return render(); };
  const click = async label => {
    const target = render().find(node => node.type === 'button' && text(node) === label);
    assert.ok(target && !target.props.disabled, `Missing enabled button: ${label}`);
    target.props.onClick();
    return flush();
  };
  render(); await flush();
  await click('Podcast');
  render().find(node => node.props.label === 'Format').props.onChange('lecture');
  const create = ['create', { kind: 'podcast', podcast_mode: 'lecture', request_key: 'key', generation: { podcast_script: script('lecture') } }];
  const failed = await click('Create podcast');
  assert.deepEqual(plain(calls), [['script', 'lecture'], create]);
  assert.ok(failed.some(node => node.props.role === 'alert' && text(node).includes('Save failed')));
  const nodes = await click('Retry audio request');
  assert.deepEqual(plain(calls), [['script', 'lecture'], create, create]);
  // The same click makes a podcast about one section.
  const parts = nodes.find(node => node.type === 'section-picker' && node.props.value === 'paper');
  assert.deepEqual(plain(parts.props.options), [{ value: 'paper', title: 'Whole paper' }, { value: '0', title: '2 Methods', page: 3 }]);
  parts.props.onChange('0');
  await click('Create podcast');
  assert.deepEqual(plain(calls.slice(3)), [
    ['script', 'lecture', { kind: 'section', title: '2 Methods', sources: [{ page_number: 3, start_offset: 7 }] }],
    ['create', { source_kind: 'section', ...create[1] }],
  ]);
  assert.ok(nodes.some(node => node.type === 'audio-player' && node.props.record.audio_id === 'audio'));
  effects.forEach(effect => effect.cleanup?.());
});

test('transcript names the speaker once, for two voices and for older one-voice recordings', () => {
  const { segmentSpeaker } = load('podcastApi.ts', { './audioApi': {} });
  const talk = { segments: [{ speaker_role: 'host_a' }, { speaker_role: 'host_b' }] };
  assert.equal(segmentSpeaker(talk, 2, 1, 'It measures spins.'), 'Host B');
  assert.equal(segmentSpeaker(talk, 2, 1, 'Host B. It measures spins.'), null);
  assert.equal(segmentSpeaker(talk, 3, 1, 'It measures spins.'), null);
  assert.equal(segmentSpeaker(undefined, 2, 1, 'It measures spins.'), null);
});

test('script description says who wrote it and how much is copied', () => {
  const { describeScript } = load('podcastApi.ts', { './audioApi': {} });
  const describe = generation => describeScript({ generation });
  assert.equal(describe({ generation_strategy: 'llm', copied_share: 0.012 }), 'Explained by AI · 1% word for word from the paper');
  assert.match(describe({ generation_strategy: 'mixed', copied_share: 0.2 }), /some parts read the paper's own words · 20%/);
  assert.match(describe({ generation_strategy: 'extractive_fallback' }), /could not write a script\)$/);
});

test('a question is sent with the paused position and server problems are shown', async () => {
  class ApiError extends Error {}
  const calls = [];
  let reply = { ok: true, json: async () => ({ answered: true, answer: 'Spins.', sources: [] }) };
  const api = load('podcastApi.ts', { './audioApi': { AudioApiError: ApiError } }, {
    fetch: async (url, options) => { calls.push([url, JSON.parse(options.body)]); return reply; },
  });
  assert.equal((await api.askHosts('audio 1', 'What?', 1234.6)).answer, 'Spins.');
  assert.deepEqual(calls, [['/backend/audio-records/audio%201/ask', { question: 'What?', position_ms: 1235 }]]);
  reply = { ok: false, status: 503, json: async () => ({ detail: 'The language model is unavailable.' }) };
  await assert.rejects(() => api.askHosts('audio', 'What?', 0), /unavailable/);
});

test('a section podcast sends only its own part of the paper', async () => {
  const calls = [];
  const api = load('podcastApi.ts', { './audioApi': { AudioApiError: Error, loadPaperPassages: async () => passages } }, {
    fetch: async (url, options) => { calls.push(JSON.parse(options.body)); return { ok: true, json: async () => script('lecture') }; },
  });
  const sources = [{ page_number: 1, source_id: 'page', start_offset: 1, end_offset: 3 }];
  const result = await api.generatePodcastScript('paper', 'lecture', 3, undefined, { kind: 'section', title: 'x'.repeat(130), sources });
  assert.deepEqual(calls, [{ mode: 'lecture', duration_minutes: 3, sources, section: 'x'.repeat(120) }]);
  assert.equal((await api.preparePodcastRequest('paper', result, 'key', undefined, 'section')).source_kind, 'section');
});

test('subsections are indented under their section', () => {
  const { sectionDepth } = load('components/SectionPicker.tsx', { react: {}, 'lucide-react': {}, 'react/jsx-runtime': {} });
  const titles = ['Whole paper', '2. Methods', '2 Methods', '2.1. Data', '2.1.3 Birds', 'IV. METHODOLOGY', '10. Conclusion'];
  assert.deepEqual(titles.map(sectionDepth), [0, 0, 0, 1, 2, 0, 0]);
});
