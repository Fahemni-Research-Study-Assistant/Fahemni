"use client";

import { useEffect, useRef, useState } from "react";
import ConceptFlow from "./ConceptFlow";
import {
  buildGraph,
  inLearningOrder,
  loadSavedGraph,
  saveGraph,
  type ConceptGraph,
} from "../conceptsApi";

const ROW = 44;

/** Mount with key={paperId}, so a new paper never shows the previous paper's map. */
export default function ConceptsPanel({ paperId, visible = true }: { paperId: string; visible?: boolean }) {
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
      {graph && <p className="fa-muted text-xs">Each arrow points to what to learn next.</p>}

      {status === "loading" && (
        <p role="status" className="fa-muted mt-2 text-xs">Loading the concept map...</p>
      )}
      {error && <p role="alert" className="mt-2 text-sm text-red-800">{error}</p>}

{graph && (
  <div className="mt-3">
    {/* Drawn only when it can be seen: the map fits itself to the space it has. */}
    {visible && <ConceptFlow graph={graph} selected={selected} onSelect={setSelected} />}
    <div className="mt-3" />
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
          title={graph ? "Replaces the saved map" : undefined}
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
            This can take a minute or more. Keep this paper open.
          </p>
        </>
      )}
      {cancelled && (
        <p role="status" className="fa-muted mt-2 text-xs leading-5">
          Cancelled. Nothing was changed. The AI may still be finishing, so a new map can take longer.
        </p>
      )}
    </section>
  );
}
