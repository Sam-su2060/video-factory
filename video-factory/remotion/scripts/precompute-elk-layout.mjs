#!/usr/bin/env node
/**
 * Precompute real ELK.js layered graph layouts (plus 2-row S-Flow serpentine
 * layouts for 4-5 node linear chains/cycles) once per job before Remotion
 * renders. Enforces phone-reading typography bounds (36px/28px) and strict 2D
 * geometric clearance checks so cards and edge labels never collide.
 */
import crypto from "node:crypto";
import fs from "node:fs";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const ELK = require("elkjs");

const BOARD_WIDTH = 1600;
const BOARD_HEIGHT = 700;
const BOARD_MARGIN = 12;
const FONT_SIZE_BODY = 36;
const FONT_SIZE_SECONDARY = 28;
const MIN_NODE_WIDTH = 244;
const MAX_NODE_WIDTH = 460;
const NODE_PADDING_X = 44; // Real padding is 40. The rest absorbs browser rounding.
const MIN_NODE_GAP = 24;
const MIN_LABEL_CLEARANCE = 8;
const MAX_EDGE_LABEL_CHARS = 36;
const MAX_EDGE_PILL_WIDTH = 280;
const ALLOWED_TONES = new Set(["control", "infra", "workload"]);
const DEFAULT_TONE_CYCLE = ["control", "infra", "workload"];
const KIND_TO_TONE = {
  gateway: "control",
  decision: "control",
  control: "control",
  security: "control",
  monitor: "control",
  user: "control",
  client: "control",
  actor: "control",
  team: "control",
  service: "infra",
  api: "infra",
  app: "infra",
  model: "infra",
  queue: "infra",
  broker: "infra",
  stream: "infra",
  scheduler: "infra",
  cloud: "infra",
  external: "infra",
  saas: "infra",
  internet: "infra",
  database: "workload",
  storage: "workload",
  cache: "workload",
};
const PLACEHOLDER_RE = /^(?:(?:node|service|component|box|step|item|system|module|layer|stage|element|entity)\s*(?:[a-z]|\d+)|placeholder|tbd|todo|unknown|n\/a|monitoring\s+hub|hub|generic\s+\w+|key detail|practical outcome)$/i;

function glyphAdvanceFactor(ch) {
  if ("ilI.,:;|!'` ".includes(ch)) return 0.38;
  if ("mwMW@%".includes(ch)) return 0.9;
  if (ch >= "A" && ch <= "Z") return 0.72;
  if (ch.codePointAt(0) > 0x2fff) return 1.05;
  return 0.62;
}

function estimateTextWidthPx(text, fontSize = FONT_SIZE_SECONDARY) {
  let width = 0;
  for (const ch of String(text || "")) {
    width += glyphAdvanceFactor(ch) * fontSize;
  }
  return width;
}

// Same rule and widths as src/diagramText.ts, which rejects cards that break it.
// A single word wider than the card does not fit, because the browser never splits it.
const CARD_GLYPH_WIDTHS = require("../src/fonts/dm-sans-bold-widths.json");

function cardWordWidth(word) {
  let width = 0;
  for (const ch of word) width += (CARD_GLYPH_WIDTHS[ch] ?? 1.05) * FONT_SIZE_BODY;
  return width;
}

function wrappedCardLines(label, cardWidth) {
  const inner = cardWidth - NODE_PADDING_X;
  const space = cardWordWidth(" ");
  let lines = 1;
  let used = 0;
  for (const word of String(label).trim().split(/\s+/)) {
    // The browser may also break after a hyphen.
    word.split(/(?<=-)/).forEach((part, index) => {
      const gap = used && index === 0 ? space : 0;
      const width = cardWordWidth(part);
      if (width > inner) lines = Infinity;
      if (used && used + gap + width > inner) {
        lines += 1;
        used = width;
      } else {
        used += gap + width;
      }
    });
  }
  return lines;
}

function resolveSemanticTone(node, index) {
  const rawTone = typeof node?.tone === "string" ? node.tone.trim().toLowerCase() : "";
  if (ALLOWED_TONES.has(rawTone)) {
    return rawTone;
  }
  const rawKind = typeof node?.kind === "string" ? node.kind.trim().toLowerCase() : "";
  if (rawKind && KIND_TO_TONE[rawKind]) {
    return KIND_TO_TONE[rawKind];
  }
  return DEFAULT_TONE_CYCLE[index % DEFAULT_TONE_CYCLE.length];
}

