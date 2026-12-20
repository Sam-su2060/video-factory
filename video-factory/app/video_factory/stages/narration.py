"""Conservative sentence fitting and optional rewrite reservations (stdlib only).

Word counts estimate duration, not measured speech. Price ceilings are supplied
by an operator, never discovered/inferred here; no pricing means no paid rewrite.
"""
from copy import deepcopy
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
import re
from statistics import median

from ..state import StateError, atomic_write_json, digest, read_json

FITTER_VERSION = "sentence-prefix-v1"
REWRITE_VERSION = "narration-rewrite-v1"
MAX_REWRITE_INPUT_BYTES = 64 * 1024
MAX_REWRITE_OUTPUT_TOKENS = 8192
MAX_REWRITE_RESPONSE_BYTES = 64 * 1024
REWRITE_TIMEOUT_SECONDS = 90
OPERATIONS = {"expansion", "polish"}
ABBREVIATION_RE = re.compile(r"(?:\b(?:mr|mrs|ms|dr|prof|sr|jr|vs|etc|fig|no|e\.g|i\.e)\.|\b(?:[a-z]\.)+)\Z", re.IGNORECASE)
PROTECTED_QUALIFIER_RE = re.compile(r"\b(?:not|never|only|unless|except|caution|warning|avoid|must|may|might|should|hypothetical|fictional|synthetic|suppose|imagine)\b", re.IGNORECASE)


def narration_projection(sections):
    return [{key: s.get(key) for key in ("id", "text", "claim_ids", "content_kind")} for s in sections]


def recent_voice_pace(root, recent_jobs, *, provider, model, voice, speed):
    """Estimate the requested pace from independent completed takes of this voice."""
    samples = []
    seen = set()
    for record in recent_jobs[:6]:
        job = str(record.get("job_id") or "")
        if not re.fullmatch(r"job_[0-9a-f]{8}", job) or job in seen:
            continue
        seen.add(job)
        try:
            status = read_json(root / job / "status.json")
            identity = tuple(status.get(key) for key in ("tts_provider", "tts_model", "tts_voice"))
            if (identity != (provider, model, voice) or status.get("status") != "completed"
                    or status.get("tts_voice_consistent") is not True or status.get("audio_cached")):
                continue
            sections = read_json(root / job / "props.json").get("sections")
            if not isinstance(sections, list):
                continue
            words = chars = seconds = 0
            for section in sections:
                duration, rate = float(section["audio_duration_seconds"]), float(section["tts_speed"])
                text = section["text"]
                if not (isinstance(text, str) and text.strip() and 3 <= duration <= 180 and 0.7 <= rate <= 1.4):
                    continue
                words += len(text.split())
                chars += len(text)
                seconds += duration * rate
            if seconds >= 20 and 1.6 <= words / seconds <= 3 and 9 <= chars / seconds <= 23:
                samples.append((words / seconds, chars / seconds))
        except (StateError, KeyError, TypeError, ValueError, OverflowError):
            continue
    if len(samples) < 2:
        return None
    return {"provider": provider, "model": model, "voice": voice, "speed": speed, "sample_jobs": len(samples),
            "words_per_second": round(median(w for w, _ in samples) * speed, 4),
            "chars_per_second": round(median(c for _, c in samples) * speed, 4)}


def script_word_rate(sections, pace):
    """Short everyday words take less time to say than dense technical terms."""
    texts = [s["text"] for s in sections if isinstance(s, dict) and isinstance(s.get("text"), str)]
    words = sum(len(t.split()) for t in texts)
    chars = sum(len(t) for t in texts)
    base = pace["words_per_second"]
    if words < 24 or not chars:
        return base
    estimate = pace["chars_per_second"] * words / chars
    return round(max(0.8 * base, min(1.25 * base, estimate)), 4)


def sentence_prefix(text, max_words):
    if len(text.split()) <= max_words:
        return text, "within_budget"
    end = 0
    for match in re.finditer(r"[.!?]+[\"”’')\]}`]*(?=\s|$)", text):
        prefix = text[:match.end()]
        if match.group().startswith(".") and ABBREVIATION_RE.search(prefix.rstrip('\"”’\')]}')):
            continue
        if any(prefix.count(left) != prefix.count(right) for left, right in (("(", ")"), ("[", "]"), ("{", "}"), ("“", "”"))):
            continue
        if prefix.count('"') % 2 or prefix.count("`") % 2 or len(re.findall(r"(?<!\w)'|'(?!\w)", prefix)) % 2:
            continue
        if re.search(r"(?:^|\s)\d+[.]\Z", prefix):
            continue  # A numbered-list marker is not a sentence.
        if len(prefix.split()) > max_words:
            break
        end = match.end()
    if not end:
        return text, "no_complete_prefix"
    if PROTECTED_QUALIFIER_RE.search(text[end:]):
        return text, "protected_qualifier_in_suffix"
    return text[:end].rstrip(), "sentence_prefix_trimmed"


