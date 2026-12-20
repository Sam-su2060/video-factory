"""Deterministic final-text diagnostics, NOT semantic truth or upload approval.

The caller supplies currently revalidated research claims. Numeric matching is
lexical (with small English numbers/units normalized), never entailment. All
declared content kinds still require semantic review, including examples.
"""
from decimal import Decimal
import hashlib
import json
import re

from ..claims import (
    ClaimReferenceError, INTERNAL_REFERENCE_RE, compact_claim_catalog,
    content_kind, validate_script_claims,
)
from ..providers.tts import SpeechContractError, validate_prepared_spoken_section
from .narration import duration_checks

SCHEMA_VERSION = 1
CHECKER_VERSION = "final-text-v6"
VISIBLE_FIELDS = ("section_title", "key_points", "code", "config_snippet", "command_list",
                  "table_headers", "table_rows", "comparison_items", "diagram_nodes", "diagram_edges", "beats", "logo_row",
                  "benchmark_chart", "leaderboard_items", "metric_cards", "editorial_clipping",
                  "stat_contrast", "quote_wall", "scoreboard", "metaphor", "stinger_data",
                  "code_callouts", "source_citation")
GLOBAL_FIELDS = ("title", "subtitle", "presenter", "callToAction", "visual_evidence", "evidence_shots")
SEO_FIELDS = ("youtube_title", "youtube_description", "youtube_tags", "hashtags", "chapters",
              "pinned_comment", "thumbnail_text", "thumbnail_banner", "search_keywords")
SMALL_NUMBERS = dict(zip(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(),
    map(str, range(20)),
))
UNITS = {"%": "%", "percent": "%", "percentage": "%", "ms": "ms", "milliseconds": "ms", "millisecond": "ms",
         "s": "seconds", "sec": "seconds", "second": "seconds", "seconds": "seconds",
         "min": "minutes", "minute": "minutes", "minutes": "minutes", "hour": "hours", "hours": "hours",
         "day": "days", "days": "days", "gb": "gb", "gib": "gib", "mb": "mb", "mib": "mib",
         "x": "x", "times": "x", "million": "million", "billion": "billion", "thousand": "thousand"}
NUMBER_RE = re.compile(
    r"(?<![\w.])(?:v\d+(?:\.\d+)*|\d+(?:\.\d+){2,}|[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|(?:"
    + "|".join(SMALL_NUMBERS) + r")\b)(?!\d)", re.IGNORECASE,
)
# Natural lead-ins ("Imagine…", "Say you…", "Picture this…") disclose a made-up example as well as "hypothetical".
EXAMPLE_CUE = re.compile(r"\b(?:hypothetical|fictional|synthetic|suppose|imagine|illustrative|pseudocode|non-executable|"
                         r"picture (?:this|yourself)|say you|let['’]s say|pretend)\b", re.IGNORECASE)
# Narrow regression diagnostic, NOT an executable/flag allowlist or tool audit.
PLACEHOLDER_COMMAND_RE = re.compile(
    r"(?m)^\s*(?:[$#>]\s*)?(?:sudo\s+)?(monitoring-tool|dashboard)(?=\s|$)", re.IGNORECASE,
)


def input_digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=True, allow_nan=False).encode()).hexdigest()


_DIGIT_WORDS = {
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
}
_SPOKEN_DECIMAL_RE = re.compile(
    r"\b(" + "|".join(_DIGIT_WORDS) + r"|\d+)\s+point\s+((?:(?:" + "|".join(_DIGIT_WORDS) + r"|\d)\s+){0,3}(?:" + "|".join(_DIGIT_WORDS) + r"|\d))\b",
    re.IGNORECASE,
)


def _normalize_spoken_decimals(text):
    def _replace(match):
        whole_raw = match.group(1).lower()
        whole = _DIGIT_WORDS.get(whole_raw, whole_raw)
        frac_parts = [_DIGIT_WORDS.get(tok.lower(), tok) for tok in match.group(2).split()]
        return f"{whole}.{''.join(frac_parts)}"

    return _SPOKEN_DECIMAL_RE.sub(_replace, text)


_BOUND = re.compile(r"\b(up to|at most|at least|more than|less than|fewer than|over|under|about|approximately)\s*$", re.I)
_COUNT = re.compile(
    r"\s+(?:(new|additional|unique|total)\s+)?"
    r"(voices?|languages?|users?|requests?|workers?|files?|devices?|tokens?|nodes?|cores?|samples?|tasks?|parameters?)\b",
    re.I,
)


