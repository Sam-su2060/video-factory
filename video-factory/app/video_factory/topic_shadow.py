"""F1c: pure, current-snapshot synthetic intent counts, not selection accuracy."""
import hashlib
from pathlib import Path
import time

from . import topic_ledger as ledger, topic_scoring as scoring

PROTOCOL = {
    "version": "synthetic-shadow-v1", "maximum_decisions": 5,
    "snapshot": "current_acquired_once_not_historical_replay",
    "window": "rank_asof_equals_start_lt_end_lte_evaluation_asof",
    "decision_time": "start_inclusive_end_exclusive",
    "duplicate_key": "window_id_topic_id_refuse_even_identical",
    "intents": ["accept", "reject", "abstain"],
    "decision_order": "topic_id_ascii_asc",
    "counts": "N_slate_A_accept_R_reject_B_abstain_V_A_plus_R_plus_B_U_N_minus_V",
    "metrics": {"top1_agreement": "A1/(A1+R1)", "top1_review": "V1/min(1,N)",
                "top5_review": "V/N", "decisive": "(A+R)/N", "rejection": "R/(A+R)",
                "abstention": "B/V", "unreviewed": "U/N"},
    "zero_denominator": "unknown", "top1_reference": "advisory_not_accuracy",
    "intent_verification": "unauthenticated", "persistence": "none",
}


def _hash(value, deadline):
    ledger._walk(value, deadline)  # Object API is bounded BEFORE encoding too.
    raw = ledger._encode(value)
    ledger._check(deadline)
    return hashlib.sha256(raw).hexdigest()


def _sources(deadline):
    module = Path(__file__)
    cli = module.parents[2] / "helpers/scout_topics.py"
    if not cli.is_file():
        cli = module.parents[3] / "scripts/scout_topics.py"
    return {name: hashlib.sha256(ledger._read(path, ledger.MAX_BYTES, deadline)).hexdigest()
            for name, path in (("topic_shadow.py", module), ("scout_topics.py", cli))}


def _fixed():
    return {**ledger.fixed(), "selection": False, "autoeligibility": "not_evaluated",
            "intent_verification": "unauthenticated", "top1_reference": "advisory_not_accuracy",
            "snapshot": PROTOCOL["snapshot"], "qualification": "not_run",
            "corpus_recall": "not_evaluated", "costs": "not_evaluated",
            "qualification_14_day": "not_run"}


def _context(store, as_of, deadline):
    ledger._check(deadline)
    ranked = scoring.rank_topics(store, as_of=as_of, timeout=deadline - time.monotonic())
    ledger._check(deadline)
    binding = {"rank_context_sha256": ranked["context_sha256"],
               "rank_result_sha256": ranked["result_sha256"],
               "slate": [{"topic_id": p["topic_id"], "proposal_sha256": p["proposal_sha256"]}
                         for p in ranked["proposals"]],
               "protocol_sha256": _hash(PROTOCOL, deadline), "sources": _sources(deadline)}
    binding["shadow_context_sha256"] = _hash(binding, deadline)
    ledger._check(deadline)
    return {**_fixed(), "status": "shadow_context", "binding": binding}


def shadow_context(store, *, as_of, timeout=60):
    """Bind one freshly recomputed F1b result, ordered slate and current sources."""
    ledger._timestamp(as_of)  # Both public entry points validate cutoffs before IO.
    return _context(store, as_of, ledger._deadline(timeout))