function measureNodeBox(label, minWidth = MIN_NODE_WIDTH, compactHeight = false, maxWidth = MAX_NODE_WIDTH) {
  const trimmed = String(label || "").trim();
  const floorWidth = Math.max(MIN_NODE_WIDTH, minWidth);
  const effectiveMaxW = Math.max(floorWidth, Math.min(MAX_NODE_WIDTH, maxWidth));
  for (let w = floorWidth; w <= effectiveMaxW; w += 8) {
    const lines = wrappedCardLines(trimmed, w);
    if (lines <= 2) {
      const height = compactHeight ? (lines > 1 ? 156 : 140) : (lines > 1 ? 184 : 164);
      return { width: w, height };
    }
  }
  for (let w = floorWidth; w <= effectiveMaxW; w += 8) {
    const lines = wrappedCardLines(trimmed, w);
    if (lines <= 3) {
      return { width: w, height: compactHeight ? 196 : 216 };
    }
  }
  throw new Error(`elk_overdense_node_label:${trimmed.slice(0, 40)}`);
}

function splitBalancedTwoLines(text) {
  const words = text.split(/\s+/).filter(Boolean);
  if (words.length < 2) return null;
  let best = null;
  let bestMaxW = Infinity;
  for (let splitAt = 1; splitAt < words.length; splitAt++) {
    const line1 = words.slice(0, splitAt).join(" ");
    const line2 = words.slice(splitAt).join(" ");
    const maxW = Math.max(estimateTextWidthPx(line1, FONT_SIZE_SECONDARY), estimateTextWidthPx(line2, FONT_SIZE_SECONDARY));
    if (maxW < bestMaxW) {
      bestMaxW = maxW;
      best = { lines: [line1, line2], maxWidthPx: maxW };
    }
  }
  return best;
}

function measureEdgeLabel(label, { allowTwoLine = false, forceTwoLine = false, maxPillWidth = MAX_EDGE_PILL_WIDTH } = {}) {
  const trimmed = String(label || "").trim().replace(/\s+/g, " ");
  if (!trimmed) return null;
  if (trimmed.length > MAX_EDGE_LABEL_CHARS) {
    throw new Error(`elk_overdense_edge_label:${trimmed.slice(0, 40)}`);
  }
  const singleWidth = Math.max(84, Math.ceil(estimateTextWidthPx(trimmed, FONT_SIZE_SECONDARY) + 28));
  if (forceTwoLine) {
    const split = splitBalancedTwoLines(trimmed);
    if (split) {
      const twoLineWidth = Math.max(88, Math.ceil(split.maxWidthPx + 28));
      if (twoLineWidth <= MAX_EDGE_PILL_WIDTH && twoLineWidth < singleWidth) {
        return {
          text: trimmed,
          width: twoLineWidth,
          height: 74,
        };
      }
    }
  }
  if (singleWidth <= maxPillWidth) {
    return {
      text: trimmed,
      width: singleWidth,
      height: 46,
    };
  }
  if (!allowTwoLine) {
    throw new Error(`elk_overdense_edge_label:${trimmed.slice(0, 40)}`);
  }
  const split = splitBalancedTwoLines(trimmed);
  if (!split) {
    throw new Error(`elk_overdense_edge_label:${trimmed.slice(0, 40)}`);
  }
  const twoLineWidth = Math.max(88, Math.ceil(split.maxWidthPx + 28));
  if (twoLineWidth > MAX_EDGE_PILL_WIDTH) {
    throw new Error(`elk_overdense_edge_label:${trimmed.slice(0, 40)}`);
  }
  return {
    text: trimmed,
    width: twoLineWidth,
    height: 74,
  };
}

function boxesOverlap(a, b, pad = 0) {
  return (
    a.x < b.x + b.width + pad &&
    a.x + a.width + pad > b.x &&
    a.y < b.y + b.height + pad &&
    a.y + a.height + pad > b.y
  );
}

function segmentIntersectsRect(p1, p2, rect) {
  const minX = Math.min(p1.x, p2.x);
  const maxX = Math.max(p1.x, p2.x);
  const minY = Math.min(p1.y, p2.y);
  const maxY = Math.max(p1.y, p2.y);
  const rx1 = rect.x + 2;
  const ry1 = rect.y + 2;
  const rx2 = rect.x + rect.width - 2;
  const ry2 = rect.y + rect.height - 2;
  if (maxX <= rx1 || minX >= rx2 || maxY <= ry1 || minY >= ry2) return false;
  if (Math.abs(p1.x - p2.x) < 1e-6) return p1.x > rx1 && p1.x < rx2 && maxY > ry1 && minY < ry2;
  if (Math.abs(p1.y - p2.y) < 1e-6) return p1.y > ry1 && p1.y < ry2 && maxX > rx1 && minX < ry2;
  return true;
}

