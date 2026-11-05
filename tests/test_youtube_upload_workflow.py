import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_PATH = ROOT / "workflows" / "video-factory-run-and-preview.json"


class YouTubeUploadWorkflowTest(unittest.TestCase):
    def test_workflow_uploads_private_by_default(self):
        # Generation uploads privately; publishing is a separate operator action.
        workflow = json.loads(WORKFLOW_PATH.read_text(encoding="utf-8"))
        nodes = {node["name"]: node for node in workflow["nodes"]}

        self.assertIn("Should Upload to YouTube", nodes)
        self.assertIn("Upload to YouTube", nodes)
        self.assertIn("Upload Summary", nodes)

        assignments = nodes["Video Inputs"]["parameters"]["assignments"]["assignments"]
        assignments_by_name = {assignment["name"]: assignment for assignment in assignments}
        assignment_names = set(assignments_by_name)
        self.assertTrue(
            {
                "upload_to_youtube",
                "youtube_title",
                "youtube_description",
                "youtube_privacy_status",
                "youtube_tags",
                "youtube_made_for_kids",
                "youtube_dry_run",
            }.issubset(assignment_names)
        )
        self.assertIs(True, assignments_by_name["upload_to_youtube"]["value"])
        self.assertEqual("private", assignments_by_name["youtube_privacy_status"]["value"])
        self.assertIs(False, assignments_by_name["youtube_made_for_kids"]["value"])
        self.assertIs(False, assignments_by_name["youtube_dry_run"]["value"])

        gate = nodes["Should Upload to YouTube"]
        gate_condition = gate["parameters"]["conditions"]["boolean"][0]
        self.assertEqual('={{ $node["Video Inputs"].json["upload_to_youtube"] }}', gate_condition["value1"])
        self.assertIs(True, gate_condition["value2"])

        upload = nodes["Upload to YouTube"]
        self.assertEqual("POST", upload["parameters"]["method"])
        self.assertEqual("http://10.0.2.2:50092/youtube/upload", upload["parameters"]["url"])
        self.assertEqual("predefinedCredentialType", upload["parameters"]["authentication"])
        self.assertEqual("youTubeOAuth2Api", upload["parameters"]["nodeCredentialType"])
        upload_headers = upload["parameters"]["headerParameters"]["parameters"]
        self.assertTrue(
            any(
                header["name"] == "X-N8N-Bridge-Token" and header["value"] == "__N8N_BRIDGE_TOKEN__"
                for header in upload_headers
            )
        )
        self.assertIn('job_id: $node["Start Video Job"].json["job_id"]', upload["parameters"]["jsonBody"])
        self.assertNotIn('json["path"]', upload["parameters"]["jsonBody"])
        self.assertIn('$node["Check Status"].json["seo"]?.youtube_title', upload["parameters"]["jsonBody"])
        self.assertIn('$node["Check Status"].json["seo"]?.youtube_description', upload["parameters"]["jsonBody"])
        self.assertIn('$node["Check Status"].json["seo"]?.youtube_tags', upload["parameters"]["jsonBody"])
        self.assertIn('$node["Video Inputs"].json["youtube_title"]', upload["parameters"]["jsonBody"])
        self.assertIn('$node["Video Inputs"].json["youtube_privacy_status"]', upload["parameters"]["jsonBody"])
        self.assertIn('|| "private"', upload["parameters"]["jsonBody"])
        self.assertNotIn('"unlisted"', upload["parameters"]["jsonBody"])
        self.assertIn('$node["Video Inputs"].json["youtube_dry_run"]', upload["parameters"]["jsonBody"])

        connections = workflow["connections"]
        self.assertEqual("Should Upload to YouTube", connections["Preview Summary"]["main"][0][0]["node"])
        self.assertEqual("Upload to YouTube", connections["Should Upload to YouTube"]["main"][0][0]["node"])
        self.assertEqual("Upload Summary", connections["Upload to YouTube"]["main"][0][0]["node"])

    def test_non_idempotent_nodes_do_not_retry(self):
        workflow = json.loads(WORKFLOW_PATH.read_text(encoding="utf-8"))
        nodes = {node["name"]: node for node in workflow["nodes"]}

        # /generate creates a new job per call and uploads publish videos, so
        # n8n must not retry these nodes on transient response failures.
        for name in ("Start Video Job", "Upload to YouTube"):
            self.assertFalse(nodes[name].get("retryOnFail", False), name)

    def test_both_workflows_forward_execution_and_workflow_identity_without_post_retries(self):
        for name in ("video-factory-start-render.json", "video-factory-run-and-preview.json"):
            workflow = json.loads((ROOT / "workflows" / name).read_text())
            self.assertNotIn("$exec.id", json.dumps(workflow))
            start = next(n for n in workflow["nodes"] if n["name"] == "Start Video Job")
            self.assertFalse(start.get("retryOnFail"))
            self.assertIn("n8n_workflow_id: $workflow.id", start["parameters"]["jsonBody"])


if __name__ == "__main__":
    unittest.main()
