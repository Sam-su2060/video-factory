"""Stable reference metadata across text edits; no semantic/truth certification."""
import hashlib
import re

CLAIM_SCHEMA_VERSION = 1
CLAIM_ID_RE = re.compile(r"^claim_[0-9a-f]{24}$")
INTERNAL_REFERENCE_RE = re.compile(r"(?:claim|src)_[0-9a-f]{24}")
MAX_CLAIMS = 24
SCRIPT_CLAIM_LIMIT = 16
CONTENT_KINDS = {"factual", "explanatory", "illustrative", "unknown"}


class ClaimReferenceError(ValueError):
    pass


def content_kind(section):
    value = section.get("content_kind", "unknown")
    if not isinstance(value, str) or value not in CONTENT_KINDS:
        raise ClaimReferenceError("Invalid content_kind")
    return value


def claim_id_for_text(text):
    normalized = " ".join(text.split()).casefold()
    return "claim_" + hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:24]


def compact_claim_catalog(claims=None):
    if claims is None:
        return []
    if not isinstance(claims, list) or len(claims) > MAX_CLAIMS:
        raise ClaimReferenceError("Invalid claim catalog")
    catalog, seen = [], set()
    for claim in claims:
        if not isinstance(claim, dict):
            raise ClaimReferenceError("Invalid claim catalog entry")
        identifier, text = claim.get("claim_id"), claim.get("text")
        if (not isinstance(identifier, str) or not CLAIM_ID_RE.fullmatch(identifier) or identifier in seen or
                not isinstance(text, str) or not text.strip() or len(text.strip()) > 600 or
                claim_id_for_text(text) != identifier):
            raise ClaimReferenceError("Invalid or stale claim catalog entry")
        seen.add(identifier)
        catalog.append({"claim_id": identifier, "text": text.strip()})
    return catalog


def script_claims(claims, script=None, key_points=()):
    """The validated claims a script may use. A saved script keeps the catalog it was written with."""
    saved = script.get("claim_catalog") if isinstance(script, dict) else None
    if isinstance(saved, list):
        ids = {c.get("claim_id") for c in saved if isinstance(c, dict)}
        kept = [claim for claim in claims if claim["claim_id"] in ids]
        # Only a full selection counts: the current limit, or the first eight used by older jobs.
        # Anything else is a damaged catalog and must fail the caller's stale check.
        if len(kept) == min(len(claims), SCRIPT_CLAIM_LIMIT) or kept == claims[:8]:
            return kept
    if len(claims) <= SCRIPT_CLAIM_LIMIT:
        return list(claims)
    # Over the limit, keep what the requester asked about. Ties keep research order.
    wanted = {w for point in key_points or () for w in re.findall(r"[a-z]{4,}", str(point).casefold())}
    ranked = sorted(claims, key=lambda c: -len(wanted & set(re.findall(r"[a-z]{4,}", c["text"].casefold()))))
    kept = {claim["claim_id"] for claim in ranked[:SCRIPT_CLAIM_LIMIT]}
    return [claim for claim in claims if claim["claim_id"] in kept]


def validate_claim_ids(value, claim_catalog=None):
    known = {claim["claim_id"] for claim in compact_claim_catalog(claim_catalog)}
    if not isinstance(value, list) or len(value) > MAX_CLAIMS:
        raise ClaimReferenceError("claim_ids must be a bounded list")
    seen = set()
    for identifier in value:
        if not isinstance(identifier, str) or not CLAIM_ID_RE.fullmatch(identifier) or identifier in seen:
            raise ClaimReferenceError("Invalid or duplicate claim reference")
        if identifier not in known:
            raise ClaimReferenceError("Dangling claim reference")
        seen.add(identifier)
    return list(value)