function verifyLayoutGeometry(nodes, edges) {
  for (let i = 0; i < nodes.length; i++) {
    const n = nodes[i];
    if (
      n.x < BOARD_MARGIN ||
      n.y < BOARD_MARGIN ||
      n.x + n.width > BOARD_WIDTH - BOARD_MARGIN ||
      n.y + n.height > BOARD_HEIGHT - BOARD_MARGIN
    ) {
      throw new Error("elk_node_out_of_bounds");
    }
    for (let j = i + 1; j < nodes.length; j++) {
      if (boxesOverlap(n, nodes[j], MIN_NODE_GAP - 0.5)) {
        throw new Error("elk_node_collision");
      }
    }
  }

  const labelBoxes = [];
  for (const edge of edges) {
    for (let sIdx = 0; sIdx < edge.points.length - 1; sIdx++) {
      for (const n of nodes) {
        if (n.id === edge.from || n.id === edge.to) continue;
        if (segmentIntersectsRect(edge.points[sIdx], edge.points[sIdx + 1], n)) {
          throw new Error(`elk_non_incident_edge_node_crossing:${edge.id}:${n.id}`);
        }
      }
    }
    if (String(edge.label || "").trim() && !edge.label_pos) {
      throw new Error(`elk_missing_edge_label_pos:${edge.id}`);
    }
    if (edge.label_pos) {
      const lp = edge.label_pos;
      if (
        lp.x < BOARD_MARGIN ||
        lp.y < BOARD_MARGIN ||
        lp.x + lp.width > BOARD_WIDTH - BOARD_MARGIN ||
        lp.y + lp.height > BOARD_HEIGHT - BOARD_MARGIN
      ) {
        throw new Error(`elk_edge_label_out_of_bounds:${edge.id}`);
      }
      for (const n of nodes) {
        if (boxesOverlap(lp, n, MIN_LABEL_CLEARANCE)) {
          throw new Error(`elk_edge_label_node_collision:${edge.id}:${n.id}`);
        }
      }
      for (const prevLbl of labelBoxes) {
        if (boxesOverlap(lp, prevLbl, MIN_LABEL_CLEARANCE)) {
          throw new Error(`elk_edge_label_overlap:${edge.id}`);
        }
      }
      labelBoxes.push(lp);
    }
  }
}

function detectLinearChainOrder(parsedNodes, rawEdges) {
  const n = parsedNodes.length;
  if (n !== 4 && n !== 5) return null;
  if (rawEdges.length !== n - 1 && rawEdges.length !== n) return null;

  const outMap = new Map(parsedNodes.map((node) => [node.id, []]));
  const inDeg = new Map(parsedNodes.map((node) => [node.id, 0]));
  const edgeKeys = new Set();

  for (const edge of rawEdges) {
    const from = String(edge?.from || "");
    const to = String(edge?.to || "");
    const key = `${from}->${to}`;
    if (edgeKeys.has(key)) return null;
    edgeKeys.add(key);
    outMap.get(from).push(to);
    inDeg.set(to, (inDeg.get(to) || 0) + 1);
  }

  for (const node of parsedNodes) {
    if (outMap.get(node.id).length > 1 || (inDeg.get(node.id) || 0) > 1) {
      return null;
    }
  }

  const roots = parsedNodes.filter((node) => (inDeg.get(node.id) || 0) === 0);
  if (rawEdges.length === n - 1 && roots.length !== 1) return null;
  if (rawEdges.length === n && roots.length !== 0) return null;

  const startId = roots.length === 1 ? roots[0].id : parsedNodes[0].id;
  const order = [];
  const visited = new Set();
  let cur = startId;
  while (cur && !visited.has(cur)) {
    visited.add(cur);
    order.push(cur);
    const nexts = outMap.get(cur) || [];
    cur = nexts[0] || "";
  }
  if (order.length !== n) return null;
  // For cyclic N-edge graphs, the final edge must return to the start node.
  if (rawEdges.length === n) {
    const tailNext = (outMap.get(order[n - 1]) || [])[0];
    if (tailNext !== order[0]) return null;
  }
  return order;
}

