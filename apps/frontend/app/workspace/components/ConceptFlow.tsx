
"use client";

import { useMemo } from "react";
import {
  ReactFlow,
  Background,
  Controls,
  MarkerType,
  Position,
  type Node,
  type Edge,
} from "@xyflow/react";

import type { ConceptGraph } from "../conceptsApi";
import { createFlowLayout } from "../conceptFlowLayout";

type Props = {
  graph: ConceptGraph;
  selected: string;
  onSelect: (id: string) => void;
};

export default function ConceptFlow({
  graph,
  selected,
  onSelect,
}: Props) {
  const layout = useMemo(
    () => createFlowLayout(graph),
    [graph]
  );

  const nodes: Node[] = layout.nodes.map((node) => ({
    ...node,
    selected: node.id === selected,
    sourcePosition: Position.Bottom,
    targetPosition: Position.Top,
    draggable: false,
    connectable: false,
    style: {
      width: 200,
      padding: 12,
      borderRadius: 10,
      border:
        node.id === selected
          ? "2px solid #665185"
          : "1px solid #c9b9dc",
      background:
        node.id === selected ? "#e6dff0" : "#fffdf8",
      color: "#29445f",
      fontSize: 16,
      fontWeight: 600,
      overflowWrap: "anywhere",
    },
  }));

  const edges: Edge[] = layout.edges.map((edge) => ({
    ...edge,
    type: "smoothstep",
    selectable: false,
    style: {
      stroke: "#8a73ad",
      strokeWidth: 1.8,
    },
    markerEnd: {
      type: MarkerType.ArrowClosed,
      color: "#8a73ad",
    },
  }));

  if (nodes.length === 0) {
    return null;
  }

  return (
    <div
      aria-label="Interactive concept map"
      className="fa-concept-flow mt-3 overflow-hidden rounded-xl border border-[#d8cde8]"
      style={{
        width: "100%",
        height: "clamp(320px, 52dvh, 560px)",
        background: "#f8f5ef",
      }}
    >
<ReactFlow
  style={{ backgroundColor: "#f8f5ef" }}
  nodes={nodes}
  edges={edges}
        onNodeClick={(_, node) => onSelect(node.id)}
        onPaneClick={() => onSelect("")}
        nodesDraggable={false}
        nodesConnectable={false}
        edgesReconnectable={false}
        deleteKeyCode={null}
        fitView
        fitViewOptions={{
          // Start at the first concepts; the whole map is often too small to read.
          nodes: graph.learning_order.slice(0, 4).map((id) => ({ id })),
          padding: 0.15,
          minZoom: 0.85,
          maxZoom: 1,
        }}
        minZoom={0.1}
        maxZoom={2}
        panOnDrag
        zoomOnScroll={false}
        zoomOnPinch
      >
        <Background color="#d8d0c5" gap={18} />
        <Controls showInteractive={false} />
      </ReactFlow>
    </div>
  );
}
