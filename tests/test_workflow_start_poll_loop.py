import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_PATH = ROOT / "workflows" / "video-factory-run-and-preview.json"


class StartPollLoopContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workflow = json.loads(WORKFLOW_PATH.read_text(encoding="utf-8"))
        cls.nodes = {node["name"]: node for node in cls.workflow["nodes"]}
        cls.connections = cls.workflow["connections"]

    def test_execution_timeout(self):
        self.assertEqual(self.workflow["settings"]["executionTimeout"], 2700)

    def test_no_synchronous_run_video_job_node(self):
        self.assertNotIn("Run Video Job", self.nodes)

    def test_start_video_job_node_exists(self):
        node = self.nodes["Start Video Job"]
        self.assertEqual("n8n-nodes-base.httpRequest", node["type"])
        self.assertEqual("POST", node["parameters"]["method"])
        self.assertIn("/videojob/start", node["parameters"]["url"])
        headers = node["parameters"]["headerParameters"]["parameters"]
        self.assertTrue(
            any(h["name"] == "X-N8N-Bridge-Token" and h["value"] == "__N8N_BRIDGE_TOKEN__" for h in headers)
        )

    def test_wait_node_exists(self):
        node = self.nodes["Wait"]
        self.assertEqual("n8n-nodes-base.wait", node["type"])
        self.assertEqual(node["parameters"]["amount"], 90)
        self.assertEqual(node["parameters"]["unit"], "seconds")

    def test_check_status_node_exists(self):
        node = self.nodes["Check Status"]
        self.assertEqual("n8n-nodes-base.httpRequest", node["type"])
        self.assertIn("/videojob/status/", node["parameters"]["url"])
        headers = node["parameters"]["headerParameters"]["parameters"]
        self.assertTrue(
            any(h["name"] == "X-N8N-Bridge-Token" and h["value"] == "__N8N_BRIDGE_TOKEN__" for h in headers)
        )

    def test_is_done_if_node_exists(self):
        node = self.nodes["Is Done?"]
        self.assertEqual("n8n-nodes-base.if", node["type"])

    def test_should_continue_if_node_exists(self):
        node = self.nodes["Should Continue?"]
        self.assertEqual("n8n-nodes-base.if", node["type"])
        conditions = node["parameters"]["conditions"]
        string_conds = conditions["string"]
        self.assertNotIn("options", conditions)
        self.assertEqual(node["parameters"].get("combineOperation"), "any")
        checked_values = {c["value2"] for c in string_conds}
        self.assertIn("processing", checked_values)
        self.assertIn("queued", checked_values)
        self.assertIn("running", checked_values)

    def test_loop_connections(self):
        conns = self.connections
        self.assertEqual("Wait", conns["Start Video Job"]["main"][0][0]["node"])
        self.assertEqual("Check Status", conns["Wait"]["main"][0][0]["node"])
        is_done_outputs = conns["Is Done?"]["main"]
        self.assertEqual("Download MP4", is_done_outputs[0][0]["node"])
        self.assertEqual("Should Continue?", is_done_outputs[1][0]["node"])
        should_continue_outputs = conns["Should Continue?"]["main"]
        self.assertEqual("Wait", should_continue_outputs[0][0]["node"])
        self.assertEqual("Job Failed", should_continue_outputs[1][0]["node"])

    def test_download_mp4_follows_is_done(self):
        self.assertIn("Download MP4", self.nodes)
        self.assertEqual("Is Done?", self._upstream_of("Download MP4"))

    def test_preview_summary_follows_download(self):
        self.assertEqual("Download MP4", self._upstream_of("Preview Summary"))

    def test_upload_gate_intact(self):
        self.assertEqual("Preview Summary", self._upstream_of("Should Upload to YouTube"))
        self.assertEqual(
            "Upload to YouTube",
            self.connections["Should Upload to YouTube"]["main"][0][0]["node"],
        )
        self.assertEqual("Upload to YouTube", self._upstream_of("Upload Summary"))

    def test_all_http_nodes_have_bridge_token(self):
        for name, node in self.nodes.items():
            if node["type"] == "n8n-nodes-base.httpRequest":
                headers = node["parameters"].get("headerParameters", {}).get("parameters", [])
                self.assertTrue(
                    any(h["name"] == "X-N8N-Bridge-Token" and h["value"] == "__N8N_BRIDGE_TOKEN__" for h in headers),
                    f"{name} missing X-N8N-Bridge-Token header",
                )

    def _upstream_of(self, node_name):
        for src, conn in self.connections.items():
            for output in conn.get("main", []):
                for target in output:
                    if target["node"] == node_name:
                        return src
        return None


if __name__ == "__main__":
    unittest.main()
