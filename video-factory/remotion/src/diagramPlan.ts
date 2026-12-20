import { diagramCardFits, wrappedCardLines } from "./diagramText";
import { validatePrecomputedElkLayout, type PrecomputedElkLayout } from "./elkLayout";
import { FONT_SIZE_SECONDARY } from "./theme/tokens";
import { DIAGRAM_KIND_STYLES } from "./theme/videoThemes";

export type DiagramNode = {
  id: string;
  label: string;
  x: number;
  y: number;
  width: number;
  height: number;
  kind?: string;
  tone: "control" | "infra" | "workload";
};

export type DiagramEdge = {
  id: string;
  from: string;
  to: string;
  label: string;
  bend?: number;
  points?: Array<{ x: number; y: number }>;
  label_pos?: { x: number; y: number; width: number; height: number };
};

export type DiagramPlanInput = {
  text: string;
  section_title: string;
  diagram_nodes?: Array<{ id: string; label: string; kind?: string; tone?: "control" | "infra" | "workload" }>;
  diagram_edges?: Array<{ from: string; to: string; label?: string }>;
  diagram_layout?: PrecomputedElkLayout;
};

export const toTone = (value?: string, kind?: string, index = 0): "control" | "infra" | "workload" => {
  if (value === "control" || value === "infra" || value === "workload") {
    return value;
  }
  const palette = kind ? DIAGRAM_KIND_STYLES[kind.trim().toLowerCase()]?.palette : undefined;
  if (palette === "workload") return "workload";
  if (palette === "infra") return "infra";
  if (palette === "control" || palette === "amber") return "control";
  return (["control", "infra", "workload"] as const)[index % 3];
};

const detectFallbackChainOrder = (
  explicitNodes: Array<{ id: string }>,
  explicitEdges: Array<{ from: string; to: string }>,
): number[] | null => {
  const n = explicitNodes.length;
  if (n !== 4 && n !== 5) return null;
  if (explicitEdges.length !== n - 1 && explicitEdges.length !== n) return null;

  const indexById = new Map(explicitNodes.map((node, idx) => [node.id.trim(), idx]));
  const outMap: number[][] = Array.from({ length: n }, () => []);
  const inDeg = new Array<number>(n).fill(0);
  const edgeKeys = new Set<string>();

  for (const edge of explicitEdges) {
    const u = indexById.get(edge.from);
    const v = indexById.get(edge.to);
    if (u === undefined || v === undefined || u === v) return null;
    const key = `${u}->${v}`;
    if (edgeKeys.has(key)) return null;
    edgeKeys.add(key);
    outMap[u].push(v);
    inDeg[v] += 1;
  }
  if (outMap.some((outs) => outs.length > 1) || inDeg.some((deg) => deg > 1)) {
    return null;
  }
  const roots = inDeg.map((deg, idx) => (deg === 0 ? idx : -1)).filter((idx) => idx >= 0);
  if (explicitEdges.length === n - 1 && roots.length !== 1) return null;
  if (explicitEdges.length === n && roots.length !== 0) return null;

  const order: number[] = [];
  const visited = new Set<number>();
  let cur: number | undefined = roots.length === 1 ? roots[0] : 0;
  while (cur !== undefined && !visited.has(cur)) {
    visited.add(cur);
    order.push(cur);
    cur = outMap[cur][0];
  }
  if (order.length !== n) return null;
  if (explicitEdges.length === n && outMap[order[n - 1]][0] !== order[0]) return null;
  return order;
};

const minCardWidthForLabel = (label: string, floorWidth: number): number => {
  const trimmed = label.trim();
  const floor = Math.max(224, floorWidth);
  if (!trimmed) return floor;
  for (let w = floor; w <= 460; w += 8) {
    if (wrappedCardLines(trimmed, w) <= 2) {
      return w;
    }
  }
  return 460;
};

const withoutReturnEdges = (
  nodes: Array<{ id: string }>,
  edges: Array<{ from: string; to: string }>,
): Array<{ from: string; to: string }> => {
  const open = new Set<string>();
  const done = new Set<string>();
  const kept: Array<{ from: string; to: string }> = [];
  const visit = (id: string) => {
    if (open.has(id) || done.has(id)) return;
    open.add(id);
    for (const edge of edges) {
      if (edge.from !== id || open.has(edge.to)) continue;
      kept.push(edge);
      visit(edge.to);
    }
    open.delete(id);
    done.add(id);
  };
  const ids = nodes.map((n) => n.id.trim());
  ids.filter((id) => !edges.some((e) => e.to === id)).forEach(visit);
  ids.forEach(visit);
  return kept;
};

