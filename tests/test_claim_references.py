"""Claim reference integrity, not semantic support or production QC approval."""
from copy import deepcopy
import hashlib
import importlib
import json
import os
import shutil
import subprocess
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_video_style_server import load_server_module, approved_rewrite_budget, approved_rewrite_environment

TEXT = "Controllers reconcile desired state with observed state."
CLAIM_ID = "claim_" + hashlib.sha256(" ".join(TEXT.split()).casefold().encode()).hexdigest()[:24]
CATALOG = [{"claim_id": CLAIM_ID, "text": TEXT}]
UNKNOWN = "claim_" + "f" * 24


def sections():
    return [{"id": "s1", "text": TEXT, "claim_ids": [CLAIM_ID], "section_title": "Reconcile", "duration_seconds": 12}]


class ClaimReferenceTest(unittest.TestCase):
    def setUp(self):
        self.claims = importlib.import_module("video_factory.claims")

    def test_catalog_is_compact_immutable_input_and_binds_initial_claim_text(self):
        original = [{**CATALOG[0], "supports": [{"private_runtime_field": "not-renderer-data"}]}]
        self.assertEqual(CATALOG, self.claims.compact_claim_catalog(original))
        self.assertIn("supports", original[0])
        for invalid in ([{**CATALOG[0], "text": "Changed statement."}], [CATALOG[0], CATALOG[0]],
                        [{"claim_id": "S1", "text": TEXT}], {CLAIM_ID: TEXT}):
            with self.subTest(invalid=invalid), self.assertRaises(self.claims.ClaimReferenceError):
                self.claims.compact_claim_catalog(invalid)

    def test_section_references_must_be_unique_known_ids_and_never_narrated(self):
        self.claims.validate_sections(sections(), CATALOG, require_fields=True)
        for change in ({"claim_ids": [UNKNOWN]}, {"claim_ids": [CLAIM_ID, CLAIM_ID]},
                       {"claim_ids": CLAIM_ID}, {"claim_ids": None}, {"text": "The internal reference is " + CLAIM_ID},
                       {"text": "α" + CLAIM_ID + "β_suffix"}):
            bad = [{**sections()[0], **change}]
            with self.subTest(change=change), self.assertRaises(self.claims.ClaimReferenceError):
                self.claims.validate_sections(bad, CATALOG, require_fields=True)
        with self.assertRaises(self.claims.ClaimReferenceError):
            self.claims.validate_sections(sections(), [])

    def test_tracked_generation_requires_explicit_reference_fields(self):
        bad = sections()
        bad[0].pop("claim_ids")
        with self.assertRaises(self.claims.ClaimReferenceError):
            self.claims.validate_sections(bad, CATALOG, require_fields=True)
        self.claims.validate_sections(bad, None, require_fields=False)

    def test_text_rewrites_preserve_references_without_requiring_the_model_to_echo_them(self):
        original = sections()
        saved = deepcopy(original)
        updated = self.claims.apply_text_rewrites(original, [{"id": "s1", "text": "Controllers continuously reconcile state."}], CATALOG)
        self.assertEqual([CLAIM_ID], updated[0]["claim_ids"])
        self.assertEqual(saved, original)
        self.assertNotEqual(original[0]["text"], updated[0]["text"])
        updated[0]["claim_ids"].clear()
        self.assertEqual([CLAIM_ID], original[0]["claim_ids"])

    def test_metadata_changing_or_partial_rewrites_are_rejected_transactionally(self):
        original = sections() + [{**sections()[0], "id": "s2"}]
        saved = deepcopy(original)
        good = [{"id": "s1", "text": "Updated first section."}, {"id": "s2", "text": "Updated second section."}]
        bad_responses = [good[:1], [good[0], good[0]], [good[0], {**good[1], "id": "unknown"}],
                         [good[0], {**good[1], "claim_ids": []}],
                         [good[0], {**good[1], "claim_ids": [UNKNOWN]}]]
        for items in bad_responses:
            with self.subTest(items=items), self.assertRaises(self.claims.ClaimReferenceError):
                self.claims.apply_text_rewrites(original, items, CATALOG)
            self.assertEqual(saved, original)

    def test_rewrite_cannot_reassign_to_another_valid_catalog_claim(self):
        second_text = "Workers process queued updates."
        second = {"claim_id": self.claims.claim_id_for_text(second_text), "text": second_text}
        with self.assertRaises(self.claims.ClaimReferenceError):
            self.claims.apply_text_rewrites(sections(), [{"id": "s1", "text": "A changed statement.",
                "claim_ids": [second["claim_id"]]}], CATALOG + [second])

    def test_explicit_reference_metadata_cannot_hide_duplicate_or_empty_sections(self):
        for bad in ([], sections() + sections(), [{**sections()[0], "text": " "}],
                    sections() + [{"id": "s2", "text": TEXT}]):
            with self.subTest(bad=bad), self.assertRaises(self.claims.ClaimReferenceError):
                self.claims.validate_sections(bad, CATALOG)

    def test_reordered_response_is_applied_by_section_id_without_reordering_metadata(self):
        original = sections() + [{**sections()[0], "id": "s2"}]
        updated = self.claims.apply_text_rewrites(original, [{"id": "s2", "text": "Second update."},
                    {"id": "s1", "text": "First update."}], CATALOG)
        self.assertEqual(["s1", "s2"], [section["id"] for section in updated])
        self.assertEqual(["First update.", "Second update."], [section["text"] for section in updated])
        self.assertEqual([[CLAIM_ID], [CLAIM_ID]], [section["claim_ids"] for section in updated])

    def test_cached_tracked_scripts_require_current_catalog_and_no_dangling_refs(self):
        script = {"claim_schema_version": 1, "claim_catalog": CATALOG, "sections": sections()}
        self.assertEqual((CATALOG, "tracked"), self.claims.validate_script_claims(script, CATALOG))
        with self.assertRaises(self.claims.ClaimReferenceError):
            self.claims.validate_script_claims(script, [])
        bad = deepcopy(script)
        bad["sections"][0]["claim_ids"] = [UNKNOWN]
        with self.assertRaises(self.claims.ClaimReferenceError):
            self.claims.validate_script_claims(bad, CATALOG)

    def test_legacy_diagnostics_are_untracked_and_cannot_borrow_a_catalog(self):
        legacy = {"sections": [{"id": "s1", "text": TEXT}]}
        self.assertEqual(([], "legacy_untracked"), self.claims.validate_script_claims(legacy, CATALOG))
        legacy["sections"][0]["claim_ids"] = [CLAIM_ID]
        with self.assertRaises(self.claims.ClaimReferenceError):
            self.claims.validate_script_claims(legacy, CATALOG)