# "Zero-day" names a kind of flaw. "39 cents" and "$0.39" are the same price.
_ZERO_DAY = re.compile(r"\bzero[-‑]days?\b", re.I)
_CENTS = re.compile(r"(?<![\w.])(\d{1,2}|" + "|".join(SMALL_NUMBERS) + r")\s+cents?\b", re.I)


def _dollars(match):
    return "$" + str(Decimal(SMALL_NUMBERS.get(match[1].lower(), match[1])) / 100)


def numeric_tokens(text, *, bind_context=False):
    # URLs and chapter timecodes are provenance/timing, not quantities. Chapter
    # titles and all other digits (including versions/code) are still inspected.
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"(?m)^\d{1,2}:\d{2}(?::\d{2})?\s+", "", text)
    text = _normalize_spoken_decimals(text)
    text = _CENTS.sub(_dollars, _ZERO_DAY.sub(" ", text))
    tokens = []
    for match in NUMBER_RE.finditer(text):
        raw = match.group().lower()
        number = SMALL_NUMBERS.get(raw, raw)
        if number.count(".") < 2 and not number.startswith("v"):
            number = format(Decimal(number.replace(",", "")).normalize(), "f")
        suffix = re.match(r"\s*(%|[a-z]+)\b|\s*(%)", text[match.end():], re.IGNORECASE)
        unit = UNITS.get((suffix.group(1) or suffix.group(2)).lower(), "") if suffix else ""
        currency = text[:match.start()].rstrip()[-1:]
        if currency in {"$", "€", "£"}:
            unit = currency + (" " + unit if unit else "")
        token = number + (" " + unit if unit else "")
        if bind_context:
            bound = _BOUND.search(text[:match.start()])
            if bound:
                token = bound[1].casefold() + " " + token
            # A count can also be shown alone on a card. When a noun is present,
            # require evidence for that role, including additions versus totals.
            count = _COUNT.match(text, match.end())
            if count and not unit:
                modifier = "new " if (count[1] or "").casefold() in ("new", "additional") else ""
                tokens.append(token + " " + modifier + count[2].casefold().rstrip("s"))
        tokens.append(token)
    return sorted(set(tokens))


# A version attached to a product is an identifier. Decimal normalization
# otherwise treats Model-1.20, Model-1.2 and Other-1.2 as interchangeable.
_MODEL_VERSION = re.compile(r"(?<![\w-])[a-z][a-z0-9]*(?:-[a-z0-9]+)*-v?\d+(?:\.\d+)+(?![\w-]|\.\d)", re.I)


def _model_versions(text):
    text = text.replace("‑", "-").replace("‐", "-")
    return {m.casefold() for m in _MODEL_VERSION.findall(re.sub(r"https?://\S+", " ", text))}


def numeric_facts(text):
    """Bind common explicit qualifiers and model names without changing display tokens."""
    return set(numeric_tokens(text, bind_context=True)) | _model_versions(text)


# A zero elsewhere in a release cannot substantiate a zero-latency promise.
PROMISE_RE = re.compile(r"\b(?:(?:no|zero|0)\s*[- ]?(?:delay|lag|latency)|(?:delay|lag|latency)[- ]free|"
                        r"guaranteed|unlimited|always private)\b", re.I)


_NEGATED = re.compile(r"(?:\b(?:not|never|no|without)|n['’]t)\s+(?:(?:a|an|the|be|always)\s+)?$", re.I)


def _promises(text):
    """Promises the copy makes. "Not a guaranteed fix" makes none."""
    return [m[0] for m in PROMISE_RE.finditer(text) if not _NEGATED.search(text[:m.start()])]


def _excerpt_facts(excerpt):
    # Page snapshots keep Markdown emphasis, which can split "over **5 million**".
    return numeric_facts(re.sub(r"\*\*(?=\S)([^*\n]+?)(?<=\S)\*\*", r"\1", excerpt))


def claim_evidence(claims):
    """Facts stated by validated claims or the exact excerpts they cite."""
    excerpts = [support["excerpt"] for claim in claims for support in claim.get("supports", [])]
    facts = {token for claim in claims for token in numeric_facts(claim["text"])}
    facts.update(token for excerpt in excerpts for token in _excerpt_facts(excerpt))
    return facts, " ".join([*(claim["text"] for claim in claims), *excerpts]).casefold()


