"""Unit tests for G1e offline Shiki precomputed token, diff/line focus, and terminal trial."""
from __future__ import annotations

from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_code_terminal_trial as T
from run_code_terminal_trial import CodeTerminalTrialError


class CodeTerminalTrialTest(unittest.TestCase):
    def setUp(self) -> None:
        base_tmp = Path("/tmp/opencode")
        base_tmp.mkdir(parents=True, exist_ok=True)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="g1e-unit-", dir=str(base_tmp))))

    def test_locked_package_inventory_confirms_no_unapproved_packages(self) -> None:
        historical_lock = Path(__file__).resolve().parent / "fixtures/video_factory/remotion-package-lock-g1e-g1f.json"
        inv = T.inspect_locked_packages(historical_lock)
        self.assertEqual(inv["lock_sha256"], "934f842bd22583bbf0d22a655dfcb9f521e43e8b54bf18800ddb5628afddb1f2")
        self.assertEqual(inv["locked_package_count"], 233)
        self.assertFalse(inv["shiki_installed"])
        self.assertFalse(inv["xterm_installed"])
        self.assertFalse(inv["asciinema_installed"])

    def test_precomputed_shiki_tokens_reconstruct_exact_source_and_outperform_regex(self) -> None:
        artifact = T.precompute_shiki_tokens(
            T.DEFAULT_CODE_SAMPLE,
            language="python",
            theme="github-dark-default",
            diff_annotations=T.DEFAULT_DIFF_ANNOTATIONS,
        )
        validated = T.validate_shiki_token_artifact(artifact, expected_source=T.DEFAULT_CODE_SAMPLE)
        self.assertEqual(validated["reconstructed_source"], T.DEFAULT_CODE_SAMPLE)
        self.assertEqual(validated["line_count"], 14)
        self.assertGreater(artifact["shiki_semantic_token_count"], artifact["regex_baseline_token_count"])
        self.assertEqual(artifact["lines"][2]["tokens"], [])  # Blank line 3 preserved intact

    def test_shiki_token_tampering_ellipsis_and_density_overflow_are_rejected(self) -> None:
        artifact = T.precompute_shiki_tokens(
            T.DEFAULT_CODE_SAMPLE,
            language="python",
            diff_annotations=T.DEFAULT_DIFF_ANNOTATIONS,
        )
        for mutator, expected_err in [
            (lambda a: a.update(language="cobol"), "unsupported_shiki_language"),
            (lambda a: a.update(theme="solarized-light"), "unsupported_shiki_theme"),
            (lambda a: a["lines"][0]["tokens"][0].update(color="red"), "invalid_token_color"),
            (lambda a: a["lines"][0]["tokens"][0].update(font_style=9), "invalid_token_font_style"),
            (lambda a: a["lines"][0]["tokens"][0].update(scope="bad<script>"), "invalid_token_scope"),
            (lambda a: a["lines"][0]["tokens"][0].update(content="tampered"), "token_source_sha256_mismatch"),
            (lambda a: a["lines"][5].update(old_line_number=5), "invalid_diff_line_mapping"),
            (lambda a: a.update(artifact_sha256="0" * 64), "token_artifact_digest_mismatch"),
        ]:
            damaged = deepcopy(artifact)
            mutator(damaged)
            with self.assertRaisesRegex(CodeTerminalTrialError, expected_err):
                T.validate_shiki_token_artifact(damaged)

        with self.assertRaisesRegex(CodeTerminalTrialError, "ellipsis_truncation_refused"):
            T.precompute_shiki_tokens("def truncated():\n    return ...", language="python")

        with self.assertRaisesRegex(CodeTerminalTrialError, "text_density_budget_exceeded"):
            T.precompute_shiki_tokens("x = " + ("'dense_token' + " * 80), language="python")

    def test_diff_line_focus_windows_and_progressive_beat_shift(self) -> None:
        artifact = T.precompute_shiki_tokens(
            T.DEFAULT_CODE_SAMPLE,
            language="python",
            diff_annotations=T.DEFAULT_DIFF_ANNOTATIONS,
        )
        beat1 = T.evaluate_diff_line_focus(artifact, start_line=4, end_line=8, diff_focus_lines=[6, 8])
        beat2 = T.evaluate_diff_line_focus(artifact, start_line=8, end_line=13, diff_focus_lines=[8, 9, 10, 11, 12, 13])
        self.assertNotEqual(beat1["markup_sha256"], beat2["markup_sha256"])
        self.assertIn('data-diff-op="add"', beat1["markup"])
        self.assertIn('data-diff-op="modify"', beat1["markup"])
        self.assertIn('data-diff-focus="true"', beat1["markup"])
        self.assertIn("font-size:36px", beat1["markup"])

        with self.assertRaisesRegex(CodeTerminalTrialError, "diff_focus_line_outside_active_range"):
            T.evaluate_diff_line_focus(artifact, start_line=4, end_line=8, diff_focus_lines=[10])

        with self.assertRaisesRegex(CodeTerminalTrialError, "diff_focus_line_on_unchanged_context"):
            T.evaluate_diff_line_focus(artifact, start_line=4, end_line=8, diff_focus_lines=[4])

        with self.assertRaisesRegex(CodeTerminalTrialError, "focus_range_exceeds_window_budget"):
            T.evaluate_diff_line_focus(artifact, start_line=1, end_line=14)

    def test_arbitrary_network_socket_secret_and_destructive_commands_are_refused(self) -> None:
        refusals = [
            ("echo hello; id", "shell_metacharacter_refused"),
            ("python3 -m app && whoami", "shell_metacharacter_refused"),
            ("curl -s https://api.example.com/v1/tokens", "network_command_refused"),
            ("wget https://example.com/payload.sh", "network_command_refused"),
            ("docker ps --format json", "container_socket_command_refused"),
            ("podman run --rm alpine id", "container_socket_command_refused"),
            ("python3 -c 'open(\"/var/run/docker.sock\")'", "container_socket_command_refused"),
            ("bws secret list", "secret_access_command_refused"),
            ("printenv OPENAI_API_KEY", "secret_access_command_refused"),
            ("cat /run/video-factory/video-factory.env", "secret_access_command_refused"),
            ("rm -rf /tmp/opencode/foo", "destructive_command_refused"),
            ("python3 -m unapproved_module --check", "arbitrary_command_refused"),
        ]
        for bad_cmd, expected_code in refusals:
            with self.subTest(bad_cmd=bad_cmd), self.assertRaisesRegex(CodeTerminalTrialError, expected_code):
                T.validate_command_admission(bad_cmd)

        tampered_spec = deepcopy(T.APPROVED_TERMINAL_FIXTURES["vf-lease-verify-v1"])
        tampered_spec["argv"] = ("python3", "-B", "-c", "print('tampered')")
        with self.assertRaisesRegex(CodeTerminalTrialError, "approved_fixture_tampered"):
            T.validate_command_admission(tampered_spec)

    def test_terminal_recording_validation_and_tampering_refusals(self) -> None:
        recording = T.build_terminal_recording()
        summary = T.validate_terminal_recording(recording)
        self.assertEqual(summary["command_count"], 2)
        self.assertEqual(summary["frame_count"], 2)
        self.assertNotEqual(recording["frames"][0]["markup_sha256"], recording["frames"][1]["markup_sha256"])

        for mutator, expected_err in [
            (lambda r: r["header"].update(timestamp=1700000000), "invalid_recording_header"),
            (lambda r: r["header"]["env"].update(OPENAI_API_KEY="sk-***"), "invalid_recording_header"),
            (lambda r: r["events"][1].__setitem__(0, -0.5), "nonmonotonic_recording_timestamp"),
            (lambda r: r["events"][1].__setitem__(2, "\x1b[2Jcleared\n"), "unsafe_ansi_or_control_sequence"),
            (lambda r: r["events"][1].__setitem__(2, "docker.sock leaked\n"), "unsafe_recording_content"),
            (lambda r: r["commands"][0].update(fixture_id="unapproved"), "arbitrary_command_refused"),
            (lambda r: r.update(recording_sha256="0" * 64), "recording_digest_mismatch"),
        ]:
            damaged = deepcopy(recording)
            mutator(damaged)
            with self.assertRaisesRegex(CodeTerminalTrialError, expected_err):
                T.validate_terminal_recording(damaged)

    def test_sandbox_container_command_rejects_mutable_tags_sockets_and_secrets(self) -> None:
        valid_image = "sha256:" + ("a" * 64)
        cmd = T.build_sandbox_container_command(valid_image, workdir=self.root)
        T.validate_sandbox_command(cmd)

        with self.assertRaisesRegex(CodeTerminalTrialError, "immutable_image_required"):
            T.build_sandbox_container_command("localhost/video-factory:latest")

        for bad_extra, expected_err in [
            (["--privileged"], "unsafe_sandbox_privilege_or_network"),
            (["--network=host"], "unsafe_sandbox_privilege_or_network"),
            (["--volume", "/var/run/docker.sock:/var/run/docker.sock:ro"], "socket_mount_refused"),
            (["--volume", "/tmp/work:/work:rw"], "writable_host_mount_refused"),
            (["--env=OPENAI_API_KEY=sk-test"], "secret_or_unapproved_env_refused"),
        ]:
            with self.assertRaisesRegex(CodeTerminalTrialError, expected_err):
                T.validate_sandbox_command([*cmd[:-4], *bad_extra, *cmd[-4:]])

    def test_end_to_end_local_trial_suite_and_report_verification(self) -> None:
        historical_lock = Path(__file__).resolve().parent / "fixtures/video_factory/remotion-package-lock-g1e-g1f.json"
        with patch.object(T, "inspect_locked_packages", return_value=T.inspect_locked_packages(historical_lock)):
            report = T.run_trial_suite(self.root / "out")
        self.assertEqual(report["protocol"], T.PROTOCOL)
        self.assertEqual(report["status"], "unknown")
        self.assertFalse(report["upload_eligible"])
        self.assertIsNone(report["production_adoption_recommended"])
        self.assertTrue(report["remotion_ssr_probe"]["code_focus_shifted"])
        self.assertTrue(report["remotion_ssr_probe"]["term_focus_shifted"])
        self.assertEqual(report["remotion_ssr_probe"]["font_size_body"], 36)

        report_path = self.root / "out/report.json"
        tampered = json.loads(report_path.read_text(encoding="utf-8"))
        tampered["upload_eligible"] = True
        report_path.write_text(json.dumps(tampered), encoding="utf-8")
        with self.assertRaisesRegex(CodeTerminalTrialError, "invalid_report_qualification_state"):
            T.verify_code_terminal_report(report_path)

    def test_storage_floor_guard_refuses_low_disk(self) -> None:
        fake_usage = type("Usage", (), {"free": 1024})()
        with patch("shutil.disk_usage", return_value=fake_usage):
            with self.assertRaisesRegex(CodeTerminalTrialError, "storage_floor_refused"):
                T.run_trial_suite(self.root / "low-disk")

    def test_strict_json_loads_rejects_duplicate_keys_and_nonfinite_values(self) -> None:
        with self.assertRaisesRegex(CodeTerminalTrialError, "duplicate_json_key"):
            T.strict_json_loads('{"a": 1, "a": 2}')
        with self.assertRaisesRegex(CodeTerminalTrialError, "nonfinite_json"):
            T.strict_json_loads('{"a": NaN}')

    def test_symlink_file_and_mount_paths_are_refused(self) -> None:
        real_file = self.root / "real.txt"
        real_file.write_text("hello", encoding="utf-8")
        link_file = self.root / "link.txt"
        os.symlink(real_file, link_file)
        with self.assertRaisesRegex(CodeTerminalTrialError, "symlink_path_refused"):
            T.ensure_safe_regular_file(link_file)

        link_dir = self.root / "link_dir"
        os.symlink(self.root, link_dir)
        with self.assertRaisesRegex(CodeTerminalTrialError, "symlink_mount_refused"):
            T.build_sandbox_container_command("sha256:" + ("a" * 64), workdir=link_dir)

    def test_text_density_and_line_window_match_remotion_token_contracts(self) -> None:
        self.assertEqual(T.validate_text_density("Readable short text", 1400, 36, 2)["status"], "pass")
        self.assertEqual(T.validate_text_density("x" * 2000, 300, 36, 2)["status"], "fail")
        with self.assertRaisesRegex(CodeTerminalTrialError, "invalid_text_density_budget"):
            T.validate_text_density("too small font", 1400, 20, 2)

        text = "\n".join("" if i == 4 else f"line_{i + 1}: --keep_exact=true" for i in range(24))
        win = T.line_window(text, 20)
        self.assertGreater(win["start"], 12)
        self.assertLessEqual(win["start"], 20)
        self.assertGreater(win["end"], 20)
        self.assertEqual("\n".join(win["lines"]), "\n".join(text.split("\n")[win["start"] : win["end"]]))

    def test_container_sandbox_probe_rejects_nonisolated_worker_responses(self) -> None:
        valid_payload = {
            "uid": 1000,
            "gid": 1000,
            "root_readonly": True,
            "cap_eff": True,
            "no_new_privs": True,
            "interfaces": ["lo"],
            "leaked_env_keys": [],
            "visible_sockets": [],
            "fixture_runs": {},
        }
        for bad_change in [
            {"uid": 0},
            {"root_readonly": False},
            {"cap_eff": False},
            {"no_new_privs": False},
            {"interfaces": ["lo", "eth0"]},
            {"leaked_env_keys": ["OPENAI_API_KEY"]},
            {"visible_sockets": ["/var/run/docker.sock"]},
        ]:
            bad = {**valid_payload, **bad_change}
            fake_proc = subprocess.CompletedProcess(args=["podman"], returncode=0, stdout=json.dumps(bad), stderr="")
            with patch("subprocess.run", return_value=fake_proc):
                with self.assertRaisesRegex(CodeTerminalTrialError, "container_isolation_contract_failed"):
                    T.run_container_sandbox_probe("sha256:" + ("a" * 64), deadline=time.monotonic() + 30)

    def test_nondeterministic_or_mismatched_approved_fixture_output_is_refused(self) -> None:
        recording = T.build_terminal_recording()
        proc_a = subprocess.CompletedProcess(args=["python3"], returncode=0, stdout="out_a\n", stderr="")
        proc_b = subprocess.CompletedProcess(args=["python3"], returncode=0, stdout="out_b\n", stderr="")
        with patch("subprocess.run", side_effect=[proc_a, proc_b]):
            with self.assertRaisesRegex(CodeTerminalTrialError, "nondeterministic_fixture_output"):
                T.execute_approved_fixtures_locally(recording, deadline=time.monotonic() + 30)

        proc_wrong = subprocess.CompletedProcess(args=["python3"], returncode=0, stdout="wrong_digest\n", stderr="")
        with patch("subprocess.run", side_effect=[proc_wrong, proc_wrong]):
            with self.assertRaisesRegex(CodeTerminalTrialError, "fixture_output_digest_mismatch"):
                T.execute_approved_fixtures_locally(recording, deadline=time.monotonic() + 30)

    def test_stale_report_source_hashes_and_forged_digest_are_refused(self) -> None:
        historical_lock = Path(__file__).resolve().parent / "fixtures/video_factory/remotion-package-lock-g1e-g1f.json"
        with patch.object(T, "inspect_locked_packages", return_value=T.inspect_locked_packages(historical_lock)):
            report = T.run_trial_suite(self.root / "out")
        report_path = self.root / "out/report.json"

        forged = deepcopy(report)
        forged["report_digest"] = "0" * 64
        report_path.write_text(json.dumps(forged), encoding="utf-8")
        with self.assertRaisesRegex(CodeTerminalTrialError, "report_digest_mismatch"):
            T.verify_code_terminal_report(report_path)

        stale = deepcopy(report)
        stale["source_hashes"]["package.json"] = "f" * 64
        stale_without_digest = {k: v for k, v in stale.items() if k != "report_digest"}
        stale["report_digest"] = T.sha256_bytes(T.canonical_json_bytes(stale_without_digest))
        report_path.write_text(json.dumps(stale), encoding="utf-8")
        with self.assertRaisesRegex(CodeTerminalTrialError, "stale_report_source_hashes"):
            T.verify_code_terminal_report(report_path)

    def test_cli_requires_immutable_sha256_image_digest(self) -> None:
        with self.assertRaisesRegex(CodeTerminalTrialError, "immutable_image_required"):
            T.main(["--image", "localhost/video-factory:latest"])


if __name__ == "__main__":
    unittest.main()
