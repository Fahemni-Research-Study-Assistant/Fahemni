"use client";

import { useEffect, useRef, useState } from "react";
import { Network } from "lucide-react";
import {
  buildGraph,
  inLearningOrder,
  loadSavedGraph,
  saveGraph,
  type ConceptGraph,
} from "../conceptsApi";

const ROW = 44;
const GUTTER = 56;

/** Arcs from each prerequisite down to the concept that needs it. */
function LinkArcs({ graph }: { graph: ConceptGraph }) {
  const row = new Map(graph.learning_order.map((id, index) => [id, index]));
  const height = graph.learning_order.length * ROW;
  const y = (id: string) => (row.get(id) ?? 0) * ROW + ROW / 2;

  return (
    <svg
      width={GUTTER}
      height={height}
      className="absolute left-0 top-0"
      aria-hidden="true"
    >
      <defs>
        <marker id="concept-arrow" viewBox="0 0 8 8" refX="7" refY="4"
          markerWidth="6" markerHeight="6" orient="auto">
          <path d="M0 0 L8 4 L0 8 z" fill="#8a73ad" />
        </marker>
      </defs>
      {graph.edges.map((edge) => {
        const from = y(edge.prerequisite_id);
        const to = y(edge.dependent_id);
        const bend = Math.max(4, GUTTER - 14 - ((to - from) / ROW) * 9);
        return (
          <path
            key={`${edge.prerequisite_id}>${edge.dependent_id}`}
            d={`M${GUTTER - 4} ${from} C${bend} ${from}, ${bend} ${to}, ${GUTTER - 4} ${to}`}
            fill="none"
            stroke="#8a73ad"
            strokeWidth="1.6"
            markerEnd="url(#concept-arrow)"
          />
        );
      })}
    </svg>
  );
}