def validate_sections(sections, claim_catalog=None, *, require_fields=False):
    if not isinstance(sections, list):
        raise ClaimReferenceError("Sections must be a list")
    compact_claim_catalog(claim_catalog)
    tracked = require_fields or claim_catalog is not None or any(isinstance(s, dict) and "claim_ids" in s for s in sections)
    if tracked and not sections:
        raise ClaimReferenceError("Tracked script has no sections")
    seen = set()
    for section in sections:
        if not isinstance(section, dict):
            raise ClaimReferenceError("Invalid section")
        content_kind(section)
        identifier, text = section.get("id"), section.get("text")
        if not isinstance(identifier, str) or not identifier.strip() or len(identifier) > 120:
            raise ClaimReferenceError("Invalid section identity")
        if identifier in seen and tracked:
            raise ClaimReferenceError("Duplicate section identity")
        seen.add(identifier)
        if not isinstance(text, str) or (tracked and not text.strip()):
            raise ClaimReferenceError("Invalid section narration")
        if INTERNAL_REFERENCE_RE.search(text):
            raise ClaimReferenceError("Claim references must be metadata, not narration")
        if tracked and "claim_ids" not in section:
            raise ClaimReferenceError("Missing explicit claim_ids field")
        validate_claim_ids(section.get("claim_ids", []), claim_catalog)


def apply_text_rewrites(sections, items, claim_catalog=None, *, only_expand=False):
    """Validate the complete response before adopting any text; preserve metadata."""
    validate_sections(sections, claim_catalog, require_fields=claim_catalog is not None)
    if not isinstance(items, list) or len(items) != len(sections):
        raise ClaimReferenceError("Rewrite changed section count")
    originals = {section["id"]: section for section in sections}
    if len(originals) != len(sections):
        raise ClaimReferenceError("Ambiguous rewrite section identity")
    by_id = {}
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            raise ClaimReferenceError("Invalid rewrite section")
        identifier = item["id"]
        if identifier not in originals or identifier in by_id:
            raise ClaimReferenceError("Rewrite changed section identity")
        text = item.get("text")
        if not isinstance(text, str) or not text.strip() or INTERNAL_REFERENCE_RE.search(text):
            raise ClaimReferenceError("Invalid rewrite narration")
        original_ids = validate_claim_ids(originals[identifier].get("claim_ids", []), claim_catalog)
        if "claim_ids" in item and set(validate_claim_ids(item["claim_ids"], claim_catalog)) != set(original_ids):
            raise ClaimReferenceError("Rewrite changed claim references")
        if "content_kind" in item and content_kind(item) != content_kind(originals[identifier]):
            raise ClaimReferenceError("Rewrite changed content classification")
        by_id[identifier] = text.strip()
    updated = []
    for original in sections:
        text = by_id[original["id"]]
        section = dict(original)
        if not only_expand or len(text.split()) > len(original["text"].split()):
            section["text"] = text
        if "claim_ids" in original or claim_catalog is not None:
            section["claim_ids"] = validate_claim_ids(original.get("claim_ids", []), claim_catalog)
        updated.append(section)
    validate_sections(updated, claim_catalog, require_fields=claim_catalog is not None)
    return updated


def validate_script_claims(script, current_catalog):
    if not isinstance(script, dict) or not isinstance(script.get("sections"), list) or not script["sections"]:
        raise ClaimReferenceError("Invalid script sections")
    if "claim_schema_version" not in script and "claim_catalog" not in script:
        validate_sections(script["sections"], None)
        return [], "legacy_untracked"
    if type(script.get("claim_schema_version")) is not int or script["claim_schema_version"] != CLAIM_SCHEMA_VERSION or "claim_catalog" not in script:
        raise ClaimReferenceError("Unsupported script claim schema")
    catalog = compact_claim_catalog(script["claim_catalog"])
    if catalog != compact_claim_catalog(current_catalog):
        raise ClaimReferenceError("Script claim catalog is stale")
    validate_sections(script["sections"], catalog, require_fields=True)
    return catalog, "tracked"