class ServerClaimFlowTest(unittest.TestCase):
    def setUp(self):
        self.server = load_server_module()
        self.server.RESEARCH_PREFERRED_DOMAINS = ["example.com"]
        self.server.RESEARCH_SOURCE_OWNERS = {"example.com": "fixture-owner"}
        self.server.RESEARCH_STRICT_FETCH = False
        self.server.RESEARCH_ENABLED = False

    def client(self, payload):
        client = Mock()
        client.with_options.return_value = client
        client.chat.completions.create.return_value = SimpleNamespace(choices=[SimpleNamespace(finish_reason="stop",
            message=SimpleNamespace(content=json.dumps(payload), refusal=None))])
        return client

    def job(self, root, script=None):
        research = importlib.import_module("video_factory.stages.research")
        job = root / "job_12345678"
        job.mkdir()
        document = research.make_source_document({"url": "https://docs.example.com/a"}, TEXT,
                    retrieval_method="tavily_raw_content", retrieved_at="2026-11-06T00:00:00+00:00",
                    preferred_domains=["example.com"], source_owners=self.server.RESEARCH_SOURCE_OWNERS)
        ledger = research.build_research_ledger("Synthetic", "Synthetic", [document], {"claims": [{
                    "text": TEXT, "supports": [{"source_id": document["source_id"], "excerpt": TEXT}]}]},
                    preferred_domains=["example.com"], source_owners=self.server.RESEARCH_SOURCE_OWNERS)
        self.server._atomic_write_json(job / "research.json", ledger)
        (job / "request.json").write_text(json.dumps({"topic": "Synthetic", "duration_minutes": 1,
                                                   "draft": True, "delivery_targets": []}))
        if script is not None:
            (job / "script.json").write_text(json.dumps(script))
        self.server.DATA_DIR = root
        self.server.REMOTION_DIR = root / "remotion"
        self.server.REMOTION_DIR.mkdir()
        return job

    def test_generation_prompt_provides_catalog_and_normalization_preserves_claim_ids(self):
        prompt = self.server.build_prompt("Synthetic", 2, claim_catalog=CATALOG)
        self.assertIn(CLAIM_ID, prompt)
        self.assertIn('"claim_ids"', prompt)
        normalized = self.server.normalize_sections(sections(), 2, claim_catalog=CATALOG)
        self.assertEqual([CLAIM_ID], normalized[0]["claim_ids"])
        for bad in ([{**sections()[0], "claim_ids": [UNKNOWN]}], [{**sections()[0], "claim_ids": "S1"}]):
            with self.assertRaises(ValueError):
                self.server.normalize_sections(bad, 2, claim_catalog=CATALOG)

    def test_expansion_and_polishing_keep_ids_and_original_inputs_unchanged(self):
        budget = approved_rewrite_budget(self)
        original = sections()
        saved = deepcopy(original)
        expanded = " ".join(["Controllers continuously reconcile desired and observed state."] * 20)
        expand_client = self.client({"sections": [{"id": "s1", "text": expanded}]})
        polish_client = self.client({"sections": [{"id": "s1", "text": "Controllers reconcile the desired state continuously."}]})
        with patch.object(self.server, "get_script_candidates", return_value=[(expand_client, "fixture", "fixture")]):
            updated, changed = self.server._expand_underfilled_narration(original, "Synthetic", 2, "", claim_catalog=CATALOG, rewrite_budget=budget)
        self.assertTrue(changed)
        self.assertEqual(saved, original)
        self.assertEqual([CLAIM_ID], updated[0]["claim_ids"])
        with patch.object(self.server, "make_openrouter_client", return_value=polish_client):
            polished = self.server._polish_narration(updated, "Synthetic", "", claim_catalog=CATALOG, rewrite_budget=budget)
        self.assertEqual([CLAIM_ID], polished[0]["claim_ids"])
        self.assertIn(CLAIM_ID, expand_client.chat.completions.create.call_args.kwargs["messages"][0]["content"])
        self.assertIn(CLAIM_ID, polish_client.chat.completions.create.call_args.kwargs["messages"][0]["content"])

    def test_optional_rewriters_reject_metadata_poisoning_without_partial_mutation(self):
        budget = approved_rewrite_budget(self)
        original, saved = sections(), sections()
        client = self.client({"sections": [{"id": "s1", "text": "A much longer invented narration with extra details.", "claim_ids": [UNKNOWN]}]})
        with patch.object(self.server, "get_script_candidates", return_value=[(client, "fixture", "fixture")]):
            updated, changed = self.server._expand_underfilled_narration(original, "Synthetic", 2, "", claim_catalog=CATALOG, rewrite_budget=budget)
        self.assertFalse(changed)
        self.assertEqual(saved, updated)
        with patch.object(self.server, "make_openrouter_client", return_value=client):
            polished = self.server._polish_narration(original, "Synthetic", "", claim_catalog=CATALOG, rewrite_budget=budget)
        self.assertEqual(saved, polished)
        self.assertEqual(saved, original)

    def test_composition_payload_keeps_ids_and_rejects_dangling_input(self):
        payload = self.server._build_composition_section_payload(sections()[0], job_id="job_12345678",
                    section_index=0, duration=3, cursor=0, claim_catalog=CATALOG)
        self.assertEqual([CLAIM_ID], payload["claim_ids"])
        with self.assertRaises(ValueError):
            self.server._build_composition_section_payload({**sections()[0], "claim_ids": [UNKNOWN]},
                    job_id="job_12345678", section_index=0, duration=3, cursor=0, claim_catalog=CATALOG)

    def test_dangling_rewrite_input_is_rejected_before_provider_selection(self):
        bad = [{**sections()[0], "claim_ids": [UNKNOWN]}]
        with patch.object(self.server, "get_script_candidates") as expand_provider, \
             patch.object(self.server, "make_openrouter_client") as polish_provider:
            with self.assertRaises(ValueError):
                self.server._expand_underfilled_narration(bad, "Synthetic", 2, "", claim_catalog=CATALOG)
            with self.assertRaises(ValueError):
                self.server._polish_narration(bad, "Synthetic", "", claim_catalog=CATALOG)
            expand_provider.assert_not_called()
            polish_provider.assert_not_called()

    def test_invalid_generated_references_fail_before_expansion_polish_or_tts(self):
        bad = {"sections": [{**sections()[0], "claim_ids": [UNKNOWN]}]}
        client = self.client(bad)
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as tmp, \
             patch.object(self.server, "generate_video_blueprint", return_value=None), \
             patch.object(self.server, "get_script_candidates", return_value=[(client, "fixture", "fixture")]), \
             patch.object(self.server, "_expand_underfilled_narration") as expand, \
             patch.object(self.server, "_polish_narration") as polish, \
             patch.object(self.server, "synthesize_speech") as tts:
            job = self.job(Path(tmp))
            self.server.run_pipeline(job.name, job, "Synthetic", 1, "")
            status = json.loads((job / "status.json").read_text())
            self.assertEqual("failed", status["status"])
            self.assertIn("Dangling claim reference", status["error"])
            expand.assert_not_called()
            polish.assert_not_called()
            tts.assert_not_called()
            self.assertFalse((job / "audio").exists())

    def test_invalid_cached_references_fail_before_any_provider_or_audio_work(self):
        for bad in ({"sections": sections()}, {"claim_schema_version": 1, "claim_catalog": CATALOG,
                      "sections": [{**sections()[0], "claim_ids": [UNKNOWN]}]},
                    {"claim_schema_version": 1, "claim_catalog": [], "sections": [{**sections()[0], "claim_ids": []}]}):
            with self.subTest(bad=bad), tempfile.TemporaryDirectory(dir="/tmp/opencode") as tmp, \
                 patch.object(self.server, "get_script_candidates") as provider, \
                 patch.object(self.server, "synthesize_speech") as tts:
                job = self.job(Path(tmp), bad)
                self.server.run_pipeline(job.name, job, "Synthetic", 1, "")
                status = json.loads((job / "status.json").read_text())
                self.assertEqual("failed", status["status"])
                provider.assert_not_called()
                tts.assert_not_called()
                self.assertFalse((job / "audio").exists())

    def test_cached_catalog_cannot_authorize_itself_without_current_research(self):
        script = {"claim_schema_version": 1, "claim_catalog": CATALOG, "sections": sections()}
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as tmp, \
             patch.object(self.server, "get_script_candidates") as provider, \
             patch.object(self.server, "synthesize_speech") as tts:
            job = self.job(Path(tmp), script)
            (job / "research.json").write_text('{"schema_version":2,"status":"unavailable"}')
            self.server.run_pipeline(job.name, job, "Synthetic", 1, "")
            status = json.loads((job / "status.json").read_text())
            self.assertEqual("failed", status["status"])
            self.assertIn("catalog is stale", status["error"])
            provider.assert_not_called()
            tts.assert_not_called()

    def test_attribution_selects_used_claims_and_never_falls_back_from_empty_references(self):
        research = importlib.import_module("video_factory.stages.research")
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as tmp:
            job = self.job(Path(tmp))
            ledger = json.loads((job / "research.json").read_text())
            policy = {"preferred_domains": ["example.com"], "source_owners": self.server.RESEARCH_SOURCE_OWNERS}
            self.assertEqual(["https://docs.example.com/a"], research.cited_source_urls(ledger, claim_ids=[CLAIM_ID], **policy))
            self.assertEqual([], research.cited_source_urls(ledger, claim_ids=[], **policy))
            with self.assertRaises(ValueError):
                research.cited_source_urls(ledger, claim_ids=[UNKNOWN], **policy)

    def test_legacy_cached_diagnostic_does_not_receive_research_attribution(self):
        legacy = {"title": "Synthetic", "sections": [{k: v for k, v in sections()[0].items() if k != "claim_ids"}]}
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as tmp, \
             patch.object(self.server, "audio_duration_seconds", return_value=3), \
             patch.object(self.server, "synthesize_speech") as tts:
            job = self.job(Path(tmp), legacy)
            (job / "audio").mkdir()
            (job / "audio/section_0.mp3").write_bytes(b"fixture-cache-only")

            def render(cmd, stage, **kwargs):
                (job / "output.mp4").write_bytes(b"fixture-render-only")

            with patch.object(self.server, "run_command", side_effect=render):
                self.server.run_pipeline(job.name, job, "Synthetic", 1, "")
            status = json.loads((job / "status.json").read_text())
            self.assertEqual("completed", status["status"], status)
            self.assertEqual("legacy_untracked", status["claim_linkage"])
            seo = json.loads((job / "seo.json").read_text())
            self.assertNotIn("Sources", seo["youtube_description"])
            self.assertNotIn("research_sources", seo)
            tts.assert_not_called()

    def test_stubbed_pipeline_persists_rewrite_links_and_composition_catalog(self):
        client = self.client({"title": "Synthetic", "sections": sections()})
        expanded = " ".join([TEXT] * 20)
        responses = [client.chat.completions.create.return_value,
                     self.client({"sections": [{"id": "s1", "text": expanded}]}).chat.completions.create.return_value]
        client.chat.completions.create.side_effect = responses
        polish_client = self.client({"sections": [{"id": "s1", "text": "Controllers continuously reconcile desired and observed state."}]})
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as tmp, patch.dict(os.environ, approved_rewrite_environment()), \
             patch.object(self.server, "generate_video_blueprint", return_value=None), \
             patch.object(self.server, "get_script_candidates", return_value=[(client, "fixture", "fixture")]), \
             patch.object(self.server, "make_openrouter_client", return_value=polish_client), \
             patch.object(self.server, "audio_duration_seconds", return_value=3), \
             patch.object(self.server, "synthesize_speech") as tts:
            job = self.job(Path(tmp))
            (job / "audio").mkdir()
            (job / "audio/section_0.mp3").write_bytes(b"fixture-cache-only-not-qualified-audio")

            def render(cmd, stage, **kwargs):
                self.assertEqual("render", stage)
                (job / "output.mp4").write_bytes(b"fixture-render-only-not-qualified-media")

            with patch.object(self.server, "run_command", side_effect=render):
                self.server.run_pipeline(job.name, job, "Synthetic", 1, "")
            status = json.loads((job / "status.json").read_text())
            self.assertEqual("completed", status["status"], status)
            self.assertEqual("tracked", status["claim_linkage"])
            self.assertEqual(1, status["claim_reference_count"])
            script = json.loads((job / "script.json").read_text())
            props = json.loads((job / "props.json").read_text())
            for artifact in (script, props):
                self.assertEqual(1, artifact["claim_schema_version"])
                self.assertEqual(CATALOG, artifact["claim_catalog"])
                self.assertEqual([CLAIM_ID], artifact["sections"][0]["claim_ids"])
            self.assertEqual(0o600, (job / "script.json").stat().st_mode & 0o777)
            tts.assert_not_called()


