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

const equation = load('equation.ts');
const math = load('math.ts');
function memory() {
  const saved = new Map();
  return { saved, getItem: key => saved.get(key) ?? null, setItem: (key, value) => saved.set(key, value), removeItem: key => saved.delete(key) };
}
// The part of the server that keeps chats. `limit` is the longest chat it takes.
function account(chats = {}, limit = Infinity) {
  const server = { chats, down: false, fetch: async (url, options) => {
    if (server.down) return reply({}, 503);
    const id = url.match(/papers\/(.+)\/saved-chat$/)[1];
    if (options.method !== 'PUT') return reply({ messages: chats[id] ?? [] });
    if (options.body.length > limit) return reply({}, 413);
    chats[id] = JSON.parse(options.body).messages;
    return reply(null, 204);
  } };
  return server;
}
const tick = () => new Promise(resolve => setTimeout(resolve, 5));
function render(props, api, cutEquation, server = account()) {
  const slots = [], refs = [], started = new Set();
  let state = 0, ref = 0, effect = 0;
  const React = {
    useState(initial) {
      const i = state++;
      if (!(i in slots)) slots[i] = typeof initial === 'function' ? initial() : initial;
      return [slots[i], value => { slots[i] = typeof value === 'function' ? value(slots[i]) : value; }];
    },
    useRef(initial) { const i = ref++; return refs[i] ?? (refs[i] = { current: initial }); },
    useEffect(fn) { const i = effect++; if (!started.has(i)) { started.add(i); fn(); } },
  };
  const jsx = (type, props) => typeof type === 'function' ? type(props) : { type, props };
  const Chat = load('components/StudyChat.tsx', {
    react: React, 'lucide-react': { ArrowUp: 'svg', MessageCircle: 'svg' }, 'react/jsx-runtime': { jsx, jsxs: jsx }, '../chatApi': api, '../chatStorage': load('chatStorage.ts', {}, { localStorage: memory(), fetch: server.fetch }),
    '../equation': equation, './AnswerText': { default: ({ text }) => text }, './PDFViewer': { cutEquation },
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
      nodes(); // the first look starts loading the saved chat
      await tick();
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
      return { kind: 'paper', answered: true, text: `Answer ${calls.length}`, sources: [{ page_number: 3, quote: 'Quote' }], equations: [] };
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
    askGeneral: async () => { if (fail) throw new Error('Unavailable'); return { kind: 'general', answered: true, text: 'Ok', sources: [], equations: [] }; },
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
    askPaper: async () => ({ kind: 'paper', answered: false, text: 'Not found', sources: [], equations: ['5'] }),
    askGeneral: async question => ({ kind: 'general', answered: true, text: `General: ${question}`, sources: [], equations: [] }),
  });
  chat.type('What did they measure?');
  await chat.key();
  chat.button('Answer from general knowledge instead').props.onClick();
  await new Promise(resolve => setImmediate(resolve));
  assert.match(chat.page(), /General knowledge, not from this paper.*General: What did they measure\?/s);
});

test('a cancelled answer never appears and the question can be edited', async () => {
  let finish;
  const chat = render({ paperId: 'paper' }, { askPaper: () => new Promise(resolve => { finish = resolve; }) });
  chat.type('First');
  await chat.key();
  chat.button('Cancel').props.onClick();
  finish({ kind: 'paper', answered: true, text: 'Stale', sources: [], equations: [] });
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(chat.box().value, 'First');
  assert.ok(!chat.page().includes('Stale'));
});

