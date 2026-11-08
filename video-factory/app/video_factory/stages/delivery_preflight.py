"""Pure offline delivery protocol demonstrations, never remote admission or actions."""
import json
from pathlib import Path
import re
import stat
import time

from ..state import digest
from .. import upload_qc as q
from . import attachments as a
from . import review as r

VERSION = "offline-delivery-preflight-v1"
POLICY = {"json_bytes": 32768, "max_attempts": 16, "max_observations": 4,
          "max_depth": 12, "max_nodes": 4096, "max_container_items": 64, "max_string_characters": 256,
          "deadline_seconds": 60, "provenance": "synthetic_fixture", "actions": "none"}
GATES = ("oauth", "video_grant", "thumbnail_grant", "caption_grant", "channel",
         "custom_thumbnail", "processing", "disclosure", "qc", "rights", "operator", "production")
SHA = r"[0-9a-f]{64}"
STATES = ("pending", "in_progress", "acknowledged", "failed", "uncertain")


class PreflightError(ValueError):
    pass


def _fixed():
    return {"status": "unknown", "upload_eligible": False, "transmission_authorized": False,
            "retry_authorized": False, "video_insertion_authorized": False,
            "live_checks": {key: "not_run" for key in a.UNRUN}}


def _object(value, fields):
    if not isinstance(value, dict) or set(value) != set(fields):
        raise PreflightError("preflight_object_schema")


def _sha(value):
    if not isinstance(value, str) or not re.fullmatch(SHA, value):
        raise PreflightError("preflight_hash_schema")


def _id(value, kind):
    if not isinstance(value, str) or not re.fullmatch("fixture-" + kind + r"-[a-z][a-z0-9-]{0,31}", value):
        raise PreflightError("preflight_fixture_identity_required")


def _sources(deadline):
    package = Path(__file__).absolute().parents[1]
    base = package.parent.parent
    cli = next((p for p in (base / "helpers/preflight_video_delivery.py", base.parent / "scripts/preflight_video_delivery.py")
                if p.is_file()), None)
    if cli is None:
        raise PreflightError("preflight_cli_source_missing")
    return {"delivery_preflight.py": a._read(Path(__file__), 1024**2, deadline)[0]["sha256"],
            "preflight_video_delivery.py": a._read(cli, 1024**2, deadline)[0]["sha256"]}


def _context(root, expected_revision, source, deadline):
    snapshot, _, pointer = r._current(root, source, deadline)
    if pointer["revision"] != expected_revision:
        raise PreflightError("preflight_stale_expected_revision")
    pointer_binding, current = a._json(root / "review.json", deadline)
    if current != pointer:
        raise PreflightError("preflight_review_changed")
    attachment_binding, receipt = a._json(root / "attachments.json", deadline)
    if attachment_binding != snapshot["inputs"]["attachments"]:
        raise PreflightError("preflight_attachments_changed")
    files = receipt["bindings"]["files"]
    seo_binding, seo = a._json(root / "seo.json", deadline)
    if seo_binding != files["seo.json"]:
        raise PreflightError("preflight_metadata_changed")
    metadata = q.metadata_for_seo(seo)
    metadata_sha = digest(metadata)
    if metadata_sha != receipt["bindings"]["metadata_sha256"]:
        raise PreflightError("preflight_metadata_changed")
    a._deadline(deadline)
    try:
        observation = q.require_upload_qc(root, root / receipt["media_name"], metadata)
    except q.UploadQCError:
        qc = {"status": "blocked", "observation_sha256": digest("blocked")}
    else:
        # A separate observation, never a simulated QC pass or delivery permission.
        qc = {"status": "observed_pass", "observation_sha256": digest(observation)}
    a._deadline(deadline)
    hashes = {"review_revision": expected_revision, "review_pointer_sha256": pointer_binding["sha256"],
              "attachment_sha256": attachment_binding["sha256"],
              "media_sha256": files[receipt["media_name"]]["sha256"], "metadata_sha256": metadata_sha,
              "thumbnail_sha256": receipt["thumbnail"]["sha256"], "caption_sha256": receipt["srt"]["sha256"],
              "policy_sha256": digest({"version": VERSION, "policy": POLICY, "gates": GATES,
                                       "qualification_profiles": q.QUALIFIED_PROFILES}), **_sources(deadline)}
    declaration = snapshot["inputs"]["disclosure"]
    return {"mode": "offline_context", "context_sha256": digest({"hashes": hashes, "qc": qc}),
            "hashes": hashes, "shared_upload_qc": qc, "review_intent": pointer["state"],
            "disclosure": {key: declaration[key] for key in ("decision", "realism")}, **_fixed()}


def _recheck(root, revision, source, deadline, before):
    if _context(root, revision, source, deadline) != before:
        raise PreflightError("preflight_inputs_changed")
    a._deadline(deadline)