function tryBuildSerpentineChainLayout(parsedNodes, rawEdges, topologyDigest) {
  const order = detectLinearChainOrder(parsedNodes, rawEdges);
  if (!order) return null;

  const nodeById = new Map(parsedNodes.map((n) => [n.id, n]));
  const slotById = new Map();
  const n = order.length;

  if (n === 4) {
    const boxes = order.map((id) => measureNodeBox(nodeById.get(id).label, 420, false));
    const colLeftW = Math.min(MAX_NODE_WIDTH, Math.max(420, boxes[0].width, boxes[3].width));
    const colRightW = Math.min(MAX_NODE_WIDTH, Math.max(420, boxes[1].width, boxes[2].width));
    const colLeftX = 110;
    const colRightX = 1490 - colRightW;
    const h0 = Math.max(boxes[0].height, boxes[1].height);
    const h1 = Math.max(boxes[2].height, boxes[3].height);
    const row0Y = 64;
    const row1Y = 432;
    slotById.set(order[0], { x: colLeftX, y: row0Y, width: colLeftW, height: h0 });
    slotById.set(order[1], { x: colRightX, y: row0Y, width: colRightW, height: h0 });
    slotById.set(order[2], { x: colRightX, y: row1Y, width: colRightW, height: h1 });
    slotById.set(order[3], { x: colLeftX, y: row1Y, width: colLeftW, height: h1 });
  } else {
    const boxes = order.map((id) => measureNodeBox(nodeById.get(id).label, 320, false));
    const col0W = Math.max(320, boxes[0].width, boxes[4].width);
    const col1W = Math.max(320, boxes[1].width);
    const col2W = Math.max(320, boxes[2].width, boxes[3].width);
    if (col0W > 368 || col1W > 368 || col2W > 368) {
      return null;
    }
    const row0H = Math.max(boxes[0].height, boxes[1].height, boxes[2].height);
    const row1H = Math.max(boxes[3].height, boxes[4].height);
    const col0X = 52;
    const col2X = 1548 - col2W;
    const col1X = Math.round((col0X + col0W + col2X - col1W) / 2);
    const row0Y = 64;
    const row1Y = 432;
    slotById.set(order[0], { x: col0X, y: row0Y, width: col0W, height: row0H });
    slotById.set(order[1], { x: col1X, y: row0Y, width: col1W, height: row0H });
    slotById.set(order[2], { x: col2X, y: row0Y, width: col2W, height: row0H });
    slotById.set(order[3], { x: col2X, y: row1Y, width: col2W, height: row1H });
    slotById.set(order[4], { x: col0X, y: row1Y, width: col0W, height: row1H });
  }

  // Always preserve exact original input node ordering for validator parity.
  const nodes = parsedNodes.map((node) => {
    const s = slotById.get(node.id);
    return {
      id: node.id,
      label: node.label,
      ...(node.kind ? { kind: node.kind } : {}),
      tone: node.tone,
      x: s.x,
      y: s.y,
      width: s.width,
      height: s.height,
    };
  });

  const laidById = new Map(nodes.map((node) => [node.id, node]));
  const rankById = new Map(order.map((id, idx) => [id, idx]));

  const edges = rawEdges.map((rawEdge, idx) => {
    const fromId = String(rawEdge?.from || "");
    const toId = String(rawEdge?.to || "");
    const a = laidById.get(fromId);
    const b = laidById.get(toId);
    const rA = rankById.get(fromId);
    const rB = rankById.get(toId);

    let pStart;
    let pEnd;
    let maxPillW = MAX_EDGE_PILL_WIDTH;

    if (rA + 1 === rB && Math.abs(a.y - b.y) < 12) {
      if (a.x < b.x) {
        pStart = { x: a.x + a.width, y: Math.round(a.y + a.height / 2) };
        pEnd = { x: b.x, y: Math.round(b.y + b.height / 2) };
        maxPillW = Math.min(MAX_EDGE_PILL_WIDTH, Math.max(88, pEnd.x - pStart.x - 24));
      } else {
        pStart = { x: a.x, y: Math.round(a.y + a.height / 2) };
        pEnd = { x: b.x + b.width, y: Math.round(b.y + b.height / 2) };
        maxPillW = Math.min(MAX_EDGE_PILL_WIDTH, Math.max(88, pStart.x - pEnd.x - 24));
      }
    } else if (rA + 1 === rB) {
      const cx = Math.round((Math.max(a.x, b.x) + Math.min(a.x + a.width, b.x + b.width)) / 2);
      pStart = { x: cx, y: a.y + a.height };
      pEnd = { x: cx, y: b.y };
    } else {
      // Closing feedback edge from last row-2 node back up to row-1 head.
      const cx = Math.round((Math.max(a.x, b.x) + Math.min(a.x + a.width, b.x + b.width)) / 2);
      pStart = { x: cx, y: a.y };
      pEnd = { x: cx, y: b.y + b.height };
    }

    const labelMeta = measureEdgeLabel(rawEdge?.label || "", {
      allowTwoLine: true,
      maxPillWidth: maxPillW,
    });
    const midX = Math.round((pStart.x + pEnd.x) / 2);
    const midY = Math.round((pStart.y + pEnd.y) / 2);
    const labelPos = labelMeta
      ? {
          x: Math.round(midX - labelMeta.width / 2),
          y: Math.round(midY - labelMeta.height / 2),
          width: labelMeta.width,
          height: labelMeta.height,
        }
      : undefined;

    return {
      id: `edge_${idx + 1}`,
      from: fromId,
      to: toId,
      label: labelMeta ? labelMeta.text : "",
      points: [pStart, pEnd],
      ...(labelPos ? { label_pos: labelPos } : {}),
    };
  });

  verifyLayoutGeometry(nodes, edges);
  return {
    schema_version: 1,
    engine: "elkjs",
    algorithm: "org.eclipse.elk.layered",
    direction: "RIGHT",
    board: { width: BOARD_WIDTH, height: BOARD_HEIGHT },
    topology_sha256: topologyDigest,
    nodes,
    edges,
  };
}

