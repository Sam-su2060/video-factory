"""Synthetic auth-action contracts, not live identity or production qualification."""
import base64
from copy import deepcopy
from datetime import datetime
import hashlib
import hmac
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video-factory/app"))
from video_factory import review_actions as e
from video_factory.stages import attachments as a, review as r
from video_factory.stages.timeline import invalidate_downstream_for_change
from video_factory.state import atomic_write_json, digest
from test_attachments import attachment_fixture, fake_renderer, runner, IMAGE, SOURCE

KEY = bytes(range(32))  # Public synthetic fixture, never a runtime key.
ATTESTED = {"namespace": e.VERSION, "issuer": "fixture-issuer", "subject": "fixture-editor",
            "method": "POST", "session_valid": True, "csrf_valid": True}
CHILD = """
import json,os,signal,sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from video_factory import review_actions as e
from video_factory.stages import review as r
root = Path(sys.argv[2])
packet = json.loads(sys.stdin.readline())
attested = {'namespace': e.VERSION, 'issuer': 'fixture-issuer', 'subject': 'fixture-editor',
            'method': 'POST', 'session_valid': True, 'csrf_valid': True}
api = e.SyntheticReviewActions(principal_adapter=lambda request: dict(attested), signing_key=bytes(range(32)),
        clock=lambda: packet['now'], allowlist=[('fixture-issuer', 'fixture-editor')])
def audit(event, args):
    if event.startswith(('socket.', 'subprocess.', 'os.system', 'os.exec', 'os.spawn')):
        raise AssertionError('external effect')
    if event == 'open':
        name = str(args[0])
        if any(part in name for part in ('delivery.json', '.env', 'credentials', 'token.json')):
            raise AssertionError('credential/delivery read')
sys.addaudithook(audit)
assert not any(n in sys.modules for n in ('fastapi','pydantic','openai','httpx','google.auth'))
"""


class AuthenticatedReviewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared = tempfile.TemporaryDirectory(prefix="auth-review-shared-", dir="/tmp/opencode")
        cls.addClassCleanup(cls.shared.cleanup)
        attachment_fixture(cls.shared.name)
        a.prepare_attachments(cls.shared.name, image=IMAGE, source=SOURCE, runner=runner, renderer=fake_renderer)

    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory(prefix="auth-review-", dir="/tmp/opencode"))
        self.root = Path(self.temp) / "job_fixture"
        shutil.copytree(self.shared.name, self.root)
        self.attested = dict(ATTESTED)
        self.allowed = [(ATTESTED["issuer"], ATTESTED["subject"])]
        self.now = [int(time.time()) + 2]
        self.api = self.make_api()
        self.opened = self.open()
        self.body = {"revision": self.opened["review"]["revision"], "action": "approve", "notes": "", "confirmed": True}

    def open(self, **kwargs):
        args = {"disclosure": "not_required", "reason": "Non-realistic synthetic diagrams",
                "realism": "non_realistic", "actor": "self-declared-not-authorized"}
        return r.open_review(self.root, **{**args, **kwargs})

    def make_api(self, **kwargs):
        return e.SyntheticReviewActions(**{"principal_adapter": lambda request: dict(self.attested), "signing_key": KEY,
                     "clock": lambda: self.now[0], "allowlist": self.allowed, **kwargs})

    def issue(self, **kwargs):
        return self.api.issue(self.root, body=self.body, **kwargs)

    def consume(self, token, **kwargs):
        return self.api.consume(self.root, body=self.body, token=token, **kwargs)

    def records(self):
        parent = self.root / e.NAME
        return {p.relative_to(parent).as_posix(): p.read_bytes() for p in parent.rglob("*") if p.is_file()}

    def resign(self, claims=None, *, raw=None, domain=e.DOMAIN, key=KEY):
        raw = e._canonical(claims) if raw is None else raw
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode() + "." + hmac.new(key, domain + raw, hashlib.sha256).hexdigest()

    def child(self, code, token):
        process = subprocess.Popen([sys.executable, "-S", "-c", CHILD + code, str(ROOT / "video-factory/app"), str(self.root)],
                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                  env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "PYTHONDONTWRITEBYTECODE": "1"})
        self.addCleanup(lambda: process.kill() if process.poll() is None else None)
        process.stdin.write(json.dumps({"body": self.body, "token": token, "now": self.now[0]}) + "\n")
        process.stdin.flush()
        return process

    def test_default_and_all_partial_injections_refuse_before_io_key_adapter_clock(self):
        adapter, clock = Mock(side_effect=AssertionError("adapter")), Mock(side_effect=AssertionError("clock"))
        injections = {"principal_adapter": adapter, "signing_key": KEY, "clock": clock, "allowlist": self.allowed}
        with patch.object(e, "_job_path", side_effect=AssertionError("filesystem")) as paths, patch.object(e.hmac, "new", side_effect=AssertionError("key used")) as key_use:
            for mask in range(15):
                api = e.SyntheticReviewActions(**{key: value for i, (key, value) in enumerate(injections.items()) if mask & (1 << i)})
                for operation in (api.issue, api.consume):
                    with self.subTest(mask=mask, operation=operation.__name__), self.assertRaises(e.ReviewActionError):
                        operation(object(), body=self.body)
        for observed in (adapter, clock, paths, key_use):
            observed.assert_not_called()
        self.assertFalse((self.root / e.NAME).exists())

    def test_invalid_configuration_refuses_before_callbacks_or_filesystem(self):
        bad = [{"signing_key": key} for key in (b"", b"x" * 31, b"x" * 33, bytearray(KEY), "x" * 32, lambda: KEY)]
        bad += [{"allowlist": value} for value in ([], self.allowed * 65, self.allowed * 2, ["fixture-editor"],
                    [("", "fixture-editor")], [("issuer", "x" * 49)], [["issuer", "subject"]], {("issuer", "subject")})]
        bad += [{"clock": 1}, {"principal_adapter": object()}]
        adapter = Mock(side_effect=AssertionError("callback"))
        with patch.object(e, "_job_path", side_effect=AssertionError("filesystem")) as paths:
            for args in bad:
                api = self.make_api(principal_adapter=adapter, **args) if "principal_adapter" not in args else self.make_api(**args)
                with self.subTest(fields=list(args)), self.assertRaises(e.ReviewActionError):
                    api.issue(self.root, body=self.body)
        adapter.assert_not_called()
        paths.assert_not_called()

    def test_exact_allowlist_accepts_one_and_64_and_rejects_substring_identity(self):
        self.allowed.extend(("fixture-issuer", "other-" + str(n)) for n in range(63))
        token = self.issue()
        self.consume(token)
        self.assertEqual(64, len(self.allowed))
        for key in ("issuer", "subject"):
            self.attested[key] = ATTESTED[key] + "-suffix"
            with self.assertRaises(e.ReviewActionError):
                self.issue()
            self.attested[key] = ATTESTED[key]

    def test_get_session_csrf_namespace_and_body_identity_refuse_early(self):
        with patch.object(e, "_job_path", side_effect=AssertionError("filesystem")) as paths:
            for key, value in (("method", "GET"), ("method", "post"), ("session_valid", False), ("csrf_valid", 1),
                               ("namespace", "production"), ("issuer", "other"), ("subject", "other")):
                self.attested[key] = value
                with self.subTest(field=key), self.assertRaises(e.ReviewActionError):
                    self.issue()
                self.attested = dict(ATTESTED)
            for field in ("actor", "principal", "issuer", "subject", "method", "session", "csrf", "publish", "schedule"):
                with self.subTest(field=field), self.assertRaises(e.ReviewActionError):
                    self.api.issue(self.root, body={**self.body, field: "body-identity-not-trusted"})
        paths.assert_not_called()

    def test_confirmed_post_only_at_both_issue_and_consume(self):
        token = self.issue()
        for value in (False, None, 1, "true"):
            body = {**self.body, "confirmed": value}
            for operation in (lambda: self.api.issue(self.root, body=body), lambda: self.api.consume(self.root, body=body, token=token)):
                with self.subTest(value=value), self.assertRaises(e.ReviewActionError):
                    operation()
        self.attested["method"] = "GET"
        with self.assertRaises(e.ReviewActionError):
            self.consume(token)
        self.assertFalse((self.root / e.NAME).exists())

    def test_action_notes_and_body_bounds_refuse_before_adapter(self):
        bad = [{"action": action} for action in ("publish", "schedule", "approved", "rejected", "", [], None)]
        bad += [{"notes": notes} for notes in (None, " x", "x ", "bad\ntext", "x" * 4097)]
        bad += [{"revision": revision} for revision in ("", "a" * 63, "A" * 64, 1)]
        with patch.object(self.api, "_adapter", side_effect=AssertionError("adapter")) as adapter:
            for changed in bad:
                with self.subTest(fields=list(changed)), self.assertRaises(e.ReviewActionError):
                    self.api.issue(self.root, body={**self.body, **changed})
        adapter.assert_not_called()
        self.body.update(action="reject")
        with self.assertRaises(e.ReviewActionError):
            self.issue()

    def test_private_token_current_crypto_bindings_nonce_and_derived_actor(self):
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        token = self.issue()
        second = self.issue()
        claims, _ = self.api._decode(token)
        self.assertEqual(e.CLAIMS, set(claims))
        self.assertNotEqual(claims["nonce"], self.api._decode(second)[0]["nonce"])
        self.assertEqual(32, len(bytes.fromhex(claims["nonce"])))
        self.assertEqual(self.now[0], claims["iat"])
        self.assertEqual(300, claims["exp"] - claims["iat"])
        self.assertEqual(hashlib.sha256(os.fsencode(self.root.resolve())).hexdigest(), claims["path_sha256"])
        self.assertEqual(hashlib.sha256((self.root / "review.json").read_bytes()).hexdigest(), claims["review_pointer_sha256"])
        self.assertFalse((self.root / e.NAME).exists())
        result = self.consume(token)
        self.assertEqual("approved", result["state"])
        self.assertEqual({**r._fixed(), "transmission_allowed": False, "publish_allowed": False, "schedule_allowed": False},
                         {key: result[key] for key in e._fixed()})
        decision = r.show_review(self.root)["decision"]
        self.assertEqual(e._actor({k: ATTESTED[k] for k in ("issuer", "subject")}), decision["actor"])
        self.assertNotEqual(self.opened["snapshot"]["actor"], decision["actor"])
        self.assertEqual(self.now[0], int(datetime.fromisoformat(decision["at"]).timestamp()))
        for relative, raw in self.records().items():
            self.assertNotIn(token.encode(), raw)
            self.assertNotIn(KEY, raw)
            path = self.root / e.NAME / relative
            self.assertEqual(0o600, path.stat().st_mode & 0o777)
            self.assertEqual(1, path.stat().st_nlink)
            self.assertEqual(0o700, path.parent.stat().st_mode & 0o777)
        for path, raw in before.items():
            if path.name != "review.json":
                self.assertEqual(raw, path.read_bytes())

    def test_reject_notes_bound_exactly_unicode_allowed_and_never_exposed(self):
        self.body.update(action="reject", notes="Needs private review: café")
        token = self.issue()
        self.body["notes"] += "."
        with self.assertRaises(e.ReviewActionError):
            self.consume(token)
        self.body["notes"] = "Needs private review: café"
        result = self.consume(token)
        self.assertNotIn("private", json.dumps(result))
        self.assertEqual(self.body["notes"], r.show_review(self.root)["decision"]["notes"])

    def test_e1b_disclosure_rejection_rules_remain_authoritative_without_consumption(self):
        for disclosure, realism in (("unknown", "non_realistic"), ("required", "realistic"), ("not_required", "unknown")):
            newer = self.open(disclosure=disclosure, realism=realism, reason=disclosure + realism)
            self.body["revision"] = newer["review"]["revision"]
            with self.assertRaises(e.ReviewActionError):
                self.issue()
        self.assertFalse((self.root / e.NAME).exists())
        self.body.update(action="reject", notes="Unresolved disclosure")
        self.consume(self.issue())

    def test_signed_token_is_canonical_strict_bounded_and_domain_separated(self):
        claims, _ = self.api._decode(self.issue())
        raw = e._canonical(claims)
        invalid = ("", "x" * 8193, "a.b", self.resign(claims, domain=b"wrong-domain"), self.resign(claims, key=b"z" * 32),
                   self.resign(raw=json.dumps(claims, indent=2).encode()), self.resign(raw=raw[:-1] + b',"iat":1}'),
                   self.resign(raw=b'{"iat":NaN}'), self.resign(raw=b'[]'), self.resign(raw=b'{' + b' ' * 4096 + b'}'),
                   self.resign(raw=b'{"x":' + b'[' * 1500 + b'0' + b']' * 1500 + b'}'))
        for token in invalid:
            with self.subTest(index=invalid.index(token)), self.assertRaises(e.ReviewActionError):
                self.consume(token)
        token = self.issue()
        with patch.object(e.hmac, "compare_digest", wraps=hmac.compare_digest) as comparison:
            self.consume(token)
        self.assertGreaterEqual(comparison.call_count, 1)

    def test_all_claim_tampering_or_validly_resigned_wrong_bindings_refuse(self):
        claims, _ = self.api._decode(self.issue())
        for key in claims:
            changed = deepcopy(claims)
            changed[key] = ("f" * 64 if key.endswith("sha256") or key == "revision" else "wrong")
            if key == "principal":
                changed[key] = {"issuer": "fixture-issuer", "subject": "other"}
            with self.subTest(key=key), self.assertRaises(e.ReviewActionError):
                self.consume(self.resign(changed))
        for changed in ({**claims, "extra": True}, {k: v for k, v in claims.items() if k != "nonce"}):
            with self.assertRaises(e.ReviewActionError):
                self.consume(self.resign(changed))
        token = self.issue()
        with self.assertRaises(e.ReviewActionError):
            self.consume(("A" if token[0] != "A" else "B") + token[1:])
        self.assertFalse((self.root / e.NAME).exists())

    def test_ttl_and_epoch_exact_integer_no_skew_and_expiry_boundary(self):
        for ttl in (0, 301, True, 1.0, "300"):
            with self.subTest(ttl=ttl), self.assertRaises(e.ReviewActionError):
                self.issue(ttl=ttl)
        token = self.issue(ttl=1)
        claims, _ = self.api._decode(token)
        for value in (True, 1.0, "123", -1, 253402300800):
            with self.subTest(value=value), self.assertRaises(e.ReviewActionError):
                self.make_api(clock=lambda: value).issue(self.root, body=self.body)
        for key, value in (("iat", True), ("exp", float(claims["exp"])), ("exp", claims["iat"] + 301), ("exp", claims["iat"])):
            with self.subTest(field=key, value=value), self.assertRaises(e.ReviewActionError):
                self.consume(self.resign({**claims, key: value}))
        self.now[0] = claims["iat"] - 1
        with self.assertRaises(e.ReviewActionError):
            self.make_api().consume(self.root, body=self.body, token=token)
        self.now[0] = claims["exp"]
        with self.assertRaises(e.ReviewActionError):
            self.consume(token)
        self.assertFalse((self.root / e.NAME).exists())

    def test_backward_clock_within_issue_between_calls_and_fresh_instance_history(self):
        token = self.issue()
        self.now[0] -= 1
        with self.assertRaises(e.ReviewActionError):
            self.issue()
        self.now[0] += 1
        self.consume(token)
        self.body["revision"] = self.open(reason="New revision")["review"]["revision"]
        self.now[0] -= 1
        with self.assertRaises(e.ReviewActionError):
            self.make_api().issue(self.root, body=self.body)
        readings = iter((self.now[0] + 10, self.now[0] + 9))
        with self.assertRaises(e.ReviewActionError):
            self.make_api(clock=lambda: next(readings)).issue(self.root, body=self.body)

    def test_revocation_allowlist_changes_and_principal_switch_before_consume(self):
        token = self.issue()
        self.allowed[0] = ("fixture-issuer", "other")
        with self.assertRaises(e.ReviewActionError):
            self.consume(token)
        self.allowed[:] = [(ATTESTED["issuer"], ATTESTED["subject"]), ("fixture-issuer", "other")]
        with self.assertRaises(e.ReviewActionError):
            self.consume(token)
        self.attested["subject"] = "other"
        with self.assertRaises(e.ReviewActionError):
            self.consume(token)
        self.attested = dict(ATTESTED)
        self.attested["session_valid"] = False
        with self.assertRaises(e.ReviewActionError):
            self.consume(token)
        self.assertFalse((self.root / e.NAME).exists())

    def test_revocation_during_issue_and_before_e1b_hook_refuses_without_consumption(self):
        count = [0]
        def revoked(_):
            count[0] += 1
            return {**ATTESTED, "session_valid": count[0] < 3}
        with self.assertRaises(e.ReviewActionError):
            self.make_api(principal_adapter=revoked).issue(self.root, body=self.body)
        self.assertFalse((self.root / e.NAME).exists())
        token = self.issue()
        actual = r._recheck
        def revoke(*args):
            actual(*args)
            self.attested["csrf_valid"] = False
        with patch.object(r, "_recheck", side_effect=revoke), self.assertRaises(e.ReviewActionError):
            self.consume(token)
        self.assertFalse((self.root / e.NAME).exists())

    def test_clock_before_snapshot_refuses_issuance_even_with_no_history(self):
        self.now[0] = int(datetime.fromisoformat(self.opened["snapshot"]["at"]).timestamp()) - 1
        with self.assertRaises(e.ReviewActionError):
            self.issue()
        self.assertFalse((self.root / e.NAME).exists())

    def test_replay_second_token_and_old_revision_refuse_with_history_preserved(self):
        first, second = self.issue(), self.issue()
        self.consume(first)
        saved = self.records()
        for token in (first, second):
            with self.assertRaises(e.ReviewActionError):
                self.consume(token)
        old_body = dict(self.body)
        self.body["revision"] = self.open(reason="New revision")["review"]["revision"]
        with self.assertRaises(e.ReviewActionError):
            self.api.consume(self.root, body=old_body, token=first)
        self.consume(self.issue())
        self.assertEqual(saved, {key: self.records()[key] for key in saved})

    def test_raw_pointer_snapshot_bytes_job_path_and_current_inputs_bind(self):
        token = self.issue()
        for path in (self.root / "review.json", self.root / "reviews" / self.body["revision"] / "snapshot.json"):
            saved = path.read_bytes()
            path.write_bytes(saved + b" ")
            with self.subTest(path=path.name), self.assertRaises(e.ReviewActionError):
                self.consume(token)
            path.write_bytes(saved)
        copied = Path(self.temp) / "other" / self.root.name
        shutil.copytree(self.root, copied)
        with self.assertRaises(e.ReviewActionError):
            self.api.consume(copied, body=self.body, token=token)
        atomic_write_json(self.root / "quality.json", {"new": True})
        with self.assertRaises(e.ReviewActionError):
            self.consume(token)
        self.assertFalse((self.root / e.NAME).exists())

    def test_policy_module_source_and_latest_revision_changes_invalidate(self):
        token = self.issue()
        with patch.dict(e.POLICY, {"scope": "changed"}), self.assertRaises(e.ReviewActionError):
            self.consume(token)
        binding = self.api._binding(time.monotonic() + 10)
        with patch.object(self.api, "_binding", return_value={**binding, "module_sha256": "f" * 64}), self.assertRaises(e.ReviewActionError):
            self.consume(token)
        sources = r._sources(time.monotonic() + 10)
        with patch.object(r, "_sources", return_value={**sources, "review.py": {"sha256": "f" * 64, "size_bytes": 1}}), self.assertRaises(e.ReviewActionError):
            self.consume(token)
        self.open(reason="Current revision changed")
        with self.assertRaises(e.ReviewActionError):
            self.consume(token)

    def test_nonce_consumed_only_after_e1b_validation_before_decision(self):
        token = self.issue()
        original = r._create
        seen = []
        def observe(path, value, deadline):
            if path.name in {"consumed.json", "decision.json", "decided.json", "applied.json"}:
                seen.append(path.name)
                if path.name == "consumed.json":
                    self.assertFalse((self.root / "reviews" / self.body["revision"] / "decision.json").exists())
                elif path.name == "decision.json":
                    self.assertEqual(1, len(list((self.root / e.NAME).glob("*/consumed.json"))))
            original(path, value, deadline)
        with patch.object(r, "_create", side_effect=observe), patch.object(r, "_lease", wraps=r._lease) as lease:
            self.consume(token)
        self.assertEqual(["consumed.json", "decision.json", "decided.json", "applied.json"], seen)
        self.assertEqual(1, lease.call_count)
        records = self.records()
        consumed = json.loads(next(raw for name, raw in records.items() if name.endswith("consumed.json")))
        applied = json.loads(next(raw for name, raw in records.items() if name.endswith("applied.json")))
        result = r.show_review(self.root)
        self.assertEqual(consumed["record_digest"], applied["consumed_digest"])
        self.assertEqual(result["decision"]["record_digest"], applied["decision_digest"])
        self.assertEqual(r._completion(result["snapshot"], result["decision"])["record_digest"], applied["decided_digest"])

    def test_revocation_or_expiry_after_consumption_refuses_before_decision_and_blocks_new_actions(self):
        for mode in ("revoke", "expire"):
            with self.subTest(mode=mode):
                root = Path(self.temp) / mode / self.root.name
                shutil.copytree(self.root, root)
                api = self.make_api()
                token = api.issue(root, body=self.body)
                original = r._create
                def interrupt(path, value, deadline):
                    original(path, value, deadline)
                    if path.name == "consumed.json":
                        if mode == "revoke":
                            self.attested["session_valid"] = False
                        else:
                            self.now[0] += 300
                with patch.object(r, "_create", side_effect=interrupt), self.assertRaises(e.ReviewActionError):
                    api.consume(root, body=self.body, token=token)
                self.attested = dict(ATTESTED)
                self.assertFalse((root / "reviews" / self.body["revision"] / "decision.json").exists())
                self.assertEqual(1, len(list((root / e.NAME).glob("*/consumed.json"))))
                with self.assertRaises(e.ReviewActionError):
                    self.make_api().issue(root, body=self.body)

    def test_revocation_before_applied_ack_leaves_uncertainty_blocking_new_revision(self):
        token = self.issue()
        original = r._create
        def revoke(path, value, deadline):
            original(path, value, deadline)
            if path.name == "decided.json":
                self.attested["csrf_valid"] = False
        with patch.object(r, "_create", side_effect=revoke), self.assertRaises(e.ReviewActionError):
            self.consume(token)
        self.assertFalse(list((self.root / e.NAME).glob("*/applied.json")))
        self.attested = dict(ATTESTED)
        self.body["revision"] = self.open(reason="New revision cannot hide uncertainty")["review"]["revision"]
        with self.assertRaises(e.ReviewActionError):
            self.issue()

    def test_actual_concurrent_consumers_have_one_winner_without_network_or_credentials(self):
        token = self.issue()
        processes = [self.child("""
print('ready', flush=True)
sys.stdin.readline()
try:
    api.consume(root, body=packet['body'], token=packet['token'])
except e.ReviewActionError:
    sys.exit(2)
""", token) for _ in range(2)]
        for process in processes:
            self.assertEqual("ready", process.stdout.readline().strip())
        for process in processes:
            process.stdin.write("go\n")
            process.stdin.flush()
        for process in processes:
            _, stderr = process.communicate(timeout=30)
            self.assertEqual("", stderr)
        self.assertEqual([0, 2], sorted(process.returncode for process in processes))
        self.assertEqual(2, len(self.records()))
        self.assertEqual("approved", r.show_review(self.root)["review"]["state"])

    def test_actual_sigkill_consumption_decision_and_ack_block_replay_and_new_revision(self):
        for boundary in ("consumed.json", "decision.json", "decided.json"):
            with self.subTest(boundary=boundary):
                root = Path(self.temp) / boundary / self.root.name
                shutil.copytree(self.root, root)
                api = self.make_api()
                token = api.issue(root, body=self.body)
                saved_root = self.root
                self.root = root
                process = self.child("""
original = r._create
def interrupt(path, value, deadline):
    original(path, value, deadline)
    if path.name == sys.argv[3]:
        os.kill(os.getpid(), signal.SIGKILL)
r._create = interrupt
api.consume(root, body=packet['body'], token=packet['token'])
""".replace("sys.argv[3]", repr(boundary)), token)
                process.communicate(timeout=30)
                self.assertEqual(-signal.SIGKILL, process.returncode)
                before = self.records()
                for operation in (lambda: self.consume(token), lambda: self.issue()):
                    with self.assertRaises(e.ReviewActionError):
                        operation()
                if boundary != "decision.json":
                    newer = self.open(reason="Different revision cannot erase uncertainty")
                    with self.assertRaises(e.ReviewActionError):
                        api.issue(root, body={**self.body, "revision": newer["review"]["revision"]})
                self.assertEqual(before, self.records())
                self.root = saved_root

    def test_actual_sigkill_after_applied_is_complete_but_never_replayable(self):
        token = self.issue()
        process = self.child("""
original = r._create
def interrupt(path, value, deadline):
    original(path, value, deadline)
    if path.name == 'applied.json':
        os.kill(os.getpid(), signal.SIGKILL)
r._create = interrupt
api.consume(root, body=packet['body'], token=packet['token'])
""", token)
        process.communicate(timeout=30)
        self.assertEqual(-signal.SIGKILL, process.returncode)
        self.assertEqual(2, len(self.records()))
        with self.assertRaises(e.ReviewActionError):
            self.consume(token)

    def test_history_survives_renderer_invalidation_and_completed_new_revision(self):
        self.consume(self.issue())
        saved = self.records()
        invalidate_downstream_for_change(self.root, "renderer")
        self.assertEqual(saved, self.records())
        shutil.copyfile(Path(self.shared.name) / "output.mp4", self.root / "output.mp4")
        a.prepare_attachments(self.root, image=IMAGE, source=SOURCE, runner=runner, renderer=fake_renderer)
        self.body["revision"] = self.open(reason="Fresh attachments")["review"]["revision"]
        self.consume(self.issue())
        self.assertEqual(saved, {key: self.records()[key] for key in saved})

    def test_orphan_partial_unknown_corrupt_private_history_never_repaired(self):
        self.consume(self.issue())
        self.body["revision"] = self.open(reason="Next revision")["review"]["revision"]
        parent = self.root / e.NAME
        marker = next(parent.glob("*/applied.json"))
        saved = marker.read_bytes()
        for raw in (b"{", b"{}", b'[]', b'{"x":1,"x":1}', b'{"x":NaN}'):
            marker.write_bytes(raw)
            with self.subTest(raw=raw), self.assertRaises(e.ReviewActionError):
                self.issue()
            self.assertEqual(raw, marker.read_bytes())
        marker.write_bytes(saved)
        for path in (parent, marker.parent, marker):
            mode = path.stat().st_mode & 0o777
            path.chmod(0o755 if path.is_dir() else 0o644)
            with self.assertRaises(e.ReviewActionError):
                self.issue()
            path.chmod(mode)
        for path in (marker.parent / "unknown.json", parent / "orphan"):
            path.write_text("orphan")
            with self.assertRaises(e.ReviewActionError):
                self.issue()
            self.assertEqual("orphan", path.read_text())
            path.unlink()
        orphan = parent / ("f" * 64)
        orphan.mkdir(mode=0o700)
        with self.assertRaises(e.ReviewActionError):
            self.issue()

    def test_consumed_and_applied_digest_schema_and_binding_tamper_refuse(self):
        self.consume(self.issue())
        self.body["revision"] = self.open(reason="Next revision")["review"]["revision"]
        for path in (self.root / e.NAME).glob("*/*.json"):
            saved = path.read_bytes()
            original = json.loads(saved)
            for field in original:
                changed = deepcopy(original)
                changed[field] = "wrong"
                if field != "record_digest":
                    changed = r._sealed({key: value for key, value in changed.items() if key != "record_digest"})
                atomic_write_json(path, changed)
                with self.subTest(record=path.name, field=field), self.assertRaises(e.ReviewActionError):
                    self.issue()
            path.write_bytes(saved)

    def test_singlelink_symlink_fifo_lock_and_ancestor_refuse_without_ledger_read(self):
        token = self.issue()
        for path in (self.root / "review.json", self.root / "attachments.json", self.root / "seo.json", self.root / "timeline.json",
                     self.root / "thumbnail_props.json", self.root / "output.mp4", self.root / "subtitles.srt",
                     self.root / "reviews" / self.body["revision"] / "snapshot.json"):
            saved = path.read_bytes()
            alias = Path(self.temp) / "delivery.json"
            os.link(path, alias)
            with self.subTest(name=path.name), self.assertRaises(e.ReviewActionError):
                self.consume(token)
            self.assertEqual(saved, alias.read_bytes())
            alias.unlink()
        lock = self.root.parent / ".locks" / (self.root.name + ".lock")
        alias = Path(self.temp) / "lock-alias"
        os.link(lock, alias)
        with self.assertRaises(e.ReviewActionError):
            self.consume(token)
        alias.unlink()
        path = self.root / "quality.json"
        os.mkfifo(path)
        with self.assertRaises(e.ReviewActionError):
            self.consume(token)
        path.unlink()
        ancestor = Path(self.temp) / "alias"
        ancestor.symlink_to(self.root.parent, target_is_directory=True)
        with self.assertRaises(e.ReviewActionError):
            self.api.consume(ancestor / self.root.name, body=self.body, token=token)
        self.consume(token)
        self.body["revision"] = self.open(reason="Next")["review"]["revision"]
        path = next((self.root / e.NAME).glob("*/consumed.json"))
        os.link(path, alias)
        with self.assertRaises(e.ReviewActionError):
            self.issue()

    def test_history_and_record_size_bounds_without_deletion_or_overwrite(self):
        self.consume(self.issue())
        saved = self.records()
        self.body["revision"] = self.open(reason="Next")["review"]["revision"]
        with patch.dict(e.POLICY, {"max_history": 1}), self.assertRaises(e.ReviewActionError):
            self.issue()
        self.assertEqual(saved, self.records())
        marker = next((self.root / e.NAME).glob("*/applied.json"))
        marker.write_bytes(b" " * (e.POLICY["record_bytes"] + 1))
        with self.assertRaises(e.ReviewActionError):
            self.issue()
        self.assertEqual(e.POLICY["record_bytes"] + 1, marker.stat().st_size)

    def test_deadline_after_consumption_never_reports_success(self):
        token = self.issue()
        actual = r._sync
        readings = [0]
        def delayed(directory, deadline):
            actual(directory, deadline)
            if (directory / "consumed.json").exists():
                readings[0] = 61
        with patch.object(r.time, "monotonic", side_effect=lambda: readings[0]), patch.object(r, "_sync", side_effect=delayed):
            with self.assertRaises(e.ReviewActionError):
                self.consume(token)
        self.assertTrue(list((self.root / e.NAME).glob("*/consumed.json")))
        self.assertFalse(list((self.root / e.NAME).glob("*/applied.json")))
        with self.assertRaises(e.ReviewActionError):
            self.issue()

    def test_deadline_after_applied_persistence_never_reports_success_or_allows_replay(self):
        token = self.issue()
        actual = r._sync
        readings = [0]
        def delayed(directory, deadline):
            actual(directory, deadline)
            if (directory / "applied.json").exists():
                readings[0] = 61
        with patch.object(r.time, "monotonic", side_effect=lambda: readings[0]), patch.object(r, "_sync", side_effect=delayed):
            with self.assertRaises(e.ReviewActionError):
                self.consume(token)
        self.assertTrue(list((self.root / e.NAME).glob("*/applied.json")))
        self.assertEqual("approved", r.show_review(self.root)["review"]["state"])
        with self.assertRaises(e.ReviewActionError):
            self.consume(token)

    def test_audited_stdlib_child_never_reads_delivery_credentials_or_spawns_tools(self):
        os.mkfifo(self.root / "delivery.json")
        token = self.issue()
        process = self.child("""
issued = api.issue(root, body=packet['body'])
result = api.consume(root, body=packet['body'], token=issued)
assert result['state'] == 'approved' and result['upload_eligible'] is False
assert not any(n in sys.modules for n in ('fastapi','pydantic','openai','httpx','google.auth'))
assert not (root/'youtube_attachment_simulation.json').exists()
print('isolated', flush=True)
""", token)
        stdout, stderr = process.communicate(timeout=30)
        self.assertEqual(0, process.returncode, stderr)
        self.assertEqual("isolated\n", stdout)
        self.assertTrue((self.root / "delivery.json").is_fifo())

    def test_callback_exceptions_never_echo_private_values_or_keys(self):
        def broken(_):
            raise RuntimeError("private-token-key-session")
        with self.assertRaises(e.ReviewActionError) as error:
            self.make_api(principal_adapter=broken).issue(self.root, body=self.body)
        self.assertEqual("synthetic_review_action_refused", str(error.exception))

    def test_default_e1b_public_actor_timestamp_and_no_action_history_unchanged(self):
        result = r.decide_review(self.root, expected_revision=self.body["revision"], decision="approved", actor="self-declared")
        self.assertEqual("self-declared", result["decision"]["actor"])
        self.assertEqual(result, r.show_review(self.root))
        self.assertFalse((self.root / e.NAME).exists())
        self.assertEqual(r._fixed(), {key: result["decision"][key] for key in r._fixed()})


if __name__ == "__main__":
    unittest.main()