@unittest.skipUnless(shutil.which("node") and (ROOT / "video-factory/remotion/node_modules/typescript").is_dir(), "Node/TypeScript required")
class TypeScriptClaimReferenceTest(unittest.TestCase):
    def test_actual_composition_normalization_and_root_metadata_keep_refs_and_reject_dangling(self):
        source = r"""
const fs = require('fs'), path = require('path'), Module = require('module'), ts = require('typescript');
function load(relative, extra={}) {
  const filename = path.resolve(relative);
  const compiled = ts.transpileModule(fs.readFileSync(filename,'utf8'), {
    compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.React,esModuleInterop:true}
  }).outputText;
  const m = new Module(filename,module); m.paths = module.paths;
  m.require = id => {
    if (id in extra) return extra[id];
    if (id.startsWith('.') && id.endsWith('.json')) return require(path.resolve(path.dirname(filename), id));
    if (id.startsWith('.')) {
      for (const ext of ['.ts','.tsx']) {
        const target=path.resolve(path.dirname(filename),id+ext);
        if(fs.existsSync(target)) return load(target);
      }
    }
    return require(id);
  };
  m._compile(compiled,filename); return m.exports;
}
const references = load('src/claimReferences.ts');
const composition = load('src/compositions/AgentSkillsVideo.tsx', {
  '../fonts':{dmSansFontFamily:'sans-serif',jetBrainsFontFamily:'monospace'},
  '../claimReferences':references,
});
const root = load('src/Root.tsx', {'./compositions/AgentSkillsVideo':composition,
  './compositions/ThumbnailStill':{ThumbnailStill:()=>null},
  './compositions/MainVideo':{MainVideo:()=>null},'./data/narration_timeline.json':{}});
const element=root.Root().props.children.find(c=>c.props.id==='AgentSkillsVideo');
const input=JSON.parse(fs.readFileSync(0,'utf8'));
const sections=input.sections.map(s=>({...s,audio_path:'fixture.mp3',content_kind:'illustrative'}));
const normalized=composition.normalizeSections(sections,input.catalog,1);
const duration=composition.getAgentSkillsDurationInFrames(sections,input.catalog,1);
const metadata=element.props.calculateMetadata({props:{sections,claim_catalog:input.catalog,claim_schema_version:1}}).durationInFrames;
const legacyDuration=composition.getAgentSkillsDurationInFrames(sections.map(({claim_ids,...rest})=>rest));
let rejected=0;
for(const mutate of [
  s=>({...s,claim_ids:[input.unknown]}), s=>({...s,claim_ids:null}),
  s=>({...s,claim_ids:[...s.claim_ids,...s.claim_ids]}),s=>({...s,text:''}),
  s=>({...s,claim_ids:undefined}),s=>({...s,text:'α'+input.catalog[0].claim_id+'β_suffix'}),
  s=>({...s,content_kind:'verified'})
]) {
  const bad=[mutate(sections[0])];
  for(const invoke of [()=>composition.normalizeSections(bad,input.catalog,1),
    ()=>element.props.calculateMetadata({props:{sections:bad,claim_catalog:input.catalog,claim_schema_version:1}})]) {
    try { invoke(); } catch(e) { rejected++; }
  }
}
for(const badProps of [
  {sections,claim_catalog:[],claim_schema_version:1},
  {sections,claim_catalog:[...input.catalog,...input.catalog],claim_schema_version:1},
  {sections,claim_catalog:input.catalog,claim_schema_version:2},
]) {
  for(const invoke of [()=>composition.normalizeSections(badProps.sections,badProps.claim_catalog,badProps.claim_schema_version),
    ()=>element.props.calculateMetadata({props:badProps})]) {
    try { invoke(); } catch(e) { rejected++; }
  }
}
console.log(JSON.stringify({ids:normalized[0].claim_ids,kind:normalized[0].content_kind,duration,metadata,legacyDuration,rejected}));
"""
        result = subprocess.run(["node", "-e", source], cwd=ROOT / "video-factory/remotion", text=True,
                  input=json.dumps({"sections": sections(), "catalog": CATALOG, "unknown": UNKNOWN}),
                  capture_output=True, timeout=30)
        self.assertEqual(0, result.returncode, result.stderr)
        output = json.loads(result.stdout)
        self.assertEqual([CLAIM_ID], output["ids"])
        self.assertEqual(output["duration"], output["metadata"])
        self.assertEqual(output["duration"], output["legacyDuration"])
        self.assertEqual(20, output["rejected"])
        self.assertEqual("illustrative", output["kind"])


if __name__ == "__main__":
    unittest.main()
