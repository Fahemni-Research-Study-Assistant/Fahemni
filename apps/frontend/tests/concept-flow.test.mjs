
import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";
import ts from "typescript";

const source = fs.readFileSync(
  new URL(
    "../app/workspace/conceptFlowLayout.ts",
    import.meta.url
  ),
  "utf8"
);

const compiled = ts.transpileModule(source, {
  compilerOptions: {
    module: ts.ModuleKind.CommonJS,
    target: ts.ScriptTarget.ES2022,
  },
}).outputText;

const context = { exports: {} };
vm.runInNewContext(compiled, context);

const { createFlowLayout } = context.exports;

function fixture() {
  return {
    paper_id: "test-paper",
    concepts: [
      { concept_id: "c", label: "Neural Networks" },
      { concept_id: "a", label: "Linear Algebra" },
      { concept_id: "b", label: "Machine Learning" },
    ],
    learning_order: ["a", "b", "c"],
    edges: [
      { prerequisite_id: "a", dependent_id: "b" },
      { prerequisite_id: "b", dependent_id: "c" },
    ],
  };
}

const plain = (value) => JSON.parse(JSON.stringify(value));

test("React Flow nodes follow the backend learning order", () => {
  const { nodes } = createFlowLayout(fixture());

  assert.deepEqual(
    plain(nodes.map((node) => node.id)),
    ["a", "b", "c"]
  );

  assert.deepEqual(
    plain(nodes.map((node) => node.data.label)),
    [
      "1. Linear Algebra",
      "2. Machine Learning",
      "3. Neural Networks",
    ]
  );
});

test("prerequisite edges point toward dependent concepts", () => {
  const { edges } = createFlowLayout(fixture());

  assert.deepEqual(
    plain(edges.map(({ source, target }) => ({ source, target }))),
    [
      { source: "a", target: "b" },
      { source: "b", target: "c" },
    ]
  );
});

test("nodes are positioned vertically in learning order", () => {
  const { nodes } = createFlowLayout(fixture());

  assert.equal(nodes[0].position.y, 0);
  assert.ok(nodes[1].position.y > nodes[0].position.y);
  assert.ok(nodes[2].position.y > nodes[1].position.y);
});

test("duplicate prerequisite edges are removed", () => {
  const graph = fixture();

  graph.edges.push({
    prerequisite_id: "a",
    dependent_id: "b",
  });

  const { edges } = createFlowLayout(graph);

  assert.equal(edges.length, 2);
});

test("invalid edges and self-connections are excluded", () => {
  const graph = fixture();

  graph.edges.push(
    { prerequisite_id: "missing", dependent_id: "a" },
    { prerequisite_id: "a", dependent_id: "missing" },
    { prerequisite_id: "a", dependent_id: "a" }
  );

  const { edges } = createFlowLayout(graph);

  assert.equal(edges.length, 2);
});

test("duplicate and unknown learning-order IDs are excluded", () => {
  const graph = fixture();

  graph.learning_order = ["a", "a", "missing", "b", "c"];

  const { nodes } = createFlowLayout(graph);

  assert.deepEqual(
    plain(nodes.map((node) => node.id)),
    ["a", "b", "c"]
  );
});

test("concept maps without edges remain visible", () => {
  const graph = fixture();
  graph.edges = [];

  const { nodes, edges } = createFlowLayout(graph);

  assert.equal(nodes.length, 3);
  assert.equal(edges.length, 0);
});

test("empty concept maps are handled safely", () => {
  const graph = {
    paper_id: "empty",
    concepts: [],
    learning_order: [],
    edges: [],
  };

  const { nodes, edges } = createFlowLayout(graph);

  assert.equal(nodes.length, 0);
  assert.equal(edges.length, 0);
});

test("graph conversion does not modify the original API response", () => {
  const graph = fixture();
  const original = JSON.stringify(graph);

  createFlowLayout(graph);

  assert.equal(JSON.stringify(graph), original);
});
