import { FONT_SIZE_BODY, requireTextDensity } from "./theme/tokens";

export type ElkPoint = { x: number; y: number };
export type ElkLabelBox = { x: number; y: number; width: number; height: number };

export type ElkLayoutNode = {
  id: string;
  label: string;
  kind?: string;
  tone?: "control" | "infra" | "workload";
  x: number;
  y: number;
  width: number;
  height: number;
};

export type ElkLayoutEdge = {
  id: string;
  from: string;
  to: string;
  label: string;
  points: ElkPoint[];
  label_pos?: ElkLabelBox;
};

export type PrecomputedElkLayout = {
  schema_version: number;
  engine: string;
  algorithm?: string;
  direction?: string;
  board?: { width: number; height: number };
  topology_sha256?: string;
  nodes: ElkLayoutNode[];
  edges: ElkLayoutEdge[];
};

const BOARD_WIDTH = 1600;
const BOARD_HEIGHT = 700;

function boxesOverlap(
  a: { x: number; y: number; width: number; height: number },
  b: { x: number; y: number; width: number; height: number },
  pad = 0,
): boolean {
  return (
    a.x < b.x + b.width + pad &&
    a.x + a.width + pad > b.x &&
    a.y < b.y + b.height + pad &&
    a.y + a.height + pad > b.y
  );
}

/**
 * Validate precomputed ELK graph layout against exact diagram identity,
 * 1600x700 board bounds, non-overlapping node boxes, and 36px phone density.
 */
export function validatePrecomputedElkLayout(
  artifact: PrecomputedElkLayout | undefined,
  expectedNodes: Array<{ id: string; label: string; tone?: string }>,
  expectedEdges: Array<{ from: string; to: string; label?: string }>,
): PrecomputedElkLayout | null {
  if (!artifact || typeof artifact !== "object") return null;
  if (artifact.schema_version !== 1 || artifact.engine !== "elkjs") return null;
  if (!Array.isArray(artifact.nodes) || !Array.isArray(artifact.edges)) return null;
  if (artifact.nodes.length !== expectedNodes.length || artifact.edges.length !== expectedEdges.length) {
    return null;
  }

  for (let i = 0; i < expectedNodes.length; i++) {
    const got = artifact.nodes[i];
    const exp = expectedNodes[i];
    if (
      !got ||
      got.id !== exp.id.trim() ||
      got.label !== exp.label.trim() ||
      ![got.x, got.y, got.width, got.height].every(Number.isFinite) ||
      got.width < 200 ||
      got.height < 100 ||
      got.x < 0 ||
      got.y < 0 ||
      got.x + got.width > BOARD_WIDTH ||
      got.y + got.height > BOARD_HEIGHT
    ) {
      return null;
    }
    try {
      requireTextDensity(got.label, got.width - 40, FONT_SIZE_BODY, 2);
    } catch {
      return null;
    }
    for (let j = i + 1; j < artifact.nodes.length; j++) {
      if (boxesOverlap(got, artifact.nodes[j])) return null;
    }
  }

  const labelBoxes: ElkLabelBox[] = [];
  for (let i = 0; i < expectedEdges.length; i++) {
    const got = artifact.edges[i];
    const exp = expectedEdges[i];
    if (
      !got ||
      got.from !== exp.from ||
      got.to !== exp.to ||
      String(got.label || "") !== String(exp.label || "") ||
      !Array.isArray(got.points) ||
      got.points.length < 2 ||
      got.points.some((p) => !p || !Number.isFinite(p.x) || !Number.isFinite(p.y))
    ) {
      return null;
    }
    const hasLabel = String(got.label || "").trim().length > 0;
    if (hasLabel && !got.label_pos) {
      return null;
    }
    if (got.label_pos !== undefined) {
      const lp = got.label_pos;
      if (
        !lp ||
        ![lp.x, lp.y, lp.width, lp.height].every(Number.isFinite) ||
        lp.width <= 0 ||
        lp.height <= 0 ||
        lp.x < 0 ||
        lp.y < 0 ||
        lp.x + lp.width > BOARD_WIDTH ||
        lp.y + lp.height > BOARD_HEIGHT ||
        artifact.nodes.some((n) => boxesOverlap(lp, n, 2)) ||
        labelBoxes.some((prev) => boxesOverlap(lp, prev, 2))
      ) {
        return null;
      }
      labelBoxes.push(lp);
    }
  }

  return artifact;
}
