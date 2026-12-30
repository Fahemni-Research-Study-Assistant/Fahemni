
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";
import ts from "typescript";

const source = fs.readFileSync(
  new URL("../app/workspace/audioSelection.ts", import.meta.url),
  "utf8"
);

const compiled = ts.transpileModule(source, {
  compilerOptions: {
    module: ts.ModuleKind.CommonJS,
    target: ts.ScriptTarget.ES2022,
  },
}).outputText;

const exports = {};

vm.runInNewContext(compiled, {
  exports,
  require(name) {
    if (name === "./audioApi") return {};
    throw new Error(`Unexpected import: ${name}`);
  },
});

const {
  findSelectionOffsets,
  buildAudioSourceRequest,
} = exports;

function plain(value) {
  return JSON.parse(JSON.stringify(value));
}

test("exact selection maps to original offsets", () => {
  assert.deepEqual(
    plain(findSelectionOffsets("Hello world", "world")),
    { start_offset: 6, end_offset: 11 }
  );
});

test("PDF whitespace differences preserve original offsets", () => {
  assert.deepEqual(
    plain(findSelectionOffsets("Alpha\n  beta", "Alpha beta")),
    { start_offset: 0, end_offset: 12 }
  );
});

test("Unicode offsets use code points", () => {
  assert.deepEqual(
    plain(findSelectionOffsets("A𝛼 B", "B")),
    { start_offset: 3, end_offset: 4 }
  );
});

test("ambiguous repeated text is rejected", () => {
  assert.throws(
    () => findSelectionOffsets("repeat repeat", "repeat"),
    /more than once/i
  );
});

test("missing text is rejected", () => {
  assert.throws(
    () => findSelectionOffsets("Original text", "Unknown"),
    /could not be matched/i
  );
});

test("blank selections are rejected", () => {
  assert.throws(
    () => findSelectionOffsets("Original text", "   "),
    /readable PDF text/i
  );
});

const passages = [
  {
    page_number: 1,
    source_id: "page-1",
    text: "1. Introduction\nAlpha beta.\n2. Methods\nGamma.",
  },
];

const selection = {
  paperId: "paper-1",
  pageNumber: 1,
  text: "Alpha beta.",
  kind: "selection",
};

test("selection requests contain exact page offsets", () => {
  assert.deepEqual(
    plain(buildAudioSourceRequest(passages, selection)),
    {
      kind: "selection",
      page_number: 1,
      start_offset: 16,
      end_offset: 27,
    }
  );
});

test("numbered headings produce section requests", () => {
  assert.deepEqual(
    plain(
      buildAudioSourceRequest(passages, {
        ...selection,
        kind: "section",
        text: "1. Introduction",
      })
    ),
    {
      kind: "section",
      page_number: 1,
      heading_offset: 0,
    }
  );
});

test("missing pages are rejected", () => {
  assert.throws(
    () =>
      buildAudioSourceRequest(passages, {
        ...selection,
        pageNumber: 9,
      }),
    /unavailable or ambiguous/i
  );
});

test("a word inside a sentence cannot become a section heading", () => {
  assert.throws(
    () =>
      buildAudioSourceRequest(passages, {
        ...selection,
        kind: "section",
        text: "beta",
      }),
    /from its beginning/i
  );
});

const headingOffset = (text, selected) =>
  buildAudioSourceRequest(
    [{ page_number: 1, source_id: "page-1", text }],
    { ...selection, kind: "section", text: selected }
  ).heading_offset;

test("unnumbered headings are found at the start of their line", () => {
  assert.equal(headingOffset("Title\nAbstract\nWe present.", "Abstract"), 6);
  assert.equal(headingOffset("Title\nAbstract\u2014We present.", "Abstract"), 6);
  // The same word in a sentence, or starting a wrapped line, is not the heading.
  assert.equal(
    headingOffset("See the Introduction.\nIntroduction to it\nIntroduction\nText", "Introduction"),
    41
  );
});

test("a title selected without its number points to the number", () => {
  assert.equal(headingOffset("\u{1D400}\n 2.1. Data Sets\nText", "Data Sets"), 3);
  assert.equal(headingOffset("Text\nIV. METHODOLOGY\nMore", "METHODOLOGY"), 5);
});

test("a heading that occurs twice asks for its number", () => {
  assert.throws(
    () => headingOffset("1. Model\nText\n2. Model\nText", "Model"),
    /together with its number/i
  );
});

test("duplicate pages are rejected", () => {
  assert.throws(
    () =>
      buildAudioSourceRequest(
        [...passages, ...passages],
        selection
      ),
    /unavailable or ambiguous/i
  );
});
