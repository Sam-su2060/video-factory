"""No sockets/helpers/jobs: exercise the real GET handler's preview boundary."""

import copy
import importlib.util
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
JOB = "job_12abcdef"
ROUTE = f"/videojob/status/{JOB}"
PRIVATE = "private-sentinel /secret/file https://example.invalid/session?token=secret"


class FakeHandler:
    def __init__(self, path, headers):
        self.path = path
        self.headers = headers
        self.wfile = io.BytesIO()
        self.status = None
        self.response_headers = {}

    def send_response(self, status):
        self.status = status

    def send_header(self, name, value):
        self.response_headers[name] = value

    def end_headers(self):
        pass


class BridgePreviewSummaryTest(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("bridge_preview_test", ROOT / "scripts/n8n_bridge.py")
        self.bridge = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.bridge)
        self.bridge.TOKEN = "fixture-token"
        self.bridge.ALLOW_INSECURE = False
        self.payload = {
            "ok": True, "job_id": JOB, "status": "completed",
            "upload_qc_status": "blocked", "quality_status": "fail",
            "quality_diagnostic_status": "fail", "mix_diagnostic_status": "fail",
            "final_text_check_status": "fail", "thumbnail_path": None,
            "seo": {"youtube_title": PRIVATE, "thumbnail_text": PRIVATE,
                    "pinned_comment": PRIVATE, "youtube_description": PRIVATE},
            **{name: PRIVATE for name in (
                "error", "stderr", "stdout", "output_path", "selected_output_path",
                "download_endpoint", "url", "session_url", "youtube_video_id",
                "topic", "stage", "upload_qc_reason", "n8n_execution_id")},
            "status_code": 200, "upload_eligible": True,
            "download": {"path": PRIVATE, "header_auth_required": False},
        }
        # Any accidental network access is an immediate test failure.
        network = patch.object(self.bridge.urllib.request, "urlopen", side_effect=AssertionError("network forbidden"))
        network.start()
        self.addCleanup(network.stop)

    def request(self, path=None, *, payload=..., rc=0, headers=None, exception=None):
        handler = FakeHandler(path or ROUTE + "?view=preview",
                              {"X-N8N-Bridge-Token": "fixture-token"} if headers is None else headers)
        with patch.object(self.bridge, "_run_json_command", return_value=(rc, self.payload if payload is ... else payload),
                          side_effect=exception) as helper:
            self.bridge.Handler.do_GET(handler)
        return handler, helper

    def decoded(self, handler):
        body = handler.wfile.getvalue()
        self.assertEqual("application/json", handler.response_headers["Content-Type"])
        self.assertEqual(str(len(body)), handler.response_headers["Content-Length"])
        return json.loads(body)

    def test_completed_projection_is_exact_allowlist_and_does_not_mutate(self):
        before = copy.deepcopy(self.payload)
        handler, helper = self.request()
        helper.assert_called_once_with([self.bridge.VIDEOJOB_BIN, "status", "--job-id", JOB])
        self.assertEqual(200, handler.status)
        self.assertEqual({
            "ok": True, "job_id": JOB, "status": "completed",
            "qc": {"assessment": "reported_unverified", "upload_qc_status": "blocked", "quality_status": "fail",
                   "quality_diagnostic_status": "fail", "mix_diagnostic_status": "fail",
                   "final_text_check_status": "fail"},
            "seo": {"assessment": "unassessed", "title_present": True,
                    "thumbnail_text_present": True, "pinned_comment_present": True},
            "download": {"path": f"/videojob/download/{JOB}", "header_auth_required": True},
            "thumbnail_status": "reported_absent",
            "requested_duration_seconds": None,
            "measured_duration_seconds": None,
            "duration_assessment": "Reported timeline estimate only; not media-probed, billed or certified",
            "upload_eligible": False,
        }, self.decoded(handler))
        self.assertNotIn(PRIVATE, handler.wfile.getvalue().decode())
        self.assertEqual(before, self.payload)

    def test_duration_projection_is_bounded_numeric_and_not_probed_or_certified(self):
        disclosure = "Reported timeline estimate only; not media-probed, billed or certified"
        values = (60, 181.5, 0.001, 3600, None, 0, -1, 3600.001, 10**400,
                  float("nan"), float("inf"), float("-inf"), True, False, "60", PRIVATE, [], {})
        for value in values:
            with self.subTest(value=value):
                payload = {**self.payload, "requested_duration_seconds": value,
                           "measured_duration_seconds": value, "duration_assessment": PRIVATE,
                           "duration_calibration": {"assessment": PRIVATE, "billed": True}}
                before = copy.deepcopy(payload)
                handler, _ = self.request(payload=payload)
                summary = self.decoded(handler)
                expected = value if type(value) in (int, float) and 0 < value <= 3600 else None
                self.assertEqual(expected, summary["requested_duration_seconds"])
                self.assertEqual(expected, summary["measured_duration_seconds"])
                self.assertEqual(disclosure, summary["duration_assessment"])
                self.assertNotIn("duration_calibration", summary)
                self.assertNotIn(PRIVATE, handler.wfile.getvalue().decode())
                self.assertNotIn("NaN", handler.wfile.getvalue().decode())
                self.assertNotIn("Infinity", handler.wfile.getvalue().decode())
                self.assertIs(False, summary["upload_eligible"])
                self.assertEqual(before, payload)
        for status in ("queued", "processing", "running", "completed", "failed"):
            handler, _ = self.request(payload={**self.payload, "status": status,
                                              "requested_duration_seconds": 360,
                                              "measured_duration_seconds": 318.033})
            summary = self.decoded(handler)
            self.assertEqual(360, summary["requested_duration_seconds"])
            self.assertEqual(318.033, summary["measured_duration_seconds"])
            self.assertEqual(disclosure, summary["duration_assessment"])

    def test_diagnostic_fields_are_fixed_enums_not_errors_or_approval(self):
        fields = ("quality_diagnostic_status", "mix_diagnostic_status", "final_text_check_status")
        for value in ("pass", "fail", "unknown", "not_run", PRIVATE, "approved", None, True, 1, [], {}):
            with self.subTest(value=value):
                payload = {**self.payload, **dict.fromkeys(fields, value),
                           "diagnostics": {"error": PRIVATE}, "thumbnail_status": PRIVATE}
                handler, _ = self.request(payload=payload)
                summary = self.decoded(handler)
                expected = value if isinstance(value, str) and value in {"pass", "fail", "unknown", "not_run"} else "unknown"
                for field in fields:
                    self.assertEqual(expected, summary["qc"][field])
                self.assertEqual("completed", summary["status"])
                self.assertIsNotNone(summary["download"])
                self.assertIs(False, summary["upload_eligible"])
                self.assertNotIn(PRIVATE, handler.wfile.getvalue().decode())
        payload = {key: value for key, value in self.payload.items() if key not in fields}
        handler, _ = self.request(payload=payload)
        for field in fields:
            self.assertEqual("unknown", self.decoded(handler)["qc"][field])

    def test_thumbnail_report_validates_path_without_forwarding_or_claiming_bytes(self):
        valid = f"/app/data/{JOB}/thumbnail.png"
        host_path = str(Path(self.bridge.VIDEO_FACTORY_DATA_ROOT) / JOB / "thumbnail.png")
        for value in (valid, host_path, None, "", PRIVATE, True, 1, [], {},
                      valid + "\n", valid + "?token=secret", valid.replace(JOB, "job_ffffffff"),
                      f"/app/data/{JOB}/../{JOB}/thumbnail.png", "https://example.invalid" + valid):
            with self.subTest(value=value):
                handler, _ = self.request(payload={**self.payload, "thumbnail_path": value})
                summary = self.decoded(handler)
                expected = "reported_absent" if value is None else (
                    "reported_present" if isinstance(value, str) and value in (valid, host_path) else "unknown")
                self.assertEqual(expected, summary["thumbnail_status"])
                self.assertNotIn("thumbnail_path", summary)
                self.assertNotIn(PRIVATE, handler.wfile.getvalue().decode())
                self.assertIs(False, summary["upload_eligible"])
        handler, _ = self.request(payload={key: value for key, value in self.payload.items() if key != "thumbnail_path"})
        self.assertEqual("unknown", self.decoded(handler)["thumbnail_status"])
        for status in ("queued", "running", "failed", "completed"):
            for expiry in (True, None, "false", 0):
                handler, _ = self.request(payload={**self.payload, "status": status,
                                                  "thumbnail_path": valid, "artifacts_expired": expiry})
                self.assertEqual("unknown", self.decoded(handler)["thumbnail_status"])
        handler, _ = self.request(payload={**self.payload, "status": "running", "thumbnail_path": valid})
        self.assertEqual("unknown", self.decoded(handler)["thumbnail_status"])

    def test_status_enums_and_expiry_gate_descriptor_not_qc(self):
        for status in ("queued", "processing", "running", "completed", "failed"):
            for expiry in (False, True, None, 0, 1, "false", "", [], {}):
                with self.subTest(status=status, expiry=expiry):
                    payload = {**self.payload, "status": status, "artifacts_expired": expiry,
                               "upload_qc_status": "pass", "quality_status": "pass"}
                    handler, _ = self.request(payload=payload)
                    summary = self.decoded(handler)
                    self.assertEqual(200, handler.status)
                    self.assertEqual(status, summary["status"])
                    self.assertEqual(status == "completed" and expiry is False, summary["download"] is not None)
                    self.assertIs(False, summary["upload_eligible"])
                    self.assertEqual("reported_unverified", summary["qc"]["assessment"])

    def test_auth_precedes_helper_and_selector_validation(self):
        for path in (ROUTE + "?view=preview", ROUTE + "?view=raw", ROUTE):
            for headers in ({}, {"X-N8N-Bridge-Token": "wrong"}):
                with self.subTest(path=path, headers=headers):
                    handler, helper = self.request(path, headers=headers)
                    self.assertEqual(401, handler.status)
                    self.assertEqual({"ok": False, "error": "unauthorized"}, self.decoded(handler))
                    helper.assert_not_called()
        self.bridge.TOKEN = ""
        handler, helper = self.request()
        self.assertEqual(503, handler.status)
        helper.assert_not_called()

    def test_insecure_no_token_never_claims_header_auth(self):
        self.bridge.TOKEN = ""
        self.bridge.ALLOW_INSECURE = True
        handler, helper = self.request(headers={})
        self.assertEqual(200, handler.status)
        self.assertIsNone(self.decoded(handler)["download"])
        helper.assert_called_once()
        # Raw development behavior remains untouched.
        handler, _ = self.request(ROUTE, headers={})
        self.assertEqual(self.payload, self.decoded(handler))

    def test_invalid_selector_never_falls_back_to_raw(self):
        for query in ("", "view", "view=", "view=raw", "view=Preview", "view=preview&view=preview",
                      "view=preview&view=raw", "view=raw&view=preview", "other=preview",
                      "view=preview&other=x", "view=preview&", "view=preview%00", "view=%ZZ",
                      "view=preview#fragment", "view=preview\n"):
            with self.subTest(query=query):
                handler, helper = self.request(ROUTE + "?" + query)
                self.assertEqual(400, handler.status)
                self.assertEqual({"ok": False, "error": "invalid_preview_request"}, self.decoded(handler))
                helper.assert_not_called()

    def test_strict_request_id_rejects_before_helper(self):
        for job_id in ("", "job_12ABCDEf", "job_1234567", "job_123456789", "legacy_job", "../secret",
                       JOB + "/extra", "%6aob_12abcdef", JOB + "%0a", " " + JOB, JOB + "\n"):
            with self.subTest(job_id=job_id):
                handler, helper = self.request("/videojob/status/" + job_id + "?view=preview")
                self.assertEqual(400, handler.status)
                helper.assert_not_called()

    def test_identity_status_and_payload_shape_errors_are_fixed_safe(self):
        cases = [[], "private", None, {}, {**self.payload, "ok": 1}]
        cases += [{**self.payload, "job_id": value} for value in ("job_abcdef12", PRIVATE, None, [], 1)]
        cases += [{**self.payload, "status": value} for value in (PRIVATE, "unknown", "Completed", None, [], {}, True)]
        for payload in cases:
            with self.subTest(payload_type=type(payload).__name__):
                handler, _ = self.request(payload=payload)
                self.assertEqual(502, handler.status)
                self.assertEqual({"ok": False, "error": "preview_status_unavailable"}, self.decoded(handler))

    def test_helper_failures_do_not_echo_errors_stderr_or_status_code(self):
        for rc in (1, 6, 124):
            for status_code in (400, 401, 404, 410, 503, 200, PRIVATE, []):
                handler, _ = self.request(rc=rc, payload={**self.payload, "status_code": status_code})
                self.assertEqual(504 if rc == 124 else 502, handler.status)
                self.assertEqual({"ok": False, "error": "preview_status_unavailable"}, self.decoded(handler))
        for exception in (OSError(PRIVATE), RuntimeError(PRIVATE), ValueError(PRIVATE)):
            handler, _ = self.request(exception=exception)
            self.assertEqual(502, handler.status)
            self.assertEqual({"ok": False, "error": "preview_status_unavailable"}, self.decoded(handler))

    def test_malformed_optional_fields_do_not_become_prose_or_approval(self):
        for value in (PRIVATE, None, True, 1, [], {}, "approved"):
            handler, _ = self.request(payload={**self.payload, "quality_status": value, "upload_qc_status": value,
                                              "seo": value})
            summary = self.decoded(handler)
            self.assertEqual("unknown", summary["qc"]["upload_qc_status"])
            self.assertEqual("unknown", summary["qc"]["quality_status"])
            self.assertEqual({"assessment": "unassessed", "title_present": False,
                              "thumbnail_text_present": False, "pinned_comment_present": False}, summary["seo"])
        for value in ("", " \n", None, True, 1, [], {}):
            handler, _ = self.request(payload={**self.payload, "seo": {name: value for name in (
                "youtube_title", "thumbnail_text", "pinned_comment")}})
            self.assertFalse(self.decoded(handler)["seo"]["title_present"])

    def test_raw_legacy_status_id_payload_and_http_mapping_unchanged(self):
        for rc, code in ((0, 200), (6, 410)):
            payload = {**self.payload, "status_code": 410}
            handler, helper = self.request("/videojob/status/legacy_job", payload=payload, rc=rc)
            self.assertEqual(code, handler.status)
            self.assertEqual(payload, self.decoded(handler))
            helper.assert_called_once_with([self.bridge.VIDEOJOB_BIN, "status", "--job-id", "legacy_job"])

    def test_download_route_still_delegates_to_streaming_proxy(self):
        handler = FakeHandler(f"/videojob/download/{JOB}", {"X-N8N-Bridge-Token": "fixture-token"})
        with patch.object(self.bridge, "_stream_video_download") as stream, patch.object(self.bridge, "_run_json_command") as helper:
            self.bridge.Handler.do_GET(handler)
        stream.assert_called_once_with(handler, JOB)
        helper.assert_not_called()
        self.assertEqual(b"", handler.wfile.getvalue())


if __name__ == "__main__":
    unittest.main()
