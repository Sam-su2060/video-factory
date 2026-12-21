"""Release staging/selection is exercised only in disposable directories."""
import json
import os
from pathlib import Path
import subprocess
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from video_factory_release import release_sources, stage_release, verify_release, select_release


class ReleaseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(tempfile.TemporaryDirectory(dir="/tmp/opencode"))
        self.root = Path(self.tmp)

    def stage(self, image="a"):
        return stage_release(ROOT, self.root / "releases", "sha256:" + image * 64)

    def test_manifest_binds_source_image_and_dependencies_without_runtime_data(self):
        release = self.stage()
        manifest = verify_release(release)
        self.assertEqual("sha256:" + "a" * 64, manifest["image"])
        self.assertEqual({"requirements.lock", "remotion/package-lock.json"}, set(manifest["dependency_hashes"]))
        self.assertIn("app/video_factory/server.py", manifest["files"])
        self.assertIn("app/video_factory/constants.py", manifest["files"])
        self.assertIn("app/video_factory/seo.py", manifest["files"])
        self.assertIn("app/video_factory/sanitizers.py", manifest["files"])
        self.assertIn("app/video_factory/section_normalization.py", manifest["files"])
        self.assertIn("app/video_factory/prompts.py", manifest["files"])
        self.assertIn("app/video_factory/stages/__init__.py", manifest["files"])
        self.assertIn("app/video_factory/stages/research.py", manifest["files"])
        self.assertIn("app/video_factory/source_fetch.py", manifest["files"])
        self.assertIn("app/video_factory/repository_sources.py", manifest["files"])
        self.assertIn("app/video_factory/claims.py", manifest["files"])
        self.assertIn("app/video_factory/stages/critic.py", manifest["files"])
        self.assertIn("app/video_factory/stages/semantic.py", manifest["files"])
        self.assertIn("app/video_factory/stages/narration.py", manifest["files"])
        self.assertIn("app/video_factory/stages/timeline.py", manifest["files"])
        self.assertIn("app/video_factory/stages/beats.py", manifest["files"])
        self.assertIn("app/video_factory/stages/evidence.py", manifest["files"])
        self.assertIn("app/video_factory/stages/qc.py", manifest["files"])
        self.assertIn("app/video_factory/stages/ocr.py", manifest["files"])
        self.assertIn("app/video_factory/stages/mix.py", manifest["files"])
        self.assertIn("app/video_factory/stages/normalize.py", manifest["files"])
        self.assertIn("helpers/normalize_video_mix.py", manifest["files"])
        self.assertIn("helpers/check_preview_readiness.py", manifest["files"])
        self.assertIn("helpers/assess_job_qc.py", manifest["files"])
        self.assertIn("helpers/kokoro_tts_service.py", manifest["files"])
        self.assertIn("helpers/video_factory_studio.py", manifest["files"])
        self.assertIn("helpers/studio_assets/index.html", manifest["files"])
        self.assertIn("helpers/studio_assets/studio.css", manifest["files"])
        self.assertIn("helpers/studio_assets/studio.js", manifest["files"])
        self.assertIn("systemd/kokoro-tts.service", manifest["files"])
        self.assertIn("systemd/video-factory-studio.service", manifest["files"])
        installed = subprocess.run([sys.executable, "-S", str(release / "helpers/check_preview_readiness.py"),
                                    "--help"], capture_output=True, text=True, timeout=5,
                                   env={"PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(0, installed.returncode, installed.stderr)
        assess_help = subprocess.run([sys.executable, "-S", str(release / "helpers/assess_job_qc.py"),
                                      "--help"], capture_output=True, text=True, timeout=5,
                                     env={"PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(0, assess_help.returncode, assess_help.stderr)
        kokoro_help = subprocess.run([sys.executable, "-S", str(release / "helpers/kokoro_tts_service.py"),
                                      "--help"], capture_output=True, text=True, timeout=5,
                                     env={"PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(0, kokoro_help.returncode, kokoro_help.stderr)
        studio_help = subprocess.run([sys.executable, "-S", str(release / "helpers/video_factory_studio.py"),
                                      "--help"], capture_output=True, text=True, timeout=5,
                                     env={"PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(0, studio_help.returncode, studio_help.stderr)
        self.assertIn("build/check-ffmpeg-security.py", manifest["files"])
        self.assertIn("workflows/video-factory-feature-preview.json", manifest["files"])
        self.assertIn("workflows/video-factory-production.json", manifest["files"])
        self.assertIn("workflows/video-factory-upload-approved.json", manifest["files"])
        self.assertIn("workflows/video-factory-topic-scout.json", manifest["files"])
        self.assertIn("workflows/video-factory-style-scout.json", manifest["files"])
        self.assertIn("app/video_factory/stages/topic_scout.py", manifest["files"])
        self.assertIn("app/video_factory/stages/youtube_style_scout.py", manifest["files"])
        self.assertIn("app/video_factory/stages/sound.py", manifest["files"])
        self.assertIn("helpers/mix_video_assets.py", manifest["files"])
        self.assertIn("helpers/prepare_video_attachments.py", manifest["files"])
        self.assertIn("app/video_factory/stages/attachments.py", manifest["files"])
        self.assertIn("app/video_factory/stages/review.py", manifest["files"])
        self.assertIn("helpers/review_video_job.py", manifest["files"])
        self.assertIn("app/video_factory/stages/review_digest.py", manifest["files"])
        self.assertIn("helpers/prepare_review_digest.py", manifest["files"])
        self.assertIn("app/video_factory/stages/delivery_preflight.py", manifest["files"])
        self.assertIn("helpers/preflight_video_delivery.py", manifest["files"])
        self.assertIn("app/video_factory/topic_ledger.py", manifest["files"])
        self.assertIn("app/video_factory/topic_scoring.py", manifest["files"])
        self.assertIn("app/video_factory/topic_shadow.py", manifest["files"])
        self.assertIn("helpers/scout_topics.py", manifest["files"])
        self.assertIn("app/video_factory/topic_selection.py", manifest["files"])
        self.assertIn("app/video_factory/topic_admission.py", manifest["files"])
        self.assertIn("helpers/select_topic.py", manifest["files"])
        self.assertIn("remotion/render-thumbnail.cjs", manifest["files"])
        self.assertIn("remotion/scripts/precompute-shiki-tokens.mjs", manifest["files"])
        self.assertIn("remotion/scripts/precompute-elk-layout.mjs", manifest["files"])
        self.assertIn("remotion/src/compositions/ThumbnailStill.tsx", manifest["files"])
        self.assertIn("remotion/src/thumbnail-index.tsx", manifest["files"])
        for name in ("worker.cjs", "dom.cjs"):
            self.assertIn("capture/" + name, manifest["files"])
        from video_factory.stages.evidence import capture_worker_dir
        self.assertEqual(release / "capture", capture_worker_dir(release / "app/video_factory/stages/evidence.py"))
        self.assertIn("app/video_factory/providers/__init__.py", manifest["files"])
        self.assertIn("app/video_factory/providers/tts.py", manifest["files"])
        self.assertIn("app/video_factory/upload_qc.py", manifest["files"])
        self.assertIn("app/video_factory/youtube_attachments.py", manifest["files"])
        self.assertIn("app/video_factory/review_actions.py", manifest["files"])
        self.assertIn("remotion/src/claimReferences.ts", manifest["files"])
        for file in ("theme/tokens.ts", "visualBeats.ts", "components/CameraFrame.tsx", "components/ProgressiveFocus.tsx",
                     "scenes/QuoteCard.tsx", "scenes/KineticStat.tsx", "scenes/LogoRow.tsx", "scenes/EvidenceShot.tsx"):
            self.assertIn("remotion/src/" + file, manifest["files"])
        self.assertIn("remotion/src/fonts/manifest.json", manifest["files"])
        self.assertFalse(any("node_modules" in p or p.startswith("data/") or ".env" in p and p != "runtime.env" for p in manifest["files"]))
        self.assertEqual(release, self.stage())
        self.assertEqual(0o444, (release / "app/video_factory/server.py").stat().st_mode & 0o777)

    def test_modified_sources_fail_verification(self):
        release = self.stage()
        file = release / "app/video_factory/server.py"
        file.chmod(0o644)
        file.write_text("tampered")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            verify_release(release)

    def test_extra_files_fail_verification(self):
        release = self.stage()
        release.chmod(0o755)
        (release / "unexpected.txt").write_text("unreviewed")
        with self.assertRaisesRegex(ValueError, "file set"):
            verify_release(release)

    def test_runtime_image_dependency_summary_and_directory_name_must_agree(self):
        release = self.stage()
        manifest_path = release / "manifest.json"
        original = manifest_path.read_text()
        release.chmod(0o755)
        manifest_path.chmod(0o644)
        for change, message in (({"image": "sha256:" + "c" * 64}, "runtime image"),
                                ({"dependency_hashes": {"requirements.lock": "0" * 64}}, "dependency summary")):
            manifest_path.write_text(json.dumps({**json.loads(original), **change}))
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, message):
                verify_release(release)
        manifest_path.write_text(original)
        renamed = release.with_name("0" * 24)
        release.rename(renamed)
        with self.assertRaisesRegex(ValueError, "directory name"):
            select_release(self.root, renamed)

    def test_nested_credentials_generated_media_and_dependencies_are_excluded(self):
        repo = self.root / "fixture-repo"
        for path in release_sources(ROOT).values():
            target = repo / path.relative_to(ROOT)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
        src = repo / "video-factory/remotion/src"
        for relative in (".env", "ignored.mp4", "node_modules/fake/package.json"):
            target = src / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("fixture-only-excluded-content")
        release = stage_release(repo, self.root / "releases", "sha256:" + "a" * 64)
        files = verify_release(release)["files"]
        self.assertNotIn("remotion/src/.env", files)
        self.assertNotIn("remotion/src/ignored.mp4", files)
        self.assertNotIn("remotion/src/node_modules/fake/package.json", files)

    def test_mutable_image_tags_are_rejected(self):
        for image in ("localhost/video-factory:latest", "localhost/video-factory:test", "sha256:bad"):
            with self.assertRaises(ValueError):
                stage_release(ROOT, self.root / "releases", image)

    def test_switch_and_managed_rollback_restore_whole_release_and_image(self):
        first, second = self.stage("a"), self.stage("b")
        self.assertIsNone(select_release(self.root, first))
        self.assertEqual(first, select_release(self.root, second))
        previous = (self.root / "previous").resolve()
        self.assertEqual(first, previous)
        select_release(self.root, previous)
        self.assertEqual(first, (self.root / "current").resolve())
        self.assertIn("sha256:" + "a" * 64, (self.root / "current/runtime.env").read_text())

    def test_host_helper_imports_need_no_provider_dependencies(self):
        release = self.stage()
        script = """
import runpy,sys
from pathlib import Path
root=Path(sys.argv[1])
for name in ('youtube-upload','n8n_bridge.py','kokoro_tts_service.py','video_factory_studio.py','assess_job_qc.py','prune_video_factory_jobs.py','review_video_job.py','prepare_review_digest.py','preflight_video_delivery.py','scout_topics.py','select_topic.py'):
    runpy.run_path(str(root/'helpers'/name),run_name='helper_import_test')
assert not any(n in sys.modules for n in ('fastapi','pydantic','openai','google.auth'))
from video_factory.stages.review import _sources
import hashlib,time
assert _sources(time.monotonic()+5)['review_video_job.py']['sha256'] == hashlib.sha256((root/'helpers/review_video_job.py').read_bytes()).hexdigest()
from video_factory.stages.review_digest import _sources as digest_sources
assert digest_sources(time.monotonic()+5)['prepare_review_digest.py']['sha256'] == hashlib.sha256((root/'helpers/prepare_review_digest.py').read_bytes()).hexdigest()
from video_factory.stages.delivery_preflight import _sources as preflight_sources
assert preflight_sources(time.monotonic()+5)['preflight_video_delivery.py'] == hashlib.sha256((root/'helpers/preflight_video_delivery.py').read_bytes()).hexdigest()
from video_factory.youtube_attachments import _sources as attachment_sources
from video_factory.youtube_attachments import CanonicalFixtureLedger
import inspect
assert 'attachment_backend' in inspect.signature(runpy.run_path(str(root/'helpers/youtube-upload'),run_name='canonical_import')['upload_video']).parameters
assert type(CanonicalFixtureLedger()) is CanonicalFixtureLedger
assert attachment_sources(time.monotonic()+5)['youtube-upload'] == hashlib.sha256((root/'helpers/youtube-upload').read_bytes()).hexdigest()
assert attachment_sources(time.monotonic()+5)['youtube_attachments.py'] == hashlib.sha256((root/'app/video_factory/youtube_attachments.py').read_bytes()).hexdigest()
from video_factory.review_actions import SyntheticReviewActions, ReviewActionError
try:
    SyntheticReviewActions().issue(root/'missing-job')
except ReviewActionError:
    pass
else:
    raise AssertionError('review actions must default disabled')
assert not (root/'missing-job').exists()
from video_factory.topic_ledger import normalize_url, fixed
assert normalize_url('HTTPS://Feed.Example:443/a?b=2&a=1#fragment') == 'https://feed.example/a?b=2&a=1'
assert not any(fixed()[key] for key in ('live_collection','generation','upload','transmission','schedule','publish'))
assert not any(n in sys.modules for n in ('fastapi','pydantic','openai','httpx','google.auth'))
from video_factory.timing import build_composition_timing
assert build_composition_timing([])['total_duration_frames'] == 362
"""
        result = subprocess.run([sys.executable, "-S", "-c", script, str(release)], env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(0, result.returncode, result.stderr)

    def test_font_manifest_matches_vendored_assets_and_licenses(self):
        import hashlib
        fonts = ROOT / "video-factory/remotion/src/fonts"
        for name, info in json.loads((fonts / "manifest.json").read_text()).items():
            self.assertEqual(info["sha256"], hashlib.sha256((fonts / name).read_bytes()).hexdigest())

    def test_released_topic_helper_operates_with_site_packages_disabled(self):
        release = self.stage()
        # Safe store ancestry is intentional; the shared /tmp/opencode parent
        # may be group-writable and is unsuitable for owned ledger storage.
        private = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="released-topics-", dir="/tmp")))
        store = private / "ledger"
        helper = release / "helpers/scout_topics.py"
        fixture = ROOT / "tests/fixtures/video_factory/topic_feed_synthetic.json"
        results = []
        for command, extra in (("init", []), ("ingest", ["--fixture", str(fixture)]), ("show", []),
                               ("ingest", ["--fixture", str(fixture)])):
            result = subprocess.run([sys.executable, "-S", str(helper), command, "--store", str(store), *extra],
                capture_output=True, text=True, timeout=10, env={"PYTHONDONTWRITEBYTECODE": "1"})
            self.assertEqual(0, result.returncode, result.stderr)
            results.append(json.loads(result.stdout))
        self.assertEqual(["initialized", "ingested", "observed", "replayed"], [value["status"] for value in results])
        self.assertEqual(verify_release(release)["files"]["app/video_factory/topic_ledger.py"], results[1]["producer_sha256"])
        self.assertEqual(results[1]["counts"], results[3]["counts"])
        before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in store.iterdir()}
        result = subprocess.run([sys.executable, "-S", str(helper), "rank", "--store", str(store),
                                 "--as-of", "2026-11-09T12:00:00Z"], capture_output=True, text=True,
                                timeout=10, env={"PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(0, result.returncode, result.stderr)
        ranked = json.loads(result.stdout)
        self.assertEqual("ranked", ranked["status"])
        self.assertEqual("fixture-topic-alpha", ranked["proposals"][0]["topic_id"])
        self.assertEqual(0, ranked["proposals"][0]["score"])
        for name in ("topic_ledger.py", "topic_scoring.py"):
            self.assertEqual(verify_release(release)["files"]["app/video_factory/" + name], ranked["sources"][name])
        self.assertEqual(verify_release(release)["files"]["helpers/scout_topics.py"], ranked["sources"]["scout_topics.py"])
        self.assertEqual(before, {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in store.iterdir()})

    def test_released_shadow_cli_binds_released_sources_and_evaluates_readonly(self):
        release = self.stage()
        private = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="released-shadow-", dir="/tmp")))
        store, helper = private / "store", release / "helpers/scout_topics.py"
        def cli(command, *extra):
            result = subprocess.run([sys.executable, "-S", str(helper), command, "--store", str(store), *extra],
                capture_output=True, text=True, timeout=10, env={"PYTHONDONTWRITEBYTECODE": "1"})
            self.assertEqual(0, result.returncode, result.stderr)
            return json.loads(result.stdout)
        cli("init")
        cli("ingest", "--fixture", str(ROOT / "tests/fixtures/video_factory/topic_scoring_synthetic.json"))
        before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in store.iterdir()}
        context = cli("shadow-context", "--as-of", "2026-11-09T12:00:00Z")
        files = verify_release(release)["files"]
        for name, relative in (("topic_shadow.py", "app/video_factory/topic_shadow.py"), ("scout_topics.py", "helpers/scout_topics.py")):
            self.assertEqual(files[relative], context["binding"]["sources"][name])
        packet = json.loads((ROOT / "tests/fixtures/video_factory/topic_shadow_synthetic.json").read_bytes())
        packet["binding"] = context["binding"]
        members = {p["topic_id"]: p["proposal_sha256"] for p in context["binding"]["slate"]}
        for decision in packet["decisions"]:
            decision["proposal_sha256"] = members[decision["topic_id"]]
        path = private / "packet.json"
        path.write_text(json.dumps(packet))
        extra = ("--as-of", "2026-11-09T12:00:00Z", "--evaluation-as-of", "2026-11-23T12:00:00Z", "--fixture", str(path))
        result = cli("shadow-evaluate", *extra)
        self.assertEqual("shadow_evaluated", result["status"])
        self.assertEqual({"N": 5, "A": 2, "R": 1, "B": 1, "V": 4, "U": 1}, result["counts"])
        self.assertEqual(result, cli("shadow-evaluate", *extra))
        self.assertEqual(before, {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in store.iterdir()})

    def test_released_selection_cli_binds_sources_and_replays_original_receipt(self):
        release = self.stage()
        private = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="released-selection-", dir="/tmp")))
        ledger, reservations = private / "ledger", private / "reservations"
        env = {"PYTHONDONTWRITEBYTECODE": "1"}
        def run(helper, *args):
            result = subprocess.run([sys.executable, "-S", str(release / "helpers" / helper), *args],
                capture_output=True, text=True, timeout=10, env=env)
            self.assertEqual(0, result.returncode, result.stderr)
            return json.loads(result.stdout)
        run("scout_topics.py", "init", "--store", str(ledger))
        run("scout_topics.py", "ingest", "--store", str(ledger), "--fixture", str(ROOT / "tests/fixtures/video_factory/topic_scoring_synthetic.json"))
        common = ("--ledger", str(ledger), "--reservations", str(reservations), "--namespace", "fixture-release")
        run("select_topic.py", "init", *common)
        context = run("select_topic.py", "context", *common, "--as-of", "2026-11-09T12:00:00Z")
        files = verify_release(release)["files"]
        for name, digest in context["binding"]["sources"].items():
            relative = ("helpers/" if name in ("select_topic.py", "scout_topics.py") else "app/video_factory/") + name
            self.assertEqual(files[relative], digest)
        packet = json.loads((ROOT / "tests/fixtures/video_factory/topic_selection_synthetic.json").read_bytes())
        packet.update(binding=context["binding"], **context["binding"]["orderedslate"][0])
        path = private / "packet.json"
        path.write_text(json.dumps(packet))
        extra = ("--as-of", "2026-11-09T12:00:00Z", "--fixture", str(path))
        receipt = run("select_topic.py", "reserve", *common, *extra)
        self.assertEqual("reserved_synthetic", receipt["status"])
        self.assertEqual(context["binding"]["sources"], receipt["sources"])
        before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in reservations.iterdir()}
        self.assertEqual(receipt, run("select_topic.py", "reserve", *common, *extra))
        self.assertEqual(receipt, run("select_topic.py", "show", *common, "--attempt-id", packet["attempt_id"]))
        self.assertEqual(before, {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in reservations.iterdir()})

    def test_released_admission_module_defaults_disabled_and_runs_synthetic_readonly_upstream(self):
        release = self.stage()
        private = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="released-admission-", dir="/tmp")))
        script = """
import sys,json,hashlib
from pathlib import Path
sys.path.insert(0,str(Path(sys.argv[1])/'app'))
from video_factory import topic_admission as a,topic_ledger as l,topic_selection as s
root=Path(sys.argv[2]); fixture=Path(sys.argv[3])
paths=(root/'ledger',root/'reservations',root/'admissions')
for name in ('init','admit','show'):
    try: getattr(a.SyntheticTopicAdmission(),name)(*paths,namespace='fixture-release')
    except a.TopicAdmissionError: pass
    else: raise AssertionError('must default disabled')
assert not any(root.iterdir())
l.init_store(paths[0]); l.ingest_fixture(paths[0],fixture/'topic_scoring_synthetic.json')
s.init_store(*paths[:2],namespace='fixture-release')
binding=s.selection_context(*paths[:2],namespace='fixture-release',as_of='2026-11-09T12:00:00Z')['binding']
packet=json.loads((fixture/'topic_selection_synthetic.json').read_bytes())
packet.update(binding=binding,**binding['orderedslate'][0])
r=s.reserve_topic(*paths[:2],namespace='fixture-release',as_of='2026-11-09T12:00:00Z',packet=packet)
before=[{p.name:(p.read_bytes(),p.stat().st_mtime_ns) for p in d.iterdir()} for d in paths[:2]]
policy=a.FixturePolicy(**json.loads((fixture/'topic_admission_synthetic.json').read_bytes()))
api=a.SyntheticTopicAdmission(fixture_policy=policy,clock=lambda:1794225600,
    capacity=lambda:{'free_bytes':4096,'slots':1},killswitch=lambda:False)
api.init(*paths,namespace='fixture-release')
request={'selection_packet':packet,'as_of':'2026-11-09T12:00:00Z',
    'reservation_receipt_sha256':r['receipt_sha256'],'estimated_cost_microusd':1000000}
s.reserve_topic=lambda *args,**kwargs: (_ for _ in ()).throw(AssertionError('reserve forbidden'))
result=api.admit(*paths,namespace='fixture-release',request=request)
assert result['sources']['topic_admission.py']==hashlib.sha256((Path(sys.argv[1])/'app/video_factory/topic_admission.py').read_bytes()).hexdigest()
api.clock=api.capacity=api.killswitch=lambda: (_ for _ in ()).throw(AssertionError('replay guard'))
assert result==api.admit(*paths,namespace='fixture-release',request=request)
assert result==api.show(*paths,namespace='fixture-release',reservation_key=r['reservation_key'])
assert before==[{p.name:(p.read_bytes(),p.stat().st_mtime_ns) for p in d.iterdir()} for d in paths[:2]]
assert not any(n in sys.modules for n in ('fastapi','pydantic','openai','httpx','video_factory.server','video_factory.state'))
"""
        result = subprocess.run([sys.executable, "-S", "-c", script, str(release), str(private), str(ROOT / "tests/fixtures/video_factory")],
            env={"PYTHONDONTWRITEBYTECODE": "1"}, capture_output=True, text=True, timeout=15)
        self.assertEqual(0, result.returncode, result.stderr)

    def test_selection_preserves_unrelated_pointer_files(self):
        release = self.stage()
        pointer = self.root / "previous"
        pointer.write_text("unrelated operator work")
        with self.assertRaises(ValueError):
            select_release(self.root, release)
        self.assertEqual("unrelated operator work", pointer.read_text())
        self.assertFalse((self.root / "current").exists())

    def test_selection_rejects_release_outside_managed_storage(self):
        release = self.stage()
        other = self.root / "other"
        other.mkdir()
        with self.assertRaises(ValueError):
            select_release(other, release)
        self.assertFalse((other / "current").exists())


if __name__ == "__main__":
    unittest.main()
