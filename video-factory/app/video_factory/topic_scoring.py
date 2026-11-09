"""F1b: fixed synthetic metadata coverage, never truth or selection authority."""
import hashlib
from pathlib import Path

from . import topic_ledger as ledger

MAX_RECORDS = 4096
MAX_BYTES = 8 * 1024 * 1024
UNKNOWN = ("pillars", "watchlist", "truth", "independence", "freshness",
           "rights", "velocity", "safety", "channelhistory")
RUBRIC = {
    "version": "synthetic-coverage-v1", "points_per_dimension": 10,
    "dimensions": ["owner", "authority", "time"], "maximum": 30,
    "grouping": "topic_canonical_url", "aggregation": "all_visible_groups_complete",
    "authority": "consistent_nonunknown_primary_secondary_equal",
    "time": "consistent_nonnull_published_lte_observed_lte_asof",
    "reasons": ["complete", "missing", "conflict", "invalid_order"],
    "reason_precedence": ["conflict", "missing", "invalid_order", "complete"],
    "bonuses": "none", "unknown": list(UNKNOWN), "top": 5,
    "ordering": "score_desc_topic_id_ascii_asc",
}
COLUMNS = {
    "batches": "batch_id raw_sha256 raw_json producer_sha256 observed_at feed_count observation_count new_url_count new_topic_count",
    "urls": "canonical_url",
    "topics": "topic_id entity version label declaration_sha256",
    "observations": "batch_id feed_id item_id feed_url canonical_url topic_id original_url declared_owner declared_authority published_at item_sha256",
}


def _hash(value, deadline):
    """Hash bounded records, not an unbounded whole-history JSON allocation."""
    ledger._check(deadline)
    raw = ledger._encode(value)
    ledger._check(deadline)
    return hashlib.sha256(raw).hexdigest()


def _records_hash(kind, rows, deadline):
    digest = hashlib.sha256((kind + "\n").encode("ascii"))
    for row in sorted(rows):
        ledger._check(deadline)
        digest.update(_hash(row, deadline).encode("ascii") + b"\n")
    ledger._check(deadline)
    return digest.hexdigest()


def _snapshot(conn, deadline):
    # SUM/COUNT return only scalar bounds. No large row/BLOB fetch or encoder
    # runs until the entire history fits. Six bytes per text byte bounds ASCII
    # JSON escaping; include punctuation/integer overhead and exact raw bytes.
    records, size, counts = 0, 0, {}
    for table, columns in COLUMNS.items():
        ledger._check(deadline)
        terms = [f"coalesce(length(CAST({column} AS BLOB)),0)*{1 if column == 'raw_json' else 6}+32"
                 for column in columns.split()]
        count, bound = conn.execute(f"SELECT count(*),coalesce(sum({' + '.join(terms)}),0) FROM {table}").fetchone()
        counts[table] = count
        records += count
        size += bound + count * 2
        if records > MAX_RECORDS or size > MAX_BYTES:
            ledger._refuse()
    if conn.execute("SELECT 1 FROM batches WHERE typeof(raw_json)!='blob' OR length(raw_json)>? LIMIT 1", (ledger.MAX_BYTES,)).fetchone():
        ledger._refuse()
    result = {}
    for table, columns in COLUMNS.items():
        ledger._check(deadline)
        result[table] = []
        for row in conn.execute(f"SELECT {','.join(columns.split())} FROM {table}"):
            ledger._check(deadline)
            if len(result[table]) >= counts[table]:
                ledger._refuse()
            result[table].append(row)
        ledger._check(deadline)
    return result


def _validated_history(snapshot, deadline):
    topics, observations, urls, batches = {}, {}, set(), []
    observed_times = {}
    for row in snapshot["batches"]:
        ledger._check(deadline)
        batch_id, raw_hash, raw, producer, observed, feeds, count, new_urls, new_topics = row
        ledger._identifier(batch_id)
        ledger._batch_result((raw_hash, producer, feeds, count, new_urls, new_topics), replay=True)
        value, _, declarations, reconstructed = ledger.validate_batch(raw, deadline=deadline)
        if (hashlib.sha256(raw).hexdigest() != raw_hash or value["batch_id"] != batch_id
                or value["observed_at"] != observed or len(value["feeds"]) != feeds or len(reconstructed) != count):
            ledger._refuse()
        observed_times[batch_id] = observed
        # new_* counts depend on ingestion order and are NOT logical history.
        batches.append((batch_id, raw_hash, producer, observed, feeds, count))
        for topic_id, declaration in declarations.items():
            if topic_id in topics and topics[topic_id] != declaration:
                ledger._refuse()
            topics[topic_id] = declaration
        for observation in reconstructed:
            key = observation[:3]
            if key in observations:
                ledger._refuse()
            observations[key] = observation
            urls.add(observation[4])
            if len(observations) > MAX_RECORDS:
                ledger._refuse()
    expected_topics = {(key, *value) for key, value in topics.items()}
    if (set(snapshot["topics"]) != expected_topics
            or set(snapshot["observations"]) != set(observations.values())
            or set(snapshot["urls"]) != {(url,) for url in urls}):
        ledger._refuse()
    return batches, topics, list(observations.values()), observed_times


