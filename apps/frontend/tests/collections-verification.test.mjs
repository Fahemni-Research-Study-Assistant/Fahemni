import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import ts from 'typescript';

// Exercise the actual TypeScript helpers using the existing frontend test pattern.
function load(name, globals = {}, modules = {}) {
  const source = fs.readFileSync(new URL(`../app/collections/${name}`, import.meta.url), 'utf8');
  const context = { exports: {}, Error, TypeError, AbortController, ...globals,
    require: name => { assert.ok(name in modules, `Unexpected import: ${name}`); return modules[name]; } };
  vm.runInNewContext(ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText, context);
  return context.exports;
}

const evidence = { paper_id: 'paper-a', passage_id: 'p2', page: 2, quote: 'Accuracy was 92%.' };
const paper = { paper_id: 'paper-a', filename: 'paper.pdf', title: null, page_count: 3,
  passages: [
    { passage_id: 'p1', page_number: 1, passage_number: 1, text: 'Introduction' },
    { passage_id: 'p2', page_number: 2, passage_number: 2, text: 'Accuracy was\n92%. More results.' },
    { passage_id: 'p3', page_number: 2, passage_number: 3, text: 'Page context' },
    { passage_id: 'p4', page_number: 3, passage_number: 4, text: 'Conclusion' },
  ] };
function harness(fetch) {
  const liveApi = load('liveApi.ts', { fetch });
  return { ...liveApi, ...load('evidenceApi.ts', {}, { './liveApi': liveApi }) };
}
const ok = body => ({ ok: true, status: 200, json: async () => body });

test('source navigation requests the correct paper and returns only the cited page', async () => {
  const controller = new AbortController();
  const h = harness(async (url, options) => {
    assert.equal(url, '/backend/papers/paper-a');
    assert.equal(options.signal, controller.signal);
    assert.equal(options.cache, 'no-store');
    return ok(paper);
  });
  const result = await h.loadEvidencePage(evidence, controller.signal);
  assert.equal(result.page, 2);
  assert.equal(result.paperName, 'paper.pdf');
  assert.equal(result.pageCount, 3);
  assert.equal(result.citedPassageId, 'p2');
  assert.equal(result.passages.map(p => p.passage_id).join(','), 'p2,p3');
  assert.equal(result.quoteMatches, true);
});

test('mismatched quote is flagged rather than accepted', async () => {
  const h = harness(async () => ok(paper));
  assert.equal((await h.loadEvidencePage({ ...evidence, quote: 'Accuracy was 100%.' })).quoteMatches, false);
  assert.equal((await h.loadEvidencePage({ ...evidence, quote: ' ' })).quoteMatches, false);
});

test('wrong paper, wrong page and missing passage are rejected', async () => {
  const h = harness(async () => ok(paper));
  await assert.rejects(h.loadEvidencePage({ ...evidence, paper_id: 'paper-b' }), /does not match/);
  await assert.rejects(h.loadEvidencePage({ ...evidence, page: 3 }), /not found on this page/);
  await assert.rejects(h.loadEvidencePage({ ...evidence, page: 4 }), /outside/);
  await assert.rejects(h.loadEvidencePage({ ...evidence, passage_id: 'missing' }), /not found/);
});

test('source API preserves server errors and network failures and can be retried', async () => {
  let call = 0;
  const h = harness(async () => {
    if (++call === 1) throw new TypeError('Network unavailable');
    if (call === 2) return { ok: false, status: 503, json: async () => ({ detail: 'Database unavailable' }) };
    if (call === 3) return { ok: false, status: 404, json: async () => ({ detail: 'Paper not found' }) };
    return ok(paper);
  });
  await assert.rejects(h.loadEvidencePage(evidence), /Network unavailable/);
  await assert.rejects(h.loadEvidencePage(evidence), e => e.status === 503 && e.message === 'Database unavailable');
  await assert.rejects(h.loadEvidencePage(evidence), e => e.status === 404 && e.message === 'Paper not found');
  assert.equal((await h.loadEvidencePage(evidence)).quoteMatches, true);
});

