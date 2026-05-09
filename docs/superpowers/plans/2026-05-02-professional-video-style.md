# Professional Video Style Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Upgrade the video factory so generated technical videos use varied professional visuals: architecture diagrams, hands-on code/terminal/config proof, and table/comparison scenes for business-impact topics.

**Architecture:** Keep the existing server-to-Remotion pipeline. Strengthen schema generation and normalization in `server.py`, then add deterministic Remotion panels for the new structured fields. Keep build and override trees synchronized because service rebuilds and runtime mounts use both paths.

**Tech Stack:** Python 3 `unittest`, FastAPI server code, React/TypeScript Remotion composition, systemd-managed video-factory service.

---

## File Structure

- Modify `video-factory/overrides/server.py`: source-of-truth server changes for prompt schema, field sanitizers, and visual rebalancing.
- Modify `video-factory/build/server.py`: synchronized copy used for container rebuild safety.
- Modify `video-factory/overrides/remotion/src/compositions/AgentSkillsVideo.tsx`: source-of-truth runtime Remotion composition.
- Modify `video-factory/build/remotion/src/compositions/AgentSkillsVideo.tsx`: synchronized Remotion build copy.
- Create `tests/test_video_style_server.py`: Python regression tests for prompt and normalization behavior.
- Use existing `tests/test_video_factory_branding.py`, `tests/test_n8n_bridge_drawio_config.py`, and `tests/test_drawio_diagram_fallback.py` as baseline regression coverage.

Do not commit during execution unless the user explicitly asks for a commit.

---

### Task 1: Add Server Tests For Prompt And Normalization

**Files:**
- Create: `tests/test_video_style_server.py`
- Read: `video-factory/overrides/server.py`

- [ ] **Step 1: Write the failing test file**

Create `tests/test_video_style_server.py` with this content:

```python
import importlib.util
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
SERVER_PATH = ROOT / "video-factory" / "overrides" / "server.py"


def load_server_module():
    spec = importlib.util.spec_from_file_location("video_factory_server_under_test", SERVER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class VideoStyleServerTest(unittest.TestCase):
    def test_prompt_requires_professional_visual_variety(self):
        server = load_server_module()
        prompt = server.build_prompt("AI use benefits in infrastructure", 2)
        self.assertIn("table_headers", prompt)
        self.assertIn("table_rows", prompt)
        self.assertIn("comparison_items", prompt)
        self.assertIn("at least 3 different visual_hint values", prompt)
        self.assertIn("No more than 40%", prompt)
        self.assertIn("Never use only 2 nodes", prompt)

    def test_table_sections_preserve_sanitized_table_data(self):
        server = load_server_module()
        sections = server.normalize_sections(
            [
                {
                    "id": "s1",
                    "text": "AI changes infrastructure planning by making cost and reliability tradeoffs visible.",
                    "duration_seconds": 15,
                    "section_title": "Impact Table",
                    "visual_hint": "table",
                    "visual_icon": "table",
                    "key_points": ["Cost", "Reliability"],
                    "table_headers": ["Area", "Before", "After"],
                    "table_rows": [
                        ["Incident triage", "Manual review", "Ranked signals"],
                        ["Capacity", "Static buffers", "Predictive scaling"],
                    ],
                }
            ],
            2,
            topic="AI benefits in infrastructure",
        )
        self.assertEqual("table", sections[0]["visual_hint"])
        self.assertEqual(["Area", "Before", "After"], sections[0]["table_headers"])
        self.assertEqual(2, len(sections[0]["table_rows"]))

    def test_repetitive_two_node_diagrams_are_rebalanced_for_technical_topic(self):
        server = load_server_module()
        raw_sections = []
        for index in range(1, 7):
            raw_sections.append(
                {
                    "id": f"s{index}",
                    "text": f"Section {index} explains AI infrastructure operations with concrete engineering implications.",
                    "duration_seconds": 15,
                    "section_title": f"Part {index}",
                    "visual_hint": "diagram",
                    "visual_icon": "network",
                    "diagram_nodes": [
                        {"id": "n1", "label": "AI", "tone": "control"},
                        {"id": "n2", "label": "Infra", "tone": "infra"},
                    ],
                    "diagram_edges": [{"from": "n1", "to": "n2", "label": "helps"}],
                }
            )
        sections = server.normalize_sections(raw_sections, 2, topic="AI use in infrastructure ops")
        hints = [section["visual_hint"] for section in sections]
        self.assertGreaterEqual(len(set(hints)), 3)
        self.assertLessEqual(hints.count("diagram"), 2)
        self.assertTrue(any(hint in {"terminal", "config", "code"} for hint in hints))

    def test_comparison_items_are_sanitized_and_preserved(self):
        server = load_server_module()
        sections = server.normalize_sections(
            [
                {
                    "id": "s1",
                    "text": "A comparison makes the operational change easier to evaluate.",
                    "duration_seconds": 15,
                    "section_title": "Before And After",
                    "visual_hint": "comparison",
                    "visual_icon": "git-compare",
                    "comparison_items": [
                        {"label": "Before", "value": "Reactive", "detail": "Humans inspect every alert"},
                        {"label": "After", "value": "Assisted", "detail": "AI ranks likely causes"},
                    ],
                }
            ],
            2,
            topic="AI ops workflow",
        )
        self.assertEqual("comparison", sections[0]["visual_hint"])
        self.assertEqual(2, len(sections[0]["comparison_items"]))
        self.assertEqual("Before", sections[0]["comparison_items"][0]["label"])


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run tests and verify they fail for missing behavior**

Run:

```bash
python3 -m unittest tests.test_video_style_server
```

Expected: FAIL because `build_prompt()` does not mention new fields and `normalize_sections()` does not accept `topic` or rebalance hints.

---

### Task 2: Extend Server Schema And Normalization

**Files:**
- Modify: `video-factory/overrides/server.py`
- Modify: `video-factory/build/server.py`
- Test: `tests/test_video_style_server.py`

- [ ] **Step 1: Add `table` visual hint**

In both server files, add `"table"` to `VALID_VISUAL_HINTS` after `"timeline"`.

- [ ] **Step 2: Add table and comparison sanitizers**

In both server files, after `_sanitize_key_points()`, add:

```python
def _sanitize_table_headers(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    headers: list[str] = []
    for item in value:
        text = str(item).strip()
        if text:
            headers.append(text[:28])
        if len(headers) >= 4:
            break
    return headers


def _sanitize_table_rows(value: Any, column_count: int) -> list[list[str]]:
    if not isinstance(value, list) or column_count <= 0:
        return []
    rows: list[list[str]] = []
    for raw_row in value:
        if not isinstance(raw_row, list):
            continue
        row = [str(cell).strip()[:40] for cell in raw_row[:column_count]]
        if len(row) < column_count:
            row.extend([""] * (column_count - len(row)))
        if any(cell for cell in row):
            rows.append(row)
        if len(rows) >= 5:
            break
    return rows


def _sanitize_comparison_items(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    items: list[dict[str, str]] = []
    for raw_item in value:
        if not isinstance(raw_item, dict):
            continue
        label = str(raw_item.get("label", "")).strip()[:28]
        item_value = str(raw_item.get("value", "")).strip()[:36]
        detail = str(raw_item.get("detail", "")).strip()[:80]
        if label and (item_value or detail):
            items.append({"label": label, "value": item_value, "detail": detail})
        if len(items) >= 4:
            break
    return items
```

- [ ] **Step 3: Add technical-topic helpers and rebalancer**

In both server files, before `normalize_sections()`, add:

```python
TECHNICAL_TOPIC_RE = re.compile(
    r"\b(ai|infra|infrastructure|ops|devops|sre|cloud|kubernetes|docker|api|database|security|"
    r"terraform|ansible|server|network|linux|python|javascript|typescript|ci/cd|pipeline)\b",
    re.IGNORECASE,
)

BUSINESS_TOPIC_RE = re.compile(
    r"\b(benefit|benefits|roi|cost|saving|savings|metric|metrics|business|leadership|impact|efficiency)\b",
    re.IGNORECASE,
)


def _is_technical_topic(topic: str) -> bool:
    return bool(TECHNICAL_TOPIC_RE.search(topic or ""))


def _is_business_topic(topic: str) -> bool:
    return bool(BUSINESS_TOPIC_RE.search(topic or ""))


def _apply_professional_visual_balance(sections: list[dict], topic: str) -> list[dict]:
    if len(sections) < 3:
        return sections

    for section in sections:
        hint = str(section.get("visual_hint", "concept"))
        if hint in {"diagram", "architecture", "workflow"} and len(section.get("diagram_nodes", [])) < 3:
            section.pop("diagram_nodes", None)
            section.pop("diagram_edges", None)
            section["visual_hint"] = "concept"
        if hint == "table" and (not section.get("table_headers") or not section.get("table_rows")):
            section["visual_hint"] = "concept"
        if hint == "comparison" and len(section.get("comparison_items", [])) < 2:
            section["visual_hint"] = "concept"

    technical = _is_technical_topic(topic)
    business = _is_business_topic(topic)
    concrete_hints = {"terminal", "config", "code"}
    existing_concrete = [s for s in sections if s.get("visual_hint") in concrete_hints]
    if technical and len(existing_concrete) < 2:
        replacements = [s for s in sections if s.get("visual_hint") == "concept"]
        if replacements:
            replacements[0]["visual_hint"] = "terminal"
            replacements[0]["visual_icon"] = "terminal"
            replacements[0]["command_list"] = ["journalctl -u app.service --since 15m", "kubectl get events --sort-by=.lastTimestamp"]
        if len(replacements) > 1:
            replacements[1]["visual_hint"] = "config"
            replacements[1]["visual_icon"] = "settings"
            replacements[1]["config_snippet"] = "policy:\n  review_required: true\n  rollback_window: 15m"

    if business and not any(s.get("visual_hint") == "table" for s in sections):
        target = next((s for s in sections if s.get("visual_hint") == "concept"), None)
        if target:
            target["visual_hint"] = "table"
            target["visual_icon"] = "table"
            target["table_headers"] = ["Area", "Before", "After"]
            target["table_rows"] = [
                ["Triage", "Manual", "Ranked signals"],
                ["Capacity", "Static", "Predictive"],
                ["Review", "Reactive", "Proactive"],
            ]

    target_unique_count = min(3, len(sections))
    if len({str(s.get("visual_hint", "concept")) for s in sections}) < target_unique_count:
        fallback_cycle = ["concept", "comparison", "terminal", "config"]
        for index, section in enumerate(sections):
            if index < len(fallback_cycle):
                section["visual_hint"] = fallback_cycle[index]
                if section["visual_hint"] == "comparison":
                    section["comparison_items"] = [
                        {"label": "Before", "value": "Manual", "detail": "Humans inspect raw signals"},
                        {"label": "After", "value": "Assisted", "detail": "AI ranks likely causes"},
                    ]

    return sections
```

- [ ] **Step 4: Extend `normalize_sections()` signature and body**

Change the function signature in both server files:

```python
def normalize_sections(raw_sections: list[dict], target_minutes: int, topic: str = "") -> list[dict]:
```

Inside the loop, after key points are handled and before command list handling, add:

```python
        table_headers = _sanitize_table_headers(section.get("table_headers"))
        table_rows = _sanitize_table_rows(section.get("table_rows"), len(table_headers))
        if table_headers and table_rows:
            sec_data["table_headers"] = table_headers
            sec_data["table_rows"] = table_rows

        comparison_items = _sanitize_comparison_items(section.get("comparison_items"))
        if comparison_items:
            sec_data["comparison_items"] = comparison_items
```

Replace the final `return sections` with:

```python
    return _apply_professional_visual_balance(sections, topic)
```

Update the call in `run_pipeline()` from:

```python
script_sections = normalize_sections(script_data.get("sections", []), duration_minutes)
```

to:

```python
script_sections = normalize_sections(script_data.get("sections", []), duration_minutes, topic=topic)
```

- [ ] **Step 5: Update `build_prompt()` schema and rules**

In both server files, update the JSON schema string to include these keys inside each section object:

```json
"table_headers":["Area","Before","After"],"table_rows":[["Triage","Manual","AI-assisted"]],"comparison_items":[{"label":"Before","value":"Manual","detail":"Raw alert review"}]
```

Update the visual hint sentence so it says:

```text
One of: 'code', 'diagram', 'architecture', 'terminal', 'concept', 'comparison', 'list', 'demo', 'workflow', 'config', 'timeline', 'table'.
```

Add these exact prompt rules after the existing visual hint rules:

```python
        f"PROFESSIONAL VISUAL MIX (MANDATORY): Use at least 3 different visual_hint values across the video. "
        f"No more than 40% of sections may use the same visual_hint. "
        f"For technical topics, at least 2 sections must use 'terminal', 'config', or 'code' with realistic examples. "
        f"Never make every section a diagram. "
        f"If visual_hint is 'table', provide table_headers with 2-4 headers and table_rows with 2-5 rows. "
        f"If visual_hint is 'comparison', provide comparison_items with 2-4 objects containing label, value, and detail. "
        f"DIAGRAM QUALITY: Never use only 2 nodes. Diagram, architecture, and workflow sections must have 3-5 concrete nodes. "
```

- [ ] **Step 6: Run server tests**

Run:

```bash
python3 -m unittest tests.test_video_style_server
```

Expected: `Ran 4 tests ... OK`.

- [ ] **Step 7: Run all Python tests**

Run:

```bash
python3 -m unittest discover -s tests
```

Expected: all tests pass.

---

### Task 3: Add Remotion Types And Panels

**Files:**
- Modify: `video-factory/overrides/remotion/src/compositions/AgentSkillsVideo.tsx`
- Modify: `video-factory/build/remotion/src/compositions/AgentSkillsVideo.tsx`

- [ ] **Step 1: Extend `AgentVideoSection` type**

In both TSX files, add these optional fields to `AgentVideoSection`:

```ts
  table_headers?: string[];
  table_rows?: string[][];
  comparison_items?: Array<{ label: string; value: string; detail?: string }>;
```

- [ ] **Step 2: Extend `normalizeSections()` mapping**

In both TSX files, add to the object returned from `.map((s, index) => ({ ... }))`:

```ts
      table_headers: Array.isArray(s.table_headers)
        ? s.table_headers.map((header) => String(header)).filter((header) => header.trim().length > 0).slice(0, 4)
        : undefined,
      table_rows: Array.isArray(s.table_rows)
        ? s.table_rows
            .filter((row) => Array.isArray(row))
            .map((row) => row.map((cell) => String(cell)).slice(0, 4))
            .filter((row) => row.some((cell) => cell.trim().length > 0))
            .slice(0, 5)
        : undefined,
      comparison_items: Array.isArray(s.comparison_items)
        ? s.comparison_items
            .map((item) => ({
              label: String((item as { label?: string }).label || ""),
              value: String((item as { value?: string }).value || ""),
              detail: String((item as { detail?: string }).detail || ""),
            }))
            .filter((item) => item.label.trim().length > 0 && (item.value.trim().length > 0 || item.detail.trim().length > 0))
            .slice(0, 4)
        : undefined,
```

- [ ] **Step 3: Add `ComparisonPanel` component**

In both TSX files, place this component before `TerminalPanel`:

```tsx
const ComparisonPanel: React.FC<{
  items: Array<{ label: string; value: string; detail?: string }>;
  theme: VideoTheme;
  keyPoints: string[];
}> = ({ items, theme, keyPoints }) => {
  const frame = useCurrentFrame();
  const columns = Math.max(2, Math.min(4, items.length));

  return (
    <div
      style={{
        width: "100%",
        maxWidth: 1020,
        borderRadius: 28,
        padding: 28,
        background: "linear-gradient(180deg, rgba(10,15,28,0.84), rgba(6,10,18,0.94))",
        border: `1px solid ${theme.accent}44`,
        boxShadow: `0 28px 70px rgba(0,0,0,0.58), 0 0 50px ${theme.accent}18`,
      }}
    >
      <div style={{ display: "grid", gridTemplateColumns: `repeat(${columns}, 1fr)`, gap: 18 }}>
        {items.map((item, index) => {
          const reveal = interpolate(frame, [10 + index * 12, 28 + index * 12], [0, 1], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          });
          return (
            <div
              key={`${item.label}-${index}`}
              style={{
                minHeight: 230,
                borderRadius: 24,
                padding: 24,
                background: "rgba(15,23,42,0.86)",
                border: `1px solid ${index === items.length - 1 ? theme.accent : "rgba(255,255,255,0.12)"}`,
                opacity: reveal,
                transform: `translateY(${interpolate(reveal, [0, 1], [18, 0])}px)`,
              }}
            >
              <div style={{ fontSize: 13, fontWeight: 800, letterSpacing: 1.5, textTransform: "uppercase", color: theme.accent }}>
                {item.label}
              </div>
              <div style={{ marginTop: 22, fontSize: 38, lineHeight: 1.04, fontWeight: 800, color: "#f8fafc" }}>
                {item.value}
              </div>
              {item.detail ? <div style={{ marginTop: 18, fontSize: 18, lineHeight: 1.35, color: "#cbd5e1" }}>{item.detail}</div> : null}
            </div>
          );
        })}
      </div>
      <div style={{ marginTop: 22 }}>
        <InsightList points={keyPoints} theme={theme} compact />
      </div>
    </div>
  );
};
```

- [ ] **Step 4: Add `TablePanel` component**

In both TSX files, place this component after `ComparisonPanel`:

```tsx
const TablePanel: React.FC<{ headers: string[]; rows: string[][]; theme: VideoTheme; keyPoints: string[] }> = ({
  headers,
  rows,
  theme,
  keyPoints,
}) => {
  const frame = useCurrentFrame();
  const columnCount = Math.max(1, headers.length);

  return (
    <div
      style={{
        width: "100%",
        maxWidth: 1040,
        borderRadius: 28,
        overflow: "hidden",
        background: "rgba(8,13,26,0.92)",
        border: `1px solid ${theme.accent}44`,
        boxShadow: `0 28px 70px rgba(0,0,0,0.58), 0 0 50px ${theme.accent}18`,
      }}
    >
      <div style={{ padding: "20px 26px", borderBottom: `1px solid ${theme.accent}33`, color: theme.accent, fontSize: 13, fontWeight: 800, letterSpacing: 1.6, textTransform: "uppercase" }}>
        Operational Snapshot
      </div>
      <div style={{ display: "grid", gridTemplateColumns: `repeat(${columnCount}, 1fr)`, background: `${theme.accent}18` }}>
        {headers.map((header) => (
          <div key={header} style={{ padding: "16px 20px", fontSize: 16, fontWeight: 800, color: "#f8fafc", borderRight: "1px solid rgba(255,255,255,0.08)" }}>
            {header}
          </div>
        ))}
      </div>
      {rows.map((row, rowIndex) => {
        const reveal = interpolate(frame, [12 + rowIndex * 10, 28 + rowIndex * 10], [0, 1], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
        });
        return (
          <div
            key={`row-${rowIndex}`}
            style={{
              display: "grid",
              gridTemplateColumns: `repeat(${columnCount}, 1fr)`,
              background: rowIndex % 2 === 0 ? "rgba(15,23,42,0.78)" : "rgba(30,41,59,0.58)",
              opacity: reveal,
            }}
          >
            {headers.map((_, colIndex) => (
              <div key={`${rowIndex}-${colIndex}`} style={{ padding: "18px 20px", fontSize: 18, lineHeight: 1.25, color: colIndex === 0 ? "#f8fafc" : "#cbd5e1", fontWeight: colIndex === 0 ? 800 : 500, borderRight: "1px solid rgba(255,255,255,0.06)", borderTop: "1px solid rgba(255,255,255,0.06)" }}>
                {row[colIndex] || ""}
              </div>
            ))}
          </div>
        );
      })}
      <div style={{ padding: "20px 26px 24px" }}>
        <InsightList points={keyPoints} theme={theme} compact />
      </div>
    </div>
  );
};
```

- [ ] **Step 5: Route new panels in `SectionVisual`**

In both TSX files, after `const keyPoints = buildKeyPoints(section);`, add:

```ts
  const tableMode = visualHint === "table" && Boolean(section.table_headers?.length && section.table_rows?.length);
  const comparisonMode = visualHint === "comparison" && Boolean(section.comparison_items?.length);
