# Video Factory Offline ELK Layered Layout Trial (`G1f`)

This runbook documents the test-only **G1f** (`g1f-offline-elk-layout-v1`) trial for **ELK (`org.eclipse.elk.layered`) precomputed graph layouts**, **measured node and edge labels**, **collision and clearance checks**, and **preserved node identity for progressive reveal**.

## Scope and Non-Goals

- **Offline & Test-Only:** [run_elk_layout_trial.py](../../tests/run_elk_layout_trial.py) and [test_elk_layout_trial.py](../../tests/test_elk_layout_trial.py) live strictly under `tests/` and write reports only under `/tmp/opencode/...`.
- **Production Freeze Preserved:** No files under `video-factory/remotion/src`, `video-factory/app`, `scripts/drawio_diagram.py`, `package.json`, `package-lock.json`, or `requirements.lock` are modified.
- **No Unapproved Dependencies:** `video-factory/remotion/package-lock.json` (`934f842bd22583bbf0d22a655dfcb9f521e43e8b54bf18800ddb5628afddb1f2`, `233` locked packages) does not bundle `elkjs` or `dagre`. The trial generates canonical `elk.layered` JSON artifacts (`children`, `edges`, `sections[].startPoint/bendPoints/endPoint`, `labels`) offline in Python using the exact font-metric tables from [drawio_diagram.py](../../scripts/drawio_diagram.py) and phone-reading floors from [tokens.ts](../../video-factory/remotion/src/theme/tokens.ts).
- **Truthfulness Boundary:** Report top-level `status` remains `"unknown"`, `production_adoption_recommended` is `null`, `upload_eligible` is `false`, and `checks.ocr_qualification`, `checks.human_phone_review`, `checks.live_n8n_execution`, and `checks.production_adoption` are `"not_run"`.

## Commands

Run the 16-test unit suite (host/sandbox):

```bash
python3 -B -m unittest tests/test_elk_layout_trial.py -v
```

Run the full isolated container trial against the pinned Remotion image digest:

```bash
python3 -B tests/run_elk_layout_trial.py \
  --image sha256:981bc8b117c2e757b652bb36d77727fa1a9df938a3842e24f58c5755c28c2079
```

Verify an existing report against current source hashes:

```bash
python3 -B tests/run_elk_layout_trial.py \
  --verify-report /tmp/opencode/elk-layout-trial-owrp8ji4/report.json
```

## Source Hash Binding

| File | SHA-256 |
| --- | --- |
| `video-factory/remotion/src/compositions/AgentSkillsVideo.tsx` | `2d1ccd96ffbba72123232d7aa03912163a91492fcd1fde0f5c43f0980f9a2651` |
| `video-factory/remotion/src/lib/visualBeats.ts` | `46f9778ca2a30ad915cae19167933bc3fee1a80a20be57717f3a72d5d12618c1` |
| `video-factory/remotion/src/theme/tokens.ts` | `fc2008a1d6f6bbf3b1a8c670e0ac43f6ff252268c9b04368551dbf2c868945e8` |
| `scripts/drawio_diagram.py` | `b2a83b351b252af15459a20191a7bc640a747c72f68339b49cce59cf2bbea9b5` |
| `video-factory/remotion/package.json` | `dee67460453cff544e6bf37e25b6b2b77e255b405d3665bc4540989334363874` |
| `video-factory/remotion/package-lock.json` | `934f842bd22583bbf0d22a655dfcb9f521e43e8b54bf18800ddb5628afddb1f2` |
| `tests/run_elk_layout_trial.py` | `b705b4ed65fbf4f860b1405ad045bd2cf90cc85b3160279fa6390a83d77d42b1` |

## Verified Trial Receipts (`2026-11-12`)