const computeLayeredSlots = (
  explicitNodes: Array<{ id: string; label?: string }>,
  explicitEdges: Array<{ from: string; to: string }>,
): Array<{ x: number; y: number; width: number; height: number }> => {
  const serpentineOrder = detectFallbackChainOrder(explicitNodes, explicitEdges);
  if (serpentineOrder) {
    const slots: Array<{ x: number; y: number; width: number; height: number }> = new Array(explicitNodes.length);
    if (serpentineOrder.length === 4) {
      const coords = [
        { x: 110, y: 64, width: 420, height: 172 },
        { x: 1070, y: 64, width: 420, height: 172 },
        { x: 1070, y: 432, width: 420, height: 172 },
        { x: 110, y: 432, width: 420, height: 172 },
      ];
      serpentineOrder.forEach((nodeIdx, pos) => {
        slots[nodeIdx] = coords[pos];
      });
      return slots;
    }
    const coords5 = [
      { x: 52, y: 64, width: 328, height: 172 },
      { x: 636, y: 64, width: 328, height: 172 },
      { x: 1220, y: 64, width: 328, height: 172 },
      { x: 1220, y: 432, width: 328, height: 172 },
      { x: 52, y: 432, width: 328, height: 172 },
    ];
    serpentineOrder.forEach((nodeIdx, pos) => {
      slots[nodeIdx] = coords5[pos];
    });
    return slots;
  }

  const indexById = new Map(explicitNodes.map((n, i) => [n.id.trim(), i]));
  const count = explicitNodes.length;
  const colOf = new Array<number>(count).fill(0);
  // Longest-path layering on acyclic steps avoids left-pointing zigzags.
  // Reply arrows are skipped. Counting them would push the same cards right on every pass.
  const forward = withoutReturnEdges(explicitNodes, explicitEdges);
  for (let pass = 0; pass < count - 1; pass++) {
    let changed = false;
    for (const edge of forward) {
      const u = indexById.get(edge.from);
      const v = indexById.get(edge.to);
      if (u !== undefined && v !== undefined && u !== v && colOf[v] <= colOf[u] && colOf[u] + 1 < count) {
        colOf[v] = colOf[u] + 1;
        changed = true;
      }
    }
    if (!changed) break;
  }
  const maxCol = Math.max(0, ...colOf);
  const numCols = maxCol + 1;
  const cols: number[][] = Array.from({ length: numCols }, () => []);
  colOf.forEach((c, idx) => cols[c].push(idx));

  const boardW = 1600;
  const boardH = 700;
  const marginX = 32;
  const marginY = 36;
  const baseFloor = numCols <= 3 ? 296 : 232;
  const colMinW = cols.map((nodeIndices) =>
    Math.max(baseFloor, ...nodeIndices.map((idx) => minCardWidthForLabel(String(explicitNodes[idx]?.label || ""), baseFloor))),
  );
  const minGapX = numCols <= 2 ? 260 : numCols === 3 ? 180 : 168;
  const minSingleRowW = colMinW.reduce((sum, w) => sum + w, 0) + (numCols - 1) * minGapX;

  if (numCols >= 4 && minSingleRowW > boardW - 2 * marginX) {
    // Fold dense 4+ column DAGs into 2 vertical bands so inter-column gaps stay wide enough for edge pills.
    const topCount = Math.ceil(numCols / 2);
    const botCount = numCols - topCount;
    const bandCols = Math.max(topCount, botCount);
    const gapX = bandCols <= 2 ? 360 : 220;
    const nodeW = Math.min(440, Math.max(280, Math.floor((boardW - 2 * marginX - gapX * (bandCols - 1)) / bandCols)));
    const slots: Array<{ x: number; y: number; width: number; height: number }> = new Array(count);

    const placeBand = (bandIndices: number[], yStart: number, bandHeight: number, reverseX: boolean) => {
      const len = bandIndices.length;
      const totalW = len * nodeW + Math.max(0, len - 1) * gapX;
      const startX = Math.round((boardW - totalW) / 2);
      bandIndices.forEach((colIdx, pos) => {
        const visualPos = reverseX ? len - 1 - pos : pos;
        const nodeIndices = cols[colIdx];
        const rows = nodeIndices.length;
        const nodeH = rows >= 2 ? 156 : 168; // 156 is the least that holds a two-line name.
        const gapY = 12;
        const colH = rows * nodeH + Math.max(0, rows - 1) * gapY;
        const baseY = yStart + Math.max(0, Math.round((bandHeight - colH) / 2));
        nodeIndices.forEach((nIdx, rIdx) => {
          slots[nIdx] = {
            x: startX + visualPos * (nodeW + gapX),
            y: baseY + rIdx * (nodeH + gapY),
            width: Math.max(nodeW, colMinW[colIdx]),
            height: nodeH,
          };
        });
      });
    };

    const topIndices = Array.from({ length: topCount }, (_, i) => i);
    const botIndices = Array.from({ length: botCount }, (_, i) => topCount + i);
    placeBand(topIndices, 16, 324, false);
    placeBand(botIndices, 360, 324, true);
    return slots;
  }

  const slack = Math.max(0, boardW - 2 * marginX - minSingleRowW);
  const gapX = numCols > 1 ? minGapX + Math.floor((slack * 0.55) / (numCols - 1)) : 0;
  const extraWPerCol = Math.floor((slack * 0.45) / numCols);
  const colWidths = colMinW.map((w) => Math.min(460, w + extraWPerCol));
  const totalUsedW = colWidths.reduce((sum, w) => sum + w, 0) + Math.max(0, numCols - 1) * gapX;
  const startX = Math.round((boardW - totalUsedW) / 2);

  const slots: Array<{ x: number; y: number; width: number; height: number }> = new Array(count);
  let curX = startX;
  cols.forEach((nodeIndices, cIdx) => {
    const nodeW = colWidths[cIdx];
    const rows = nodeIndices.length;
    const nodeH = rows >= 3 ? 156 : 172;
    const gapY = rows >= 3 ? 48 : 72;
    const totalColH = rows * nodeH + (rows - 1) * gapY;
    const startY = Math.max(marginY, Math.round((boardH - totalColH) / 2));
    nodeIndices.forEach((nIdx, rIdx) => {
      slots[nIdx] = {
        x: curX,
        y: startY + rIdx * (nodeH + gapY),
        width: nodeW,
        height: nodeH,
      };
    });
    curX += nodeW + gapX;
  });
  return slots;
};