function tryBuildSerpentineBranchLayout(parsedNodes, rawEdges, topologyDigest) {
  if (parsedNodes.length !== 5 || rawEdges.length !== 4) return null;
  const outMap = new Map(parsedNodes.map((node) => [node.id, []]));
  const inMap = new Map(parsedNodes.map((node) => [node.id, []]));
  for (const edge of rawEdges) {
    outMap.get(String(edge?.from || "")).push(String(edge?.to || ""));
    inMap.get(String(edge?.to || "")).push(String(edge?.from || ""));
  }

  let layoutSpec = null;
  const roots = parsedNodes.filter((node) => inMap.get(node.id).length === 0).map((n) => n.id);
  const sinks = parsedNodes.filter((node) => outMap.get(node.id).length === 0).map((n) => n.id);

  // Fan-out: r0 -> r1 -> r2 -> {b0, b1}
  if (roots.length === 1 && sinks.length === 2) {
    const r0 = roots[0];
    const r1 = outMap.get(r0)[0];
    const r2 = r1 ? outMap.get(r1)[0] : "";
    const branches = r2 ? outMap.get(r2) : [];
    if (
      r1 && r2 && branches.length === 2 &&
      outMap.get(r0).length === 1 && inMap.get(r1).length === 1 &&
      outMap.get(r1).length === 1 && inMap.get(r2).length === 1 &&
      new Set([r0, r1, r2, branches[0], branches[1]]).size === 5 &&
      inMap.get(branches[0]).length === 1 && inMap.get(branches[1]).length === 1
    ) {
      layoutSpec = { mode: "fan_out", stem: [r0, r1, r2], branches };
    }
  }

  // Fan-in: {b0, b1} -> r0 -> r1 -> r2
  if (!layoutSpec && roots.length === 2 && sinks.length === 1) {
    const r2 = sinks[0];
    const r1 = inMap.get(r2)[0];
    const r0 = r1 ? inMap.get(r1)[0] : "";
    const branches = r0 ? inMap.get(r0) : [];
    if (
      r1 && r0 && branches.length === 2 &&
      inMap.get(r2).length === 1 && outMap.get(r1).length === 1 &&
      inMap.get(r1).length === 1 && outMap.get(r0).length === 1 &&
      new Set([r0, r1, r2, branches[0], branches[1]]).size === 5 &&
      outMap.get(branches[0]).length === 1 && outMap.get(branches[1]).length === 1
    ) {
      layoutSpec = { mode: "fan_in", stem: [r0, r1, r2], branches };
    }
  }

  if (!layoutSpec) return null;

  const nodeById = new Map(parsedNodes.map((n) => [n.id, n]));
  const [r0, r1, r2] = layoutSpec.stem;
  const [b0, b1] = layoutSpec.branches;
  const boxes = new Map(parsedNodes.map((n) => [n.id, measureNodeBox(n.label, 300, false)]));
  const col0W = layoutSpec.mode === "fan_in"
    ? Math.max(320, boxes.get(r0).width, boxes.get(b0).width)
    : Math.max(320, boxes.get(r0).width);
  const col1W = Math.max(320, boxes.get(r1).width, boxes.get(b1).width);
  const col2W = layoutSpec.mode === "fan_out"
    ? Math.max(320, boxes.get(r2).width, boxes.get(b0).width)
    : Math.max(320, boxes.get(r2).width);
  if (col0W > 368 || col1W > 368 || col2W > 368) return null;

  const row0H = Math.max(boxes.get(r0).height, boxes.get(r1).height, boxes.get(r2).height);
  const row1H = Math.max(boxes.get(b0).height, boxes.get(b1).height);
  const col0X = 52;
  const col2X = 1548 - col2W;
  const col1X = Math.round((col0X + col0W + col2X - col1W) / 2);
  const row0Y = 52;
  const row1Y = 436;

  const slotById = new Map([
    [r0, { x: col0X, y: row0Y, width: col0W, height: row0H }],
    [r1, { x: col1X, y: row0Y, width: col1W, height: row0H }],
    [r2, { x: col2X, y: row0Y, width: col2W, height: row0H }],
    [b0, { x: layoutSpec.mode === "fan_out" ? col2X : col0X, y: row1Y, width: layoutSpec.mode === "fan_out" ? col2W : col0W, height: row1H }],
    [b1, { x: col1X, y: row1Y, width: col1W, height: row1H }],
  ]);

  const nodes = parsedNodes.map((node) => {
    const s = slotById.get(node.id);
    return {
      id: node.id,
      label: node.label,
      ...(node.kind ? { kind: node.kind } : {}),
      tone: node.tone,
      x: s.x,
      y: s.y,
      width: s.width,
      height: s.height,
    };
  });
  const laidById = new Map(nodes.map((n) => [n.id, n]));
  const midCorridorY = Math.round((row0Y + row0H + row1Y) / 2);

  const edges = rawEdges.map((rawEdge, idx) => {
    const fromId = String(rawEdge?.from || "");
    const toId = String(rawEdge?.to || "");
    const a = laidById.get(fromId);
    const b = laidById.get(toId);
    let points;
    let labelCenter;
    let maxPillW = MAX_EDGE_PILL_WIDTH;

    if (Math.abs(a.y - b.y) < 12) {
      const pStart = { x: a.x + a.width, y: Math.round(a.y + a.height / 2) };
      const pEnd = { x: b.x, y: Math.round(b.y + b.height / 2) };
      points = [pStart, pEnd];
      maxPillW = Math.min(MAX_EDGE_PILL_WIDTH, Math.max(88, pEnd.x - pStart.x - 24));
      labelCenter = { x: Math.round((pStart.x + pEnd.x) / 2), y: pStart.y };
    } else if (Math.abs(a.x - b.x) < 12) {
      const cx = Math.round(a.x + a.width / 2);
      const down = b.y > a.y;
      const pStart = { x: cx, y: down ? a.y + a.height : a.y };
      const pEnd = { x: cx, y: down ? b.y : b.y + b.height };
      points = [pStart, pEnd];
      labelCenter = { x: cx, y: midCorridorY };
    } else if (layoutSpec.mode === "fan_out") {
      const startX = Math.round(a.x + a.width * 0.22);
      const startY = a.y + a.height;
      const endX = Math.round(b.x + b.width / 2);
      const endY = b.y;
      points = [{ x: startX, y: startY }, { x: startX, y: midCorridorY }, { x: endX, y: midCorridorY }, { x: endX, y: endY }];
      labelCenter = { x: Math.round((startX + endX) / 2), y: midCorridorY };
    } else {
      const startX = Math.round(a.x + a.width / 2);
      const startY = a.y;
      const endX = Math.round(b.x + b.width * 0.78);
      const endY = b.y + b.height;
      points = [{ x: startX, y: startY }, { x: startX, y: midCorridorY }, { x: endX, y: midCorridorY }, { x: endX, y: endY }];
      labelCenter = { x: Math.round((startX + endX) / 2), y: midCorridorY };
    }

    const labelMeta = measureEdgeLabel(rawEdge?.label || "", { allowTwoLine: true, maxPillWidth: maxPillW });
    const labelPos = labelMeta
      ? {
          x: Math.round(labelCenter.x - labelMeta.width / 2),
          y: Math.round(labelCenter.y - labelMeta.height / 2),
          width: labelMeta.width,
          height: labelMeta.height,
        }
      : undefined;
    return {
      id: `edge_${idx + 1}`,
      from: fromId,
      to: toId,
      label: labelMeta ? labelMeta.text : "",
      points,
      ...(labelPos ? { label_pos: labelPos } : {}),
    };
  });

  verifyLayoutGeometry(nodes, edges);
  return {
    schema_version: 1,
    engine: "elkjs",
    algorithm: "org.eclipse.elk.layered",
    direction: "RIGHT",
    board: { width: BOARD_WIDTH, height: BOARD_HEIGHT },
    topology_sha256: topologyDigest,
    nodes,
    edges,
  };
}