def material_unsupported(text, evidence):
    """Values worth a rewrite. Bare counts up to twelve ("four steps", "zero-day") are prose, not claims."""
    facts, source = evidence
    unmatched = []
    for token in numeric_facts(text) - facts:
        count = re.fullmatch(r"(\d+)(?: (.+))?", token)
        if not count or int(count[1]) > 12 or count[2] in UNITS.values():
            unmatched.append(token)
    promises = [p for p in _promises(text) if p.casefold() not in source]
    return sorted({*unmatched, *promises})


# Remarks about the research itself, such as "no source claims were supplied". Viewers never see that research.
_RESEARCH_NOUN = r"(?:sources?|claims?|evidence|measurements?|source material|research notes?)"
RESEARCH_REMARK = re.compile(
    r"[^.!?]*(?:\b" + _RESEARCH_NOUN + r"\b[^.!?]{0,40}\b(?:supplied|provided)\b|"
    r"\b(?:supplied|provided)\s+(?:\w+\s+)?" + _RESEARCH_NOUN + r"\b|"
    r"\b(?:sources?|evidence|claims?) here\b|\bclaim catalog\b)[^.!?]*[.!?]?", re.I)


def research_remarks(section):
    """Quotes from narration, title or points that talk about the research instead of the topic."""
    texts = [section.get("text"), section.get("section_title"), *(section.get("key_points") or [])]
    return [m[0].strip() for text in texts if isinstance(text, str) for m in RESEARCH_REMARK.finditer(text)]


def plain_title(section, evidence):
    """Drop only the unsupported words. Otherwise use the section's own wording, never a new claim."""
    title = str(section.get("section_title") or "")
    values = {w for v in material_unsupported(title, evidence) for w in v.casefold().split()}
    kept = " ".join(w for w in title.split() if not material_unsupported(w.strip("="), evidence)
                    and w.strip("=").casefold() not in values)
    if kept.count("==") % 2:
        kept = kept.replace("==", "")
    for text in (kept, *(str(p) for p in section.get("key_points") or [])):
        if 2 <= len(text.split()) and len(text) <= 60 and not material_unsupported(text, evidence):
            return text
    return ""


def script_text_findings(sections, claims):
    """Unsupported values in narrated or visible copy, checked against every claim the writer had.

    A value linked to the wrong claim stays with the strict final report, since
    repairs cannot change claim links. Code payloads are examples, not assertions.
    """
    evidence = claim_evidence(claims)
    findings = []
    for index, section in enumerate(sections):
        if content_kind(section) == "illustrative" and EXAMPLE_CUE.search(str(section.get("text") or "")):
            continue
        for key in ("text", *VISIBLE_FIELDS):
            if key in {"code", "config_snippet", "command_list", "beats", "source_citation"}:
                continue
            for path, text in _strings(section.get(key), key):
                values = material_unsupported(text, evidence)
                if values:
                    findings.append({"section_index": index, "path": path, "values": values})
    return findings


# "The three models" and "the one used" point back to something. They do not count it.
_BACK_REFERENCE = re.compile(r"\b(the|all|both|these|those)\s+(?:" + "|".join(SMALL_NUMBERS) + r")\b(?!\s*-?\s*(?:"
                             + "|".join(u for u in UNITS if u != "%") + r")\b)", re.I)


def unsupported_claim_numbers(text, supports):
    """Numbers, including model versions, must occur in the actual cited excerpts."""
    supported = {token for support in supports for token in _excerpt_facts(support["excerpt"])}
    text = _BACK_REFERENCE.sub(lambda m: m[0] if _COUNT.match(text, m.end()) else m[1], text)
    return sorted(numeric_facts(text) - supported)


_NOT_A_NAME = {"in", "by", "since", "about", "over", "under", "from", "only", "nearly", "up", "to", "on", "for", "and", "at", "of",
               "with", "between", "after", "before", "until", "the", "a", "an", "all", "than", "around", "jan", "january", "feb",
               "february", "mar", "march", "apr", "april", "may", "jun", "june", "jul", "july", "aug", "august", "sep", "sept",
               "september", "oct", "october", "nov", "november", "dec", "december"}