export const buildDiagramPlan = (section: DiagramPlanInput): { nodes: DiagramNode[]; edges: DiagramEdge[] } => {
  if ((section.diagram_nodes?.length ?? 0) > 5) return { nodes: [], edges: [] };
  const explicitNodes = (section.diagram_nodes || [])
    .filter((node) => node && typeof node.label === "string" && node.label.trim().length > 0)
    .slice(0, 5);

  const placeholder = /^(?:(?:node|service|component|box|step|item|system|module|layer|stage|element|entity)\s*(?:[a-z]|\d+)|placeholder|tbd|todo|unknown|n\/a|monitoring\s+hub|hub|generic\s+\w+|key detail|practical outcome)$/i;
  if (explicitNodes.length < 2 || explicitNodes.some(n => typeof n.id !== "string" || !n.id || n.id !== n.id.trim() || placeholder.test(n.label.trim())) ||
      new Set(explicitNodes.map(n => n.id)).size !== explicitNodes.length ||
      /learning path|study guide|career roadmap|curriculum/i.test(`${section.section_title} ${section.text}`)) return { nodes: [], edges: [] };

  const nodeIdSet = new Set(explicitNodes.map((n) => n.id.trim()));
  const explicitEdges = (section.diagram_edges || [])
    .filter((edge) => edge && nodeIdSet.has(edge.from) && nodeIdSet.has(edge.to))
    .slice(0, 14)
    .map((edge, i) => ({
      id: `edge_${i + 1}`,
      from: edge.from,
      to: edge.to,
      label: edge.label || "",
      bend: i % 2 === 0 ? 18 : -14,
    }));

  if (!explicitEdges.length || explicitEdges.length !== (section.diagram_edges || []).length) return { nodes: [], edges: [] };
  const elkValid = validatePrecomputedElkLayout(section.diagram_layout, explicitNodes, explicitEdges);
  if (elkValid) {
    const kindById = new Map(explicitNodes.map((n) => [n.id.trim(), n.kind]));
    return {
      nodes: elkValid.nodes.map((n, i) => {
        const kind = n.kind ?? kindById.get(n.id);
        return {
          id: n.id,
          label: n.label,
          x: n.x,
          y: n.y,
          width: n.width,
          height: n.height,
          ...(kind ? { kind } : {}),
          tone: toTone(n.tone, kind, i),
        };
      }),
      edges: elkValid.edges.map((e, i) => ({
        id: e.id || `edge_${i + 1}`,
        from: e.from,
        to: e.to,
        label: e.label || "",
        points: e.points,
        label_pos: e.label_pos,
      })),
    };
  }
  const slots = computeLayeredSlots(explicitNodes, explicitEdges);
  const nodes: DiagramNode[] = explicitNodes.map((node, i) => ({
    id: node.id.trim(),
    label: node.label.trim(),
    x: slots[i].x,
    y: slots[i].y,
    width: slots[i].width,
    height: slots[i].height,
    ...(node.kind ? { kind: node.kind } : {}),
    tone: toTone(node.tone, node.kind, i),
  }));
  if (!nodes.every((node) => diagramCardFits(node.label, node.width, node.height))) {
    throw new Error("Text exceeds the phone-reading density budget; refit content, do not shrink type");
  }
  return { nodes, edges: explicitEdges };
};

