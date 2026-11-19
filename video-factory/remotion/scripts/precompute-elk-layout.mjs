#!/usr/bin/env node
/**
 * Precompute real ELK.js layered graph layouts once per job before Remotion renders.
 * Enforces phone-reading typography bounds and geometric collision checks;
 * refuses over-dense layouts rather than shrinking text below readable floors.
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
const MIN_NODE_WIDTH = 250;
const MAX_NODE_WIDTH = 460;
const NODE_PADDING_X = 40;
const MIN_NODE_GAP = 24;
const ALLOWED_TONES = new Set(["control", "infra", "workload"]);
const PLACEHOLDER_RE = /^(?:(?:node|service|component|box|step|item|system|module|layer|stage|element|entity)\s*(?:[a-z]|\d+)|placeholder|tbd|todo|unknown|n\/a|monitoring\s+hub|hub|generic\s+\w+|key detail|practical outcome)$/i;

function estimateWrappedLines(text, innerWidth, fontSize) {
  const columns = Math.max(1, Math.floor(innerWidth / (fontSize * 0.64)));
  let total = 0;
  for (const rawLine of String(text).split("\n")) {
    let units = 0;
    for (const ch of rawLine) {
      units += ch === "\t" ? 4 : ch.codePointAt(0) > 0x2fff ? 1.6 : 1;
    }
    total += Math.max(1, Math.ceil(units / columns));
  }
  return total;
}

function measureNodeBox(label, minWidth = MIN_NODE_WIDTH, compactHeight = false) {
  const trimmed = String(label || "").trim();
  const floorWidth = Math.max(MIN_NODE_WIDTH, minWidth);
  for (let w = floorWidth; w <= MAX_NODE_WIDTH; w += 8) {
    const lines = estimateWrappedLines(trimmed, w - NODE_PADDING_X, FONT_SIZE_BODY);
    if (lines <= 2) {
      const height = compactHeight ? (lines > 1 ? 144 : 136) : (lines > 1 ? 176 : 164);
      return { width: w, height };
    }
  }
  throw new Error(`elk_overdense_node_label:${trimmed.slice(0, 40)}`);
}

function measureEdgeLabel(label) {
  const trimmed = String(label || "").trim();
  if (!trimmed) return null;
  if (estimateWrappedLines(trimmed, 240, FONT_SIZE_SECONDARY) > 1) {
    throw new Error(`elk_overdense_edge_label:${trimmed.slice(0, 40)}`);
  }
  return {
    text: trimmed,
    width: Math.min(156, Math.max(56, Math.ceil(trimmed.length * FONT_SIZE_SECONDARY * 0.42) + 8)),
    height: 32,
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

async function runElkCandidate(elk, children, elkEdges, topologyDigest, { betweenLayers, nodeNode, edgeNodeBetweenLayers }) {
  const graph = {
    id: "root",
    layoutOptions: {
      "elk.algorithm": "layered",
      "elk.direction": "RIGHT",
      "elk.edgeRouting": "ORTHOGONAL",
      "elk.spacing.nodeNode": String(nodeNode),
      "elk.layered.spacing.nodeNodeBetweenLayers": String(betweenLayers),
      "elk.spacing.edgeEdge": "16",
      "elk.spacing.edgeNode": "10",
      "elk.layered.spacing.edgeEdgeBetweenLayers": "14",
      "elk.layered.spacing.edgeNodeBetweenLayers": String(edgeNodeBetweenLayers),
      "elk.layered.nodePlacement.strategy": "NETWORK_SIMPLEX",
      "elk.padding": "[top=8,left=8,bottom=8,right=8]",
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
      tone: meta.tone,
      x: Math.round(Number(c.x) + offsetX),
      y: Math.round(Number(c.y) + offsetY),
      width: Math.round(Number(c.width)),
      height: Math.round(Number(c.height)),
    };
  });

  // Strict board bounds & node-node separation verification.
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

  const nodeMap = new Map(nodes.map((n) => [n.id, n]));
  const labelBoxes = [];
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
    for (let sIdx = 0; sIdx < points.length - 1; sIdx++) {
      for (const n of nodes) {
        if (n.id === fromId || n.id === toId) continue;
        if (segmentIntersectsRect(points[sIdx], points[sIdx + 1], n)) {
          throw new Error(`elk_non_incident_edge_node_crossing:${e.id}:${n.id}`);
        }
      }
    }
    let labelPos;
    const lbl = Array.isArray(e.labels) && e.labels[0];
    if (lbl && Number.isFinite(lbl.x) && Number.isFinite(lbl.y)) {
      labelPos = {
        x: Math.round(Number(lbl.x) + offsetX),
        y: Math.round(Number(lbl.y) + offsetY),
        width: Math.round(Number(lbl.width)),
        height: Math.round(Number(lbl.height)),
      };
      for (const n of nodes) {
        if (boxesOverlap(labelPos, n, 2)) {
          throw new Error(`elk_edge_label_node_collision:${e.id}:${n.id}`);
        }
      }
      for (const prevLbl of labelBoxes) {
        if (boxesOverlap(labelPos, prevLbl, 4)) {
          throw new Error(`elk_edge_label_overlap:${e.id}`);
        }
      }
      labelBoxes.push(labelPos);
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
  const parsedNodes = rawNodes.map((node) => {
    const id = typeof node?.id === "string" ? node.id : "";
    const label = typeof node?.label === "string" ? node.label.trim() : "";
    if (!id || id !== id.trim() || seenIds.has(id) || !label || PLACEHOLDER_RE.test(label)) {
      throw new Error("elk_invalid_node");
    }
    seenIds.add(id);
    // Validate 2-line phone-readable density immediately before layout search.
    const box = measureNodeBox(label, minWidth, false);
    return { id, label, tone: ALLOWED_TONES.has(node?.tone) ? node.tone : "infra", ...box };
  });

  const elkEdges = rawEdges.map((edge, idx) => {
    const from = String(edge?.from || "");
    const to = String(edge?.to || "");
    if (!seenIds.has(from) || !seenIds.has(to) || from === to) {
      throw new Error("elk_invalid_edge_endpoint");
    }
    const labelMeta = measureEdgeLabel(edge?.label || "");
    return {
      id: `edge_${idx + 1}`,
      sources: [from],
      targets: [to],
      ...(labelMeta ? { labels: [labelMeta] } : {}),
    };
  });

  const topologyDigest = crypto
    .createHash("sha256")
    .update(JSON.stringify({ nodes: rawNodes, edges: rawEdges }), "utf8")
    .digest("hex");

  const isMultiRow = parsedNodes.length >= 4;
  const edgeNodeBetweenLayers = isMultiRow ? 10 : 24;
  const betweenCandidates = [128, 104, 84, 56, 28, 14];
  const nodeNodeCandidates = isMultiRow ? [56, 44] : [56, 44];
  const heightModes = parsedNodes.length >= 5 ? [false, true] : [false];

  let lastErr = null;
  for (const compactHeight of heightModes) {
    const children = compactHeight
      ? parsedNodes.map((n) => ({ ...n, ...measureNodeBox(n.label, minWidth, true) }))
      : parsedNodes;
    for (const betweenLayers of betweenCandidates) {
      for (const nodeNode of nodeNodeCandidates) {
        try {
          return await runElkCandidate(elk, children, elkEdges, topologyDigest, {
            betweenLayers,
            nodeNode,
            edgeNodeBetweenLayers,
          });
        } catch (err) {
          lastErr = err;
        }
      }
    }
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
