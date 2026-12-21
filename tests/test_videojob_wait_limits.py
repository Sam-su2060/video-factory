from contextlib import contextmanager
import importlib.util
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError


ROOT = Path(__file__).resolve().parents[1]
VIDEOJOB_PATH = ROOT / "scripts" / "videojob.py"


def load_videojob_module():
    spec = importlib.util.spec_from_file_location("videojob_under_test", VIDEOJOB_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PollClock:
    def __init__(self):
        self.now = 0
        self.requests = []

    def sleep(self, seconds):
        self.now += seconds

    @contextmanager
    def mock_requests(self, videojob, responses):
        responses = iter(responses)

        def request(*args, **kwargs):
            self.requests.append(self.now)
            response = next(responses)
            if isinstance(response, Exception):
                raise response
            return response

        with patch.object(videojob, "time", SimpleNamespace(
            time=lambda: self.now, monotonic=lambda: self.now, sleep=self.sleep,
        )), patch.object(videojob, "request_json", side_effect=request):
            yield

    def run(self, videojob, responses, wait_secs, poll_interval):
        with self.mock_requests(videojob, responses):
            return videojob.wait_for_job("job_abc12345", wait_secs, poll_interval)


class VideoJobWaitLimitsTest(unittest.TestCase):
    def rate_limited(self, retry_after=None):
        headers = {"Retry-After": retry_after} if retry_after is not None else {}
        error = HTTPError("/status/job_abc12345", 429, "Too Many Requests", headers, BytesIO())
        self.addCleanup(error.close)
        return error

    def test_cli_poll_defaults(self):
        parser = load_videojob_module().build_parser()
        for argv in (["run", "--topic", "Fixture"], ["wait", "--job-id", "job_abc12345"]):
            with self.subTest(argv=argv):
                self.assertEqual(15, parser.parse_args(argv).poll_interval)

    def test_poll_floor_and_longer_override(self):
        for interval, expected in ((1, 10), (20, 20)):
            with self.subTest(interval=interval):
                clock = PollClock()
                done = {"status": "completed"}
                result = clock.run(load_videojob_module(), [{"status": "running"}, done], 25, interval)
                self.assertEqual(done, result)
                self.assertEqual([0, expected], clock.requests)

    def test_transient_status_error_does_not_bypass_wait_floor(self):
        clock = PollClock()
        done = {"status": "completed"}
        result = clock.run(load_videojob_module(), [TimeoutError("status unavailable"), done], 30, 1)
        self.assertEqual(done, result)
        self.assertEqual([0, 10], clock.requests)

    def test_status_429_is_raised_without_inner_retry(self):
        videojob = load_videojob_module()
        error = self.rate_limited()
        with patch.object(videojob, "request_json", side_effect=error) as request, \
             patch.object(videojob.time, "sleep") as sleep, self.assertRaises(HTTPError) as raised:
            videojob.status_job("job_abc12345")
        self.assertIs(error, raised.exception)
        request.assert_called_once()
        sleep.assert_not_called()

    def test_wait_honors_retry_after_without_shortening_poll_interval(self):
        for header, expected in ((None, 10), ("invalid", 10), ("2", 10), ("25", 25),
                                 ("Thu, 01 Jan 1970 00:00:25 GMT", 25)):
            with self.subTest(header=header):
                clock = PollClock()
                failed = {"status": "failed", "error": "render failed"}
                result = clock.run(load_videojob_module(), [self.rate_limited(header), failed], 40, 1)
                self.assertEqual(failed, result)
                self.assertEqual([0, expected], clock.requests)

    def run_reuse(self, responses):
        videojob = load_videojob_module()
        clock = PollClock()
        job_id = "job_abc12345"
        done = {"status": "completed"}
        args = videojob.build_parser().parse_args(["run", "--topic", "Fixture", "--poll-interval", "1"])
        with clock.mock_requests(videojob, [*responses, done]), \
             patch.object(videojob, "_load_state", return_value={"job_id": job_id}), \
             patch.object(videojob, "_same_reuse_scope", return_value=True), \
             patch.object(videojob, "start_job_with_retries") as start, \
             patch.object(videojob, "_emit_wait_result", return_value=0) as emit:
            self.assertEqual(0, args.func(args))
        start.assert_not_called()
        emit.assert_called_once_with(job_id, done)
        return clock.requests

    def test_run_carries_reuse_check_rate_limit_into_wait(self):
        self.assertEqual([0, 25], self.run_reuse([self.rate_limited("25")]))

    def test_run_reuse_nonterminal_status_delays_first_wait_poll_one_interval(self):
        # Regression: the reuse check had just polled, so the wait must not poll again at t=0.
        self.assertEqual([0, 10], self.run_reuse([{"status": "running"}]))

    def test_run_reuse_failed_status_check_delays_first_wait_poll_one_interval(self):
        # Regression: a non-429 reuse-check failure keeps the job but still delays one interval.
        self.assertEqual([0, 0.5, 10.5], self.run_reuse([TimeoutError("status unavailable")] * 2))

    def test_retry_after_cannot_extend_wait_deadline_and_preserves_last_status(self):
        clock = PollClock()
        result = clock.run(load_videojob_module(), [
            {"status": "running", "stage": "render"}, self.rate_limited("60"),
        ], 12, 1)
        self.assertEqual([0, 10], clock.requests)
        self.assertEqual(12, clock.now)
        self.assertEqual({"status": "running", "stage": "render", "timed_out": True,
                          "error": "HTTP Error 429: Too Many Requests"}, result)

    def test_requested_n8n_wait_window_is_not_capped_to_30_minutes(self):
        videojob = load_videojob_module()

        self.assertEqual(2400, videojob._bounded_wait_secs(2400))

    def test_wait_window_still_has_upper_safety_bound(self):
        videojob = load_videojob_module()

        self.assertEqual(videojob.MAX_WAIT_SECS, videojob._bounded_wait_secs(videojob.MAX_WAIT_SECS + 1))

    def test_completed_wait_result_includes_seo_metadata_from_status(self):
        videojob = load_videojob_module()
        captured = {}
        seo = {"youtube_title": "Generated SEO Title", "youtube_tags": ["AI", "SRE"]}

        videojob.download_job = lambda job_id, out_path: out_path

        def fake_emit(payload, code=0):
            captured["payload"] = payload
            captured["code"] = code
            return code

        videojob.emit = fake_emit

        code = videojob._emit_wait_result(
            "job_abc12345",
            {
                "status": "completed",
                "stage": "finalize",
                "output_size_bytes": 123,
                "download_endpoint": "/download/job_abc12345",
                "seo": seo,
            },
        )

        self.assertEqual(0, code)
        self.assertEqual(seo, captured["payload"]["seo"])

    def test_run_handles_start_exception_without_same_topic_unbound_local(self):
        videojob = load_videojob_module()
        captured = {}

        def fake_emit(payload, code=0):
            captured["payload"] = payload
            captured["code"] = code
            return code

        args = videojob.build_parser().parse_args(["run", "--topic", "Fresh Topic"])
        with patch.object(videojob, "_load_state", return_value={}), \
             patch.object(videojob, "_same_reuse_scope", return_value=False), \
             patch.object(videojob, "start_job_with_retries", side_effect=TimeoutError("start timed out")), \
             patch.object(videojob, "emit", side_effect=fake_emit):
            rc = args.func(args)
        self.assertEqual(3, rc)
        self.assertEqual({"ok": False, "error": "start timed out"}, captured["payload"])


    def test_run_never_reports_a_finished_job_for_a_new_request_that_timed_out(self):
        videojob = load_videojob_module()
        captured = {}

        def fake_emit(payload, code=0):
            captured["payload"] = payload
            return code

        args = videojob.build_parser().parse_args(["run", "--topic", "Fresh Topic"])
        with patch.object(videojob, "_load_state", return_value={"job_id": "job_0ld00000"}), \
             patch.object(videojob, "_same_reuse_scope", return_value=True), \
             patch.object(videojob, "status_job", return_value={"status": "completed"}), \
             patch.object(videojob, "start_job_with_retries", side_effect=TimeoutError("start timed out")), \
             patch.object(videojob, "wait_for_job") as wait, \
             patch.object(videojob, "emit", side_effect=fake_emit):
            rc = args.func(args)
        self.assertEqual(3, rc)
        wait.assert_not_called()
        self.assertEqual({"ok": False, "error": "start timed out"}, captured["payload"])

    def test_short_download_keeps_the_previous_file(self):
        import http.server
        import threading

        class Short(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Length", "100")
                self.end_headers()
                self.wfile.write(b"ABCD")

            def log_message(self, *_):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Short)
        threading.Thread(target=server.handle_request, daemon=True).start()
        self.addCleanup(server.server_close)
        videojob = load_videojob_module()
        videojob.BASE_URL = f"http://127.0.0.1:{server.server_address[1]}"
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "job.mp4"
            out.write_bytes(b"good video")
            with self.assertRaisesRegex(OSError, "incomplete download"):
                videojob.download_job("job_abc12345", str(out))
            self.assertEqual(b"good video", out.read_bytes())
            self.assertEqual(["job.mp4"], [p.name for p in Path(tmp).iterdir()])

if __name__ == "__main__":
    unittest.main()