export const DIAGRAM_CORNER_TICKS = [
  "M 18 38 L 18 18 L 38 18",
  "M 1562 18 L 1582 18 L 1582 38",
  "M 18 662 L 18 682 L 38 682",
  "M 1562 682 L 1582 682 L 1582 662",
] as const;

export const estimatePillTextWidthPx = (text: string): number => {
  let width = 0;
  for (const ch of text) {
    let factor = 0.62;
    if ("ilI.,:;|!'` ".includes(ch)) factor = 0.38;
    else if ("mwMW@%".includes(ch)) factor = 0.9;
    else if (ch >= "A" && ch <= "Z") factor = 0.72;
    else if ((ch.codePointAt(0) ?? 0) > 0x2fff) factor = 1.05;
    width += factor * FONT_SIZE_SECONDARY;
  }
  return width;
};

export const diagramBoxesOverlap = (
  a: { x: number; y: number; width: number; height: number },
  b: { x: number; y: number; width: number; height: number },
  pad = 0,
): boolean => (
  a.x < b.x + b.width + pad &&
  a.x + a.width + pad > b.x &&
  a.y < b.y + b.height + pad &&
  a.y + a.height + pad > b.y
);

export const resolveNonOverlappingPillRect = (
  anchors: Array<{ x: number; y: number }>,
  width: number,
  height: number,
  nodes: DiagramNode[],
  placed: Array<{ x: number; y: number; width: number; height: number }>,
): { x: number; y: number; width: number; height: number } => {
  const clampRect = (cx: number, cy: number) => ({
    x: Math.max(12, Math.min(1600 - 12 - width, Math.round(cx - width / 2))),
    y: Math.max(12, Math.min(700 - 12 - height, Math.round(cy - height / 2))),
    width,
    height,
  });
  const offsets: Array<[number, number]> = [
    [0, 0],
    [0, -34],
    [0, 34],
    [0, -66],
    [0, 66],
    [0, -98],
    [0, 98],
    [-32, 0],
    [32, 0],
    [-32, -48],
    [32, -48],
    [-32, 48],
    [32, 48],
    [0, -132],
    [0, 132],
  ];
  let bestRect = clampRect(anchors[0].x, anchors[0].y);
  let bestPenalty = Infinity;
  for (const anchor of anchors) {
    for (const [dx, dy] of offsets) {
      const cand = clampRect(anchor.x + dx, anchor.y + dy);
      const nodeHit = nodes.some((n) => diagramBoxesOverlap(cand, n, 6));
      const labelHit = placed.some((p) => diagramBoxesOverlap(cand, p, 6));
      if (!nodeHit && !labelHit) {
        return cand;
      }
      const penalty =
        nodes.reduce((acc, n) => acc + (diagramBoxesOverlap(cand, n, 6) ? 10 : 0), 0) +
        placed.reduce((acc, p) => acc + (diagramBoxesOverlap(cand, p, 6) ? 5 : 0), 0);
      if (penalty < bestPenalty) {
        bestPenalty = penalty;
        bestRect = cand;
      }
    }
  }
  return bestRect;
};

export const splitEdgePillLines = (label: string, maxWidthPx: number, forceTwoLines: boolean): string[] => {
  const trimmed = label.trim().replace(/\s+/g, " ");
  if (!trimmed) return [];
  const words = trimmed.split(/\s+/).filter(Boolean);
  if (words.length >= 2 && (forceTwoLines || estimatePillTextWidthPx(trimmed) + 32 > maxWidthPx)) {
    let bestSplit = 1;
    let bestScore = Infinity;
    for (let i = 1; i < words.length; i++) {
      const l1 = words.slice(0, i).join(" ");
      const l2 = words.slice(i).join(" ");
      const score = Math.max(estimatePillTextWidthPx(l1), estimatePillTextWidthPx(l2));
      if (score < bestScore) {
        bestScore = score;
        bestSplit = i;
      }
    }
    return [words.slice(0, bestSplit).join(" "), words.slice(bestSplit).join(" ")];
  }
  return [trimmed];
};

export const trimPathEnd = (pts: Array<{ x: number; y: number }>, trimPx = 4): Array<{ x: number; y: number }> => {
  if (pts.length < 2) return pts;
  const prev = pts[pts.length - 2];
  const last = pts[pts.length - 1];
  const dx = last.x - prev.x;
  const dy = last.y - prev.y;
  const dist = Math.hypot(dx, dy);
  if (dist <= trimPx + 4) return pts;
  return [
    ...pts.slice(0, -1),
    { x: last.x - (dx / dist) * trimPx, y: last.y - (dy / dist) * trimPx },
  ];
};