def _reason(groups, index, observed_times, deadline):
    reasons = set()
    for rows in groups.values():
        ledger._check(deadline)
        values = {row[index] for row in rows}
        known = values - {None, "unknown"}
        if len(known) > 1:
            reasons.add("conflict")
        if None in values or "unknown" in values:
            reasons.add("missing")
        if index == 9 and any(row[9] is not None and row[9] > observed_times[row[0]] for row in rows):
            reasons.add("invalid_order")
    return next((reason for reason in ("conflict", "missing", "invalid_order") if reason in reasons), "complete")


def _sources(deadline):
    module = Path(__file__)
    cli = module.parents[2] / "helpers/scout_topics.py"
    if not cli.is_file():
        cli = module.parents[3] / "scripts/scout_topics.py"
    return {name: hashlib.sha256(ledger._read(path, ledger.MAX_BYTES, deadline)).hexdigest()
            for name, path in (("topic_scoring.py", module), ("topic_ledger.py", Path(ledger.__file__)),
                               ("scout_topics.py", cli))}


def rank_topics(store, *, as_of, timeout=60):
    """Return at most five distinct visible fixture topics; no persisted output."""
    ledger._timestamp(as_of)  # Required canonical UTC, before ANY filesystem IO.
    deadline = ledger._deadline(timeout)
    with ledger.readonly_snapshot(store, deadline=deadline) as conn:
        snapshot = _snapshot(conn, deadline)
        batches, topics, observations, observed_times = _validated_history(snapshot, deadline)
        history = {"batches": _records_hash("batches", batches, deadline),
                   **{table: _records_hash(table, snapshot[table], deadline)
                      for table in ("urls", "topics", "observations")}}
        history_hash = _hash(history, deadline)
        rubric_hash = _hash(RUBRIC, deadline)
        sources = _sources(deadline)
        binding = {"history_sha256": history_hash, "rubric_sha256": rubric_hash,
                   "as_of_sha256": hashlib.sha256(as_of.encode("ascii")).hexdigest(), "sources": sources}
        context_hash = _hash(binding, deadline)
        visible = {}
        for row in observations:
            ledger._check(deadline)
            if observed_times[row[0]] <= as_of:
                visible.setdefault(row[5], {}).setdefault(row[4], []).append(row)
        proposals = []
        for topic_id, groups in visible.items():
            explanation = {dimension: _reason(groups, index, observed_times, deadline)
                           for dimension, index in (("owner", 7), ("authority", 8), ("time", 9))}
            evidence = [(observed_times[row[0]], *row) for rows in groups.values() for row in rows]
            proposal = {"topic_id": topic_id, "score": 10 * sum(reason == "complete" for reason in explanation.values()),
                        "explanation": explanation, "topic_sha256": _hash((topic_id, *topics[topic_id]), deadline),
                        "evidence_sha256": _records_hash("visible_evidence", evidence, deadline)}
            proposal["proposal_sha256"] = _hash({"context_sha256": context_hash, **proposal}, deadline)
            proposals.append(proposal)
        proposals.sort(key=lambda proposal: (-proposal["score"], proposal["topic_id"]))
        result = {**ledger.fixed(), "status": "ranked", "rubric": RUBRIC["version"],
                  "qualification": "not_run", "prediction": "advisory", "autoeligibility": "not_evaluated",
                  "unknowns": dict.fromkeys(UNKNOWN, "not_run"), **binding,
                  "context_sha256": context_hash, "proposals": proposals[:5]}
        result["result_sha256"] = _hash(result, deadline)
        ledger._check(deadline)
        return result
