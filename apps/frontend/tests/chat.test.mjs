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

function render(props, api) {
  const slots = [], refs = [], started = new Set();
  let state = 0, ref = 0, effect = 0;
  const React = {
    useState(initial) {
      const i = state++;
      if (!(i in slots)) slots[i] = initial;
      return [slots[i], value => { slots[i] = typeof value === 'function' ? value(slots[i]) : value; }];
    },
    useRef(initial) { const i = ref++; return refs[i] ?? (refs[i] = { current: initial }); },
    useEffect(fn) { const i = effect++; if (!started.has(i)) { started.add(i); fn(); } },
  };
  const jsx = (type, props) => ({ type, props });
  const Chat = load('components/StudyChat.tsx', {
    react: React, 'lucide-react': { ArrowUp: 'svg', MessageCircle: 'svg' }, 'react/jsx-runtime': { jsx, jsxs: jsx }, '../chatApi': api,
  }).default;
  const walk = node => Array.isArray(node) ? node.flatMap(walk) : node?.props ? [node, ...walk(node.props.children)] : [];
  const text = node => Array.isArray(node) ? node.map(text).join('') : node?.props ? text(node.props.children) : typeof node === 'boolean' ? '' : String(node ?? '');
  const nodes = () => { state = ref = effect = 0; return walk(Chat(props)); };
  const box = () => nodes().find(node => node.type === 'textarea').props;
  return {
    nodes, box, text,
    page: () => text(nodes()[0]),
    type: value => box().onChange({ target: { value } }),
    async key(event = {}) {
      let prevented = false;
      box().onKeyDown({ key: 'Enter', nativeEvent: {}, preventDefault: () => { prevented = true; }, ...event });
      await new Promise(resolve => setImmediate(resolve));
      return prevented;
    },
    button: label => nodes().find(node => node.type === 'button' && text(node) === label),
  };
}

test('Enter sends the question to the open paper and keeps the conversation', async () => {
  const calls = [];
  const chat = render({ paperId: 'paper' }, {
    askPaper: async (id, question, messages) => {
      calls.push([id, question, messages.length]);
      return { kind: 'paper', answered: true, text: `Answer ${calls.length}`, sources: [{ page_number: 3, quote: 'Quote' }] };
    },
  });
  chat.type('Summarize it');
  assert.equal(await chat.key({ shiftKey: true }), false);
  assert.equal(await chat.key({ nativeEvent: { isComposing: true } }), false);
  assert.equal(calls.length, 0);
  assert.equal(await chat.key(), true);
  assert.equal(chat.box().value, '');
  chat.type('Make it shorter');
  await chat.key();
  assert.deepEqual(calls, [['paper', 'Summarize it', 0], ['paper', 'Make it shorter', 1]]);
  assert.match(chat.page(), /Summarize it.*Answer 1.*From page 3.*Make it shorter.*Answer 2/s);
  const send = () => chat.nodes().find(node => node.props['aria-label'] === 'Send').props;
  assert.equal(send().disabled, true);
  await chat.key();
  assert.equal(calls.length, 2); // an empty question is not sent
  chat.type('Why?');
  assert.equal(send().disabled, false);
  send().onClick();
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(calls[2], ['paper', 'Why?', 2]); // the round button sends too
});

test('without a paper the answer is general knowledge, and an error keeps the question', async () => {
  let fail = true;
  const chat = render({ paperId: null }, {
    askGeneral: async () => { if (fail) throw new Error('Unavailable'); return { kind: 'general', answered: true, text: 'Ok', sources: [] }; },
  });
  chat.type('What is a mean?');
  await chat.key();
  assert.equal(text(chat), 'Unavailable');
  assert.equal(chat.box().value, 'What is a mean?');
  fail = false;
  await chat.key();
  assert.match(chat.page(), /General knowledge.*Ok/s);
  assert.equal(text(chat), undefined);
  function text(view) { const alert = view.nodes().find(node => node.props.role === 'alert'); return alert && view.text(alert); }
});

test('a question the paper does not answer offers general knowledge, clearly labelled', async () => {
  const chat = render({ paperId: 'paper' }, {
    askPaper: async () => ({ kind: 'paper', answered: false, text: 'Not found', sources: [] }),
    askGeneral: async question => ({ kind: 'general', answered: true, text: `General: ${question}`, sources: [] }),
  });
  chat.type('What did they measure?');
  await chat.key();
  chat.button('Answer from general knowledge instead').props.onClick();
  await new Promise(resolve => setImmediate(resolve));
  assert.match(chat.page(), /General knowledge, not from this paper.*General: What did they measure\?/s);
  // A concept the paper does not explain is explained at once.
  chat.type('What is Python?');
  await chat.key();
  assert.match(chat.page(), /General: What is Python\?/);
});

test('a cancelled answer never appears and the question can be edited', async () => {
  let finish;
  const chat = render({ paperId: 'paper' }, { askPaper: () => new Promise(resolve => { finish = resolve; }) });
  chat.type('First');
  await chat.key();
  chat.button('Cancel').props.onClick();
  finish({ kind: 'paper', answered: true, text: 'Stale', sources: [] });
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(chat.box().value, 'First');
  assert.ok(!chat.page().includes('Stale'));
});

test('requests carry only answered paper history, and invalid replies are refused', async () => {
  const calls = [];
  let next = reply({ answered: true, answer: 'Yes', sources: [] });
  const api = load('chatApi.ts', {}, { fetch: async (url, options) => { calls.push([url, JSON.parse(options.body)]); return next; } });
  const message = (id, kind, answered) => ({ id, question: `q${id}`, answer: { kind, answered, text: `a${id}`, sources: [] } });
  await api.askPaper('a b', 'Why?', [message(1, 'paper', true), message(2, 'general', true), message(3, 'paper', false)]);
  assert.deepEqual(calls[0], ['/backend/papers/a%20b/chat', { question: 'Why?', history: [{ question: 'q1', answer: 'a1' }] }]);
  next = reply({ answered: true });
  await assert.rejects(api.askPaper('p', 'Why?', []), /invalid answer/);
  next = reply({}, 503);
  await assert.rejects(api.askPaper('p', 'Why?', []), /unavailable/);
  next = reply({ mode: 'general_knowledge', answer: 'x', citations: [{ page_number: 1 }] });
  await assert.rejects(api.askGeneral('Why?'), /invalid general study response/);
  next = reply({ mode: 'general_knowledge', answer: 'x', citations: [] });
  assert.deepEqual(plain(await api.askGeneral('Why?')), { kind: 'general', answered: true, text: 'x', sources: [] });
});