async function runElkCandidate(elk, children, elkEdges, topologyDigest, { betweenLayers, nodeNode, edgeNodeBetweenLayers, padding = 8 }) {
  const graph = {
    id: "root",
    layoutOptions: {
      "elk.algorithm": "layered",
      "elk.direction": "RIGHT",
      "elk.edgeRouting": "ORTHOGONAL",
      "elk.edgeLabels.placement": "CENTER",
      "elk.spacing.nodeNode": String(nodeNode),
      "elk.layered.spacing.nodeNodeBetweenLayers": String(betweenLayers),
      "elk.spacing.edgeEdge": "16",
      "elk.spacing.edgeNode": "14",
      "elk.spacing.edgeLabel": "8",
      "elk.layered.spacing.edgeEdgeBetweenLayers": "16",
      "elk.layered.spacing.edgeNodeBetweenLayers": String(edgeNodeBetweenLayers),
      "elk.layered.nodePlacement.strategy": "NETWORK_SIMPLEX",
      "elk.padding": `[top=${padding},left=${padding},bottom=${padding},right=${padding}]`,
    },
    children: children.map(({ id, width, height }) => ({ id, width, height })),
    edges: elkEdges,
  };

  const laid = await elk.layout(graph);
  const laidW = Number(laid.width ?? 0);
  const laidH = Number(laid.height ?? 0);
  if (!(laidW > 0 && laidH > 0)) {
    throw new Error("elk_empty_bounds");
  }
  if (laidW > BOARD_WIDTH - BOARD_MARGIN * 2 || laidH > BOARD_HEIGHT - BOARD_MARGIN * 2) {
    throw new Error(`elk_overdense_board_overflow:${Math.round(laidW)}x${Math.round(laidH)}`);
  }

  const offsetX = Math.round((BOARD_WIDTH - laidW) / 2);
  const offsetY = Math.round((BOARD_HEIGHT - laidH) / 2);
  const metaById = new Map(children.map((c) => [c.id, c]));

  const nodes = laid.children.map((c) => {
    const meta = metaById.get(c.id);
    return {
      id: c.id,
      label: meta.label,
      ...(meta.kind ? { kind: meta.kind } : {}),
      tone: meta.tone,
      x: Math.round(Number(c.x) + offsetX),
      y: Math.round(Number(c.y) + offsetY),
      width: Math.round(Number(c.width)),
      height: Math.round(Number(c.height)),
    };
  });

  const edges = (laid.edges || []).map((e) => {
    const sec = Array.isArray(e.sections) && e.sections[0];
    if (!sec || !sec.startPoint || !sec.endPoint) {
      throw new Error("elk_missing_edge_section");
    }
    const rawPts = [sec.startPoint, ...(sec.bendPoints || []), sec.endPoint];
    const points = rawPts.map((pt) => ({
      x: Math.round((Number(pt.x) + offsetX) * 100) / 100,
      y: Math.round((Number(pt.y) + offsetY) * 100) / 100,
    }));
    const fromId = e.sources[0];
    const toId = e.targets[0];
    let labelPos;
    const lbl = Array.isArray(e.labels) && e.labels[0];
    if (lbl && Number.isFinite(lbl.x) && Number.isFinite(lbl.y)) {
      labelPos = {
        x: Math.round(Number(lbl.x) + offsetX),
        y: Math.round(Number(lbl.y) + offsetY),
        width: Math.round(Number(lbl.width)),
        height: Math.round(Number(lbl.height)),
      };
    }
    return {
      id: e.id,
      from: fromId,
      to: toId,
      label: lbl ? String(lbl.text || "") : "",
      points,
      ...(labelPos ? { label_pos: labelPos } : {}),
    };
  });

  verifyLayoutGeometry(nodes, edges);

  return {
    schema_version: 1,
    engine: "elkjs",
    algorithm: "org.eclipse.elk.layered",
    direction: "RIGHT",
    board: { width: BOARD_WIDTH, height: BOARD_HEIGHT },
    topology_sha256: topologyDigest,
    nodes,
    edges,
  };
}