```

Change `conceptMode` to:

```ts
  const conceptMode = !diagramMode && !terminalMode && !configMode && !hasCode && !tableMode && !comparisonMode;
```

In the non-diagram render block, before terminal mode, add:

```tsx
        {tableMode ? <TablePanel headers={section.table_headers || []} rows={section.table_rows || []} theme={theme} keyPoints={keyPoints} /> : null}
        {!tableMode && comparisonMode ? <ComparisonPanel items={section.comparison_items || []} theme={theme} keyPoints={keyPoints} /> : null}
```

Then make the terminal/config/code conditions start with `!tableMode && !comparisonMode`.

- [ ] **Step 6: Typecheck Remotion**

Run:

```bash
npm run typecheck
```

Working directory: `video-factory/build/remotion`

Expected: TypeScript exits 0.

---

### Task 4: Improve CodeBlock Styling

**Files:**
- Modify: `video-factory/overrides/remotion/src/compositions/AgentSkillsVideo.tsx`
- Modify: `video-factory/build/remotion/src/compositions/AgentSkillsVideo.tsx`

- [ ] **Step 1: Add syntax-highlighting helper**

In both TSX files, before `CodeBlock`, add:

```tsx
const renderHighlightedCode = (line: string, lang: string): React.ReactNode => {
  const tokenPattern = /(\b(?:const|let|function|return|if|else|import|from|def|class|for|while|apiVersion|kind|metadata|spec|policy|true|false|null)\b|#[^\n]*|\/\/[^\n]*|"[^"]*"|'[^']*'|\b\d+(?:\.\d+)?\b)/g;
  const parts = line.split(tokenPattern).filter((part) => part.length > 0);
  return parts.map((part, index) => {
    let color = "#c9d1d9";
    if (/^#[^\n]*$|^\/\//.test(part)) color = "#8b949e";
    else if (/^"[^"]*"$|^'[^']*'$/.test(part)) color = "#a5d6ff";
    else if (/^\d/.test(part)) color = "#79c0ff";
    else if (/\b(?:const|let|function|return|if|else|import|from|def|class|for|while)\b/.test(part)) color = "#ff7b72";
    else if (/\b(?:apiVersion|kind|metadata|spec|policy|true|false|null)\b/.test(part)) color = "#d2a8ff";
    return <span key={`${lang}-${index}-${part}`} style={{ color }}>{part}</span>;
  });
};
```

- [ ] **Step 2: Limit visible lines**

In `CodeBlock`, replace:

```ts
  const lines = code.split("\n");
```

with:

```ts
  const allLines = code.split("\n");
  const lines = allLines.slice(0, 12);
  const hiddenLineCount = Math.max(0, allLines.length - lines.length);
```

- [ ] **Step 3: Render highlighted text**

Replace the line text render:

```tsx
{visibleText || " "}
```

with:

```tsx
{visibleText ? renderHighlightedCode(visibleText, lang) : " "}
```

After `lines.map(...)`, before the `InsightList`, add:

```tsx
      {hiddenLineCount > 0 ? (
        <div style={{ padding: "8px 40px 0 114px", color: "#8b949e", fontSize: 18 }}>
          ... {hiddenLineCount} more lines
        </div>
      ) : null}
```

- [ ] **Step 4: Typecheck Remotion**

Run:

```bash
npm run typecheck
```

Working directory: `video-factory/build/remotion`

Expected: TypeScript exits 0.

---

### Task 5: Deploy Overrides And Verify Live Service

**Files:**
- Source: `video-factory/overrides/server.py`
- Source: `video-factory/overrides/remotion/src/Root.tsx`
- Source: `video-factory/overrides/remotion/src/compositions/AgentSkillsVideo.tsx`
- Destination: `/var/lib/video-factory/overrides/...`

- [ ] **Step 1: Run full tests**

Run:

```bash
python3 -m unittest discover -s tests
```

Expected: all tests pass.

- [ ] **Step 2: Run TypeScript typecheck**

Run:

```bash
npm run typecheck
```

Working directory: `video-factory/build/remotion`

Expected: exits 0.

- [ ] **Step 3: Deploy runtime overrides**

Run only after user approval for live deployment:

```bash
sudo -n install -m 0644 video-factory/overrides/server.py /var/lib/video-factory/overrides/server.py
sudo -n install -m 0644 video-factory/overrides/remotion/src/Root.tsx /var/lib/video-factory/overrides/remotion/src/Root.tsx
sudo -n install -m 0644 video-factory/overrides/remotion/src/compositions/AgentSkillsVideo.tsx /var/lib/video-factory/overrides/remotion/src/compositions/AgentSkillsVideo.tsx
sudo -n systemctl restart video-factory.service
systemctl is-active video-factory.service
```

Expected: final output includes `active`.

- [ ] **Step 4: Verify health**

Run:

```bash
python3 - <<'PY'
import json, urllib.request
with urllib.request.urlopen('http://127.0.0.1:50090/health', timeout=10) as resp:
    print(resp.read().decode())
PY
```

Expected: JSON includes `"status":"ok"`.

- [ ] **Step 5: Run a short smoke generation**

Run only if the user approves spending API/render time:

```bash
python3 scripts/videojob.py run --topic "AI use benefits in infrastructure operations" --duration 1 --wait-secs 1200 --poll-interval 5 --drawio-diagrams
```

Expected: returns JSON with `"status":"completed"`, a downloaded MP4 path, and no diagram 502 errors.

---

## Self-Review

Spec coverage:

- Prompt visual variety: Task 1 and Task 2.
- Table/comparison structured fields: Task 1, Task 2, Task 3.
- Repetitive diagram correction: Task 1 and Task 2.
- Remotion panels: Task 3.
- Code panel polish: Task 4.
- Verification/deployment: Task 5.

Placeholder scan:

- No incomplete placeholder markers are present.
- Steps include exact files, code blocks, commands, and expected results.

Type consistency:

- Server fields use `table_headers`, `table_rows`, and `comparison_items`.
- Remotion `AgentVideoSection` uses the same field names.
- The plan keeps override and build trees synchronized.