def delivery_context(job_dir, *, expected_revision, source=None, timeout=60):
    """Read-only, exact current E1b context under its shared nonblocking lease."""
    _sha(expected_revision)
    with r._lease(job_dir, timeout) as (root, deadline):
        source = source or a.remotion_root()
        before = _context(root, expected_revision, source, deadline)
        _recheck(root, expected_revision, source, deadline, before)
        return before


def _strict_json(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise PreflightError("preflight_duplicate_json_key")
            result[key] = value
        return result

    def invalid(_):
        raise PreflightError("preflight_nonfinite_json")

    return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)


def _packet(value, deadline=None):
    """Bound/copy plain JSON inputs before any whole-object encoding allocation."""
    deadline = time.monotonic() + POLICY["deadline_seconds"] if deadline is None else deadline
    nodes, size = 0, 0

    def charge(count):
        nonlocal size
        size += count
        if size > POLICY["json_bytes"]:
            raise PreflightError("preflight_packet_limit")

    def visit(item, depth):
        nonlocal nodes
        a._deadline(deadline)
        nodes += 1
        if depth > POLICY["max_depth"] or nodes > POLICY["max_nodes"]:
            raise PreflightError("preflight_packet_structure_limit")
        kind = type(item)
        if kind is str:
            if len(item) > POLICY["max_string_characters"]:
                raise PreflightError("preflight_packet_string_limit")
            # Exact ensure_ascii JSON size, without allocating escaped strings.
            charge(2)
            for char in item:
                code = ord(char)
                charge(2 if char in '\\"\b\t\n\f\r' else 1 if 32 <= code < 127 else 6 if code <= 65535 else 12)
            return item
        if kind in (dict, list):
            count = len(item)
            if count > POLICY["max_container_items"]:
                raise PreflightError("preflight_packet_container_limit")
            charge(2 + max(0, count - 1) * 2 + (count * 2 if kind is dict else 0))
            if kind is list:
                return [visit(child, depth + 1) for child in item]
            result = {}
            for key, child in item.items():
                if type(key) is not str:
                    raise PreflightError("preflight_packet_key_schema")
                result[visit(key, depth + 1)] = visit(child, depth + 1)
            return result
        if item is None or kind is bool:
            charge(4 if item is None or item is True else 5)
            return item
        if kind is int and item.bit_length() <= 64:
            charge(len(str(item)))
            return item
        raise PreflightError("preflight_packet_scalar_schema")

    bounded = visit(value, 0)
    a._deadline(deadline)
    raw = json.dumps(bounded, ensure_ascii=True, allow_nan=False).encode()
    a._deadline(deadline)
    if len(raw) != size:
        raise PreflightError("preflight_packet_encoding_changed")
    result = _strict_json(raw)
    a._deadline(deadline)
    return result


def _packet_file(path, deadline, collect=False):
    """Pre-read checks assume a stable packet path/cooperating writers, not hostile swaps."""
    a._deadline(deadline)
    if ".." in Path(path).parts or Path(path).name == "delivery.json":
        raise PreflightError("preflight_packet_path")
    path = a._safe(path)
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise PreflightError("preflight_packet_single_link_regular_required")
    a._deadline(deadline)
    return a._read(path, POLICY["json_bytes"], deadline, collect)


def _gate(declared, simulated):
    if (declared, simulated) in (("yes", "fail"), ("no", "pass")):
        return "simulated_conflict"
    if declared == "yes" and simulated == "pass":
        return "simulated_pass"
    if declared == "no" or simulated == "fail":
        return "simulated_fail"
    return "simulated_unknown"


