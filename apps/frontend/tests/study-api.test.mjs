import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import ts from "typescript";

const source = readFileSync(
  new URL("../app/workspace/studyApi.ts", import.meta.url),
  "utf8",
);

const compiled = ts.transpileModule(source, {
  compilerOptions: {
    module: ts.ModuleKind.ESNext,
    target: ts.ScriptTarget.ES2022,
  },
}).outputText;

const {
  buildStudyRequest,
  selectionStudyInput,
  parseStudyResponse,
  requestStudy,
} = await import(
  `data:text/javascript;base64,${Buffer.from(compiled).toString("base64")}`
);

const paper = "00000000-0000-4000-8000-000000000001";

const citation = {
  paper_id: paper,
  passage_id: "passage-1",
  page_number: 2,
  source_id: `${paper}:p2`,
  section_title: "Methods",
  start_offset: 0,
  end_offset: 20,
};

const answer = {
  paper_id: paper,
  question: "What is the method?",
  answer: "A supervised learning method.",
  citations: [citation],
  model_name: "synthetic-test-model",
};

const summary = {
  paper_id: paper,
  content: "Paper summary.",
  citations: [citation],
  passage_count: 3,
  batch_count: 1,
  model_name: "synthetic-test-model",
};

const background = {
  paper_id: paper,
  term: "Regression",
  paper_evidence: {
    label: "paper_evidence",
    content: "Regression is used in the paper.",
    citations: [citation],
  },
  general_background: {
    label: "general_background",
    content: "Regression estimates relationships.",
    citations: [],
  },
};

test("all five operations use their exact request contracts", () => {
  assert.deepEqual(
    buildStudyRequest("ask", " Question "),
    { question: "Question" },
  );

  assert.equal(buildStudyRequest("summary"), undefined);

  assert.deepEqual(
    buildStudyRequest("section-summary", "Methods"),
    { section_title: "Methods" },
  );

  assert.deepEqual(
    buildStudyRequest("jargon/explain", "Regression"),
    { term: "Regression" },
  );

  assert.deepEqual(
    buildStudyRequest("background", "Regression"),
    { term: "Regression" },
  );
});

test("blank and oversized input is rejected", () => {
  for (const [mode, limit] of [
    ["ask", 2000],
    ["section-summary", 200],
    ["jargon/explain", 300],
    ["background", 300],
  ]) {
    assert.throws(() => buildStudyRequest(mode, "   "));
    assert.throws(() => buildStudyRequest(mode, "a".repeat(limit + 1)));
    assert.doesNotThrow(() => buildStudyRequest(mode, "a".repeat(limit)));
  }
});

test("input length uses Unicode code points", () => {
  const value = "\u{1D538}".repeat(300);
  assert.deepEqual(
    buildStudyRequest("background", value),
    { term: value },
  );
});

test("question answers retain citations and model identity", () => {
  const result = parseStudyResponse(answer, paper, "ask");
  assert.equal(result.content, answer.answer);
  assert.equal(result.modelName, answer.model_name);
  assert.deepEqual(result.citations, [citation]);
});

test("citation-free abstentions remain valid responses", () => {
  const result = parseStudyResponse({
    ...answer,
    answer: "The available evidence is insufficient to answer this question.",
    citations: [],
  }, paper, "ask");

  assert.deepEqual(result.citations, []);
});

test("full summaries retain passage and batch counts", () => {
  const result = parseStudyResponse(summary, paper, "summary");
  assert.equal(result.passageCount, 3);
  assert.equal(result.batchCount, 1);
});

test("section summaries retain their section title", () => {
  const result = parseStudyResponse({
    ...summary,
    section_title: "Methods",
  }, paper, "section-summary");

  assert.equal(result.sectionTitle, "Methods");
});

test("jargon explanations retain term and evidence", () => {
  const result = parseStudyResponse({
    paper_id: paper,
    term: "Regression",
    content: "A statistical method.",
    citations: [citation],
  }, paper, "jargon/explain");

  assert.equal(result.term, "Regression");
  assert.deepEqual(result.citations, [citation]);
});

test("background keeps general knowledge separate", () => {
  const result = parseStudyResponse(background, paper, "background");
  assert.equal(result.content, background.paper_evidence.content);
  assert.equal(
    result.generalBackground,
    background.general_background.content,
  );
  assert.deepEqual(result.citations, [citation]);
});