def _packet(packet, as_of, evaluation_as_of, deadline):
    value = ledger._decode(packet, deadline) if type(packet) is bytes else packet
    ledger._walk(value, deadline)
    ledger._keys(value, "schema_version mode binding window decisions")
    if type(value["schema_version"]) is not int or value["schema_version"] != 1 or value["mode"] != "synthetic_fixture":
        ledger._refuse()
    if type(value["binding"]) is not dict:
        ledger._refuse()
    window = value["window"]
    ledger._keys(window, "fixtureID start end")
    ledger._identifier(window["fixtureID"])
    start, end = ledger._timestamp(window["start"]), ledger._timestamp(window["end"])
    if not start == as_of < end <= evaluation_as_of:
        ledger._refuse()
    decisions = value["decisions"]
    if type(decisions) is not list or len(decisions) > 5:
        ledger._refuse()
    seen = set()
    for decision in decisions:
        ledger._check(deadline)
        ledger._keys(decision, "window_id topic_id proposal_sha256 intent decided_at")
        window_id, topic_id = ledger._identifier(decision["window_id"]), ledger._identifier(decision["topic_id"])
        key = (window_id, topic_id)
        if key in seen or window_id != window["fixtureID"]:
            ledger._refuse()
        seen.add(key)
        if (decision["intent"] not in ("accept", "reject", "abstain")
                or not start <= ledger._timestamp(decision["decided_at"]) < end):
            ledger._refuse()
    return value


def _counts(slate, decisions, deadline):
    ledger._check(deadline)
    a, r, b = (sum(d["intent"] == intent for d in decisions) for intent in ("accept", "reject", "abstain"))
    n, v = len(slate), a + r + b
    return {"N": n, "A": a, "R": r, "B": b, "V": v, "U": n - v}


def _fraction(numerator, denominator, deadline):
    ledger._check(deadline)
    return {"numerator": numerator, "denominator": denominator,
            "status": "known" if denominator else "unknown"}


def evaluate_shadow(store, *, as_of, evaluation_as_of, fixture=None, packet=None, timeout=60):
    """Evaluate a strict synthetic packet against ONE acquired current snapshot.

    Declared cutoffs do not prove when history was actually known. No persistence,
    trusted operator identity, live evaluation or 14-day qualification is supplied.
    """
    ledger._timestamp(as_of)
    ledger._timestamp(evaluation_as_of)
    deadline = ledger._deadline(timeout)
    if evaluation_as_of <= as_of or (fixture is None) == (packet is None):
        ledger._refuse()
    try:
        if fixture is not None:
            packet = ledger._read(Path(fixture), ledger.MAX_BYTES, deadline)
        value = _packet(packet, as_of, evaluation_as_of, deadline)
        context = _context(store, as_of, deadline)
        binding = context["binding"]
        if value["binding"] != binding:
            ledger._refuse()
        slate = binding["slate"]
        members = {p["topic_id"]: p["proposal_sha256"] for p in slate}
        for decision in value["decisions"]:
            if (decision["topic_id"] not in members
                    or decision["proposal_sha256"] != members[decision["topic_id"]]):
                ledger._refuse()
        decisions = sorted(value["decisions"], key=lambda d: d["topic_id"])
        counts = _counts(slate, decisions, deadline)
        top1 = _counts(slate[:1], [d for d in decisions if slate and d["topic_id"] == slate[0]["topic_id"]], deadline)
        n, a, r, b, v, u = (counts[key] for key in ("N", "A", "R", "B", "V", "U"))
        metrics = {"top1_agreement": _fraction(top1["A"], top1["A"] + top1["R"], deadline),
                   "top1_review": _fraction(top1["V"], min(1, n), deadline), "top5_review": _fraction(v, n, deadline),
                   "decisive": _fraction(a + r, n, deadline), "rejection": _fraction(r, a + r, deadline),
                   "abstention": _fraction(b, v, deadline), "unreviewed": _fraction(u, n, deadline)}
        result = {**_fixed(), "status": "shadow_evaluated", "binding": binding,
                  "window_id": value["window"]["fixtureID"], "window_sha256": _hash(value["window"], deadline),
                  "evaluation_as_of_sha256": hashlib.sha256(evaluation_as_of.encode("ascii")).hexdigest(),
                  "decisions_sha256": _hash(decisions, deadline), "counts": counts,
                  "top1_counts": top1, "metrics": metrics}
        result["result_sha256"] = _hash(result, deadline)
        ledger._check(deadline)
        return result
    except OSError:
        ledger._refuse()