def narration_seconds(total):
    """Speaking time in a video: the pauses around sections grow with it and the automatic ending is short."""
    return max(35, total - round(min(10, 3 + total / 60)))


def fit_narration(sections, target_seconds, words_per_second):
    fitted = deepcopy(sections)
    budget = max(24, int(target_seconds * words_per_second / max(1, len(sections))))
    entries = []
    for original, section in zip(sections, fitted):
        text, reason = sentence_prefix(original["text"], budget)
        section["text"] = text
        entries.append({"id": section["id"], "words_before": len(original["text"].split()),
                        "words_after": len(text.split()), "word_budget": budget, "reason": reason,
                        "before_text_sha256": hashlib.sha256(original["text"].encode()).hexdigest(),
                        "after_text_sha256": hashlib.sha256(text.encode()).hexdigest()})
    return fitted, {"fitter_version": FITTER_VERSION, "target_narration_seconds": target_seconds,
                    "words_per_second": words_per_second, "before_digest": digest(narration_projection(sections)),
                    "after_digest": digest(narration_projection(fitted)), "sections": entries}


def duration_checks(sections, prepared_sections, policy):
    """Estimate both final script and prepared speech; never certify runtime."""
    if policy is None:
        return [{"code": "narration_duration", "path": "all_sections", "status": "not_run"}]
    target, wps = policy["target_narration_seconds"], policy["words_per_second"]
    if not math.isfinite(target) or not math.isfinite(wps) or target <= 0 or wps <= 0:
        raise ValueError("Invalid narration duration policy")
    checks = [{"code": "sentence_fit_history", "path": "script", "status":
               "pass" if policy.get("fit_history_status") == "tracked" else "unknown"}]
    budget = max(24, int(target * wps / max(1, len(sections))))
    for name, values in (("script", sections), ("prepared_tts", prepared_sections)):
        total = 0
        for index, section in enumerate(values):
            words = len(section["text"].split())
            total += words
            checks.append({"code": "section_word_budget", "path": f"{name}.sections[{index}]",
                           "status": "fail" if words > budget else "pass", "words": words,
                           "word_budget": budget, "estimated_speech_seconds": words / wps})
        checks.append({"code": "total_narration_budget", "path": name, "words": total,
                       "estimated_speech_seconds": total / wps, "target_narration_seconds": target,
                       "status": "fail" if total > int(target * wps) else "unknown" if total < int(target * wps * .85) else "pass"})
    return checks


def narration_policy(sections, target_seconds, words_per_second, audit=None):
    tracked = (isinstance(audit, dict) and type(audit.get("schema_version")) is int and audit["schema_version"] == 1 and audit.get("fitter_version") == FITTER_VERSION and
               audit.get("final_digest") == digest(narration_projection(sections)) and
               audit.get("target_narration_seconds") == target_seconds and audit.get("words_per_second") == words_per_second and
               isinstance(audit.get("passes"), list) and all(isinstance(p, dict) for p in audit["passes"]) and
               [p.get("phase") for p in audit["passes"]] == ["normalization", "expansion", "polish"])
    if tracked:
        passes = audit["passes"]
        tracked = (all(p.get("fitter_version") == FITTER_VERSION and p.get("target_narration_seconds") == target_seconds and
                       p.get("words_per_second") == words_per_second and
                       all(isinstance(p.get(key), str) and re.fullmatch(r"[0-9a-f]{64}", p[key]) for key in ("before_digest", "after_digest"))
                       for p in passes) and
                   passes[-1]["after_digest"] == audit["final_digest"])
    return {"fitter_version": FITTER_VERSION, "target_narration_seconds": target_seconds,
            "words_per_second": words_per_second, "fit_history_status": "tracked" if tracked else "unknown",
            "fit_audit_digest": digest(audit) if tracked else None}


def _money(value):
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise ValueError("Invalid approved rewrite price")
    number = Decimal(str(value))
    if not number.is_finite() or not 0 <= number <= Decimal("1000"):
        raise ValueError("Invalid approved rewrite price")
    return number