test("background rejects citations in general knowledge", () => {
  assert.throws(() => parseStudyResponse({
    ...background,
    general_background: {
      ...background.general_background,
      citations: [citation],
    },
  }, paper, "background"));
});

test("responses belonging to another paper are rejected", () => {
  assert.throws(() => parseStudyResponse({
    ...answer,
    paper_id: "another-paper",
  }, paper, "ask"), /another paper/);
});

test("cross-paper citations are rejected", () => {
  assert.throws(() => parseStudyResponse({
    ...answer,
    citations: [{ ...citation, paper_id: "another-paper" }],
  }, paper, "ask"), /another paper/);
});

test("invalid citation pages and offsets are rejected", () => {
  for (const invalid of [
    { ...citation, page_number: 0 },
    { ...citation, start_offset: -1 },
    { ...citation, end_offset: 0 },
    { ...citation, start_offset: 30, end_offset: 20 },
  ]) {
    assert.throws(() => parseStudyResponse({
      ...answer,
      citations: [invalid],
    }, paper, "ask"));
  }
});

test("malformed study responses are rejected", () => {
  for (const invalid of [
    null,
    {},
    { ...answer, answer: "" },
    { ...answer, citations: null },
    { ...answer, model_name: "" },
    { ...answer, citations: [{ ...citation, passage_id: "" }] },
  ]) {
    assert.throws(() => parseStudyResponse(invalid, paper, "ask"));
  }
});

test("requests preserve endpoint, payload and abort signal", async (t) => {
  const controller = new AbortController();

  const fetchMock = t.mock.method(globalThis, "fetch", async () =>
    new Response(JSON.stringify(answer), { status: 200 })
  );

  await requestStudy(
    paper,
    "ask",
    answer.question,
    controller.signal,
  );

  const [url, options] = fetchMock.mock.calls[0].arguments;

  assert.equal(url, `/backend/papers/${paper}/ask`);
  assert.equal(options.method, "POST");
  assert.equal(options.signal, controller.signal);
  assert.equal(options.cache, "no-store");

  assert.deepEqual(
    JSON.parse(options.body),
    { question: answer.question },
  );
});

test("summary requests do not send a body", async (t) => {
  const fetchMock = t.mock.method(globalThis, "fetch", async () =>
    new Response(JSON.stringify(summary), { status: 200 })
  );

  await requestStudy(paper, "summary");

  const [url, options] = fetchMock.mock.calls[0].arguments;

  assert.equal(url, `/backend/papers/${paper}/summary`);
  assert.equal(options.body, undefined);
});

test("API errors preserve status and server explanation", async (t) => {
  t.mock.method(globalThis, "fetch", async () =>
    new Response(JSON.stringify({
      detail: "The language model is unavailable.",
    }), { status: 503 })
  );

  await assert.rejects(
    requestStudy(paper, "ask", answer.question),
    /HTTP 503.*language model is unavailable/,
  );
});

test("network failures and cancellations propagate", async (t) => {
  t.mock.method(globalThis, "fetch", async () => {
    throw new DOMException("Aborted", "AbortError");
  });

  await assert.rejects(
    requestStudy(paper, "ask", answer.question),
    { name: "AbortError" },
  );
});

test("mismatched response questions are rejected", async (t) => {
  t.mock.method(globalThis, "fetch", async () =>
    new Response(JSON.stringify({
      ...answer,
      question: "A different question",
    }), { status: 200 })
  );

  await assert.rejects(
    requestStudy(paper, "ask", answer.question),
    /does not match/,
  );
});


test("PDF questions include selected text and page context", () => {
  const input = selectionStudyInput({
    paperId: paper,
    pageNumber: 2,
    text: "Supervised learning",
    mode: "ask",
  });

  assert.match(input, /page 2/);
  assert.match(input, /Supervised learning/);
});

test("selected terminology and headings preserve exact text", () => {
  for (const mode of [
    "jargon/explain",
    "section-summary",
    "background",
  ]) {
    assert.equal(selectionStudyInput({
      paperId: paper,
      pageNumber: 1,
      text: "  Methods  ",
      mode,
    }), "Methods");
  }
});

test("oversized selected terminology is not silently truncated", () => {
  assert.throws(() => selectionStudyInput({
    paperId: paper,
    pageNumber: 1,
    text: "a".repeat(301),
    mode: "jargon/explain",
  }));
});