_PRODUCT_NAME = re.compile(
    r"(?<![\w$€£-])([A-Z]\w*(?:-[A-Za-z]\w*)*)[ -]v?\d+(?:\.\d+)*(?![\w%]|[.,]\d|\s*(?:" +
    "|".join(u for u in UNITS if u != "%") + r")\b)")


def _hyphens(text):
    return text.replace("‑", "-").replace("‐", "-")


def naming_passages(text, supports, documents):
    """Passages from the cited pages that name the versioned products in a claim.

    Pages say "the model" or put names in a table header, so the quoted line often lacks the version.
    Returns (source_id, start, end) for each passage, or nothing unless every missing number is part
    of a name found on a cited page. Any other missing number still rejects the claim.
    """
    text = _hyphens(text)
    names = [m for m in _PRODUCT_NAME.finditer(text) if m[1].casefold() not in _NOT_A_NAME]
    rest = text
    for m in reversed(names):
        rest = rest[:m.start()] + m[1] + rest[m.end():]
    if not names or unsupported_claim_numbers(rest, supports):
        return []
    passages = []
    for name in dict.fromkeys(m[0] for m in names):
        pattern = re.compile(r"(?<![\w-])" + r"[ -]".join(map(re.escape, re.split(r"[ -]", name))) + r"(?![\w-]|\.\d)", re.I)
        if any(pattern.search(_hyphens(support["excerpt"])) for support in supports):
            continue
        hits = []
        for support in supports:
            page = documents[support["source_id"]]["text"]
            for m in pattern.finditer(_hyphens(page)):
                # The nearest earlier mention is usually the antecedent or the table header.
                hits.append((m.start() > support["start"], abs(support["start"] - m.start()), support["source_id"], m.start(), m.end()))
        if not hits:
            return []
        _, _, source_id, start, end = min(hits)
        if not any(sid == source_id and a <= start and end <= b for sid, a, b in passages):
            page = documents[source_id]["text"]
            left = page.rfind("\n", 0, start) + 1
            stop = page.find("\n", end)
            right = len(page) if stop < 0 else stop
            if start - left > 160:  # Shorten long lines between words.
                cut = page.find(" ", start - 160, start)
                left = start if cut < 0 else cut + 1
            if right - end > 160:
                cut = page.rfind(" ", end, end + 160)
                right = end if cut < 0 else cut
            passages.append((source_id, left, right))
    return passages


def cited_claim_gaps(sections, claims):
    """Values a cited claim states but its quoted source text does not. Rewriting the script cannot fix these."""
    cited = {cid for section in sections for cid in section.get("claim_ids") or []}
    gaps = [unsupported_claim_numbers(claim["text"], claim.get("supports", [])) for claim in claims if claim["claim_id"] in cited]
    return [values for values in gaps if values]


def _strings(value, path):
    if isinstance(value, str):
        if value.strip():
            yield path, value
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _strings(item, f"{path}[{index}]")
    elif isinstance(value, dict):
        # Only rendered string leaves, never graph IDs, kinds, tones or paths.
        for key in ("label", "value", "detail", "focal_target", "quote_text", "stat_value", "headline",
                    "excerpt", "source_title", "stat_values", "name", "trademark_notice", "attribution",
                    "title", "subtitle", "display_value", "tag", "delta", "score", "sublabel", "badge",
                    "source_label", "published_label", "highlight_phrase", "items",
                    "before_label", "before_value", "after_label", "after_value", "delta_badge", "kicker",
                    "quote", "author", "role", "source", "left_name", "right_name", "rounds", "category",
                    "note", "verdict", "timer_value", "timer_unit", "legacy_label", "modern_label",
                    "chapter_number", "chapter_title"):
            if key in value:
                yield from _strings(value[key], f"{path}.{key}")