class RewriteBudget:
    """Caller holds the job lease. Reservations are never refunded on uncertainty.

    One expansion and one polish at most for the entire job, not per retry/input.
    USD estimates assume operator-approved price ceilings are valid for the route.
    Input bytes plus framing allowance conservatively reserve token spend; actual
    provider billing is not certified by this local accounting contract.
    """
    def __init__(self, job_dir, approved_usd="0", prices_json="{}"):
        self.path = job_dir / "narration_rewrite_budget.json"
        self.denial = ""
        try:
            self.limit = _money(approved_usd)
            self.prices = json.loads(prices_json)
            if not isinstance(self.prices, dict) or len(self.prices) > 16:
                raise ValueError("Invalid rewrite prices")
            self.state = read_json(self.path) if self.path.exists() else {"schema_version": 1, "operations": {}}
            if (type(self.state.get("schema_version")) is not int or self.state["schema_version"] != 1 or
                    not isinstance(self.state.get("operations"), dict) or set(self.state["operations"]) - OPERATIONS):
                raise ValueError("Invalid rewrite reservations")
            for record in self.state["operations"].values():
                keys = {"phase", "model", "input_digest", "input_token_reservation", "max_output_tokens", "reserved_usd", "price_ceiling", "rewrite_version"}
                if (not isinstance(record, dict) or set(record) != keys or record.get("phase") not in {"reserved", "responded", "failed"} or
                        not isinstance(record.get("model"), str) or not record["model"] or
                        not isinstance(record.get("input_digest"), str) or not re.fullmatch(r"[0-9a-f]{64}", record["input_digest"]) or
                        type(record.get("input_token_reservation")) is not int or not 1024 <= record["input_token_reservation"] <= MAX_REWRITE_INPUT_BYTES + 1024 or
                        type(record.get("max_output_tokens")) is not int or record["max_output_tokens"] != MAX_REWRITE_OUTPUT_TOKENS or
                        record.get("rewrite_version") != REWRITE_VERSION or not isinstance(record.get("price_ceiling"), dict) or
                        set(record["price_ceiling"]) != {"input_per_million", "output_per_million"}):
                    raise ValueError("Invalid rewrite reservation")
                price = record["price_ceiling"]
                expected = (record["input_token_reservation"] * _money(price["input_per_million"]) + MAX_REWRITE_OUTPUT_TOKENS * _money(price["output_per_million"])) / 1000000
                if _money(record["reserved_usd"]) != expected:
                    raise ValueError("Rewrite reservation amount mismatch")
        except (ValueError, TypeError, InvalidOperation, StateError, KeyError, OSError):
            self.denial = "invalid_budget_state_or_policy"

    @property
    def approved(self):
        if self.denial == "invalid_budget_state_or_policy":
            return False
        if self.limit <= 0 or not self.prices:
            self.denial = "rewrite_budget_not_approved_or_unpriced"
            return False
        return True

    def reserve(self, operation, prompt, model):
        if self.denial == "invalid_budget_state_or_policy":
            return False
        try:
            if operation not in OPERATIONS or operation in self.state["operations"]:
                self.denial = "rewrite_attempt_already_reserved"
                return False
            price = self.prices.get(model)
            if self.limit <= 0 or not isinstance(price, dict) or set(price) != {"input_per_million", "output_per_million"}:
                self.denial = "rewrite_budget_not_approved_or_unpriced"
                return False
            raw_bytes = len(prompt.encode())
            if raw_bytes > MAX_REWRITE_INPUT_BYTES:
                self.denial = "rewrite_input_budget_exceeded"
                return False
            input_bound = raw_bytes + 1024
            cost = (input_bound * _money(price["input_per_million"]) + MAX_REWRITE_OUTPUT_TOKENS * _money(price["output_per_million"])) / 1000000
            used = sum((_money(v["reserved_usd"]) for v in self.state["operations"].values()), Decimal(0))
            if used + cost > self.limit:
                self.denial = "rewrite_cost_budget_exceeded"
                return False
            self.state["operations"][operation] = {"phase": "reserved", "model": model,
                "input_digest": digest({"operation": operation, "prompt": prompt, "model": model}),
                "input_token_reservation": input_bound, "max_output_tokens": MAX_REWRITE_OUTPUT_TOKENS,
                "reserved_usd": str(cost), "price_ceiling": price, "rewrite_version": REWRITE_VERSION}
            self.state.update(approved_usd=str(self.limit), accounting="operator_price_ceiling_reservations_not_billing")
            atomic_write_json(self.path, self.state)
            self.denial = ""
            return True
        except (ValueError, TypeError, InvalidOperation, StateError, KeyError, OSError):
            self.denial = "invalid_budget_state_or_policy"
            return False

    def finish(self, operation, success):
        self.state["operations"][operation]["phase"] = "responded" if success else "failed"
        atomic_write_json(self.path, self.state)