test('requests carry only answered history, and invalid replies are refused', async () => {
  const calls = [];
  let next = reply({ answered: true, answer: 'Yes', sources: [] });
  const api = load('chatApi.ts', {}, { fetch: async (url, options) => { calls.push([url, JSON.parse(options.body)]); return next; } });
  const message = (id, kind, answered) => ({ id, question: `q${id}`, answer: { kind, answered, text: `a${id}`, sources: [] } });
  await api.askPaper('a b', 'Why?', [message(1, 'paper', true), message(2, 'general', true), message(3, 'paper', false)]);
  assert.deepEqual(calls[0], ['/backend/papers/a%20b/chat', { question: 'Why?', history: [{ question: 'q1', answer: 'a1', general: false }, { question: 'q2', answer: 'a2', general: true }] }]);
  next = reply({ answered: true, answer: 'Paris', sources: [], general: true });
  assert.equal((await api.askPaper('p', 'Capital?', [])).kind, 'general');
  next = reply({ answered: true });
  await assert.rejects(api.askPaper('p', 'Why?', []), /invalid answer/);
  next = reply({}, 503);
  await assert.rejects(api.askPaper('p', 'Why?', []), /unavailable/);
  next = reply({ mode: 'general_knowledge', answer: 'x', citations: [{ page_number: 1 }] });
  await assert.rejects(api.askGeneral('Why?'), /invalid general study response/);
  next = reply({ mode: 'general_knowledge', answer: 'x', citations: [] });
  assert.deepEqual(plain(await api.askGeneral('Why?')), { kind: 'general', answered: true, text: 'x', sources: [], equations: [] });
});

test('the number of an equation is found in English, Franco and Arabic', () => {
  const cases = {
    'explain equation 5': '5', 'What does Eq. (6c) mean?': '6c', 'formula number 3 please': '3', 'equation (2.1)': '2.1',
    'eshra7 mo3adla 4': '4', 'اشرح المعادلة رقم ٥': '5', 'معادلة 7': '7',
    'What is the Lindblad equation?': null, 'explain figure 5': null, 'the equation has 3 terms': null, 'solve 2x = 4': null,
  };
  for (const [question, label] of Object.entries(cases)) assert.equal(equation.askedEquation(question), label, question);
});

test('an equation is cut between the text above and below, in its own column', () => {
  const item = (str, x, y, width) => ({ str, width, height: 10, transform: [10, 0, 0, 10, x, y] });
  const items = [
    item('Some words above the equation go here', 50, 700, 240), item('x = y', 120, 670, 40), item('(5)', 278, 670, 12),
    item('and the words below follow in (5)', 50, 640, 240), item('z = w', 120, 600, 40), item('(6a)', 272, 600, 18), item('u = v', 120, 570, 40), item('(6b)', 272, 570, 18),
    item('The other column has words as well', 310, 670, 240),
  ];
  const box = equation.equationBox(items, '5', 600);
  assert.ok(box.left < 50 && box.left > 30 && box.right > 290 && box.right < 310);
  assert.ok(box.top > 678 && box.top <= 700 && box.bottom < 668 && box.bottom >= 640);
  const parts = equation.equationBox(items, '6', 600);
  assert.ok(parts.top > 608 && parts.bottom < 568);
  assert.ok(equation.equationBox(items, '6a', 600).bottom > 578); // not its neighbour (6b)
  assert.equal(equation.equationBox(items, '9', 600), null);
});

test('formulas are separated from text, and money is not a formula', () => {
  const parts = text => plain(math.answerParts(text)).map(({ kind, value }) => [kind, value]);
  assert.deepEqual(parts('It is\n$$E = mc^2$$\n\nwhere $m$ is mass.'), [
    ['text', 'It is'], ['block', 'E = mc^2'], ['text', 'where '], ['inline', 'm'], ['text', ' is mass.'],
  ]);
  assert.deepEqual(parts('$ \\nu = D $\nand'), [['inline', '\\nu = D'], ['text', '\nand']]);
  assert.deepEqual(parts('It costs $5 and $10.'), [['text', 'It costs $5 and $10.']]);
  assert.deepEqual(parts('\\(a\\) or \\[b\\]'), [['inline', 'a'], ['text', ' or'], ['block', 'b']]);
});

test('a question about an equation sends its picture, and never guesses without one', async () => {
  const calls = [];
  const picture = { label: '5', page: 4, url: 'data:image/png;base64,AAAA' };
  const chat = render({ paperId: 'paper', fileUrl: 'blob:x' }, {
    askPaper: async (id, question, messages, signal, sent) => { calls.push(sent); return { kind: 'equation', answered: true, text: '$x$', sources: [], equations: [], picture: sent }; },
  }, async (url, label) => (label === '5' ? picture : null));
  chat.type('explain equation 5');
  await chat.key();
  await new Promise(resolve => setTimeout(resolve, 5));
  assert.deepEqual(calls, [picture]);
  assert.equal(chat.nodes().find(node => node.type === 'img').props.src, picture.url);
  assert.match(chat.page(), /From page 4\. AI can make mistakes: compare with the paper/);
  chat.type('explain equation 99');
  await chat.key();
  await new Promise(resolve => setTimeout(resolve, 5));
  assert.equal(calls.length, 1);
  assert.match(chat.page(), /could not find an equation numbered \(99\)/);
});

