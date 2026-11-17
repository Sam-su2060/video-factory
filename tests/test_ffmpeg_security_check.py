"""A version floor is not patch provenance or a blanket vulnerability clearance."""
import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("ffmpeg_security_check", ROOT / "video-factory/build/check-ffmpeg-security.py")
security = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(security)


class FFmpegSecurityCheckTest(unittest.TestCase):
    def test_recorded_debian_and_host_releases_are_blocked(self):
        for version in ("5.1.9-0+deb12u1", "8.0.1-3ubuntu2"):
            report = security.assess_version(f"ffmpeg version {version} Copyright")
            self.assertEqual("blocked", report["status"])
            self.assertFalse(report["build_provenance_verified"])

    def test_each_supported_branch_has_its_own_floor(self):
        for branch, floor in security.FIXED_RELEASES.items():
            major, minor = branch
            self.assertEqual("version_floor_met",
                             security.assess_version(f"ffmpeg version {major}.{minor}.{floor} Copyright")["status"])
            if floor:
                self.assertEqual("blocked",
                                 security.assess_version(f"ffmpeg version {major}.{minor}.{floor - 1} Copyright")["status"])

    def test_unknown_branches_development_and_malformed_versions_refuse(self):
        for line in (None, "", "ffmpeg version N-123-gabcdef Copyright", "ffmpeg version 10.0 Copyright",
                     "ffmpeg version 8.2 Copyright", "ffmpeg version 5.1.10evil Copyright",
                     "ffmpeg version 8.1.2rc1 Copyright", "ffmpeg version 9.0-rc1 Copyright",
                     "ffmpeg version 8.1.2-dev Copyright", "ffmpeg version " + "9" * 5000):
            self.assertEqual("unknown", security.assess_version(line)["status"])

    def test_release_without_patch_and_distribution_suffix(self):
        self.assertEqual("version_floor_met", security.assess_version("ffmpeg version 9.0 Copyright")["status"])
        self.assertEqual("version_floor_met",
                         security.assess_version("ffmpeg version 7.1.5-0+deb13u1 Copyright")["status"])
        self.assertEqual("blocked", security.assess_version("ffmpeg version 5.1 Copyright")["status"])

    def test_report_is_narrow_and_does_not_grant_media_approval(self):
        report = security.assess_version("ffmpeg version 8.1.2 Copyright")
        self.assertEqual("known_upstream_release_floor_only", report["scope"])
        self.assertFalse(report["build_provenance_verified"])
        self.assertNotIn("upload_eligible", report)


if __name__ == "__main__":
    unittest.main()