/** Mount with key={paperId}, so a new paper never shows the previous paper's map. */
export default function ConceptsPanel({ paperId }: { paperId: string }) {
  const [graph, setGraph] = useState<ConceptGraph | null>(null);
  const [status, setStatus] = useState<"loading" | "idle" | "building" | "saving">("loading");
  const [error, setError] = useState("");
  const [cancelled, setCancelled] = useState(false);
  const [selected, setSelected] = useState("");
  const buildController = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    loadSavedGraph(paperId, controller.signal)
      .then((saved) => {
        if (controller.signal.aborted) return;
        setGraph(saved);
        setStatus("idle");
      })
      .catch((reason) => {
        if (controller.signal.aborted) return;
        setError(reason instanceof Error ? reason.message : "Unable to load the concept map.");
        setStatus("idle");
      });
    return () => {
      controller.abort();
      buildController.current?.abort();
    };
  }, [paperId]);

  async function build() {
    const controller = new AbortController();
    buildController.current = controller;
    setStatus("building");
    setError("");
    setCancelled(false);
    try {
      const built = await buildGraph(paperId, controller.signal);
      if (controller.signal.aborted) return;
      setGraph(built);
      setSelected("");
      setStatus("saving");
      try {
        await saveGraph(built, controller.signal);
      } catch (reason) {
        const detail = reason instanceof Error ? reason.message : "Unknown error.";
        if (!controller.signal.aborted) setError(`The map was built but not saved. ${detail}`);
      }
    } catch (reason) {
      if (!controller.signal.aborted) {
        setError(reason instanceof Error ? reason.message : "Unable to build the concept map.");
      }
    } finally {
      if (!controller.signal.aborted) setStatus("idle");
    }
  }

  /** Stops waiting only: the API finishes the model call. See docs/api/concept-graph.md. */
  function cancelBuild() {
    buildController.current?.abort();
    setStatus("idle");
    setCancelled(true);
  }

  const concepts = graph ? inLearningOrder(graph) : [];
  const labels = new Map(concepts.map((concept) => [concept.concept_id, concept.label]));
  const current = concepts.find((concept) => concept.concept_id === selected);
  const needs = graph?.edges
    .filter((edge) => edge.dependent_id === selected)
    .map((edge) => labels.get(edge.prerequisite_id)) ?? [];

  return (
    <section className="fa-study-card">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Network size={19} className="text-[#665185]" aria-hidden="true" />
          <h3 className="fa-heading text-lg">Concepts</h3>
        </div>
        {graph && <span className="fa-study-count">{concepts.length}</span>}
      </div>

      <p className="fa-muted mt-2 text-xs leading-5">
        {graph
          ? "Learn from top to bottom. Each arrow goes from a concept to learn first to a concept that builds on it. Select a concept for details."
          : "Find the key concepts in this paper and what to learn first."}
      </p>

      {status === "loading" && (
        <p role="status" className="fa-muted mt-2 text-xs">Loading the concept map...</p>
      )}
      {error && <p role="alert" className="mt-2 text-sm text-red-800">{error}</p>}

      {graph && (
        <div className="relative mt-3" style={{ paddingLeft: graph.edges.length ? GUTTER : 0 }}>
          {graph.edges.length > 0 && <LinkArcs graph={graph} />}
          <ol aria-label="Concepts in learning order">
            {concepts.map((concept, index) => (
              <li key={concept.concept_id} className="flex items-center" style={{ height: ROW }}>
                <button
                  type="button"
                  aria-pressed={concept.concept_id === selected}
                  title={concept.label}
                  onClick={() =>
                    setSelected(concept.concept_id === selected ? "" : concept.concept_id)}
                  className={`w-full truncate rounded-lg border px-3 py-2 text-left text-sm focus-visible:outline-2 focus-visible:outline-[#665185] ${
                    concept.concept_id === selected
                      ? "border-[#665185] bg-[#e6dff0] text-[#51416b]"
                      : "border-[#d8cde8] bg-white/80 text-[#29445f] hover:bg-[#f3eef9]"
                  }`}
                >
                  {index + 1}. {concept.label}
                </button>
              </li>
            ))}
          </ol>
        </div>
      )}

      {graph && graph.edges.length === 0 && (
        <p className="fa-muted mt-2 text-xs">The model found no links between these concepts.</p>
      )}

      {current && (
        <div className="fa-study-note mt-3" aria-live="polite">
          <p className="text-sm font-semibold">{current.label}</p>
          <p className="mt-1 break-words text-sm leading-6">{current.explanation}</p>
          {current.explanation_origin === "additional_background" && (
            <p className="fa-muted mt-1 text-xs">Includes background knowledge beyond the paper.</p>
          )}
          <p className="mt-2 break-words text-xs leading-5">Why it matters: {current.relevance}</p>
          {needs.length > 0 && (
            <p className="mt-1 break-words text-xs leading-5">Learn first: {needs.join(", ")}</p>
          )}
          {current.evidence.map((item, index) => (
            <blockquote
              key={`${item.passage_id}-${index}`}
              className="mt-2 break-words border-t border-[#e3dccf] pt-2 text-xs leading-5"
            >
              &ldquo;{item.quote}&rdquo; <span className="fa-muted">Page {item.page}</span>
            </blockquote>
          ))}
        </div>
      )}

      {graph && (graph.warnings?.length ?? 0) > 0 && (
        <details className="fa-muted mt-3 text-xs leading-5">
          <summary className="cursor-pointer">Removed or changed by checks ({graph.warnings?.length})</summary>
          <ul className="mt-1 list-disc break-words pl-4">
            {graph.warnings?.map((warning) => <li key={warning}>{warning}</li>)}
          </ul>
        </details>
      )}

      {status !== "loading" && (
        <button
          type="button"
          disabled={status !== "idle"}
          onClick={() => void build()}
          className={`fa-button mt-3 w-full text-sm ${graph ? "fa-button-secondary" : "fa-button-primary"}`}
        >
          {status === "building" ? "Building..." : status === "saving" ? "Saving..." : graph ? "Build again" : "Build concept map"}
        </button>
      )}
      {status === "building" && (
        <>
          <button
            type="button"
            onClick={cancelBuild}
            className="fa-button fa-button-secondary mt-2 w-full text-sm"
          >
            Cancel
          </button>
          <p role="status" className="fa-muted mt-2 text-xs leading-5">
            The local model is reading the paper. This can take a minute or more. Keep this paper open.
          </p>
        </>
      )}
      {cancelled && (
        <p role="status" className="fa-muted mt-2 text-xs leading-5">
          Cancelled. Nothing was changed. The local model may still be finishing this
          request, so a new build can take longer to start.
        </p>
      )}
      {graph && status === "idle" && (
        <p className="fa-muted mt-2 text-xs">Building again replaces the saved map.</p>
      )}
    </section>
  );
}