async function computeOneLayout(elk, spec) {
  const rawNodes = Array.isArray(spec?.nodes) ? spec.nodes : [];
  const rawEdges = Array.isArray(spec?.edges) ? spec.edges : [];
  if (rawNodes.length < 2 || rawNodes.length > 5 || !rawEdges.length || rawEdges.length > 14) {
    throw new Error("elk_invalid_topology_counts");
  }
  const seenIds = new Set();
  const minWidth = rawNodes.length <= 3 ? 320 : rawNodes.length === 4 ? 292 : 256;
  const parsedNodes = rawNodes.map((node, index) => {
    const id = typeof node?.id === "string" ? node.id : "";
    const label = typeof node?.label === "string" ? node.label.trim() : "";
    if (!id || id !== id.trim() || seenIds.has(id) || !label || PLACEHOLDER_RE.test(label)) {
      throw new Error("elk_invalid_node");
    }
    seenIds.add(id);
    const kind = typeof node?.kind === "string" ? node.kind.trim().toLowerCase() : "";
    const box = measureNodeBox(label, minWidth, false);
    return {
      id,
      label,
      ...(kind ? { kind } : {}),
      tone: resolveSemanticTone(node, index),
      ...box,
    };
  });

  for (const edge of rawEdges) {
    const from = String(edge?.from || "");
    const to = String(edge?.to || "");
    if (!seenIds.has(from) || !seenIds.has(to) || from === to) {
      throw new Error("elk_invalid_edge_endpoint");
    }
  }

  const topologyDigest = crypto
    .createHash("sha256")
    .update(JSON.stringify({ nodes: rawNodes, edges: rawEdges }), "utf8")
    .digest("hex");

  // Prefer the 2-row S-Flow serpentine board for pure 4-5 node chains/cycles so
  // large cards fill the 1600x700 canvas without horizontal label squeezing.
  let serpentineErr = null;
  try {
    const serpentine = tryBuildSerpentineChainLayout(parsedNodes, rawEdges, topologyDigest);
    if (serpentine) return serpentine;
  } catch (err) {
    serpentineErr = err;
  }

  const isMultiRow = parsedNodes.length >= 4;
  const widthModes = [{ baseMinWidth: minWidth, maxW: MAX_NODE_WIDTH }];
  if (isMultiRow && minWidth > MIN_NODE_WIDTH) {
    widthModes.push({ baseMinWidth: MIN_NODE_WIDTH, maxW: MAX_NODE_WIDTH });
  }
  if (isMultiRow) {
    widthModes.push({ baseMinWidth: MIN_NODE_WIDTH, maxW: 268 });
    widthModes.push({ baseMinWidth: MIN_NODE_WIDTH, maxW: 288 });
  }
  const betweenCandidates = [148, 128, 104, 84, 56, 28, 14];
  const nodeNodeCandidates = [56, 44];
  const heightModes = parsedNodes.length >= 5 ? [false, true] : [false];

  let lastErr = serpentineErr;
  for (const { baseMinWidth, maxW } of widthModes) {
    let sizedNodes;
    try {
      sizedNodes =
        baseMinWidth === minWidth && maxW === MAX_NODE_WIDTH
          ? parsedNodes
          : parsedNodes.map((n) => ({ ...n, ...measureNodeBox(n.label, baseMinWidth, false, maxW) }));
    } catch (err) {
      lastErr = err;
      continue;
    }
    const edgeNodeCandidates = isMultiRow ? (baseMinWidth < minWidth || maxW < MAX_NODE_WIDTH ? [14, 10] : [14]) : [24];
    const padding = baseMinWidth < minWidth || maxW < MAX_NODE_WIDTH ? 4 : 8;

    for (const forceTwoLine of [false, true]) {
      let elkEdges;
      try {
        elkEdges = rawEdges.map((edge, idx) => {
          const labelMeta = measureEdgeLabel(edge?.label || "", {
            allowTwoLine: true,
            forceTwoLine,
          });
          return {
            id: `edge_${idx + 1}`,
            sources: [String(edge?.from || "")],
            targets: [String(edge?.to || "")],
            ...(labelMeta ? { labels: [labelMeta] } : {}),
          };
        });
      } catch (err) {
        lastErr = err;
        continue;
      }

      for (const compactHeight of heightModes) {
        let children;
        try {
          children = compactHeight
            ? sizedNodes.map((n) => ({ ...n, ...measureNodeBox(n.label, baseMinWidth, true, maxW) }))
            : sizedNodes;
        } catch (err) {
          lastErr = err;
          continue;
        }
        for (const edgeNodeBetweenLayers of edgeNodeCandidates) {
          for (const betweenLayers of betweenCandidates) {
            for (const nodeNode of nodeNodeCandidates) {
              try {
                return await runElkCandidate(elk, children, elkEdges, topologyDigest, {
                  betweenLayers,
                  nodeNode,
                  edgeNodeBetweenLayers,
                  padding,
                });
              } catch (err) {
                lastErr = err;
              }
            }
          }
        }
      }
    }
  }
  try {
    const branchFallback = tryBuildSerpentineBranchLayout(parsedNodes, rawEdges, topologyDigest);
    if (branchFallback) return branchFallback;
  } catch (err) {
    lastErr = err;
  }
  throw lastErr || new Error("elk_layout_failed");
}

async function main() {
  const rawInput = fs.readFileSync(0, "utf8");
  if (Buffer.byteLength(rawInput, "utf8") > 512 * 1024) {
    throw new Error("elk_input_too_large");
  }
  const payload = JSON.parse(rawInput);
  const items = Array.isArray(payload?.items) ? payload.items : [];
  if (items.length === 0) {
    process.stdout.write(JSON.stringify({ schema_version: 1, engine: "elkjs", results: [] }));
    return;
  }

  const elk = new ELK();
  const results = [];
  for (const item of items) {
    const id = String(item?.id ?? "");
    try {
      const layout = await computeOneLayout(elk, item);
      results.push({ id, ok: true, layout });
    } catch (err) {
      results.push({ id, ok: false, error: String(err?.message || err || "elk_layout_failed") });
    }
  }
  process.stdout.write(JSON.stringify({ schema_version: 1, engine: "elkjs", results }));
}

main().catch((err) => {
  process.stderr.write(String(err?.message || err || "elk_precompute_failed") + "\n");
  process.exit(1);
});
