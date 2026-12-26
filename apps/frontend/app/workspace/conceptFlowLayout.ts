
import type { ConceptGraph } from "./conceptsApi";

export function createFlowLayout(graph: ConceptGraph) {
  const byId = new Map(
    graph.concepts.map((concept) => [concept.concept_id, concept])
  );

  const orderedIds = [...new Set(graph.learning_order)]
    .filter((id) => byId.has(id));

  const nodes = orderedIds.map((id, index) => {
    const concept = byId.get(id)!;

    return {
      id,
      position: {
        x: 0,
        y: index * 110,
      },
      data: {
        label: `${index + 1}. ${concept.label}`,
      },
    };
  });

  const nodeIds = new Set(nodes.map((node) => node.id));
  const seen = new Set<string>();

  const edges = graph.edges.flatMap((edge) => {
    const source = edge.prerequisite_id;
    const target = edge.dependent_id;
    const id = JSON.stringify([source, target]);

    if (
      !nodeIds.has(source) ||
      !nodeIds.has(target) ||
      source === target ||
      seen.has(id)
    ) {
      return [];
    }

    seen.add(id);

    return [{ id, source, target }];
  });

  return { nodes, edges };
}
