"""Pure offline receipt/protocol checks. Real isolated browser checks are opt-in."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
from video_factory.stages import evidence
from video_factory.stages.research import make_source_document, build_research_ledger, validated_claims
from video_factory.state import digest
from video_factory.stages.beats import plan_beat_sheet, build_visual_evidence
from video_factory.providers.tts import build_prepared_tts
from video_factory.claims import compact_claim_catalog
from video_factory.stages.critic import build_final_text_report

FIXTURE = ROOT / "tests/fixtures/video_factory/capture/tasks.html"
EXCERPT = "Tasks are used to schedule coroutines concurrently."
SOURCE_URL = "https://docs.python.org/3.11/library/asyncio-task.html"


def capture_fixture(html=None):
    html = FIXTURE.read_text() if html is None else html
    policy = {"preferred_domains": ["docs.python.org"], "source_owners": {"python.org": "psf"},
              "min_corroboration": 2, "required_network_policy": "public-pinned-v1"}
    document = make_source_document({"url": SOURCE_URL, "final_url": SOURCE_URL, "title": "Python Tasks — offline fixture",
                "network_policy": "public-pinned-v1", "redirect_chain": [SOURCE_URL], "subresources_fetched": 0,
                "body_sha256": evidence.text_hash(html), "source_content_type": "text/html"},
                EXCERPT, retrieval_method="public_http_text", retrieved_at="2026-11-07T00:00:00+00:00",
                preferred_domains=policy["preferred_domains"], source_owners=policy["source_owners"])
    ledger = build_research_ledger("Python Tasks", "Python Tasks", [document], {"claims": [{"text": EXCERPT,
             "supports": [{"source_id": document["source_id"], "excerpt": EXCERPT}]}]}, **policy)
    claim = validated_claims(ledger, **policy)[0]
    request = evidence.make_capture_request(ledger, claim["claim_id"], document["source_id"], html,
                                          research_policy=policy, mode="offline_fixture")
    return request, ledger, policy


def receipt_fixture(root):
    # Decodable synthetic PNG; not a screenshot or proof of source truth.
    request, ledger, policy = capture_fixture()
    png = synthetic_png()
    identifier = "ev_" + request["request_digest"][:24]
    record = {"schema_version": 1, "capture_version": evidence.CAPTURE_VERSION, "evidence_id": identifier,
              "request_digest": request["request_digest"], "mode": "offline_fixture", "source": request["source"],
              "captured_at": "2026-11-07T00:00:00+00:00", "image_id": "sha256:" + "a" * 64,
              "browser": {"remotion": "4.0.424", "version": "144.0.7559.20", "binarySha256": "b" * 64},
              "viewport": evidence.VIEWPORT, "image": {"sha256": hashlib.sha256(png).hexdigest(), "width": 400, "height": 100, "size_bytes": len(png)},
              "layout": {"match_sha256": evidence.text_hash(evidence.normalize_excerpt(EXCERPT)), "match_count": 1,
                         "crop_css": {"x": 0, "y": 0, "width": 200, "height": 50},
                         "rects_pixels": [{"x": 10, "y": 10, "width": 380, "height": 80}]},
              "isolation": {"uid": 1000, "rootfs_read_only": True, "rootless_uid_map": True, "capabilities_dropped": True,
                            "network_none_observed": True, "handoff_read_only": True,
                            "page_scripts_disabled": True, "credential_environment_present": False, "observed_document_url": "about:blank",
                            "host_writable_mounts": 0, "cosmetic_cleanup": []},
              "network_policy": evidence.NETWORK_POLICY, "live_site_verified": False, "byte_dom_status": "pass",
              "ocr": {"status": "not_run", "reason": "local_ocr_not_configured"}, "privacy_review": "not_run", "rights_review": "not_run", "preview_only": True,
              "match_policy": "unique_case_sensitive_html_whitespace"}
    record["receipt_digest"] = digest(record)
    path = root / (identifier + ".png")
    path.write_bytes(png)
    return record, path, ledger, policy


def png_chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def synthetic_png(data=None):
    scanlines = (b"\0" + b"\xff\xff\xff" * 400) * 100 if data is None else data
    return (b"\x89PNG\r\n\x1a\n" + png_chunk(b"IHDR", struct.pack(">IIBBBBB", 400, 100, 8, 2, 0, 0, 0)) +
            png_chunk(b"IDAT", zlib.compress(scanlines)) + png_chunk(b"IEND", b""))


class CaptureRequestTest(unittest.TestCase):
    def test_bound_source_html_excerpt_and_explicit_fixture_mode(self):
        request, _, _ = capture_fixture()
        self.assertEqual("offline_fixture", request["mode"])
        self.assertEqual(request, evidence.validate_capture_request(deepcopy(request)))
        self.assertEqual(SOURCE_URL, request["source"]["source_url"])

    def test_html_changed_excerpt_unknown_source_and_credential_fields_fail(self):
        request, _, _ = capture_fixture()
        for mutate in (lambda r: r.update(html=r["html"] + "changed"), lambda r: r["source"].update(excerpt="Different excerpt text."),
                       lambda r: r["source"].update(source_url="http://127.0.0.1/private"), lambda r: r.update(api_key="fixture-secret"),
                       lambda r: r["source"].update(source_title="person@example.invalid"),
                       lambda r: r.update(mode="live_browser")):
            bad = deepcopy(request)
            mutate(bad)
            with self.subTest(mutation=mutate), self.assertRaises(evidence.CaptureError):
                evidence.validate_capture_request(bad)

    def test_unfetched_or_unbound_provider_text_cannot_authorize_html(self):
        request, ledger, policy = capture_fixture()
        doc = ledger["documents"][0]
        doc["retrieval_method"] = "tavily_raw_content"
        with self.assertRaises(evidence.CaptureError):
            evidence.make_capture_request(ledger, request["source"]["claim_id"], doc["source_id"], request["html"], research_policy=policy)

    def test_sandbox_arguments_have_no_live_network_credentials_or_host_writable_mount(self):
        with patch.object(evidence.os, "getuid", return_value=1000), patch.object(evidence.os, "getgid", return_value=1000):
            command = evidence.capture_command("sha256:" + "a" * 64, "/tmp/opencode/fixture-handoff")
        for value in ("--network=none", "--read-only", "--read-only-tmpfs=false", "--userns=host", "--cap-drop=ALL",
                      "--security-opt=no-new-privileges", "--memory=1g", "--cpus=1", "--pids-limit=256", "--timeout=35", "--http-proxy=false"):
            self.assertIn(value, command)
        mounts = [command[i + 1] for i, value in enumerate(command) if value == "--volume"]
        self.assertEqual(["/tmp/opencode/fixture-handoff:/capture-handoff:ro"], mounts)
        self.assertFalse(any("/home/" in value or "socket" in value or ":rw" in value for value in mounts))
        with patch.object(evidence.os, "getuid", return_value=0), self.assertRaises(evidence.CaptureError):
            evidence.capture_command("sha256:" + "a" * 64, "/tmp/opencode/fixture")


class ReceiptValidationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(tempfile.TemporaryDirectory(dir="/tmp/opencode"))
        self.root = Path(self.tmp)
        self.record, self.png, self.ledger, self.policy = receipt_fixture(self.root)

    def test_match_and_pixel_coordinates_are_bound_without_qualifying_ocr_or_rights(self):
        self.assertEqual(self.record, evidence.validate_receipt(self.record, self.record["source"], self.png))
        self.assertTrue(self.record["preview_only"])
        self.assertEqual("not_run", self.record["ocr"]["status"])
        self.assertFalse(self.record["live_site_verified"])

    def test_stale_png_source_viewport_and_out_of_bounds_highlights_refuse(self):
        for mutate in (lambda r: r["image"].update(sha256="0" * 64), lambda r: r["layout"].update(match_count=2),
                       lambda r: r["layout"]["rects_pixels"][0].update(x=999), lambda r: r["viewport"].update(width=100),
                       lambda r: r["isolation"].update(uid=0), lambda r: r.update(live_site_verified=True),
                       lambda r: r.update(network_policy="allow_any_url"), lambda r: r["isolation"].update(rootless_uid_map=False),
                       lambda r: r["isolation"].update(capabilities_dropped=False), lambda r: r["isolation"].update(host_writable_mounts=1),
                       lambda r: r["layout"]["crop_css"].update(x=-1), lambda r: r["ocr"].update(status="pass")):
            bad = deepcopy(self.record)
            mutate(bad)
            # Even a freshly digested record cannot self-approve safety/QC.
            bad["receipt_digest"] = digest({k: v for k, v in bad.items() if k != "receipt_digest"})
            with self.subTest(mutation=mutate), self.assertRaises(evidence.CaptureError):
                evidence.validate_receipt(bad, self.record["source"], self.png)

    def test_png_requires_complete_crc_checked_bounded_bitstream(self):
        good = synthetic_png()
        self.assertEqual((400, 100), evidence.png_dimensions(good))
        corrupt = bytearray(good)
        corrupt[-20] ^= 1
        for png in (good[:24], bytes(corrupt), good[:-1], good + b"trailing", synthetic_png(b"short"),
                    synthetic_png(b"\0" * 300000), synthetic_png((b"\x05" + b"\0" * 1200) * 100)):
            with self.subTest(size=len(png)), self.assertRaises(evidence.CaptureError):
                evidence.png_dimensions(png)

    def test_manifest_tamper_without_redigest_and_symlink_refuse(self):
        bad = deepcopy(self.record)
        bad["layout"]["rects_pixels"][0]["x"] += 1
        with self.assertRaises(evidence.CaptureError):
            evidence.validate_receipt(bad, bad["source"], self.png)
        target = self.png.with_suffix(".real")
        self.png.rename(target)
        self.png.symlink_to(target)
        with self.assertRaises(evidence.CaptureError):
            evidence.validate_receipt(self.record, self.record["source"], self.png)

    def test_non_drafts_never_load_offline_diagnostic_screenshots(self):
        job = self.root / "job_fixture"
        (job / "evidence").mkdir(parents=True)
        target = job / "evidence" / self.png.name
        target.write_bytes(self.png.read_bytes())
        evidence.atomic_write_json(target.with_suffix(".json"), self.record)
        claims = validated_claims(self.ledger, **self.policy)
        public = self.root / "public"
        self.assertEqual(([], []), evidence.load_preview_receipts(job, claims, self.ledger["documents"], public, draft=False))
        rendered, warnings = evidence.load_preview_receipts(job, claims, self.ledger["documents"], public, draft=True)
        self.assertEqual([], warnings)
        self.assertEqual(1, len(rendered))
        self.assertTrue(rendered[0]["preview_only"])
        claims[0]["supports"][0]["excerpt"] = "Changed current excerpt."
        rendered, warnings = evidence.load_preview_receipts(job, claims, self.ledger["documents"], public, draft=True)
        self.assertEqual([], rendered)
        self.assertEqual(["receipt_invalid_or_stale"], warnings)

    def stage_receipt(self):
        job = self.root / "job_fixture"
        (job / "evidence").mkdir(parents=True)
        target = job / "evidence" / self.png.name
        target.write_bytes(self.png.read_bytes())
        evidence.atomic_write_json(target.with_suffix(".json"), self.record)
        claims = validated_claims(self.ledger, **self.policy)
        receipts, warnings = evidence.load_preview_receipts(job, claims, self.ledger["documents"], self.root / "public", draft=True)
        self.assertEqual([], warnings)
        return job, claims, receipts

    def test_beat_selection_requires_explicit_validated_draft_receipt_not_self_declared_pass(self):
        _, claims, receipts = self.stage_receipt()
        section = {"id": "s1", "text": EXCERPT, "duration_seconds": 6, "claim_ids": [claims[0]["claim_id"]]}
        def first(items, draft):
            return plan_beat_sheet({"sections": [section]}, build_prepared_tts([section]), verified_claims=claims,
                                  evidence_manifests=items, draft=draft)["sections"][0]["beats"][0]
        self.assertEqual("evidence-shot", first(receipts, True)["beat_type"])
        self.assertEqual(receipts[0]["evidence_id"], first(receipts, True)["focal_target"]["evidence_id"])
        self.assertNotEqual("evidence-shot", first(receipts, False)["beat_type"])
        for bad in ({"claim_id": claims[0]["claim_id"], "status": "pass"}, {**receipts[0], "validation": None},
                    {**receipts[0], "excerpt": "Changed text"}, {**receipts[0], "ocr_status": "pass"}):
            self.assertNotEqual("evidence-shot", first([bad], True)["beat_type"])

    def test_offline_screenshot_qc_fails_even_if_self_claiming_ocr_and_rights_pass(self):
        _, claims, receipts = self.stage_receipt()
        script = {"title": "Tasks", "claim_schema_version": 1, "claim_catalog": compact_claim_catalog(claims),
                  "sections": [{"id": "s1", "text": EXCERPT, "claim_ids": [claims[0]["claim_id"]], "content_kind": "factual"}]}
        composition = {**deepcopy(script), "evidence_shots": [{**receipts[0], "ocr_status": "pass", "rights_review": "pass"}]}
        report = build_final_text_report(script, build_prepared_tts(script["sections"]), claims, composition=composition)
        self.assertFalse(report["upload_eligible"])
        self.assertTrue(any(c["code"] == "screenshot_production_qualification" and c["status"] == "fail" for c in report["checks"]))
        self.assertTrue(any(s["path"] == "composition.evidence_shots[0].excerpt" for s in report["surfaces"]))

    def test_actual_typescript_receipt_validation_render_and_fallback(self):
        import shutil
        if not shutil.which("node") or not (ROOT / "video-factory/remotion/node_modules/typescript").is_dir():
            self.skipTest("Node/TS dependencies required")
        _, claims, receipts = self.stage_receipt()
        payload = {"check": "receipts", "catalog": compact_claim_catalog(claims), "receipts": receipts,
                   "evidence": build_visual_evidence(claims, self.ledger["documents"])}
        result = subprocess.run(["node", str(ROOT / "tests/remotion_d1b_contract.cjs")], cwd=ROOT / "video-factory/remotion",
                                input=json.dumps(payload), text=True, capture_output=True, timeout=30)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertGreaterEqual(len(json.loads(result.stdout)["checks"]), 3)

    def test_pipeline_stages_current_draft_receipt_before_beat_planning_without_capture_or_provider_calls(self):
        import test_claim_references as fixtures
        case = fixtures.ServerClaimFlowTest()
        case.setUp()
        server = case.server
        claims = validated_claims(self.ledger, **self.policy)
        section = {**fixtures.sections()[0], "text": EXCERPT, "claim_ids": [claims[0]["claim_id"]], "duration_seconds": 6}
        script = {"title": "Tasks", "claim_schema_version": 1, "claim_catalog": compact_claim_catalog(claims), "sections": [section]}
        job = case.job(self.root, script)
        server.RESEARCH_PREFERRED_DOMAINS = self.policy["preferred_domains"]
        server.RESEARCH_SOURCE_OWNERS = self.policy["source_owners"]
        server.RESEARCH_STRICT_FETCH = True
        evidence.atomic_write_json(job / "research.json", self.ledger)
        (job / "evidence").mkdir()
        (job / "evidence" / self.png.name).write_bytes(self.png.read_bytes())
        evidence.atomic_write_json(job / "evidence" / self.png.with_suffix(".json").name, self.record)
        (job / "audio").mkdir()
        (job / "audio/section_0.mp3").write_bytes(b"fixture-only cached speech")
        observed = []
        def render(cmd, stage, **kwargs):
            props = json.loads((job / "props.json").read_text())
            receipt = props["evidence_shots"][0]
            staged = server.REMOTION_DIR / "public" / receipt["image_path"]
            self.assertEqual(self.png.read_bytes(), staged.read_bytes())
            self.assertEqual("evidence-shot", props["sections"][0]["beats"][0]["scene"])
            observed.append(receipt["evidence_id"])
            (job / "output.mp4").write_bytes(b"fixture-only render")
        with patch.object(server, "audio_duration_seconds", return_value=6), patch.object(server, "run_command", side_effect=render), \
             patch.object(server, "synthesize_speech") as tts, patch.object(evidence, "run_offline_capture") as capture:
            server.run_pipeline(job.name, job, "Tasks", 1, "")
        status = json.loads((job / "status.json").read_text())
        self.assertEqual("completed", status["status"], status)
        self.assertEqual([self.record["evidence_id"]], observed)
        self.assertFalse(status["upload_eligible"])
        tts.assert_not_called()
        capture.assert_not_called()


class WorkerBrokerTest(unittest.TestCase):
    def test_bounded_stderr_and_cleanup_after_real_subprocess_overflow(self):
        command = [sys.executable, "-c", "import sys; sys.stderr.write('x' * 70000)", "--name", "offline-receipt-fixture"]
        with patch.object(evidence.subprocess, "run") as cleanup:
            with self.assertRaisesRegex(evidence.CaptureError, "capture_worker_output_limit"):
                evidence._worker_output(command)
            self.assertEqual(["podman", "--remote=false", "rm", "--force", "--ignore", "offline-receipt-fixture"], cleanup.call_args.args[0])

    def test_deadline_kills_child_and_cleans_only_its_unique_name(self):
        command = [sys.executable, "-c", "import time; time.sleep(20)", "--name", "offline-receipt-fixture-deadline"]
        with patch.object(evidence.time, "monotonic", side_effect=[0, 46]), patch.object(evidence.subprocess, "run") as cleanup:
            with self.assertRaisesRegex(evidence.CaptureError, "capture_worker_deadline_startup"):
                evidence._worker_output(command)
            self.assertEqual("offline-receipt-fixture-deadline", cleanup.call_args.args[0][-1])


if __name__ == "__main__":
    unittest.main()
