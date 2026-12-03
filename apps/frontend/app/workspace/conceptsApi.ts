// Concept graph calls for the study workspace. See docs/api/concept-graph.md.

export type ConceptEvidence = {
  passage_id: string;
  page: number;
  quote: string;
};

export type Concept = {
  concept_id: string;
  label: string;
  explanation: string;
  explanation_origin: "paper" | "additional_background";
  relevance: string;
  relevance_score?: number;
  evidence: ConceptEvidence[];
};

export type ConceptEdge = {
  prerequisite_id: string;
  dependent_id: string;
};

export type ConceptGraph = {
  paper_id: string;
  concepts: Concept[];
  edges: ConceptEdge[];
  learning_order: string[];
  warnings?: string[];
};

const paperPath = (paperId: string) =>
  `/backend/papers/${encodeURIComponent(paperId)}`;

async function readGraph(response: Response, action: string): Promise<ConceptGraph> {
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(
      typeof body?.detail === "string"
        ? body.detail
        : `${action} failed (HTTP ${response.status}).`
    );
  }
  return response.json();
}

/** The saved graph, or null when this paper has none yet. Never calls the model. */
export async function loadSavedGraph(
  paperId: string,
  signal: AbortSignal
): Promise<ConceptGraph | null> {
  const response = await fetch(`${paperPath(paperId)}/saved-concept-graph`, {
    cache: "no-store",
    signal,
  });
  if (response.status === 404) return null;
  return readGraph(response, "Loading the concept map");
}

/** Build the graph with the local model. Can take a minute or more. */
export async function buildGraph(
  paperId: string,
  signal: AbortSignal
): Promise<ConceptGraph> {
  const response = await fetch(`${paperPath(paperId)}/concept-graph`, {
    method: "POST",
    signal,
  });
  return readGraph(response, "Building the concept map");
}

export async function saveGraph(graph: ConceptGraph, signal: AbortSignal): Promise<void> {
  const response = await fetch(`${paperPath(graph.paper_id)}/saved-concept-graph`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(graph),
    signal,
  });
  await readGraph(response, "Saving the concept map");
}

/** Concepts in learning order; the API's list order is not meaningful. */
export function inLearningOrder(graph: ConceptGraph): Concept[] {
  const byId = new Map(graph.concepts.map((concept) => [concept.concept_id, concept]));
  return graph.learning_order.flatMap((id) => byId.get(id) ?? []);
}
