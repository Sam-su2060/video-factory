import importlib.machinery
import importlib.util
from concurrent.futures import ThreadPoolExecutor
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
import urllib.error
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]


def load_uploader():
    loader = importlib.machinery.SourceFileLoader("youtube_delivery_test", str(ROOT / "scripts/youtube-upload"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class YoutubeDeliveryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.job = Path(self.tmp.name) / "job_12345678"
        self.job.mkdir()
        self.file = self.job / "output_youtube.mp4"
        self.file.write_bytes(b"0123456789")
        (self.job / "status.json").write_text('{"status":"completed"}')
        (self.job / "delivery.json").write_text('{"schema_version":1,"telegram":{"status":"sent","message_id":7},"youtube":{"status":"disabled","video_id":null}}')
        self.uploader = load_uploader()
        # Isolate the existing delivery state machine; real admission is covered
        # end to end in test_upload_qc.py with current-artifact fixtures.
        qc = patch.object(self.uploader, "require_upload_qc", return_value={"binding_digest": "fixture-qc"})
        qc.start()
        self.addCleanup(qc.stop)
        self.metadata = {"snippet": {"title": "Fixture"}, "status": {"privacyStatus": "private"}}
        self.token = Mock(return_value="test-token")
        self.calls = []

    def request(self, url, *, method, token, data=None, headers=None, timeout_secs=120):
        self.calls.append((method, url, headers, data))
        if method == "GET":
            return 200, {"items": [{"id": "channel-test"}]}, {}
        if method == "POST":
            return 200, {}, {"location": "https://www.googleapis.com/upload/youtube/v3/videos?upload_id=fixture-session"}
        if headers.get("Content-Range", "").startswith("bytes */"):
            return 200, {"id": "video-test"}, {}
        state = json.loads((self.job / "delivery.json").read_text())
        self.assertTrue(state["youtube"]["session_uri"])
        self.assertEqual("channel-test", state["youtube"]["channel_id"])
        self.assertEqual(0o600, (self.job / "delivery.json").stat().st_mode & 0o777)
        return 200, {"id": "video-test"}, {}

    def upload(self, **kwargs):
        return self.uploader.upload_video(self.job, self.file, self.metadata, self.token, **kwargs)

    def test_success_persists_identity_and_preserves_telegram_state(self):
        with patch.object(self.uploader, "youtube_request", side_effect=self.request):
            result = self.upload()
        state = json.loads((self.job / "delivery.json").read_text())
        self.assertEqual("video-test", result["video_id"])
        self.assertEqual(7, state["telegram"]["message_id"])
        self.assertEqual("awaiting_review", state["youtube"]["review_state"])
        self.assertNotIn("session_uri", state["youtube"])
        self.assertNotIn("test-token", json.dumps(state))

    def test_repeated_upload_returns_existing_id_even_when_media_expired(self):
        with patch.object(self.uploader, "youtube_request", side_effect=self.request):
            self.upload()
        self.file.unlink()
        self.token.reset_mock()
        with patch.object(self.uploader, "youtube_request") as request:
            result = self.upload()
            request.assert_not_called()
        self.token.assert_not_called()
        self.assertTrue(result["reused"])

    def test_explicit_none_injections_preserve_uploaded_id_discovery_without_qc(self):
        with patch.object(self.uploader, "youtube_request", side_effect=self.request):
            self.upload()
        before = (self.job / "delivery.json").read_bytes()
        self.file.unlink()
        self.token.reset_mock()
        with patch.object(self.uploader, "require_upload_qc", side_effect=AssertionError("QC forbidden")), \
                patch.object(self.uploader, "youtube_request", side_effect=AssertionError("network forbidden")):
            result = self.upload(attachment_transport=None, attachment_request=None, attachment_backend=None)
        self.assertTrue(result["reused"])
        self.assertEqual(before, (self.job / "delivery.json").read_bytes())
        self.token.assert_not_called()

    def test_concurrent_uploaders_create_one_session(self):
        with patch.object(self.uploader, "youtube_request", side_effect=self.request):
            with ThreadPoolExecutor(2) as pool:
                results = list(pool.map(lambda _: self.upload(), range(2)))
        self.assertEqual(1, sum(method == "POST" for method, *_ in self.calls))
        self.assertEqual({"video-test"}, {r["video_id"] for r in results})

    def test_lost_final_response_is_reconciled_not_uploaded_again(self):
        def interrupted(url, **kwargs):
            if kwargs["method"] == "PUT":
                raise urllib.error.URLError("lost response")
            return self.request(url, **kwargs)

        with patch.object(self.uploader, "youtube_request", side_effect=interrupted):
            with self.assertRaises(self.uploader.UploadError):
                self.upload()
        self.calls.clear()
        with patch.object(self.uploader, "youtube_request", side_effect=self.request):
            result = self.upload()
        self.assertEqual("video-test", result["video_id"])
        self.assertFalse(any(method == "POST" for method, *_ in self.calls))
        self.assertEqual(1, sum(method == "PUT" for method, *_ in self.calls))

    def test_partial_upload_resumes_only_remaining_bytes(self):
        def interrupted(url, **kwargs):
            if kwargs["method"] == "PUT":
                raise urllib.error.URLError("interrupted")
            return self.request(url, **kwargs)
        with patch.object(self.uploader, "youtube_request", side_effect=interrupted):
            with self.assertRaises(self.uploader.UploadError):
                self.upload()
        remaining = []

        def resumed(url, **kwargs):
            if kwargs["method"] == "PUT":
                if kwargs["headers"].get("Content-Range", "").startswith("bytes */"):
                    return 308, {}, {"range": "bytes=0-2"}
                remaining.append(kwargs["data"].read())
                self.assertEqual("bytes 3-9/10", kwargs["headers"]["Content-Range"])
                return 200, {"id": "resumed-video"}, {}
            return self.request(url, **kwargs)
        with patch.object(self.uploader, "youtube_request", side_effect=resumed):
            self.assertEqual("resumed-video", self.upload()["video_id"])
        self.assertEqual([b"3456789"], remaining)

    def test_expired_or_unknown_session_never_starts_another_insert(self):
        state = {"youtube": {"status": "resumable", "session_uri": "https://www.googleapis.com/upload/youtube/v3/videos?upload_id=old",
                             "channel_id": "channel-test", "size_bytes": 10, "media_sha256": self.uploader.file_sha256(self.file),
                             "metadata_sha256": self.uploader.digest(self.metadata)}}
        (self.job / "delivery.json").write_text(json.dumps(state))
        expired = urllib.error.HTTPError("https://www.googleapis.com", 404, "Expired", {}, io.BytesIO(b"{}"))
        self.addCleanup(expired.close)

        def request(url, **kwargs):
            if kwargs["method"] == "PUT":
                raise expired
            return self.request(url, **kwargs)
        with patch.object(self.uploader, "youtube_request", side_effect=request):
            with self.assertRaises(self.uploader.UploadError):
                self.upload()
        self.assertFalse(any(m == "POST" for m, *_ in self.calls))
        self.assertEqual("needs_reconciliation", json.loads((self.job / "delivery.json").read_text())["youtube"]["status"])

    def test_changed_media_requires_explicit_new_upload(self):
        with patch.object(self.uploader, "youtube_request", side_effect=self.request):
            self.upload()
            self.file.write_bytes(b"different revision")
            with self.assertRaises(self.uploader.StateConflict):
                self.upload()

    def test_force_retains_prior_upload_history(self):
        with patch.object(self.uploader, "youtube_request", side_effect=self.request):
            self.upload()
            self.upload(force=True)
        state = json.loads((self.job / "delivery.json").read_text())
        self.assertEqual("video-test", state["youtube"]["history"][0]["video_id"])
        self.assertEqual(2, sum(m == "POST" for m, *_ in self.calls))

    def test_corrupt_delivery_state_does_not_create_upload(self):
        (self.job / "delivery.json").write_text("invalid")
        with patch.object(self.uploader, "youtube_request") as request:
            with self.assertRaises(self.uploader.StateError):
                self.upload()
            request.assert_not_called()

    def test_bad_session_host_never_receives_credentials(self):
        (self.job / "delivery.json").write_text('{"youtube":{"status":"resumable","session_uri":"http://127.0.0.1/private"}}')
        with patch.object(self.uploader, "youtube_request") as request:
            with self.assertRaises(self.uploader.UploadError):
                self.upload()
            request.assert_not_called()

    def test_unknown_channel_blocks_insert(self):
        with patch.object(self.uploader, "youtube_request", return_value=(200, {"items": []}, {})) as request:
            with self.assertRaises(self.uploader.UploadError):
                self.upload()
        self.assertEqual(1, request.call_count)
        self.assertEqual("GET", request.call_args.kwargs["method"])

    def test_exception_details_do_not_leak_tokens_or_session_urls(self):
        def interrupted(url, **kwargs):
            if kwargs["method"] == "PUT":
                raise urllib.error.URLError("private-token-value https://example.invalid/session-secret")
            return self.request(url, **kwargs)
        with patch.object(self.uploader, "youtube_request", side_effect=interrupted):
            with self.assertRaises(self.uploader.UploadError) as error:
                self.upload()
        self.assertNotIn("private-token-value", str(error.exception))
        self.assertNotIn("session-secret", (self.job / "delivery.json").read_text())

    def test_new_upload_refused_during_drain_without_remote_call(self):
        (self.job.parent / ".draining").touch()
        with patch.object(self.uploader, "youtube_request") as request:
            with self.assertRaises(self.uploader.UploadError) as error:
                self.upload()
            request.assert_not_called()
        self.assertEqual(503, error.exception.status_code)

    def test_low_level_status_probe_handles_urllib_308(self):
        response = urllib.error.HTTPError("https://www.googleapis.com", 308, "Incomplete", {"Range": "bytes=0-2"}, io.BytesIO(b""))
        with patch.object(self.uploader.urllib.request, "urlopen", side_effect=response):
            code, payload, headers = self.uploader.youtube_request("https://www.googleapis.com/upload/youtube/v3/videos", method="PUT", token="fixture", data=b"")
        self.assertEqual(308, code)
        self.assertEqual("bytes=0-2", headers["range"])

    def test_lost_insert_response_requires_reconciliation_before_another_insert(self):
        def interrupted(url, **kwargs):
            if kwargs["method"] == "POST":
                raise urllib.error.URLError("lost session location")
            return self.request(url, **kwargs)
        with patch.object(self.uploader, "youtube_request", side_effect=interrupted):
            with self.assertRaises(self.uploader.UploadError):
                self.upload()
        with patch.object(self.uploader, "youtube_request") as request:
            with self.assertRaises(self.uploader.UploadError) as error:
                self.upload()
            request.assert_not_called()
        self.assertEqual("needs_reconciliation", error.exception.state)

    def test_legacy_factory_job_is_not_blindly_reuploaded(self):
        (self.job / "delivery.json").write_text('{"youtube":{"status":"disabled","video_id":null}}')
        with patch.object(self.uploader, "youtube_request") as request:
            with self.assertRaises(self.uploader.UploadError) as error:
                self.upload()
            request.assert_not_called()
        self.assertEqual(409, error.exception.status_code)

    def test_missing_factory_lifecycle_does_not_start_an_upload(self):
        (self.job / "status.json").unlink()
        with patch.object(self.uploader, "youtube_request") as request:
            with self.assertRaises(self.uploader.UploadError) as error:
                self.upload()
            request.assert_not_called()
        self.assertEqual(503, error.exception.status_code)

    def test_thumbnail_and_captions_upload_idempotently_and_preserve_video_id_on_failure(self):
        thumb = self.job / "thumbnail.png"
        thumb.write_bytes(b"\x89PNG\r\n\x1a\n" + b"x" * 32)
        srt = self.job / "subtitles.srt"
        srt.write_text("1\n00:00:00,000 --> 00:00:02,000\nHello world.\n", encoding="utf-8")

        def req(url, *, method, token, data=None, headers=None, timeout_secs=120):
            if "thumbnails/set" in url:
                self.calls.append((method, url, headers, data))
                return 200, {"items": [{}]}, {}
            if "/youtube/v3/captions" in url:
                self.calls.append((method, url, headers, data))
                return 200, {"id": "cap-123"}, {}
            return self.request(url, method=method, token=token, data=data, headers=headers, timeout_secs=timeout_secs)

        with patch.object(self.uploader, "youtube_request", side_effect=req):
            result = self.upload(thumbnail_path=thumb, captions_path=srt)
        self.assertEqual("video-test", result["video_id"])
        self.assertEqual("uploaded", result["attachments"]["thumbnail"]["status"])
        self.assertFalse(result["attachments"]["thumbnail"]["reused"])
        self.assertEqual("uploaded", result["attachments"]["captions"]["status"])
        self.assertFalse(result["attachments"]["captions"]["reused"])
        state = json.loads((self.job / "delivery.json").read_text())
        self.assertEqual("cap-123", state["youtube"]["live_attachments"]["captions"]["caption_id"])

        # Replay with unchanged files skips both token fetch and network calls.
        self.calls.clear()
        self.token.reset_mock()
        with patch.object(self.uploader, "youtube_request", side_effect=AssertionError("replay must not hit network")):
            replayed = self.upload(thumbnail_path=thumb, captions_path=srt)
        self.token.assert_not_called()
        self.assertTrue(replayed["reused"])
        self.assertTrue(replayed["attachments"]["thumbnail"]["reused"])
        self.assertTrue(replayed["attachments"]["captions"]["reused"])

        # Updated captions upload retries only captions on existing video_id without re-uploading video.
        srt.write_text("1\n00:00:00,000 --> 00:00:02,500\nUpdated line.\n", encoding="utf-8")
        caption_err = urllib.error.HTTPError("https://www.googleapis.com", 500, "Caption failure", {}, io.BytesIO(b"{}"))
        self.addCleanup(caption_err.close)

        def fail_caption(url, *, method, token, data=None, headers=None, timeout_secs=120):
            if "/youtube/v3/captions" in url:
                raise caption_err
            raise AssertionError("only caption upload should be attempted")

        with patch.object(self.uploader, "youtube_request", side_effect=fail_caption):
            with self.assertRaises(self.uploader.UploadError) as err:
                self.upload(thumbnail_path=thumb, captions_path=srt)
        self.assertEqual("attachment_failed", err.exception.state)
        self.assertEqual("video-test", err.exception.extra["video_id"])
        self.assertEqual("https://www.youtube.com/watch?v=video-test", err.exception.extra["url"])
        self.assertEqual("uploaded", err.exception.extra["attachments"]["thumbnail"]["status"])
        self.assertEqual("failed", err.exception.extra["attachments"]["captions"]["status"])
        state = json.loads((self.job / "delivery.json").read_text())
        self.assertEqual("uploaded", state["youtube"]["status"])
        self.assertEqual("video-test", state["youtube"]["video_id"])
        self.assertEqual("failed", state["youtube"]["live_attachments"]["captions"]["status"])

    def _uploaded_with_attachments(self):
        thumb = self.job / "thumbnail.png"
        thumb.write_bytes(b"\x89PNG\r\n\x1a\n" + b"g" * 32)
        srt = self.job / "subtitles.srt"
        srt.write_text("1\n00:00:00,000 --> 00:00:02,000\nGate check.\n", encoding="utf-8")
        with patch.object(self.uploader, "youtube_request", side_effect=self.request):
            self.upload()
        return thumb, srt

    def test_attachment_writes_on_an_existing_video_need_a_current_job_and_open_admission(self):
        thumb, srt = self._uploaded_with_attachments()
        cases = (
            ('{"status":"completed","artifacts_expired":true}', False, 410),
            ('{"status":"failed"}', False, 409),
            ('{"status":"completed"}', True, 503),
        )
        for status, drained, code in cases:
            with self.subTest(status=status, drained=drained):
                (self.job / "status.json").write_text(status)
                drain = self.job.parent / ".draining"
                if drained:
                    drain.write_text("{}")
                self.token.reset_mock()
                with patch.object(self.uploader, "youtube_request", side_effect=AssertionError("network forbidden")), \
                        self.assertRaises(self.uploader.UploadError) as err:
                    self.upload(thumbnail_path=thumb, captions_path=srt)
                self.assertEqual(code, err.exception.status_code)
                self.token.assert_not_called()
                drain.unlink(missing_ok=True)
        # A plain ID lookup still works for an expired job.
        (self.job / "status.json").write_text('{"status":"completed","artifacts_expired":true}')
        with patch.object(self.uploader, "youtube_request", side_effect=AssertionError("network forbidden")):
            self.assertTrue(self.upload()["reused"])

    def test_caption_retry_adopts_a_track_stored_before_the_reply_was_lost(self):
        _, srt = self._uploaded_with_attachments()
        sent = []

        def lost_reply(url, *, method, token, data=None, headers=None, timeout_secs=120):
            sent.append(method)
            raise TimeoutError("reply lost")

        with patch.object(self.uploader, "youtube_request", side_effect=lost_reply), \
                self.assertRaises(self.uploader.UploadError):
            self.upload(captions_path=srt)
        self.assertEqual(["POST"], sent)

        def listing(url, *, method, token, data=None, headers=None, timeout_secs=120):
            self.assertEqual("GET", method, "the retry must not insert the captions again")
            return 200, {"items": [{"id": "cap-stored", "snippet": {"language": "en", "name": "English"}}]}, {}

        with patch.object(self.uploader, "youtube_request", side_effect=listing):
            result = self.upload(captions_path=srt)
        self.assertEqual("uploaded", result["attachments"]["captions"]["status"])
        captions = json.loads((self.job / "delivery.json").read_text())["youtube"]["live_attachments"]["captions"]
        self.assertEqual(("cap-stored", True), (captions["caption_id"], captions["reconciled"]))

    def test_attachment_bytes_must_match_the_checked_file(self):
        thumb = self.job / "thumbnail.png"
        thumb.write_bytes(b"\x89PNG\r\n\x1a\n" + b"n" * 32)
        delivery, youtube = {}, {}
        with patch.object(self.uploader, "youtube_request", return_value=(200, {}, {})) as request, \
                self.assertRaises(self.uploader.UploadError):
            self.uploader._sync_live_attachments_locked(
                delivery, youtube, lambda: None, video_id="video-test",
                thumbnail_info=(thumb, thumb.stat().st_size, "0" * 64), token_factory=self.token)
        request.assert_not_called()
        self.assertEqual("failed", youtube["live_attachments"]["thumbnail"]["status"])

    def test_thumbnail_403_does_not_block_captions_and_surfaces_safe_hint_and_video_id(self):
        thumb = self.job / "thumbnail.png"
        thumb.write_bytes(b"\x89PNG\r\n\x1a\n" + b"t" * 32)
        srt = self.job / "subtitles.srt"
        srt.write_text("1\n00:00:00,000 --> 00:00:02,000\nHello captions.\n", encoding="utf-8")

        raw_body = json.dumps({
            "error": {
                "code": 403,
                "message": "Untrusted secret Bearer ya29.secret-token https://evil.example/leak",
                "errors": [{"reason": "forbidden", "domain": "youtube.thumbnail"}],
            }
        }).encode("utf-8")
        thumb_err = urllib.error.HTTPError("https://www.googleapis.com", 403, "Forbidden", {}, io.BytesIO(raw_body))
        self.addCleanup(thumb_err.close)

        def req_fail_thumb(url, *, method, token, data=None, headers=None, timeout_secs=120):
            if "thumbnails/set" in url:
                raise thumb_err
            if "/youtube/v3/captions" in url:
                return 200, {"id": "cap-after-thumb-403"}, {}
            return self.request(url, method=method, token=token, data=data, headers=headers, timeout_secs=timeout_secs)

        with patch.object(self.uploader, "youtube_request", side_effect=req_fail_thumb):
            with self.assertRaises(self.uploader.UploadError) as err:
                self.upload(thumbnail_path=thumb, captions_path=srt)

        self.assertEqual(403, err.exception.status_code)
        self.assertEqual("attachment_failed", err.exception.state)
        self.assertIn("Intermediate features", str(err.exception))
        self.assertNotIn("ya29.secret-token", str(err.exception))
        self.assertNotIn("evil.example", str(err.exception))
        self.assertEqual("video-test", err.exception.extra["video_id"])
        self.assertEqual("https://www.youtube.com/watch?v=video-test", err.exception.extra["url"])
        self.assertEqual("failed", err.exception.extra["attachments"]["thumbnail"]["status"])
        self.assertEqual("forbidden", err.exception.extra["attachments"]["thumbnail"]["reason"])
        self.assertEqual("uploaded", err.exception.extra["attachments"]["captions"]["status"])

        state = json.loads((self.job / "delivery.json").read_text())
        self.assertEqual("uploaded", state["youtube"]["status"])
        self.assertEqual("video-test", state["youtube"]["video_id"])
        self.assertEqual("failed", state["youtube"]["live_attachments"]["thumbnail"]["status"])
        self.assertEqual("forbidden", state["youtube"]["live_attachments"]["thumbnail"]["error_reason"])
        self.assertNotIn("ya29.secret-token", state["youtube"]["live_attachments"]["thumbnail"]["last_error"])
        self.assertEqual("uploaded", state["youtube"]["live_attachments"]["captions"]["status"])
        self.assertEqual("cap-after-thumb-403", state["youtube"]["live_attachments"]["captions"]["caption_id"])

        # Retry after enabling Intermediate features uploads only the thumbnail and reuses video + captions.
        def req_retry_thumb_only(url, *, method, token, data=None, headers=None, timeout_secs=120):
            if "thumbnails/set" in url:
                return 200, {"items": [{}]}, {}
            raise AssertionError(f"unexpected request on retry: {method} {url}")

        with patch.object(self.uploader, "youtube_request", side_effect=req_retry_thumb_only):
            retried = self.upload(thumbnail_path=thumb, captions_path=srt)
        self.assertTrue(retried["reused"])
        self.assertEqual("video-test", retried["video_id"])
        self.assertEqual("uploaded", retried["attachments"]["thumbnail"]["status"])
        self.assertFalse(retried["attachments"]["thumbnail"]["reused"])
        self.assertTrue(retried["attachments"]["captions"]["reused"])

    def test_attachment_error_classifier_maps_oauth_scope_and_redacts_untrusted_reason(self):
        scope_body = json.dumps({"error": {"errors": [{"reason": "insufficientPermissions"}]}}).encode("utf-8")
        scope_err = urllib.error.HTTPError("https://www.googleapis.com", 403, "Forbidden", {}, io.BytesIO(scope_body))
        self.addCleanup(scope_err.close)
        code, reason, hint = self.uploader._classify_youtube_attachment_error(scope_err, kind="captions")
        self.assertEqual((403, "insufficientPermissions"), (code, reason))
        self.assertIn("youtube.force-ssl", hint)

        bad_body = json.dumps({"error": {"errors": [{"reason": "bad reason Bearer ya29.leak https://x.test"}]}}).encode("utf-8")
        bad_err = urllib.error.HTTPError("https://www.googleapis.com", 400, "Bad Request", {}, io.BytesIO(bad_body))
        self.addCleanup(bad_err.close)
        code2, reason2, hint2 = self.uploader._classify_youtube_attachment_error(bad_err, kind="thumbnail")
        self.assertEqual((400, "", "HTTP 400"), (code2, reason2, hint2))

    def test_attachment_validation_rejects_oversized_and_symlink(self):
        big_thumb = self.job / "big.png"
        big_thumb.write_bytes(b"x" * (self.uploader.MAX_THUMBNAIL_BYTES + 1))
        with self.assertRaises(self.uploader.UploadError):
            self.upload(thumbnail_path=big_thumb)

        link_thumb = self.job / "link.png"
        real_thumb = self.job / "real.png"
        real_thumb.write_bytes(b"png")
        link_thumb.symlink_to(real_thumb)
        with self.assertRaises(self.uploader.UploadError):
            self.upload(thumbnail_path=link_thumb)

    def test_bridge_youtube_upload_forwards_thumbnail_and_captions_when_requested(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("bridge_attach_test", ROOT / "scripts" / "n8n_bridge.py")
        bridge = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bridge)
        bridge.VIDEO_FACTORY_DATA_ROOT = str(self.job.parent)
        (self.job / "seo.json").write_text("{}")
        (self.job / "status.json").write_text(json.dumps({
            "status": "completed",
            "seo": {"youtube_title": "Test Title", "youtube_description": "Desc"},
        }))
        (self.job / "thumbnail.png").write_bytes(b"png")
        (self.job / "subtitles.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nHi\n", encoding="utf-8")

        cmd, _ = bridge._build_youtube_upload({
            "job_id": self.job.name,
            "dry_run": True,
            "upload_thumbnail": True,
            "upload_captions": True,
            "caption_language": "en-US",
        })
        self.assertIn("--thumbnail", cmd)
        self.assertIn(str((self.job / "thumbnail.png").resolve()), cmd)
        self.assertIn("--captions", cmd)
        self.assertIn(str((self.job / "subtitles.srt").resolve()), cmd)
        self.assertIn("en-US", cmd)

        (self.job / "thumbnail.png").unlink()
        with self.assertRaises(bridge.BridgeRequestError) as err:
            bridge._build_youtube_upload({"job_id": self.job.name, "dry_run": True, "upload_thumbnail": True})
        self.assertEqual(404, err.exception.status_code)


if __name__ == "__main__":
    unittest.main()
