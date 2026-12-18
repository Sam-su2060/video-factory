"""D1b deterministic layout/evidence/frame contracts; phone approval is manual."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
REMOTION = ROOT / "video-factory/remotion"
sys.path.insert(0, str(ROOT / "video-factory/app"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from video_factory.stages.beats import build_visual_evidence, plan_beat_sheet, validate_logo_badges, BeatContractError
from video_factory.stages.research import make_source_document, build_research_ledger, validated_claims
from video_factory.claims import compact_claim_catalog
from video_factory.providers.tts import build_prepared_tts
from video_factory.stages.timeline import build_timeline
from video_factory.stages.critic import build_final_text_report
import test_claim_references as claim_fixtures


def evidence_fixture():
    text = "The lease timeout is 5 seconds."
    policy = {"preferred_domains": ["example.com"], "source_owners": {"example.com": "fixture-owner"}}
    doc = make_source_document({"url": "https://docs.example.com/lease", "title": "Fixture lease documentation"}, text,
          retrieval_method="tavily_raw_content", retrieved_at="2026-11-06T00:00:00+00:00", **policy)
    ledger = build_research_ledger("Lease", "Lease", [doc], {"claims": [{"text": text, "supports": [
              {"source_id": doc["source_id"], "excerpt": text}]}]}, **policy)
    claims = validated_claims(ledger, **policy)
    return claims, [doc], build_visual_evidence(claims, [doc])


@unittest.skipUnless(shutil.which("node") and (REMOTION / "node_modules/typescript").is_dir(), "Node/TS dependencies required")
class PhoneFirstTypeScriptTest(unittest.TestCase):
    def run_check(self, check, **extra):
        claims, _, evidence = evidence_fixture()
        payload = {"check": check, "catalog": compact_claim_catalog(claims), "evidence": evidence, **extra}
        result = subprocess.run(["node", str(ROOT / "tests/remotion_d1b_contract.cjs")], cwd=REMOTION,
                 input=json.dumps(payload), text=True, capture_output=True, timeout=30)
        self.assertEqual(0, result.returncode, result.stderr)
        checks = json.loads(result.stdout)["checks"]
        self.assertGreater(len(checks), 2)

    def test_type_floors_density_windows_and_camera_bounds(self):
        self.run_check("tokens")

    def test_actual_root_and_sequences_honor_python_cold_open_and_stinger(self):
        sections = [{"id": f"s{i}", "text": "A lease protects state before commit.", "audio_path": "", "duration_seconds": 6} for i in range(2)]
        timeline = build_timeline(sections, prepared_tts=build_prepared_tts(sections), cold_open=True, stinger_duration_seconds=.8)
        timing = {"version": timeline["timeline_version"], "fps": 30, "total_duration_frames": timeline["total_duration_frames"],
                  "intro": timeline["intro"], "outro": timeline["outro"], "stinger": timeline["stinger"],
                  "sections": [{key: s[key] for key in ("id", "start_frame", "end_frame", "audio_start_frame", "audio_end_frame")} for s in timeline["sections"]]}
        self.run_check("timing", sections=sections, timing=timing)

    def test_only_explicit_non_placeholder_topology_renders(self):
        self.run_check("topology")

    def test_quote_stat_and_wordmark_contracts_use_real_react_implementations(self):
        self.run_check("cards")

    def test_exclusive_beat_boundaries_drive_exact_code_focus(self):
        self.run_check("focus")

    def test_shared_explainer_cues_continuity_and_count_reveals(self):
        self.run_check("explainer")

    def test_b1_diagram_routing_and_b2_stable_code_and_layout_diversity(self):
        self.run_check("b1_b2")


class RenderEvidenceTest(unittest.TestCase):
    def test_exact_revalidated_supports_are_the_only_card_inputs(self):
        claims, docs, evidence = evidence_fixture()
        self.assertEqual(1, len(evidence))
        self.assertEqual(["5 seconds"], evidence[0]["stat_values"])
        self.assertEqual("review_required", evidence[0]["rights_status"])
        self.assertEqual(docs[0]["text"], evidence[0]["excerpt"])
        invalid = deepcopy(claims)
        invalid[0]["supports"][0]["excerpt"] = "Unmatched quote."
        self.assertEqual([], build_visual_evidence(invalid, docs))
        changed = deepcopy(docs)
        changed[0]["text"] = "Changed source document."
        self.assertEqual([], build_visual_evidence(claims, changed))

    def test_code_focus_keeps_blank_lines_and_reaches_beyond_line_twelve(self):
        section = {"id": "s1", "text": ("A timeout prevents stale writes. " * 35).strip(), "duration_seconds": 24, "visual_hint": "code",
                   "code": "\n".join("" if i == 5 else f"line_{i}" for i in range(24)), "claim_ids": []}
        sheet = plan_beat_sheet({"title": "Lease", "sections": [section]}, build_prepared_tts([section]))
        targets = [beat["focal_target"] for beat in sheet["sections"][0]["beats"] if beat["beat_type"] == "code-line-focus"]
        self.assertTrue(targets)
        self.assertTrue(all(t["total_lines"] == 24 for t in targets))
        self.assertGreater(max(t["end_line"] for t in targets), 12)
        self.assertTrue(all(t["source_field"] == "code" for t in targets))

    def test_logo_obligations_are_explicit_and_no_image_assets_are_accepted(self):
        row = [{"name": "Fixture technology", "asset_kind": "text_badge", "trademark_notice": "Review pending.", "attribution": "Text badge only."}]
        self.assertEqual(row, validate_logo_badges(row))
        for invalid in ([{"name": "No obligations"}], [{**row[0], "asset_kind": "remote_image"}], [{**row[0], "asset_path": "https://example.com/logo.png"}]):
            with self.subTest(invalid=invalid), self.assertRaises(BeatContractError):
                validate_logo_badges(invalid)

    def test_new_visible_card_fields_remain_in_final_text_checks(self):
        claims, _, evidence = evidence_fixture()
        script = {"title": "Lease", "claim_schema_version": 1, "claim_catalog": compact_claim_catalog(claims),
                  "sections": [{"id": "s1", "text": claims[0]["text"], "claim_ids": [claims[0]["claim_id"]], "content_kind": "factual"}]}
        props = deepcopy(script)
        props["visual_evidence"] = [{**evidence[0], "stat_values": ["99 percent"]}]
        report = build_final_text_report(script, build_prepared_tts(script["sections"]), claims, composition=props)
        self.assertTrue(any(s["path"] == "composition.visual_evidence[0].stat_values[0]" and s["numeric_status"] == "fail" for s in report["surfaces"]))

    def test_pipeline_emits_timing_beats_and_evidence_without_paid_work(self):
        case = claim_fixtures.ServerClaimFlowTest()
        case.setUp()
        server = case.server
        script = {"title": "Synthetic", "claim_schema_version": 1, "claim_catalog": claim_fixtures.CATALOG, "sections": claim_fixtures.sections()}
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as tmp, patch.object(server, "audio_duration_seconds", return_value=6), patch.object(server, "synthesize_speech") as tts:
            job = case.job(Path(tmp), script)
            (job / "audio").mkdir()
            (job / "audio/section_0.mp3").write_bytes(b"fixture-only cached speech")

            def render(cmd, stage, **kwargs):
                (job / "output.mp4").write_bytes(b"fixture-only render")

            with patch.object(server, "run_command", side_effect=render):
                server.run_pipeline(job.name, job, "Synthetic", 1, "")
            status = json.loads((job / "status.json").read_text())
            self.assertEqual("completed", status["status"], status)
            props = json.loads((job / "props.json").read_text())
            timeline = json.loads((job / "timeline.json").read_text())
            self.assertEqual(timeline["total_duration_frames"], props["render_timing"]["total_duration_frames"])
            self.assertEqual(timeline["sections"][0]["beat_anchors"], props["sections"][0]["beats"])
            self.assertTrue(props["visual_evidence"])
            self.assertFalse(status["upload_eligible"])
            tts.assert_not_called()


if __name__ == "__main__":
    unittest.main()