test('field validation rejects excessive, duplicate and malformed fields', () => {
  const h = harness();
  const fields = Array.from({ length: 8 }, (_, i) => ({ field_id: `field${i}`, description: 'Extract value' }));
  assert.equal(h.validateRequestedFields(fields), null);
  assert.match(h.validateRequestedFields([...fields, { field_id: 'extra', description: 'Extract' }]), /1 and 8/);
  assert.match(h.validateRequestedFields([fields[0], { ...fields[0], field_id: ' field0 ' }]), /same name/);
  assert.match(h.validateRequestedFields([{ field_id: 'exp1.model', description: 'Extract' }]), /start a column name/);
  assert.match(h.validateRequestedFields([{ field_id: 'model', description: '' }]), /what to look for/);
});

test('an empty field asks for a name before anything can start', () => {
  const h = harness();
  assert.match(h.validateRequestedFields([{ field_id: ' ', description: '' }]), /every column a name/);
  assert.match(h.validateRequestedFields([{ field_id: 'x'.repeat(201), description: 'Extract' }]), /at most 200/);
});

test('papers with results or any extraction job cannot be removed', () => {
  const h = harness();
  const batch = { jobs: [{ paper_id: 'waiting', status: 'queued' }, { paper_id: 'broken', status: 'failed' }] };
  const kept = h.papersInExtraction([{ paper_id: 'done' }], batch);
  assert.deepEqual(['done', 'waiting', 'broken', 'new'].map(id => kept.has(id)), [true, true, true, false]);
  assert.equal(h.papersInExtraction([], null).size, 0);

  // An older batch that the page did not load: the refusal is explained.
  assert.match(h.removeError(new h.ApiError(409, 'retain it for provenance')).message, /part of an extraction/);
  assert.equal(h.removeError(new h.ApiError(503, 'Unavailable')).message, 'Unavailable');
});

test('uncertain batch requests retain their key while definitive rejections do not', () => {
  const h = harness();
  assert.equal(h.retainBatchRequest(new TypeError('Network error')), true);
  assert.equal(h.retainBatchRequest(new h.ApiError(503, 'Unavailable')), true);
  assert.equal(h.retainBatchRequest(new h.ApiError(422, 'Invalid request')), false);
  assert.equal(h.retainBatchRequest(new h.ApiError(409, 'Conflict')), false);
});

test('validation errors and edit conflicts retain useful details', async () => {
  const h = harness(async () => ({ ok: false, status: 409, json: async () => ({ detail: 'Version conflict' }) }));
  assert.equal(h.errorDetail([{ loc: ['body', 'fields'], msg: 'Invalid fields' }], 422), 'body.fields: Invalid fields');
  assert.equal(h.errorDetail(null, 502), 'Request failed (HTTP 502).');
  await assert.rejects(h.api('/extractions/example/fields/field', h.json('PUT', {})), e => e.status === 409 && e.message === 'Version conflict');
});

test('CSV cells escape quotes, preserve multiline content and neutralize formulas', () => {
  const { csvCell } = load('csv.ts');
  assert.equal(csvCell('a,"b"'), '"a,""b"""');
  assert.equal(csvCell('first\nsecond'), '"first\nsecond"');
  assert.equal(csvCell('=1+1'), '"\'=1+1"');
  assert.equal(csvCell('  @SUM(A1)'), '"\'  @SUM(A1)"');
});

test('deleting a collection says exactly what is lost and what stays', () => {
  const h = harness();
  const empty = h.deleteQuestion('New', 0, 0);
  assert.match(empty.title, /"New"/);
  assert.match(empty.message, /empty/);
  assert.equal(empty.lost, undefined);

  const full = h.deleteQuestion('trial', 3, 2);
  assert.match(full.lost, /corrections of 2 paper/);
  assert.match(full.kept, /3 paper\(s\)/);
  assert.match(full.note, /cannot be undone/);
  assert.equal(h.deleteQuestion('trial', 3, 0).lost, undefined);
});

test('no page uses the plain browser pop-ups', () => {
  for (const folder of ['app', 'components']) {
    const root = new URL(`../${folder}/`, import.meta.url);
    for (const file of fs.readdirSync(root, { recursive: true }).filter(name => /\.tsx?$/.test(name))) {
      const code = fs.readFileSync(new URL(file.replaceAll('\\', '/'), root), 'utf8');
      assert.doesNotMatch(code, /window\.(confirm|alert|prompt)\(/, file);
    }
  }
});

test('selected PDF text stays invisible, so words are not drawn twice', () => {
  const css = fs.readFileSync(new URL('../app/globals.css', import.meta.url), 'utf8');
  assert.match(css, /\.textLayer ::selection \{\s*color: transparent;/);
});