- **Report Path:** `/tmp/opencode/elk-layout-trial-owrp8ji4/report.json`
- **Report SHA-256:** `d4c7e8d400717bc618cf1a1cbb64be60546aa2b1bc0a001722d2e21a58afc7dd`
- **Report Digest:** `e7855696e550c8a8ce6aaeeff119ed867cfa6882a6c8755b09f715f003401e18`
- **Measured Labels & Phone-Reading Floors:**
  - Node labels are measured at `FONT_SIZE_BODY = 36px` (`maxLines = 2`, `MIN_NODE_WIDTH = 250px`, `MAX_NODE_WIDTH = 340px`, `MIN_NODE_HEIGHT = 136px`) and validated with both character-width wrapping (`measure_text_px` / `wrap_text_to_width`) and `require_text_density`.
  - Edge labels are measured at `FONT_SIZE_SECONDARY = 28px` (`maxLines = 1`) and placed along orthogonal/layered sections with collision avoidance against both node boxes (`>= 24px` node gap, `>= 8px` label gap) and earlier edge labels.
- **ELK Layered Layout vs Fixed-Slot Baseline (`1600x700` Board):**
  - **`three-node-pipeline`** (`graph_sha256: 393aa3d4f6b8de3dbd0265fd4e835605fcc74ed87f0e5092f7dba286d7e2ac46`):
    - Fixed-slot `getDiagramSlots(3)` places Slot 0 at `x=560, y=70` and Slot 1 at `x=100, y=440`, causing edge `manifest_gate -> bundle_store` to flow backward horizontally (`fixed_slot_backward_horizontal_edges = 1`).
    - ELK layered layout places `manifest_gate` (`x=28.0, y=272.5, w=309.0, h=155.0`), `bundle_store` (`x=642.0, y=272.5, w=298.0, h=155.0`), and `atomic_switch` (`x=1245.0, y=272.5, w=327.0, h=155.0`) in strictly increasing horizontal layers (`elk_backward_horizontal_edges = 0`, `min_node_clearance_px = 305.0`, `0` collisions).
  - **`five-node-dag`** (`graph_sha256: 98fb4b55f12a90c6611d5b4fe9a2a41208adbb2d144b6c05881eb2c7a9ea58fc`):
    - Fixed-slot `getDiagramSlots(5)` produces `fixed_slot_backward_horizontal_edges = 3`.
    - ELK layered layout places 5 nodes across 4 horizontal layers (`job_lease` at `x=28.0`, `remotion_worker` / `loudnorm_pass` at `x=459.0 / 458.0`, `mp4_faststart` at `x=890.0`, `upload_qc_gate` at `x=1322.0`) with `elk_backward_horizontal_edges = 0`, `min_node_clearance_px = 111.33`, and `0` node-node, edge-label-node, edge-label-edge-label, or non-incident edge-node collisions.
- **Preserved Node Identity & Progressive Reveal Invariance:**
  - Across all progressive reveal beats (`beat_1` -> `beat_2` -> `beat_3`), explicit node IDs and authoring order are preserved (`["manifest_gate", "bundle_store", "atomic_switch"]` and `["job_lease", "remotion_worker", "loudnorm_pass", "mp4_faststart", "upload_qc_gate"]`).
  - `coordinate_invariance = true` and `edge_route_invariance = true`: node `(x, y, width, height)` coordinates and edge `startPoint/bendPoints/endPoint` routes remain 100% invariant across beats—only `active` / `revealed` / `dimmed` visual states shift (`three-node-pipeline` SVG digests `a265d2762dc5...` -> `717ef6c3d278...` -> `5d27ba653b97...`; `five-node-dag` SVG digests `521e34b6c642...` -> `5001986d53fa...` -> `10170bd0b503...`).
- **Isolated Container SSR Probe (`sha256:981bc8b117c2e757b652bb36d77727fa1a9df938a3842e24f58c5755c28c2079`):**
  - Executed inside `--network=none --read-only --cap-drop=ALL --security-opt=no-new-privileges --user=1000:1000`, confirming `buildDiagramPlan(section)` preserves `["manifest_gate", "bundle_store", "atomic_switch"]` and `SectionVisual` shifts static markup across progressive reveal frames (`beat1_len = 52560`, `beat2_len = 52540`, `progressive_reveal_shifted = true`).
