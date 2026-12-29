import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import ts from 'typescript';

function load(path, imports = {}, globals = {}) {
  const exports = {};
  const source = fs.readFileSync(new URL('../app/collections/' + path, import.meta.url), 'utf8');
  vm.runInNewContext(ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText, { exports, URL, Error, ...globals, require: name => imports[name] });
  return exports;
}
const plain = value => JSON.parse(JSON.stringify(value));

test('remote lookup and import use the real backend routes and one identifier', async () => {
  const calls = [];
  const api = async (path, init) => { calls.push({path, init}); return path.includes('/lookup/') ? { title: 'Paper', pdf_url: 'https://example.org/paper.pdf' } : path.endsWith('/check') ? { status: 'accessible' } : { paper_id: 'stored', status: 'duplicate' }; };
  const json = (method, body) => ({ method, body });
  const { previewImport, importRemote } = load('importApi.ts', { './liveApi': { api, json } });
  assert.equal((await previewImport('doi', ' 10.1234/a/b ')).access, 'accessible');
  await previewImport('arxiv_id', 'hep-th/9901001');
  await previewImport('url', 'https://example.org/paper.pdf');
  await importRemote('arxiv_id', '2401.12345v2');
  assert.deepEqual(plain(calls), [
    {path: '/papers/lookup/doi/10.1234/a/b', init: {}},
    {path: '/papers/fulltext/check', init: {method: 'POST', body: {url: 'https://example.org/paper.pdf'}}},
    {path: '/papers/lookup/arxiv/hep-th/9901001', init: {}},
    {path: '/papers/fulltext/check', init: {method: 'POST', body: {url: 'https://example.org/paper.pdf'}}},
    {path: '/papers/fulltext/check', init: {method: 'POST', body: {url: 'https://example.org/paper.pdf'}}},
    {path: '/papers/import', init: {method: 'POST', body: {arxiv_id: '2401.12345v2'}}},
  ]);
});

test('empty inputs and unsafe URL forms are rejected before network requests', () => {
  const { importPayload } = load('importApi.ts', { './liveApi': {} });
  for (const url of ['http://example.org/a.pdf', 'https://user:pass@example.org/a.pdf', 'https://example.org:8080/a.pdf', 'not a url']) {
    assert.throws(() => importPayload('url', url), /HTTPS/);
  }
  assert.throws(() => importPayload('doi', ' '), /Enter an identifier/);
});

test('folder selection includes nested upper-case PDFs and excludes unsupported files', () => {
  const { folderFiles } = load('importApi.ts', { './liveApi': {} });
  const files = [
    { name: 'paper.PDF', size: 5, webkitRelativePath: 'folder/sub/paper.PDF' },
    { name: 'empty.pdf', size: 0 },
    { name: 'large.pdf', size: 25 * 1024 * 1024 + 1 },
    { name: 'notes.txt', size: 1 },
    { name: 'valid.pdf', size: 25 * 1024 * 1024 },
  ];
  assert.deepEqual(plain(folderFiles(files)), { eligible: [files[0], files[4]], excluded: 3 });
});

test('CSV keeps columns and protects formula-looking data, Unicode, quotes and newlines', () => {
  const { csvFile } = load('csv.ts');
  const rows = [['Paper', 'Evidence'], ['café, "sample"', 'Page 1:\nquote'], [' =HYPERLINK("bad")', '@SUM(A1)']];
  assert.equal(csvFile(rows), '\uFEFF"Paper","Evidence"\r\n"café, ""sample""","Page 1:\nquote"\r\n"\' =HYPERLINK(""bad"")","\'@SUM(A1)"\r\n');
});
