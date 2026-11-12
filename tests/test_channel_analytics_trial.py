"""Unit tests for G1g offline channel analytics grant & minimum-sample guardrail trial."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_channel_analytics_trial as A
from run_channel_analytics_trial import ChannelAnalyticsTrialError


class ChannelAnalyticsTrialTest(unittest.TestCase):
    def setUp(self) -> None:
        base_tmp = Path("/tmp/opencode")
        base_tmp.mkdir(parents=True, exist_ok=True)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="g1g-unit-", dir=str(base_tmp))))
        self.as_of = "2026-11-12T00:00:00Z"

    def test_f1b_rubric_baseline_is_immutable_and_keeps_channelhistory_unknown(self) -> None:
        snap = A.snapshot_scout_rubric()
        self.assertEqual(snap["rubric"]["version"], "synthetic-coverage-v1")
        self.assertEqual(snap["rubric"]["maximum"], 30)
        self.assertIn("channelhistory", snap["rubric"]["unknown"])

    def test_grant_validation_requires_opt_in_readonly_scope_and_fixture_channel(self) -> None:
        cohorts = A.build_fixture_cohorts()
        valid_grant = deepcopy(cohorts["qualified-32-video-cohort"]["grant"])
        res = A.validate_analytics_grant(valid_grant, as_of=self.as_of)
        self.assertEqual(res["granted_scopes"], [A.ANALYTICS_SCOPE_READONLY])

        for mutator, expected_err in [
            (lambda g: g.update(enabled=False), "analytics_disabled_by_default"),
            (lambda g: g.update(mode="live_google_api"), "live_analytics_mode_refused"),
            (lambda g: g.update(channel_id="UC_LIVE_REAL_CHANNEL"), "invalid_or_non_fixture_channel_id"),
            (lambda g: g.update(revoked=True), "analytics_grant_revoked"),
            (lambda g: g.update(granted_scopes=[]), "missing_analytics_scopes"),
            (
                lambda g: g.update(granted_scopes=[A.ANALYTICS_SCOPE_READONLY, "https://www.googleapis.com/auth/youtube.upload"]),
                "excessive_write_or_upload_scope_refused",
            ),
            (lambda g: g.update(granted_scopes=["https://www.googleapis.com/auth/userinfo.email"]), "missing_yt_analytics_readonly_scope"),
            (lambda g: g.update(expires_at="2026-11-01T00:00:00Z"), "analytics_grant_expired_or_not_yet_valid"),
            (lambda g: g.update(token="Bearer ya29.live_secret"), "raw_credential_or_token_refused"),
        ]:
            bad = deepcopy(valid_grant)
            mutator(bad)
            with self.assertRaisesRegex(ChannelAnalyticsTrialError, expected_err):
                A.validate_analytics_grant(bad, as_of=self.as_of)

    def test_handful_of_low_view_videos_and_below_floor_cohorts_are_refused(self) -> None:
        cohorts = A.build_fixture_cohorts()
        handful = A.evaluate_analytics_cohort(cohorts["handful-low-view-5"], as_of=self.as_of)
        self.assertFalse(handful["sample_sufficient"])
        self.assertFalse(handful["weight_tuning_eligible"])
        self.assertFalse(handful["scout_weights_mutated"])
        self.assertIsNone(handful["pillar_advisory_summary"])
        self.assertTrue(any("total_videos_below_minimum:5<30" in r for r in handful["rejection_reasons"]))

        low_floor = A.evaluate_analytics_cohort(cohorts["thirty-videos-below-view-floor"], as_of=self.as_of)
        self.assertFalse(low_floor["sample_sufficient"])
        self.assertEqual(low_floor["total_video_count"], 30)
        self.assertEqual(low_floor["qualified_video_count"], 0)
        self.assertIsNone(low_floor["pillar_advisory_summary"])

    def test_qualified_cohort_produces_advisory_summary_without_mutating_scout_weights(self) -> None:
        cohorts = A.build_fixture_cohorts()
        qual = A.evaluate_analytics_cohort(cohorts["qualified-32-video-cohort"], as_of=self.as_of)
        self.assertTrue(qual["sample_sufficient"])
        self.assertEqual(qual["qualified_video_count"], 32)
        self.assertGreaterEqual(qual["qualified_views"], A.MIN_TOTAL_VIEWS)
        self.assertFalse(qual["scout_weights_mutated"])
        self.assertFalse(qual["weight_tuning_eligible"])
        self.assertIn("systems", qual["pillar_advisory_summary"])

        with self.assertRaisesRegex(ChannelAnalyticsTrialError, "automatic_scout_weight_tuning_refused"):
            A.attempt_scout_weight_mutation({"owner": 20, "authority": 5, "time": 5})

    def test_duplicate_video_or_topic_and_invalid_metrics_are_refused(self) -> None:
        cohorts = A.build_fixture_cohorts()
        dup_v = deepcopy(cohorts["qualified-32-video-cohort"])
        dup_v["videos"][1]["video_id"] = dup_v["videos"][0]["video_id"]
        with self.assertRaisesRegex(ChannelAnalyticsTrialError, "duplicate_video_id"):
            A.evaluate_analytics_cohort(dup_v, as_of=self.as_of)

        bad_ctr = deepcopy(cohorts["qualified-32-video-cohort"])
        bad_ctr["videos"][0]["views"] = 10000
        bad_ctr["videos"][0]["impressions"] = 5000
        with self.assertRaisesRegex(ChannelAnalyticsTrialError, "invalid_views_or_impressions"):
            A.evaluate_analytics_cohort(bad_ctr, as_of=self.as_of)

    def test_end_to_end_local_trial_suite_and_report_verification(self) -> None:
        report = A.run_trial_suite(self.root, image=None)
        self.assertEqual(report["status"], "unknown")
        self.assertFalse(report["upload_eligible"])
        self.assertIsNone(report["production_adoption_recommended"])
        verified = A.verify_report_file(self.root / "report.json")
        self.assertEqual(verified["report_digest"], report["report_digest"])

        tampered = deepcopy(report)
        tampered["status"] = "pass"
        t_path = self.root / "tampered.json"
        t_path.write_text(json.dumps(tampered), encoding="utf-8")
        with self.assertRaisesRegex(ChannelAnalyticsTrialError, "report_digest_mismatch"):
            A.verify_report_file(t_path)

    def test_cli_requires_immutable_image_and_container_probe_validates_payload(self) -> None:
        with self.assertRaisesRegex(ChannelAnalyticsTrialError, "cli_requires_immutable_sha256_image"):
            A.main(["--image", "latest"])

        bad_proc = subprocess.CompletedProcess(args=["podman"], returncode=0, stdout='{"uid": 0}', stderr="")
        with patch.object(subprocess, "run", return_value=bad_proc):
            with self.assertRaisesRegex(ChannelAnalyticsTrialError, "container_probe_contract_failed"):
                A.run_container_probe("sha256:" + ("a" * 64))


if __name__ == "__main__":
    unittest.main()
