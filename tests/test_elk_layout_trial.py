"""Unit tests for G1f offline ELK layered layout trial with measured labels and collision checks."""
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
import run_elk_layout_trial as E
from run_elk_layout_trial import ElkLayoutTrialError


class ElkLayoutTrialTest(unittest.TestCase):
    def setUp(self) -> None:
        base_tmp = Path("/tmp/opencode")
        base_tmp.mkdir(parents=True, exist_ok=True)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="g1f-unit-", dir=str(base_tmp))))

    def test_locked_package_inventory_confirms_no_unapproved_layout_packages(self) -> None:
        historical_lock = Path(__file__).resolve().parent / "fixtures/video_factory/remotion-package-lock-g1e-g1f.json"
        inv = E.inspect_locked_packages(historical_lock)
        self.assertEqual(inv["lock_sha256"], "934f842bd22583bbf0d22a655dfcb9f521e43e8b54bf18800ddb5628afddb1f2")
        self.assertEqual(inv["locked_package_count"], 233)
        self.assertFalse(inv["elkjs_installed"])
        self.assertFalse(inv["dagre_installed"])

    def test_measured_node_and_edge_labels_respect_phone_reading_floors(self) -> None:
        short = E.measure_node_label("Release Gate")
        self.assertEqual(short["line_count"], 1)
        self.assertGreaterEqual(short["width"], E.MIN_NODE_WIDTH)
        self.assertEqual(short["density"]["status"], "pass")

        wrapped = E.measure_node_label("Immutable Bundle Storage")
        self.assertLessEqual(wrapped["line_count"], 2)
        self.assertEqual(wrapped["density"]["status"], "pass")

        with self.assertRaisesRegex(ElkLayoutTrialError, "node_label_exceeds_two_lines"):
            E.measure_node_label(
                "This node label has far too many words to fit within two lines at thirty six pixel body font size"
            )

        edge_lbl = E.measure_edge_label("sha256 lock")
        self.assertGreater(edge_lbl["width"], 0)
        self.assertGreater(edge_lbl["height"], 0)

    def test_placeholder_roadmap_duplicate_and_dangling_topologies_are_refused(self) -> None:
        base = deepcopy(E.TOPOLOGY_FIXTURES["three-node-pipeline"])

        for mutator, expected_err in [
            (lambda s: s.update(section_title="Career Roadmap Learning Path"), "roadmap_topic_refused"),
            (lambda s: s.__setitem__("nodes", s["nodes"][:1]), "invalid_node_count"),
            (lambda s: s["nodes"][0].update(id=" manifest_gate "), "invalid_node_id"),
            (lambda s: s["nodes"][1].update(id="manifest_gate"), "duplicate_node_id"),
            (lambda s: s["nodes"][0].update(label="Node 1"), "placeholder_or_empty_node_label"),
            (lambda s: s["nodes"][0].update(label="Monitoring Hub"), "placeholder_or_empty_node_label"),
            (lambda s: s["nodes"][0].update(tone="invalid"), "invalid_node_tone"),
            (lambda s: s["edges"][0].update(to="missing_node"), "dangling_edge_endpoint"),
            (lambda s: s["edges"][0].update(to="manifest_gate"), "self_loop_refused"),
            (lambda s: s["edges"].append({"from": "manifest_gate", "to": "bundle_store"}), "duplicate_edge_refused"),
        ]:
            bad = deepcopy(base)
            mutator(bad)
            with self.assertRaisesRegex(ElkLayoutTrialError, expected_err):
                E.validate_topology_spec(bad)

    def test_three_node_and_five_node_elk_layouts_eliminate_backward_edges_and_collisions(self) -> None:
        for top_id, spec in E.TOPOLOGY_FIXTURES.items():
            graph = E.build_elk_graph_Layout(spec)
            collisions = E.verify_layout_collisions(graph)
            self.assertTrue(collisions["board_bounds_ok"])
            self.assertEqual(collisions["node_node_collisions"], 0)
            self.assertEqual(collisions["edge_label_node_collisions"], 0)
            self.assertEqual(collisions["non_incident_edge_node_crossings"], 0)
            self.assertGreaterEqual(collisions["min_node_clearance_px"], E.MIN_NODE_GAP_PX)

            for edge in graph["edges"]:
                sec = edge["sections"][0]
                self.assertLess(
                    sec["startPoint"]["x"],
                    sec["endPoint"]["x"],
                    f"Expected forward left-to-right flow in {top_id} for {edge['id']}",
                )

        # In the 3-node pipeline, fixed-slot getDiagramSlots(3) places node 0 at x=560 and node 1 at x=100 (backward)
        fixed_3 = E.evaluate_fixed_slot_baseline(E.TOPOLOGY_FIXTURES["three-node-pipeline"])
        self.assertGreater(fixed_3["backward_horizontal_edges"], 0)

    def test_node_node_collision_and_out_of_bounds_detection(self) -> None:
        graph = E.build_elk_graph_Layout(E.TOPOLOGY_FIXTURES["three-node-pipeline"])

        overlap = deepcopy(graph)
        overlap["children"][1]["x"] = overlap["children"][0]["x"] + 10.0
        overlap["children"][1]["y"] = overlap["children"][0]["y"]
        with self.assertRaisesRegex(ElkLayoutTrialError, "node_node_collision_detected"):
            E.verify_layout_collisions(overlap)

        oob = deepcopy(graph)
        oob["children"][0]["x"] = 4.0
        with self.assertRaisesRegex(ElkLayoutTrialError, "node_out_of_board_bounds"):
            E.verify_layout_collisions(oob)

    def test_edge_label_collision_and_non_incident_node_crossing_detection(self) -> None:
        graph = E.build_elk_graph_Layout(E.TOPOLOGY_FIXTURES["three-node-pipeline"])

        label_hit = deepcopy(graph)
        label_hit["edges"][0]["labels"][0]["x"] = label_hit["children"][0]["x"] + 10.0
        label_hit["edges"][0]["labels"][0]["y"] = label_hit["children"][0]["y"] + 10.0
        with self.assertRaisesRegex(ElkLayoutTrialError, "edge_label_node_collision_detected"):
            E.verify_layout_collisions(label_hit)

        crossing = deepcopy(graph)
        mid = crossing["children"][1]
        crossing["edges"][0]["to"] = "atomic_switch"
        crossing["edges"][0]["sections"][0]["startPoint"] = {
            "x": crossing["children"][0]["x"] + crossing["children"][0]["width"],
            "y": mid["y"] + mid["height"] / 2.0,
        }
        crossing["edges"][0]["sections"][0]["endPoint"] = {
            "x": crossing["children"][2]["x"],
            "y": mid["y"] + mid["height"] / 2.0,
        }
        with self.assertRaisesRegex(ElkLayoutTrialError, "non_incident_edge_node_crossing_detected"):
            E.verify_layout_collisions(crossing)

    def test_progressive_reveal_preserves_node_identity_and_coordinate_invariance(self) -> None:
        spec = E.TOPOLOGY_FIXTURES["five-node-dag"]
        graph = E.build_elk_graph_Layout(spec)
        result = E.evaluate_progressive_reveal(spec, graph)
        self.assertEqual(
            result["preserved_node_ids"],
            ["job_lease", "remotion_worker", "loudnorm_pass", "mp4_faststart", "upload_qc_gate"],
        )
        self.assertTrue(result["coordinate_invariance"])
        self.assertTrue(result["edge_route_invariance"])
        self.assertTrue(result["monotonic_reveal"])
        self.assertEqual(len(result["beat_snapshots"]), 3)
        self.assertEqual(result["beat_snapshots"][0]["revealed_edge_ids"], ["edge_1"])
        self.assertEqual(len(result["beat_snapshots"][2]["revealed_edge_ids"]), 5)

    def test_nonmonotonic_or_unrevealed_active_node_beats_are_refused(self) -> None:
        spec = deepcopy(E.TOPOLOGY_FIXTURES["three-node-pipeline"])
        graph = E.build_elk_graph_Layout(spec)

        unrevealed_active = deepcopy(spec)
        unrevealed_active["progressive_beats"][0]["active_node_id"] = "bundle_store"
        with self.assertRaisesRegex(ElkLayoutTrialError, "active_node_not_revealed"):
            E.evaluate_progressive_reveal(unrevealed_active, graph)

        nonmonotonic = deepcopy(spec)
        nonmonotonic["progressive_beats"][1]["revealed_node_ids"] = ["bundle_store"]
        with self.assertRaisesRegex(ElkLayoutTrialError, "nonmonotonic_progressive_reveal"):
            E.evaluate_progressive_reveal(nonmonotonic, graph)

        unknown_node = deepcopy(spec)
        unknown_node["progressive_beats"][0]["revealed_node_ids"] = ["manifest_gate", "invented_node"]
        with self.assertRaisesRegex(ElkLayoutTrialError, "unknown_revealed_node_id"):
            E.evaluate_progressive_reveal(unknown_node, graph)

    def test_node_identity_mutation_or_reordering_is_refused(self) -> None:
        spec = E.TOPOLOGY_FIXTURES["three-node-pipeline"]
        graph = E.build_elk_graph_Layout(spec)
        reordered = deepcopy(graph)
        reordered["children"] = list(reversed(reordered["children"]))
        with self.assertRaisesRegex(ElkLayoutTrialError, "node_identity_or_order_mutated"):
            E.evaluate_progressive_reveal(spec, reordered)

    def test_end_to_end_local_trial_suite_and_report_verification(self) -> None:
        historical_lock = Path(__file__).resolve().parent / "fixtures/video_factory/remotion-package-lock-g1e-g1f.json"
        with patch.object(E, "inspect_locked_packages", return_value=E.inspect_locked_packages(historical_lock)):
            report = E.run_trial_suite(self.root / "out")
        self.assertEqual(report["protocol"], E.PROTOCOL)
        self.assertEqual(report["status"], "unknown")
        self.assertFalse(report["upload_eligible"])
        self.assertIsNone(report["production_adoption_recommended"])
        self.assertEqual(set(report["topologies"].keys()), {"three-node-pipeline", "five-node-dag"})

        report_path = self.root / "out/report.json"
        tampered = json.loads(report_path.read_text(encoding="utf-8"))
        tampered["upload_eligible"] = True
        report_path.write_text(json.dumps(tampered), encoding="utf-8")
        with self.assertRaisesRegex(ElkLayoutTrialError, "invalid_report_qualification_state"):
            E.verify_elk_layout_report(report_path)

    def test_stale_report_source_hashes_and_forged_digest_are_refused(self) -> None:
        historical_lock = Path(__file__).resolve().parent / "fixtures/video_factory/remotion-package-lock-g1e-g1f.json"
        with patch.object(E, "inspect_locked_packages", return_value=E.inspect_locked_packages(historical_lock)):
            report = E.run_trial_suite(self.root / "out")
        report_path = self.root / "out/report.json"

        forged = deepcopy(report)
        forged["report_digest"] = "0" * 64
        report_path.write_text(json.dumps(forged), encoding="utf-8")
        with self.assertRaisesRegex(ElkLayoutTrialError, "report_digest_mismatch"):
            E.verify_elk_layout_report(report_path)

        stale = deepcopy(report)
        stale["source_hashes"]["package.json"] = "f" * 64
        stale_without_digest = {k: v for k, v in stale.items() if k != "report_digest"}
        stale["report_digest"] = E.sha256_bytes(E.canonical_json_bytes(stale_without_digest))
        report_path.write_text(json.dumps(stale), encoding="utf-8")
        with self.assertRaisesRegex(ElkLayoutTrialError, "stale_report_source_hashes"):
            E.verify_elk_layout_report(report_path)

    def test_storage_floor_guard_refuses_low_disk(self) -> None:
        fake_usage = type("Usage", (), {"free": 1024})()
        with patch("shutil.disk_usage", return_value=fake_usage):
            with self.assertRaisesRegex(ElkLayoutTrialError, "storage_floor_refused"):
                E.run_trial_suite(self.root / "low-disk")

    def test_strict_json_loads_rejects_duplicate_keys_and_nonfinite_values(self) -> None:
        with self.assertRaisesRegex(ElkLayoutTrialError, "duplicate_json_key"):
            E.strict_json_loads('{"a": 1, "a": 2}')
        with self.assertRaisesRegex(ElkLayoutTrialError, "nonfinite_json"):
            E.strict_json_loads('{"a": Infinity}')

    def test_symlink_file_path_is_refused(self) -> None:
        real_file = self.root / "real.txt"
        real_file.write_text("ok", encoding="utf-8")
        link_file = self.root / "link.txt"
        os.symlink(real_file, link_file)
        with self.assertRaisesRegex(ElkLayoutTrialError, "symlink_path_refused"):
            E.ensure_safe_regular_file(link_file)

    def test_container_probe_rejects_invalid_worker_payloads(self) -> None:
        bad_payload = {
            "uid": 0,
            "gid": 1000,
            "plan_node_ids": ["manifest_gate", "bundle_store", "atomic_switch"],
            "progressive_reveal_shifted": True,
        }
        fake_proc = subprocess.CompletedProcess(args=["podman"], returncode=0, stdout=json.dumps(bad_payload), stderr="")
        with patch("subprocess.run", return_value=fake_proc):
            with self.assertRaisesRegex(ElkLayoutTrialError, "container_probe_contract_failed"):
                E.run_container_probe("sha256:" + ("a" * 64), deadline=time.monotonic() + 30)

    def test_cli_requires_immutable_sha256_image_digest(self) -> None:
        with self.assertRaisesRegex(ElkLayoutTrialError, "immutable_image_required"):
            E.main(["--image", "localhost/video-factory:latest"])


if __name__ == "__main__":
    unittest.main()