def build_final_text_report(
    script,
    prepared_tts,
    verified_claims,
    *,
    composition=None,
    seo=None,
    narration_policy=None,
    house_style_strict=False,
):
    """Check exact inputs afresh. No stored model/check report can self-authorize."""
    from .beats import (
        NON_SYSTEM_DIAGRAM_TOPIC_RE,
        check_substantive_anchor,
        is_placeholder_diagram_label,
        lint_banned_prose,
    )

    checks, surfaces = [], []

    def check(code, path, status, **evidence):
        checks.append({"code": code, "path": path, "status": status, **evidence})

    inputs = {"script": script, "prepared_tts": prepared_tts, "verified_claims": verified_claims,
              "composition": composition, "seo": seo, "narration_policy": narration_policy}
    try:
        current = compact_claim_catalog(verified_claims)
        catalog, linkage = validate_script_claims(script, current)
        check("claim_references", "script", "pass" if linkage == "tracked" else "unknown")
    except ClaimReferenceError:
        catalog, linkage = [], "invalid"
        check("claim_references", "script", "fail")
    by_id = {claim["claim_id"]: claim for claim in catalog}
    evidence_by_id = {claim.get("claim_id"): claim for claim in verified_claims}
    selected = list(dict.fromkeys(cid for section in script["sections"] for cid in section.get("claim_ids", [])
                                 if cid in by_id)) if linkage == "tracked" else []

    def surface(path, text, ids, kind):
        literal_payload = bool(re.search(r"\.(?:code|config_snippet|command_list)(?:\[|$)", path))
        allowed, _ = claim_evidence([evidence_by_id[cid] for cid in ids if cid in by_id])
        numbers = numeric_tokens(text)
        unmatched = sorted(numeric_facts(text) - allowed)
        numeric_status = "fail" if unmatched else "pass" if numbers else "not_run"
        references = "pass" if ids and all(cid in by_id for cid in ids) else "fail" if kind == "factual" else "unknown"
        surfaces.append({"path": path, "text_sha256": hashlib.sha256(text.encode()).hexdigest(),
                          "content_kind": kind, "claim_ids": list(ids), "numeric_tokens": numbers,
                          "numeric_context": "literal_payload" if literal_payload else "text",
                         "unmatched_numeric_tokens": unmatched, "numeric_status": numeric_status,
                         "reference_status": references, "semantic_status": "unknown"})
        check("numeric_membership", path, numeric_status, unmatched=unmatched)
        check("reference_presence", path, references)
        if re.search(r"\.(?:code|command_list)(?:\[|$)", path):
            hits = sorted({match.group(1).lower() for match in PLACEHOLDER_COMMAND_RE.finditer(text)})
            check("command_example_support", path, "fail" if hits else "unknown",
                  placeholder_names=hits, scope="known_placeholder_names_only")
        if INTERNAL_REFERENCE_RE.search(text):
            check("internal_reference_visible", path, "fail")

    # Even a numeric token in a ledger statement is not excerpt-supported just
    # because it was written by the distiller. Check its exact support excerpts.
    for claim in verified_claims:
        if claim.get("claim_id") not in by_id:
            continue
        unmatched = unsupported_claim_numbers(claim["text"], claim.get("supports", []))
        check("claim_excerpt_numbers", claim["claim_id"], "fail" if unmatched else
              "pass" if claim.get("supports") else "unknown", unmatched=unmatched)

    sections = script["sections"]
    prepared_sections = prepared_tts.get("sections", []) if isinstance(prepared_tts, dict) else []

    def _valid_prepared_section(script_sec, prep_sec):
        if not (
            isinstance(prep_sec, dict)
            and prep_sec.get("id") == script_sec.get("id")
            and isinstance(prep_sec.get("text"), str)
            and prep_sec["text"].strip()
        ):
            return False
        if any(k in prep_sec for k in ("display_text", "pronunciation_mappings", "words")):
            try:
                validate_prepared_spoken_section(prep_sec, expected_display_text=script_sec.get("text"))
            except SpeechContractError:
                return False
        return True

    aligned = (isinstance(prepared_tts, dict) and type(prepared_tts.get("schema_version")) is int and
               prepared_tts["schema_version"] == 1 and len(prepared_sections) == len(sections) and
               all(_valid_prepared_section(s, p) for s, p in zip(sections, prepared_sections)))
    check("prepared_section_identity", "prepared_tts", "pass" if aligned else "fail")
    checks.extend(duration_checks(sections, prepared_sections if aligned else [], narration_policy))
    for index, section in enumerate(sections):
        kind, ids = content_kind(section), section.get("claim_ids", []) if linkage == "tracked" else []
        path = f"script.sections[{index}]"
        check("declared_content_kind", path, "unknown" if kind == "unknown" else "pass", content_kind=kind)
        if kind == "illustrative":
            check("spoken_example_disclosure", path, "pass" if EXAMPLE_CUE.search(section["text"]) else "fail")
        placeholder_commands = any(
            PLACEHOLDER_COMMAND_RE.search(text)
            for key in ("code", "command_list")
            for _, text in _strings(section.get(key), path + "." + key)
        )
        if placeholder_commands:
            # Missing legacy classification must not hide an undisclosed example.
            if kind != "illustrative":
                check("spoken_example_disclosure", path, "pass" if EXAMPLE_CUE.search(section["text"]) else "fail")
            visible_cue = any(EXAMPLE_CUE.search(text) for key in ("section_title", "key_points")
                              for _, text in _strings(section.get(key), path + "." + key))
            check("visible_example_disclosure", path, "pass" if kind == "illustrative" or visible_cue else "fail")
        prose_lint = lint_banned_prose(section["text"], section=section, verified_claims=verified_claims)
        check(
            "banned_prose_lint",
            path,
            prose_lint["status"],
            hits=prose_lint["hits"],
            exempted_hits=prose_lint["exempted_hits"],
        )
        anchor_report = check_substantive_anchor(section, verified_claims=verified_claims)
        anchor_status = (
            "pass"
            if anchor_report["status"] == "pass"
            else ("fail" if house_style_strict else "unknown")
        )
        check(
            "substantive_anchor",
            path,
            anchor_status,
            anchors=anchor_report["anchors"],
            primary_anchor=anchor_report["primary_anchor"],
        )
        hint = str(section.get("visual_hint", "concept")).strip().lower()
        diag_nodes = section.get("diagram_nodes")
        if hint in {"diagram", "architecture", "workflow"} or (isinstance(diag_nodes, list) and diag_nodes):
            placeholder_labels = [
                str(n.get("label", "")).strip()
                for n in (diag_nodes or [])
                if isinstance(n, dict) and is_placeholder_diagram_label(str(n.get("label", "")))
            ]
            combined_topic = f"{script.get('title', '')} {section.get('section_title', '')} {section.get('text', '')}"
            non_system = bool(NON_SYSTEM_DIAGRAM_TOPIC_RE.search(combined_topic))
            check(
                "diagram_honesty",
                path,
                "fail" if (placeholder_labels or non_system) else "pass",
                placeholder_labels=placeholder_labels,
                non_system_topic=non_system,
            )
        # Labels are declarations, never evidence that real-world allegations
        # are hypothetical. No kind can turn off numeric or semantic checking.
        surface(path + ".text", section["text"], ids, kind)
        for key in VISIBLE_FIELDS:
            for leaf, text in _strings(section.get(key), path + "." + key):
                surface(leaf, text, ids, kind)
        if aligned:
            prepared = prepared_sections[index]["text"]
            surface(f"prepared_tts.sections[{index}].text", prepared, ids, kind)
            before, after = set(numeric_tokens(section["text"])), set(numeric_tokens(prepared))
            check("prepared_numeric_delta", path, "fail" if after - before else "unknown" if before - after else "pass",
                  added=sorted(after - before), removed=sorted(before - after))
            check("prepared_text_identity", path, "pass" if section["text"] == prepared else "unknown")
            if kind == "illustrative" or placeholder_commands:
                check("prepared_example_disclosure", path, "pass" if EXAMPLE_CUE.search(prepared) else "fail")

    for key in GLOBAL_FIELDS:
        for path, text in _strings(script.get(key), "script." + key):
            surface(path, text, selected, "unknown")
    if composition is None:
        check("composition_checked", "composition", "not_run")
    else:
        rendered = composition.get("sections", [])
        if composition.get("captions_enabled") or composition.get("caption_cues"):
            cues = composition.get("caption_cues")
            # Join before comparing so a quantity and its unit can span cues.
            valid = isinstance(cues, list) and cues and all(
                isinstance(c, dict) and isinstance(c.get("text"), str) and c["text"].strip() for c in cues)
            matches = aligned and valid and (
                " ".join(c["text"] for c in cues).split() ==
                " ".join(s["text"] for s in prepared_sections).split())
            check("caption_text_parity", "composition.caption_cues", "pass" if matches else "fail")
        if composition.get("evidence_shots"):
            # Pixel content is not checked by text/semantic prompts. D2a's
            # offline receipts cannot be qualified by a later model opinion.
            check("screenshot_production_qualification", "composition.evidence_shots", "fail",
                  reason="Offline diagnostic screenshots require OCR, live-site, privacy, rights and human review")
        elif any(beat.get("scene", beat.get("beat_type")) == "evidence-shot"
                 for section in rendered for beat in section.get("beats", [])):
            check("screenshot_production_qualification", "composition.evidence_shots", "fail", reason="Missing screenshot receipts")
        parity = len(rendered) == len(sections) and all(
            all(s.get(key) == r.get(key) for key in ("id", "text", "claim_ids")) and content_kind(s) == content_kind(r)
            for s, r in zip(sections, rendered))
        check("composition_section_parity", "composition", "pass" if parity else "fail")
        for key in GLOBAL_FIELDS:
            for path, text in _strings(composition.get(key), "composition." + key):
                surface(path, text, selected, "unknown")
        for index, section in enumerate(rendered):
            ids = section.get("claim_ids", []) if linkage == "tracked" else []
            for key in ("text", *VISIBLE_FIELDS):
                for path, text in _strings(section.get(key), f"composition.sections[{index}].{key}"):
                    surface(path, text, ids, content_kind(section))
    if seo is None:
        check("seo_checked", "seo", "not_run")
    else:
        for key in SEO_FIELDS:
            for path, text in _strings(seo.get(key), "seo." + key):
                surface(path, text, selected, "unknown")

    parity_warnings: list[dict[str, Any]] = []
    for index, section in enumerate(sections):
        sec_text_low = str(section.get("text", "") or "").lower()
        vis_labels: list[str] = []
        for field in ("leaderboard_items", "metric_cards", "comparison_items"):
            items = section.get(field)
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict):
                        lbl = str(item.get("label") or item.get("title") or item.get("name") or "").strip()
                        if lbl:
                            vis_labels.append(lbl)
        bench = section.get("benchmark_chart")
        if isinstance(bench, dict) and isinstance(bench.get("items"), list):
            for item in bench["items"]:
                if isinstance(item, dict):
                    lbl = str(item.get("label") or item.get("name") or "").strip()
                    if lbl:
                        vis_labels.append(lbl)
        missing_labels = [
            lbl for lbl in vis_labels
            if len(lbl) >= 3 and lbl.lower() not in sec_text_low
            and not any(tok in sec_text_low for tok in lbl.lower().replace("-", " ").split() if len(tok) >= 4)
        ]
        if missing_labels:
            parity_warnings.append({
                "section_index": index,
                "section_id": section.get("id", f"section_{index}"),
                "missing_visual_labels": missing_labels[:5],
            })
    check(
        "visual_narration_parity",
        "sections",
        "pass" if not parity_warnings else "unknown",
        warning_count=len(parity_warnings),
        warnings=parity_warnings[:12],
    )
    check("semantic_critic", "all_surfaces", "not_run", reason="No semantic reviewer has checked these inputs")
    check("audio_fidelity", "prepared_tts", "not_run", reason="Prepared input does not verify actual or cached audio")
    states = {
        item["status"]
        for item in checks
        if item["code"] not in {"semantic_critic", "audio_fidelity", "visual_narration_parity"}
    }
    deterministic = "fail" if "fail" in states else "unknown" if "unknown" in states else "not_run" if "not_run" in states else "pass"
    hashes = {key: input_digest(value) if value is not None else None for key, value in inputs.items()}
    return {"schema_version": SCHEMA_VERSION, "checker_version": CHECKER_VERSION,
            "input_hashes": hashes, "input_digest": input_digest(hashes),
            "status": "fail" if deterministic == "fail" else "unknown", "deterministic_status": deterministic,
            "semantic_status": "not_run", "upload_eligible": False, "claim_linkage": linkage,
            "narration_policy": narration_policy,
            "checks": checks, "surfaces": surfaces,
            "limitations": ["Numeric membership is not entailment, polarity, entity or unit-conversion verification",
                             "Bound and count checks cover common English phrases only. Other than decimals, words above nineteen are not normalized.",
                             "Literal payload numbers are checked lexically, not validated AMIs, versions or deployable defaults",
                             "Classification is a declaration, never proof that allegations are hypothetical",
                             "Command diagnostics detect only known placeholder names; no execution, tool or flag verification",
                            "No OCR, rendered-pixel, audio or production upload gate qualification"]}