def _attempts(attempts, kind, target, artifact_sha, seen, deadline):
    if not isinstance(attempts, list) or len(attempts) > POLICY["max_attempts"]:
        raise PreflightError("preflight_attempt_limit")
    history, tracks = [], set()
    artifact_mismatch = False
    matches = []
    for attempt in attempts:
        a._deadline(deadline)
        _object(attempt, {"attempt_id", "artifact_sha256", "events", "reconciliation"})
        _id(attempt["attempt_id"], "attempt")
        if attempt["attempt_id"] in seen:
            raise PreflightError("preflight_duplicate_attempt")
        seen.add(attempt["attempt_id"])
        _sha(attempt["artifact_sha256"])
        artifact_mismatch |= attempt["artifact_sha256"] != artifact_sha
        events = attempt["events"]
        if not isinstance(events, list) or not 1 <= len(events) <= 3:
            raise PreflightError("preflight_event_schema")
        states = []
        for index, event in enumerate(events, 1):
            _object(event, {"sequence", "state"})
            if type(event["sequence"]) is not int or event["sequence"] != index or event["state"] not in STATES:
                raise PreflightError("preflight_event_order")
            states.append(event["state"])
        if states[:2] != ["pending", "in_progress"][:len(states[:2])] or (len(states) == 3 and states[2] not in STATES[2:]):
            raise PreflightError("preflight_transition_forbidden")
        reconciliation = attempt["reconciliation"]
        _object(reconciliation, {"outcome", "observations"})
        outcome, observations = reconciliation["outcome"], reconciliation["observations"]
        if (outcome not in ("match", "absent", "ambiguous") or not isinstance(observations, list) or
                len(observations) > POLICY["max_observations"]):
            raise PreflightError("preflight_reconciliation_schema")
        exact = []
        for observation in observations:
            _object(observation, set(target) | {"artifact_sha256"} | ({"track_id"} if kind == "caption" else set()))
            _id(observation["video_id"], "video")
            _id(observation["channel_id"], "channel")
            for key in ("media_sha256", "metadata_sha256", "artifact_sha256"):
                _sha(observation[key])
            track = observation.get("track_id")
            if kind == "caption" and track is not None:
                _id(track, "track")
                # Consider the full same-context/video/artifact history, not last wins.
                if (observation["video_id"] == target["video_id"] and
                        observation["artifact_sha256"] == artifact_sha):
                    tracks.add(track)
            exact.append(all(observation[key] == value for key, value in target.items()) and
                         observation["artifact_sha256"] == artifact_sha and
                         (kind != "caption" or track is not None))
        matched = (outcome == "match" and len(exact) == 1 and exact[0] and attempt["artifact_sha256"] == artifact_sha)
        reconciled = "simulated_match" if matched else "simulated_absent" if outcome == "absent" and not observations else "simulated_unresolved"
        matches.append(matched)
        history.append({"attempt_sha256": digest(attempt["attempt_id"]), "artifact_sha256": attempt["artifact_sha256"],
                        "events": states, "reconciliation": reconciled,
                        "state": states[-1], "history_sha256": digest(attempt)})
    earlier_unresolved = any(item["state"] != "failed" or item["reconciliation"] != "simulated_absent"
                             for item in history[:-1])
    ambiguous = len(tracks) > 1 or (len(history) > 1 and (artifact_mismatch or earlier_unresolved))
    if ambiguous:
        result = "simulated_ambiguous"
    elif history and history[-1]["state"] == "acknowledged" and matches[-1]:
        result = "simulated_acknowledged"
    else:
        result = "simulated_unresolved" if history else "simulated_not_attempted"
    return {"result": result, "history": history}


def _evaluate(packet, context, deadline):
    _object(packet, {"schema_version", "provenance", "context_sha256", "declared_gates", "simulated_gates", "video", "thumbnail_attempts", "caption_attempts"})
    if type(packet["schema_version"]) is not int or packet["schema_version"] != 1 or packet["provenance"] != "synthetic_fixture":
        raise PreflightError("preflight_synthetic_schema_required")
    _sha(packet["context_sha256"])
    if packet["context_sha256"] != context["context_sha256"]:
        raise PreflightError("preflight_stale_context")
    for name, choices in (("declared_gates", ("yes", "no", "unknown")), ("simulated_gates", ("pass", "fail", "unknown"))):
        _object(packet[name], GATES)
        if any(value not in choices for value in packet[name].values()):
            raise PreflightError("preflight_gate_schema")
    target = packet["video"]
    _object(target, {"video_id", "channel_id", "media_sha256", "metadata_sha256"})
    _id(target["video_id"], "video")
    _id(target["channel_id"], "channel")
    for key in ("media_sha256", "metadata_sha256"):
        _sha(target[key])
        if target[key] != context["hashes"][key]:
            raise PreflightError("preflight_video_binding_mismatch")
    seen = set()
    attachments = {kind: _attempts(packet[kind + "_attempts"], kind, target, context["hashes"][kind + "_sha256"], seen, deadline)
                   for kind in ("thumbnail", "caption")}
    gates = {key: _gate(packet["declared_gates"][key], packet["simulated_gates"][key]) for key in GATES}
    status = "simulated_pass" if all(v == "simulated_pass" for v in gates.values()) and all(
        v["result"] == "simulated_acknowledged" for v in attachments.values()) else "simulated_unresolved"
    return {"mode": "synthetic_simulation", "simulation_status": status, "context_sha256": context["context_sha256"],
            "packet_sha256": digest(packet), "gates": gates, "attachments": attachments,
            "shared_upload_qc": context["shared_upload_qc"], **_fixed()}


def evaluate_delivery(job_dir, *, expected_revision, packet=None, packet_path=None, source=None, timeout=60):
    """Evaluate supplied synthetic history only; no persistence, transport or retries."""
    _sha(expected_revision)
    if (packet is None) == (packet_path is None):
        raise PreflightError("preflight_one_packet_required")
    with r._lease(job_dir, timeout) as (root, deadline):
        source = source or a.remotion_root()
        before = _context(root, expected_revision, source, deadline)
        if packet_path is not None:
            binding, raw = _packet_file(packet_path, deadline, True)
            supplied = _packet(_strict_json(raw), deadline)
        else:
            supplied = _packet(packet, deadline)
        result = _evaluate(supplied, before, deadline)
        if packet_path is not None and _packet_file(packet_path, deadline)[0] != binding:
            raise PreflightError("preflight_packet_changed")
        _recheck(root, expected_revision, source, deadline, before)
        return result