test('the picture is sent without its data URL prefix', async () => {
  let body;
  const api = load('chatApi.ts', {}, { fetch: async (url, options) => { body = JSON.parse(options.body); return reply({ answered: true, answer: 'x', sources: [], equations: ['5'] }); } });
  const answer = await api.askPaper('p', 'explain equation 5', [], undefined, { label: '5', page: 4, url: 'data:image/png;base64,AAAA' });
  assert.deepEqual([body.equation, body.picture, answer.kind], ['5', 'AAAA', 'equation']);
});

test('the chat of a paper is still there when the paper is opened again', async () => {
  const server = account(), sent = [];
  const api = { askPaper: async (id, question, messages) => { sent.push(messages.length); return { kind: 'paper', answered: true, text: `Re: ${question}`, sources: [], equations: [] }; } };
  const open = async paperId => { const chat = render({ paperId }, api, undefined, server); chat.page(); await tick(); return chat; };
  const first = await open('a');
  first.type('One');
  await first.key();
  assert.ok(!(await open('b')).page().includes('One')); // another paper has its own chat
  const again = await open('a');
  assert.match(again.page(), /One.*Re: One/s);
  again.type('Two');
  await again.key();
  assert.deepEqual(sent, [0, 1]); // the restored chat is also the context of a follow-up
  assert.match((await open('a')).page(), /Re: One.*Re: Two/s);
  again.button('Clear chat').props.onClick();
  await tick();
  assert.deepEqual(server.chats.a, []);
  assert.ok(!(await open('a')).page().includes('One'));
});

test('a chat that could not be loaded is never replaced by a new one', async () => {
  const old = [{ id: 0, question: 'Old', answer: { kind: 'paper', answered: true, text: 'Kept', sources: [], equations: [] } }];
  const server = account({ a: old });
  server.down = true;
  const chat = render({ paperId: 'a' }, { askPaper: async () => ({ kind: 'paper', answered: true, text: 'New', sources: [], equations: [] }) }, undefined, server);
  chat.type('Question');
  await chat.key();
  assert.match(chat.page(), /could not be loaded, so new messages are not saved/);
  server.down = false;
  chat.type('Another');
  await chat.key();
  await tick();
  assert.match(chat.page(), /New/);
  assert.equal(server.chats.a, old);
});

test('a chat from before accounts moves from the browser to the account', async () => {
  const message = { id: 0, question: 'q', answer: { kind: 'paper', answered: true, text: 't', sources: [], equations: [] } };
  const storage = memory(), server = account();
  storage.setItem('fahemni-chat:a', JSON.stringify([message]));
  storage.setItem('fahemni-chat:b', '{"not": "a list"');
  const saved = load('chatStorage.ts', {}, { localStorage: storage, fetch: server.fetch });
  assert.equal((await saved.loadChat('a'))[0].answer.text, 't');
  assert.equal(server.chats.a.length, 1);
  assert.equal(storage.getItem('fahemni-chat:a'), null);
  assert.deepEqual(plain(await saved.loadChat('b')), []); // a damaged entry does no harm
  server.chats.a = [null, { id: 1 }];
  assert.deepEqual(plain(await saved.loadChat('a')), []);
});

test('a chat that is too long is saved without its pictures', async () => {
  const server = account({}, 300);
  const saved = load('chatStorage.ts', {}, { localStorage: memory(), fetch: server.fetch });
  await saved.saveChat('a', [{ id: 0, question: 'q', answer: { kind: 'equation', answered: true, text: 't', sources: [], equations: [], picture: { label: '5', page: 4, url: 'x'.repeat(500) } } }]);
  assert.equal(server.chats.a[0].answer.text, 't');
  assert.equal(server.chats.a[0].answer.picture, undefined);
  server.down = true;
  await assert.rejects(saved.saveChat('a', []), /Unable to save/);
});
