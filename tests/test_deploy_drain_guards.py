"""Exercise only deploy refusal paths with fake commands and temporary data.

Never invoke real root/service/install operations; every test stops before the
first deployment write. The production paths for code are read-only inputs.
"""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(ROOT / "scripts"))
from video_factory_release import stage_release


class DeployDrainGuardTest(unittest.TestCase):
    def _run_refusal(self, *, supported, image_exists=True):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / "data"
            data.mkdir()
            job = data / "job_12345678"
            job.mkdir()
            original_status = '{"status":"queued"}'
            (job / "status.json").write_text(original_status)
            commands = root / "bin"
            commands.mkdir()
            scripts = {
                "id": "#!/bin/sh\necho 0\n",
                "systemctl": "#!/bin/sh\n[ \"$1\" = show ] || exit 99\necho '/app/video_factory:ro'\n",
                "cp": "#!/bin/sh\necho 'unexpected deployment write' >&2\nexit 99\n",
                "install": "#!/bin/sh\necho 'unexpected deployment write' >&2\nexit 99\n",
                "podman": "#!/bin/sh\n[ \"$1 $2\" = 'image exists' ] || exit 99\nexit " + ("0" if image_exists else "1") + "\n",
                "curl": "#!/bin/sh\nprintf '%s\\n' \"$FIXTURE_HEALTH\"\n",
                "runuser": '#!/bin/sh\nwhile [ "$1" != "--" ]; do shift; done\nshift\nexec "$@"\n',
            }
            for name, body in scripts.items():
                path = commands / name
                path.write_text(body)
                path.chmod(0o700)
            source = (ROOT / "scripts/deploy_video_factory_overrides.sh").read_text()
            source = source.replace('REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"', f'REPO_ROOT="{ROOT}"')
            source = source.replace('DATA_DIR="/home/user3/n8n_srv/video-factory/data"', f'DATA_DIR="{data}"')
            release = stage_release(ROOT, root / "releases", "sha256:" + "a" * 64)
            script = root / "deploy.sh"
            script.write_text(source)
            result = subprocess.run(["bash", str(script)], capture_output=True, text=True, timeout=10,
                                    env={**os.environ, "PATH": str(commands) + ":" + os.environ["PATH"],
                                         "FORCE": "0", "BOOTSTRAP_DRAIN": "0",
                                         "RELEASE": str(release), "RELEASE_ROOT": str(root), "ROLLBACK": "0",
                                         "FIXTURE_HEALTH": json.dumps({"status": "ok", "drain_supported": supported})})
            self.assertNotEqual(0, result.returncode)
            self.assertEqual(original_status, (job / "status.json").read_text())
            self.assertFalse((data / ".draining").exists(), result.stderr)
            return result

    def test_old_runtime_requires_explicit_bootstrap_quiet_window(self):
        result = self._run_refusal(supported=False)
        self.assertIn("approved quiet window", result.stderr)

    def test_active_job_aborts_and_releases_owned_drain(self):
        result = self._run_refusal(supported=True)
        self.assertIn("in-flight jobs", result.stderr)

    def test_missing_service_account_image_is_rejected_before_drain(self):
        result = self._run_refusal(supported=True, image_exists=False)
        self.assertIn("not present in the service account's storage", result.stderr)


if __name__ == "__main__":
    unittest.main()
