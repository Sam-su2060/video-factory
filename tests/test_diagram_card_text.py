"""The layout step and the renderer must agree on what fits, or a good layout is silently dropped."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

REMOTION = Path(__file__).resolve().parents[1] / "video-factory/remotion"


def graph(labels, edges):
    return {"nodes": [{"id": f"n{i}", "label": label, "kind": "service"} for i, label in enumerate(labels, 1)],
            "edges": [{"from": f"n{a}", "to": f"n{b}", "label": label} for a, b, label in edges]}


HUB = graph(["iPhone Camera Feed", "Kitchen Audio Stream", "GPT-Live-1.2 Engine", "Frontier Reasoning", "Spoken Guidance"],
            [(1, 3, "Video frames"), (2, 3, "Speaker audio"), (3, 4, "Complex tasks"), (4, 3, "Diagnostics"), (3, 5, "Live voice")])
TWO_WAY = graph(["Speaker Separation", "Step-by-Step Repair", "Shared Context Loop", "Warranty Screen Share"],
                [(1, 2, "Filters noise"), (2, 3, "Updates state"), (3, 2, "Next step"), (3, 4, "Keeps history"), (4, 3, "Form feedback")])
LONG_WORDS = graph(["Key Synthesizer", "Sanitization Gateway", "Performance Logs"], [(1, 2, "keys"), (2, 3, "events")])


@unittest.skipUnless(shutil.which("node") and (REMOTION / "node_modules/elkjs").exists(), "Remotion dependencies are not installed")
class DiagramCardText(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.bundle = Path(cls.tmp.name) / "plan.cjs"
        subprocess.run([REMOTION / "node_modules/.bin/esbuild", REMOTION / "src/diagramPlan.ts", "--bundle", "--platform=node",
                        f"--outfile={cls.bundle}", "--log-level=error"], check=True, timeout=60)

    def node(self, args, payload):
        return json.loads(subprocess.run(["node", *map(str, args)], input=json.dumps(payload), capture_output=True,
                                         text=True, check=True, timeout=60).stdout)

    def plan(self, item, layout=None):
        section = {"text": "", "section_title": "", "diagram_nodes": item["nodes"], "diagram_edges": item["edges"], "diagram_layout": layout}
        code = ("const {buildDiagramPlan}=require(process.argv[1]);"
                "process.stdout.write(JSON.stringify(buildDiagramPlan(JSON.parse(require('fs').readFileSync(0,'utf8')))))")
        return self.node(["-e", code, self.bundle], section)

    def test_renderer_keeps_the_computed_layout(self):
        items = [{"id": name, **item} for name, item in (("hub", HUB), ("two_way", TWO_WAY), ("long", LONG_WORDS))]
        rows = self.node([REMOTION / "scripts/precompute-elk-layout.mjs"], {"items": items})["results"]
        for item, row in zip(items, rows):
            self.assertTrue(row["ok"], row)
            plan = self.plan(item, row["layout"])
            self.assertEqual([n["x"] for n in row["layout"]["nodes"]], [n["x"] for n in plan["nodes"]], item["id"])
            self.assertTrue(all(e.get("points") for e in plan["edges"]), item["id"])

    def test_a_card_too_small_for_its_name_is_still_refused(self):
        row = self.node([REMOTION / "scripts/precompute-elk-layout.mjs"], {"items": [{"id": "hub", **HUB}]})["results"][0]
        row["layout"]["nodes"][0]["height"] = 110
        self.assertFalse(any(e.get("points") for e in self.plan(HUB, row["layout"])["edges"]))

    def test_fallback_is_not_pushed_right_by_reply_arrows(self):
        nodes = {n["id"]: n for n in self.plan(HUB)["nodes"]}
        self.assertEqual(nodes["n1"]["x"], nodes["n2"]["x"])
        self.assertEqual(nodes["n4"]["x"], nodes["n5"]["x"])
        self.assertLess(nodes["n1"]["x"] + nodes["n1"]["width"], nodes["n3"]["x"])
        self.assertLess(nodes["n3"]["x"] + nodes["n3"]["width"], nodes["n4"]["x"])


if __name__ == "__main__":
    unittest.main()
