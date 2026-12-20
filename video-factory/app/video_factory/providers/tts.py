"""Small speech-result/receipt contract, not speech fidelity or qualification.

Current MP3-only adapters collect no alignment. Null alignment slots are explicit
and cannot be relabeled as timed speech. Native alignment needs its own validated
extension. Provider/model/voice identify requested settings, not verified echoes.
"""
from copy import deepcopy
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat

from ..state import read_json

SPEECH_SCHEMA_VERSION = 1
ALIGNMENT_SCHEMA_VERSION = 1
PREPARATION_VERSION = "prepare-tts-v2"
PRONUNCIATION_GLOSSARY_VERSION = "pronunciation-glossary-v1"
IDENTITY_BASIS = "requested_parameters_not_verified_echo"
MAX_RECEIPT_BYTES = 64 * 1024

COMMAND_PRONUNCIATIONS = {
    "kubectl": "Kubernetes CLI",
    "journalctl": "systemd journal",
    "systemctl": "system control",
    "etcdctl": "E T C D control",
    "iptables": "I P tables",
    "ufw": "U F W",
    "ssh": "S S H",
    "scp": "S C P",
    "rsync": "R sync",
    "npm": "N P M",
    "npx": "N P X",
    "yaml": "YAML",
}

PRONUNCIATION_RULES = {
    "filler_opener",
    "whitespace_trim",
    "spaced_acronym",
    "phonetic_fix",
    "inline_shell_command",
    "quoted_shell_command",
    "plain_shell_command",
    "command_pronunciation",
    "ctl_suffix",
    "custom_preparation",
}

_FILLER_OPENERS_RE = re.compile(
    r"^(?:Exactly|Absolutely|Sure|Alright|Well|Great|Right|So|Now|Next|Then|Finally|Furthermore|Moreover|Ultimately|OK|Okay|Indeed|Certainly|Of course|Definitely)"
    r"[,\.!\s]*",
    re.IGNORECASE,
)

_SPACED_CAPS_RE = re.compile(
    r"\b([A-Z])(?:\s([A-Z])){1,7}\b",
)

_QUOTED_COMMAND_PATTERN = (
    r"(?P<quote>[`'\"])(?P<command>(?:[$#>]\s*)?(?:kubectl|journalctl|systemctl|curl)\b[^`'\"]{0,160})(?P=quote)"
)


class SpeechContractError(ValueError):
    """Only stable non-sensitive codes cross the adapter boundary."""


def pronunciation_glossary_sha256(glossary=None):
    mapping = COMMAND_PRONUNCIATIONS if glossary is None else glossary
    if not isinstance(mapping, dict) or not mapping or any(
        not isinstance(k, str) or not k.strip() or not isinstance(v, str) or not v.strip()
        for k, v in mapping.items()
    ):
        raise SpeechContractError("invalid_pronunciation_glossary")
    canonical = {str(k).strip().lower(): str(v).strip() for k, v in mapping.items()}
    return hashlib.sha256(
        json.dumps(canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    ).hexdigest()


def describe_inline_shell_command(command):
    command = " ".join(str(command or "").strip().split())
    command = re.sub(r"^(?:[$#>]\s*)+", "", command).strip()
    lower = command.lower()
    if lower.startswith("kubectl get events"):
        return "Kubernetes events command"
    if lower.startswith("kubectl "):
        return "Kubernetes command"
    if lower.startswith("journalctl "):
        if "app.service" in lower and "--since" in lower:
            return "systemd journal command for recent app service logs"
        return "systemd journal command"
    if lower.startswith("systemctl "):
        return "system control command"
    if lower.startswith("curl "):
        return "HTTP request command"
    return None


def _rejoin_spaced_acronyms(text):
    return _SPACED_CAPS_RE.sub(lambda m: m.group(0).replace(" ", ""), text)


def sanitize_tts_text(text):
    if not text:
        return text
    text = _FILLER_OPENERS_RE.sub("", text).strip()
    if text and text[0].islower():
        text = text[0].upper() + text[1:]
    text = _rejoin_spaced_acronyms(text)
    text = re.sub(r"\bsoo\s+doo\b", "sudo", text, flags=re.IGNORECASE)
    text = re.sub(r"\bw\s+get\b", "wget", text, flags=re.IGNORECASE)
    text = re.sub(r"\bch\s+mod\b", "chmod", text, flags=re.IGNORECASE)
    text = re.sub(r"\bslash\s+etsy\b", "/etc", text, flags=re.IGNORECASE)
    text = re.sub(r"\bslash\s+etc\b", "/etc", text, flags=re.IGNORECASE)
    return text


def summarize_inline_shell_commands_for_tts(text):
    def _replace_action(m):
        label = describe_inline_shell_command(m.group(2))
        return f"{m.group(1)} the {label}" if label else m.group(0)

    def _replace_command_noun(m):
        label = describe_inline_shell_command(m.group(2))
        return f"{m.group(1)} {label}" if label else m.group(0)

    def _replace_remaining(m):
        label = describe_inline_shell_command(m.group(1))
        return f"the {label}" if label else m.group(0)

    text = re.sub(r"\b([Rr]unning|[Uu]sing|[Ee]xecuting) the command\s+`([^`]+)`", _replace_action, text)
    text = re.sub(r"\b([Tt]he) command\s+`([^`]+)`", _replace_command_noun, text)
    return re.sub(r"`([^`]+)`", _replace_remaining, text)


def summarize_quoted_shell_commands_for_tts(text):
    def _replace_action(m):
        label = describe_inline_shell_command(m.group("command"))
        return f"{m.group('verb')} the {label}" if label else m.group(0)

    def _replace_command_noun(m):
        label = describe_inline_shell_command(m.group("command"))
        return f"{m.group('article')} {label}" if label else m.group(0)

    def _replace(m):
        label = describe_inline_shell_command(m.group("command"))
        return f"the {label}" if label else m.group(0)

    text = re.sub(
        rf"\b(?P<verb>[Rr]unning|[Uu]sing|[Ee]xecuting) the command\s+{_QUOTED_COMMAND_PATTERN}",
        _replace_action,
        text,
    )
    text = re.sub(
        rf"\b(?P<article>[Tt]he) command\s+{_QUOTED_COMMAND_PATTERN}",
        _replace_command_noun,
        text,
    )
    return re.sub(_QUOTED_COMMAND_PATTERN, _replace, text, flags=re.IGNORECASE)


def summarize_plain_shell_commands_for_tts(text):
    text = re.sub(
        r"\bkubectl\s+get\s+events(?:\s+--sort-by[=\s][^\s,;]+)?",
        "the Kubernetes events command",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        r"\bjournalctl\s+-u\s+app\.service\s+--since\s+[^\s,;]+",
        "the systemd journal command for recent app service logs",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        r"\bsystemctl\s+status\s+[^\s,;]+",
        "the system control status command",
        text,
        flags=re.IGNORECASE,
    )
    return text


def _split_identity_chunk(chunks, pos):
    cursor = 0
    out = []
    for chunk in chunks:
        length = len(chunk["text"])
        end = cursor + length
        if chunk["rule"] is None and cursor < pos < end:
            offset = pos - cursor
            out.append({
                "d_start": chunk["d_start"],
                "d_end": chunk["d_start"] + offset,
                "text": chunk["text"][:offset],
                "rule": None,
            })
            out.append({
                "d_start": chunk["d_start"] + offset,
                "d_end": chunk["d_end"],
                "text": chunk["text"][offset:],
                "rule": None,
            })
        else:
            out.append(chunk)
        cursor = end
    return out


def _apply_tracked_edits(chunks, edits):
    if not edits:
        return chunks
    for start, end, _replacement, _rule in edits:
        chunks = _split_identity_chunk(chunks, start)
        chunks = _split_identity_chunk(chunks, end)
    spans = []
    cursor = 0
    for chunk in chunks:
        next_cursor = cursor + len(chunk["text"])
        spans.append((cursor, next_cursor, chunk))
        cursor = next_cursor
    grouped = []
    for start, end, replacement, rule in edits:
        first_idx = None
        last_idx = None
        for idx, (c_start, c_end, _chunk) in enumerate(spans):
            if c_end <= start or c_start >= end:
                continue
            if first_idx is None:
                first_idx = idx
            last_idx = idx
        if first_idx is None:
            continue
        if grouped and first_idx <= grouped[-1]["last_idx"]:
            prev = grouped[-1]
            gap_text = "".join(
                spans[i][2]["text"] for i in range(prev["last_idx"] + 1, first_idx)
            )
            prev_end_in_last = min(end, spans[prev["last_idx"]][1])
            in_chunk_gap = ""
            if first_idx == prev["last_idx"]:
                c_start = spans[first_idx][0]
                in_chunk_gap = spans[first_idx][2]["text"][prev["raw_end"] - c_start:start - c_start]
            prev["text"] = prev["text"] + gap_text + in_chunk_gap + replacement
            prev["last_idx"] = max(prev["last_idx"], last_idx)
            prev["raw_end"] = end
            prev["rule"] = rule
        else:
            grouped.append({
                "first_idx": first_idx,
                "last_idx": last_idx,
                "raw_start": start,
                "raw_end": end,
                "text": replacement,
                "rule": rule,
            })
    out = []
    idx = 0
    edit_iter = iter(grouped)
    current_edit = next(edit_iter, None)
    while idx < len(spans):
        if current_edit is not None and idx == current_edit["first_idx"]:
            first_start, _first_end, first_chunk = spans[current_edit["first_idx"]]
            last_start, last_end, last_chunk = spans[current_edit["last_idx"]]
            prefix = first_chunk["text"][:max(0, current_edit["raw_start"] - first_start)]
            suffix = last_chunk["text"][max(0, current_edit["raw_end"] - last_start):]
            out.append({
                "d_start": first_chunk["d_start"],
                "d_end": last_chunk["d_end"],
                "text": prefix + current_edit["text"] + suffix,
                "rule": current_edit["rule"],
            })
            idx = current_edit["last_idx"] + 1
            current_edit = next(edit_iter, None)
        else:
            out.append(spans[idx][2])
            idx += 1
    return out


def _apply_regex_sub(chunks, pattern, repl_fn, rule, *, flags=0):
    current = "".join(chunk["text"] for chunk in chunks)
    edits = []
    for match in re.finditer(pattern, current, flags=flags):
        replacement = repl_fn(match) if callable(repl_fn) else match.expand(repl_fn)
        if replacement != match.group(0):
            edits.append((match.start(), match.end(), replacement, rule if isinstance(rule, str) else rule(match)))
    return _apply_tracked_edits(chunks, edits)


def _apply_Initial_sanitize(display_text):
    chunks = [{"d_start": 0, "d_end": len(display_text), "text": display_text, "rule": None}]
    opener_match = re.match(
        r"^\s*(?:(?:Exactly|Absolutely|Sure|Alright|Well|Great|Right|So|Now|Next|Then|Finally|Furthermore|Moreover|Ultimately|OK|Okay|Indeed|Certainly|Of course|Definitely)[,\.!\s]*)?\s*",
        display_text,
        flags=re.IGNORECASE,
    )
    lead_len = opener_match.end() if opener_match else 0
    trail_len = len(display_text) - len(display_text.rstrip())
    if lead_len > 0 and lead_len < len(display_text) - trail_len:
        first_word_match = re.match(r"\S+", display_text[lead_len:len(display_text) - trail_len])
        word_len = first_word_match.end() if first_word_match else 1
        end_pos = lead_len + word_len
        word_text = display_text[lead_len:end_pos]
        if word_text and word_text[0].islower():
            word_text = word_text[0].upper() + word_text[1:]
        rule_name = "filler_opener" if _FILLER_OPENERS_RE.match(display_text.lstrip()) else "whitespace_trim"
        chunks = _apply_tracked_edits(chunks, [(0, end_pos, word_text, rule_name)])
    elif display_text and display_text[0].islower() and _FILLER_OPENERS_RE.match(display_text):
        first_word = re.match(r"\S+", display_text)
        end_pos = first_word.end() if first_word else 1
        word_text = display_text[:end_pos]
        chunks = _apply_tracked_edits(chunks, [(0, end_pos, word_text[0].upper() + word_text[1:], "filler_opener")])
    if trail_len > 0:
        current = "".join(c["text"] for c in chunks)
        if len(current) > trail_len:
            tail_match = re.search(r"\S+\s+$", current)
            if tail_match:
                chunks = _apply_tracked_edits(
                    chunks,
                    [(tail_match.start(), tail_match.end(), tail_match.group(0).rstrip(), "whitespace_trim")],
                )
    return chunks


def _merge_empty_or_adjacent_chunks(chunks, display_text):
    merged = []
    for chunk in chunks:
        if chunk["rule"] is not None and chunk["text"] == display_text[chunk["d_start"]:chunk["d_end"]]:
            chunk = {**chunk, "rule": None}
        if not chunk["text"] and merged:
            prev = merged[-1]
            merged[-1] = {
                "d_start": prev["d_start"],
                "d_end": chunk["d_end"],
                "text": prev["text"],
                "rule": chunk["rule"] or prev["rule"] or "whitespace_trim",
            }
        elif merged and not merged[-1]["text"]:
            prev = merged[-1]
            merged[-1] = {
                "d_start": prev["d_start"],
                "d_end": chunk["d_end"],
                "text": chunk["text"],
                "rule": prev["rule"] or chunk["rule"] or "whitespace_trim",
            }
        else:
            merged.append(chunk)
    return merged


def prepare_tts_text_with_mappings(display_text, *, section_id="section_0", glossary=None):
    if not isinstance(display_text, str) or not display_text.strip():
        raise SpeechContractError("empty_spoken_input")
    _identifier(section_id)
    mapping_dict = COMMAND_PRONUNCIATIONS if glossary is None else glossary
    pronunciation_glossary_sha256(mapping_dict)
    canonical_glossary = {str(k).strip().lower(): str(v).strip() for k, v in mapping_dict.items()}

    chunks = _apply_Initial_sanitize(display_text)
    chunks = _apply_regex_sub(chunks, _SPACED_CAPS_RE, lambda m: m.group(0).replace(" ", ""), "spaced_acronym")
    for pattern, repl in (
        (r"\bsoo\s+doo\b", "sudo"),
        (r"\bw\s+get\b", "wget"),
        (r"\bch\s+mod\b", "chmod"),
        (r"\bslash\s+etsy\b", "/etc"),
        (r"\bslash\s+etc\b", "/etc"),
    ):
        chunks = _apply_regex_sub(chunks, pattern, lambda _m, r=repl: r, "phonetic_fix", flags=re.IGNORECASE)

    chunks = _apply_regex_sub(
        chunks,
        r"\b([Rr]unning|[Uu]sing|[Ee]xecuting) the command\s+`([^`]+)`",
        lambda m: f"{m.group(1)} the {describe_inline_shell_command(m.group(2))}"
        if describe_inline_shell_command(m.group(2)) else m.group(0),
        "inline_shell_command",
    )
    chunks = _apply_regex_sub(
        chunks,
        r"\b([Tt]he) command\s+`([^`]+)`",
        lambda m: f"{m.group(1)} {describe_inline_shell_command(m.group(2))}"
        if describe_inline_shell_command(m.group(2)) else m.group(0),
        "inline_shell_command",
    )
    chunks = _apply_regex_sub(
        chunks,
        r"`([^`]+)`",
        lambda m: f"the {describe_inline_shell_command(m.group(1))}"
        if describe_inline_shell_command(m.group(1)) else m.group(0),
        "inline_shell_command",
    )

    chunks = _apply_regex_sub(
        chunks,
        rf"\b(?P<verb>[Rr]unning|[Uu]sing|[Ee]xecuting) the command\s+{_QUOTED_COMMAND_PATTERN}",
        lambda m: f"{m.group('verb')} the {describe_inline_shell_command(m.group('command'))}"
        if describe_inline_shell_command(m.group('command')) else m.group(0),
        "quoted_shell_command",
    )
    chunks = _apply_regex_sub(
        chunks,
        rf"\b(?P<article>[Tt]he) command\s+{_QUOTED_COMMAND_PATTERN}",
        lambda m: f"{m.group('article')} {describe_inline_shell_command(m.group('command'))}"
        if describe_inline_shell_command(m.group('command')) else m.group(0),
        "quoted_shell_command",
    )
    chunks = _apply_regex_sub(
        chunks,
        _QUOTED_COMMAND_PATTERN,
        lambda m: f"the {describe_inline_shell_command(m.group('command'))}"
        if describe_inline_shell_command(m.group('command')) else m.group(0),
        "quoted_shell_command",
        flags=re.IGNORECASE,
    )

    for pattern, repl in (
        (r"\bkubectl\s+get\s+events(?:\s+--sort-by[=\s][^\s,;]+)?", "the Kubernetes events command"),
        (r"\bjournalctl\s+-u\s+app\.service\s+--since\s+[^\s,;]+", "the systemd journal command for recent app service logs"),
        (r"\bsystemctl\s+status\s+[^\s,;]+", "the system control status command"),
    ):
        chunks = _apply_regex_sub(chunks, pattern, lambda _m, r=repl: r, "plain_shell_command", flags=re.IGNORECASE)

    command_pattern = (
        r"\b(?:" + "|".join(re.escape(cmd) for cmd in canonical_glossary) + r"|[A-Za-z][A-Za-z0-9_-]*ctl)\b"
    )

    def _replace_cmd(m):
        token = m.group(0)
        replacement = canonical_glossary.get(token.lower())
        if replacement:
            return replacement
        if token.lower().endswith("ctl") and len(token) > 3:
            return f"{token[:-3]} control"
        return token

    def _cmd_rule(m):
        token = m.group(0).lower()
        return "command_pronunciation" if token in canonical_glossary else "ctl_suffix"

    chunks = _apply_regex_sub(chunks, command_pattern, _replace_cmd, _cmd_rule, flags=re.IGNORECASE)
    chunks = _merge_empty_or_adjacent_chunks(chunks, display_text)
    spoken_text = "".join(chunk["text"] for chunk in chunks)
    if not spoken_text.strip():
        raise SpeechContractError("empty_spoken_input")

    mappings = []
    s_cursor = 0
    chunk_records = []
    for chunk in chunks:
        s_start = s_cursor
        s_end = s_cursor + len(chunk["text"])
        s_cursor = s_end
        mapping_id = None
        if chunk["rule"] is not None:
            mapping_id = f"{section_id}_m{len(mappings)}"
            mappings.append({
                "mapping_id": mapping_id,
                "rule": chunk["rule"],
                "display_span": [chunk["d_start"], chunk["d_end"]],
                "display_text": display_text[chunk["d_start"]:chunk["d_end"]],
                "spoken_span": [s_start, s_end],
                "spoken_text": chunk["text"],
            })
        chunk_records.append({**chunk, "s_start": s_start, "s_end": s_end, "mapping_id": mapping_id})

    words = _build_word_tokens(section_id, display_text, spoken_text, chunk_records)
    return spoken_text, mappings, words


def _build_word_tokens(section_id, display_text, spoken_text, chunk_records):
    words = []
    for idx, match in enumerate(re.finditer(r"\S+", spoken_text)):
        w_start, w_end = match.start(), match.end()
        d_starts = []
        d_ends = []
        mapping_ids = []
        for chunk in chunk_records:
            if chunk["s_end"] <= w_start or chunk["s_start"] >= w_end:
                continue
            ov_start = max(w_start, chunk["s_start"])
            ov_end = min(w_end, chunk["s_end"])
            if chunk["rule"] is None:
                d_starts.append(chunk["d_start"] + (ov_start - chunk["s_start"]))
                d_ends.append(chunk["d_start"] + (ov_end - chunk["s_start"]))
            else:
                d_starts.append(chunk["d_start"])
                d_ends.append(chunk["d_end"])
                if chunk["mapping_id"] and chunk["mapping_id"] not in mapping_ids:
                    mapping_ids.append(chunk["mapping_id"])
        if not d_starts:
            raise SpeechContractError("unmapped_spoken_word")
        d_span = [min(d_starts), max(d_ends)]
        words.append({
            "word_id": f"{section_id}_w{idx}",
            "index": idx,
            "text": match.group(0),
            "spoken_span": [w_start, w_end],
            "display_span": d_span,
            "display_text": display_text[d_span[0]:d_span[1]],
            "mapping_id": mapping_ids[0] if len(mapping_ids) == 1 else (mapping_ids if mapping_ids else None),
        })
    if not words:
        raise SpeechContractError("empty_spoken_input")
    return words


def prepare_tts_text(display_text, *, glossary=None):
    if not display_text or not str(display_text).strip():
        return str(display_text or "")
    spoken_text, _mappings, _words = prepare_tts_text_with_mappings(str(display_text), glossary=glossary)
    return spoken_text


def reconstruct_spoken_text(display_text, pronunciation_mappings):
    if not isinstance(display_text, str) or not isinstance(pronunciation_mappings, list):
        raise SpeechContractError("invalid_pronunciation_mapping")
    out = []
    d_cursor = 0
    s_cursor = 0
    for item in pronunciation_mappings:
        if not isinstance(item, dict) or set(item) != {
            "mapping_id", "rule", "display_span", "display_text", "spoken_span", "spoken_text"
        }:
            raise SpeechContractError("invalid_pronunciation_mapping")
        _identifier(item["mapping_id"])
        if item["rule"] not in PRONUNCIATION_RULES:
            raise SpeechContractError("invalid_pronunciation_mapping")
        d_span, s_span = item["display_span"], item["spoken_span"]
        if (
            not isinstance(d_span, list) or len(d_span) != 2
            or not isinstance(s_span, list) or len(s_span) != 2
            or any(type(v) is not int for v in (*d_span, *s_span))
            or not (d_cursor <= d_span[0] < d_span[1] <= len(display_text))
            or not (s_cursor <= s_span[0] < s_span[1])
        ):
            raise SpeechContractError("invalid_pronunciation_mapping")
        unchanged = display_text[d_cursor:d_span[0]]
        if s_cursor + len(unchanged) != s_span[0]:
            raise SpeechContractError("invalid_pronunciation_mapping")
        if display_text[d_span[0]:d_span[1]] != item["display_text"]:
            raise SpeechContractError("invalid_pronunciation_mapping")
        if not isinstance(item["spoken_text"], str) or len(item["spoken_text"]) != s_span[1] - s_span[0]:
            raise SpeechContractError("invalid_pronunciation_mapping")
        if item["display_text"] == item["spoken_text"]:
            raise SpeechContractError("invalid_pronunciation_mapping")
        out.append(unchanged)
        out.append(item["spoken_text"])
        d_cursor = d_span[1]
        s_cursor = s_span[1]
    out.append(display_text[d_cursor:])
    return "".join(out)


def prepare_spoken_section(section_id, display_text, *, prepared_text=None, glossary=None):
    _identifier(section_id)
    if not isinstance(display_text, str) or not display_text.strip():
        raise SpeechContractError("empty_spoken_input")
    mapping_dict = COMMAND_PRONUNCIATIONS if glossary is None else glossary
    glossary_hash = pronunciation_glossary_sha256(mapping_dict)
    spoken_text, mappings, words = prepare_tts_text_with_mappings(
        display_text, section_id=section_id, glossary=mapping_dict
    )
    if prepared_text is not None and prepared_text != spoken_text:
        if not isinstance(prepared_text, str) or not prepared_text.strip():
            raise SpeechContractError("empty_spoken_input")
        spoken_text = prepared_text
        if spoken_text == display_text:
            mappings = []
            chunk_records = [{
                "d_start": 0, "d_end": len(display_text), "s_start": 0, "s_end": len(spoken_text),
                "text": spoken_text, "rule": None, "mapping_id": None,
            }]
        else:
            mappings = [{
                "mapping_id": f"{section_id}_m0",
                "rule": "custom_preparation",
                "display_span": [0, len(display_text)],
                "display_text": display_text,
                "spoken_span": [0, len(spoken_text)],
                "spoken_text": spoken_text,
            }]
            chunk_records = [{
                "d_start": 0, "d_end": len(display_text), "s_start": 0, "s_end": len(spoken_text),
                "text": spoken_text, "rule": "custom_preparation", "mapping_id": f"{section_id}_m0",
            }]
        words = _build_word_tokens(section_id, display_text, spoken_text, chunk_records)
    payload = {
        "id": section_id,
        "display_text": display_text,
        "text": spoken_text,
        "display_text_sha256": text_sha256(display_text),
        "spoken_text_sha256": text_sha256(spoken_text),
        "glossary_version": PRONUNCIATION_GLOSSARY_VERSION,
        "glossary_sha256": glossary_hash,
        "pronunciation_mappings": mappings,
        "words": words,
    }
    return validate_prepared_spoken_section(payload, expected_display_text=display_text)


def validate_prepared_spoken_section(section_payload, *, expected_display_text=None):
    required = {
        "id", "display_text", "text", "display_text_sha256", "spoken_text_sha256",
        "glossary_version", "glossary_sha256", "pronunciation_mappings", "words",
    }
    if not isinstance(section_payload, dict) or not required.issubset(section_payload):
        raise SpeechContractError("invalid_prepared_spoken_section")
    section_id = section_payload["id"]
    _identifier(section_id)
    display_text = section_payload["display_text"]
    spoken_text = section_payload["text"]
    if expected_display_text is not None and display_text != expected_display_text:
        raise SpeechContractError("prepared_display_text_mismatch")
    if (
        section_payload["display_text_sha256"] != text_sha256(display_text)
        or section_payload["spoken_text_sha256"] != text_sha256(spoken_text)
        or section_payload["glossary_version"] != PRONUNCIATION_GLOSSARY_VERSION
        or not isinstance(section_payload["glossary_sha256"], str)
        or not re.fullmatch(r"[0-9a-f]{64}", section_payload["glossary_sha256"])
    ):
        raise SpeechContractError("invalid_prepared_spoken_section")
    reconstructed = reconstruct_spoken_text(display_text, section_payload["pronunciation_mappings"])
    if reconstructed != spoken_text:
        raise SpeechContractError("pronunciation_mapping_reconstruction_mismatch")
    mapping_ids = {item["mapping_id"] for item in section_payload["pronunciation_mappings"]}
    if len(mapping_ids) != len(section_payload["pronunciation_mappings"]):
        raise SpeechContractError("duplicate_pronunciation_mapping_id")
    words = section_payload["words"]
    expected_tokens = list(re.finditer(r"\S+", spoken_text))
    if not isinstance(words, list) or not words or len(words) != len(expected_tokens):
        raise SpeechContractError("invalid_prepared_spoken_words")
    for idx, (word, match) in enumerate(zip(words, expected_tokens)):
        if (
            not isinstance(word, dict)
            or set(word) != {"word_id", "index", "text", "spoken_span", "display_span", "display_text", "mapping_id"}
            or word["word_id"] != f"{section_id}_w{idx}"
            or type(word["index"]) is not int or word["index"] != idx
            or word["text"] != match.group(0)
            or word["spoken_span"] != [match.start(), match.end()]
        ):
            raise SpeechContractError("invalid_prepared_spoken_words")
        d_span = word["display_span"]
        if (
            not isinstance(d_span, list) or len(d_span) != 2
            or any(type(v) is not int for v in d_span)
            or not (0 <= d_span[0] < d_span[1] <= len(display_text))
            or word["display_text"] != display_text[d_span[0]:d_span[1]]
        ):
            raise SpeechContractError("invalid_prepared_spoken_words")
        mid = word["mapping_id"]
        if mid is not None:
            mids = [mid] if isinstance(mid, str) else mid
            if not isinstance(mids, list) or not mids or any(m not in mapping_ids for m in mids):
                raise SpeechContractError("invalid_prepared_spoken_words")
    return section_payload


def build_prepared_tts(sections, *, prepare_fn=None, glossary=None):
    if not isinstance(sections, list) or not sections:
        raise SpeechContractError("empty_spoken_input")
    mapping_dict = COMMAND_PRONUNCIATIONS if glossary is None else glossary
    glossary_hash = pronunciation_glossary_sha256(mapping_dict)
    prepared_sections = []
    for section in sections:
        if not isinstance(section, dict) or not isinstance(section.get("id"), str) or not isinstance(section.get("text"), str):
            raise SpeechContractError("invalid_speech_section")
        display_text = section["text"]
        custom_text = prepare_fn(display_text) if prepare_fn is not None else None
        prepared_sections.append(
            prepare_spoken_section(section["id"], display_text, prepared_text=custom_text, glossary=mapping_dict)
        )
    return {
        "schema_version": 1,
        "preparation_version": PREPARATION_VERSION,
        "glossary_version": PRONUNCIATION_GLOSSARY_VERSION,
        "glossary_sha256": glossary_hash,
        "sections": prepared_sections,
    }


def _finite_nonnegative_seconds(value):
    if type(value) not in {int, float} or not math.isfinite(value) or value < 0:
        raise SpeechContractError("invalid_character_alignment_timing")
    return float(value)


def normalize_raw_character_alignment(raw_alignment, spoken_text, *, max_duration_seconds=None):
    if not isinstance(spoken_text, str) or not spoken_text.strip():
        raise SpeechContractError("empty_spoken_input")
    if not isinstance(raw_alignment, dict):
        raise SpeechContractError("invalid_raw_alignment")
    if set(raw_alignment) == {"characters", "character_start_times_seconds", "character_end_times_seconds"}:
        chars = raw_alignment["characters"]
        starts = raw_alignment["character_start_times_seconds"]
        ends = raw_alignment["character_end_times_seconds"]
        if not (isinstance(chars, list) and isinstance(starts, list) and isinstance(ends, list)):
            raise SpeechContractError("invalid_raw_alignment")
        if not (len(chars) == len(starts) == len(ends) == len(spoken_text)):
            raise SpeechContractError("alignment_text_mismatch")
    elif set(raw_alignment) == {"characters"} and isinstance(raw_alignment["characters"], list) and raw_alignment["characters"] and isinstance(raw_alignment["characters"][0], dict):
        items = raw_alignment["characters"]
        if len(items) != len(spoken_text):
            raise SpeechContractError("alignment_text_mismatch")
        chars, starts, ends = [], [], []
        for item in items:
            if not isinstance(item, dict) or set(item) != {"char", "start_seconds", "end_seconds"}:
                raise SpeechContractError("invalid_raw_alignment")
            chars.append(item["char"])
            starts.append(item["start_seconds"])
            ends.append(item["end_seconds"])
    else:
        raise SpeechContractError("invalid_raw_alignment")

    if any(not isinstance(ch, str) or len(ch) != 1 for ch in chars) or "".join(chars) != spoken_text:
        raise SpeechContractError("alignment_text_mismatch")

    norm_starts = []
    norm_ends = []
    prev_end = 0.0
    for start_raw, end_raw in zip(starts, ends):
        start = _finite_nonnegative_seconds(start_raw)
        end = _finite_nonnegative_seconds(end_raw)
        if end < start or start < prev_end:
            raise SpeechContractError("invalid_character_alignment_timing")
        norm_starts.append(round(start, 6))
        norm_ends.append(round(end, 6))
        prev_end = end

    if max_duration_seconds is not None:
        limit = _finite_nonnegative_seconds(max_duration_seconds)
        if limit <= 0 or norm_ends[-1] > limit + 1e-6:
            raise SpeechContractError("alignment_exceeds_audio_duration")

    return {
        "characters": list(chars),
        "character_start_times_seconds": norm_starts,
        "character_end_times_seconds": norm_ends,
    }


def aggregate_character_alignment(prepared_section_or_text, raw_alignment, *, section_id="section_0", max_duration_seconds=None):
    if isinstance(prepared_section_or_text, str):
        prepared = prepare_spoken_section(section_id, prepared_section_or_text)
    else:
        prepared = validate_prepared_spoken_section(deepcopy(prepared_section_or_text))
    normalized_raw = normalize_raw_character_alignment(
        raw_alignment, prepared["text"], max_duration_seconds=max_duration_seconds
    )
    starts = normalized_raw["character_start_times_seconds"]
    ends = normalized_raw["character_end_times_seconds"]
    aligned_words = []
    prev_word_end = 0.0
    for word in prepared["words"]:
        s_start, s_end = word["spoken_span"]
        word_start = starts[s_start]
        word_end = ends[s_end - 1]
        if word_end <= word_start or word_start < prev_word_end:
            raise SpeechContractError("invalid_word_alignment_timing")
        aligned_words.append({
            "word_id": word["word_id"],
            "index": word["index"],
            "text": word["text"],
            "spoken_span": list(word["spoken_span"]),
            "display_span": list(word["display_span"]),
            "display_text": word["display_text"],
            "mapping_id": deepcopy(word["mapping_id"]),
            "start_seconds": word_start,
            "end_seconds": word_end,
        })
        prev_word_end = word_end

    alignment = {
        "schema_version": ALIGNMENT_SCHEMA_VERSION,
        "section_id": prepared["id"],
        "display_text_sha256": prepared["display_text_sha256"],
        "spoken_text_sha256": prepared["spoken_text_sha256"],
        "glossary_version": prepared["glossary_version"],
        "glossary_sha256": prepared["glossary_sha256"],
        "word_count": len(aligned_words),
        "start_seconds": aligned_words[0]["start_seconds"],
        "end_seconds": aligned_words[-1]["end_seconds"],
        "words": aligned_words,
    }
    return validate_normalized_alignment(alignment, prepared, max_duration_seconds=max_duration_seconds)


def validate_normalized_alignment(alignment, prepared_section_or_text, *, section_id="section_0", max_duration_seconds=None):
    if isinstance(prepared_section_or_text, str):
        prepared = prepare_spoken_section(
            alignment.get("section_id", section_id) if isinstance(alignment, dict) else section_id,
            prepared_section_or_text,
        )
    else:
        prepared = validate_prepared_spoken_section(deepcopy(prepared_section_or_text))
    keys = {
        "schema_version", "section_id", "display_text_sha256", "spoken_text_sha256",
        "glossary_version", "glossary_sha256", "word_count", "start_seconds", "end_seconds", "words",
    }
    if (
        not isinstance(alignment, dict) or set(alignment) != keys
        or type(alignment.get("schema_version")) is not int or alignment["schema_version"] != ALIGNMENT_SCHEMA_VERSION
    ):
        raise SpeechContractError("invalid_normalized_alignment")
    if (
        alignment["section_id"] != prepared["id"]
        or alignment["display_text_sha256"] != prepared["display_text_sha256"]
        or alignment["spoken_text_sha256"] != prepared["spoken_text_sha256"]
        or alignment["glossary_version"] != prepared["glossary_version"]
        or alignment["glossary_sha256"] != prepared["glossary_sha256"]
    ):
        raise SpeechContractError("alignment_section_binding_mismatch")
    words = alignment["words"]
    if (
        not isinstance(words, list) or not words
        or type(alignment.get("word_count")) is not int
        or alignment["word_count"] != len(words)
        or len(words) != len(prepared["words"])
    ):
        raise SpeechContractError("invalid_normalized_alignment")
    prev_end = 0.0
    for actual, expected in zip(words, prepared["words"]):
        if not isinstance(actual, dict) or set(actual) != {
            "word_id", "index", "text", "spoken_span", "display_span", "display_text", "mapping_id",
            "start_seconds", "end_seconds",
        }:
            raise SpeechContractError("invalid_normalized_alignment")
        for key in ("word_id", "index", "text", "spoken_span", "display_span", "display_text", "mapping_id"):
            if actual[key] != expected[key]:
                raise SpeechContractError("alignment_word_binding_mismatch")
        start = _finite_nonnegative_seconds(actual["start_seconds"])
        end = _finite_nonnegative_seconds(actual["end_seconds"])
        if end <= start or start < prev_end:
            raise SpeechContractError("invalid_word_alignment_timing")
        prev_end = end
    if (
        round(_finite_nonnegative_seconds(alignment["start_seconds"]), 6) != round(words[0]["start_seconds"], 6)
        or round(_finite_nonnegative_seconds(alignment["end_seconds"]), 6) != round(words[-1]["end_seconds"], 6)
    ):
        raise SpeechContractError("invalid_word_alignment_timing")
    if max_duration_seconds is not None:
        limit = _finite_nonnegative_seconds(max_duration_seconds)
        if limit <= 0 or words[-1]["end_seconds"] > limit + 1e-6:
            raise SpeechContractError("alignment_exceeds_audio_duration")
    return alignment


def build_aligned_subtitle_cues(
    normalized_alignment,
    *,
    audio_start_seconds=0.0,
    max_cue_seconds=6.0,
    max_line_chars=42,
    max_lines=2,
    max_chars_per_second=None,
):
    offset = _finite_nonnegative_seconds(audio_start_seconds)
    words = normalized_alignment["words"] if isinstance(normalized_alignment, dict) else None
    if not isinstance(words, list) or not words:
        raise SpeechContractError("invalid_normalized_alignment")
    cues = []
    current_words = []

    def _wrap_words(word_items):
        lines = []
        for item in word_items:
            token = item["text"]
            if not lines:
                lines.append(token)
            elif len(lines[-1]) + 1 + len(token) <= max_line_chars:
                lines[-1] = f"{lines[-1]} {token}"
            else:
                lines.append(token)
        return lines

    def _flush(items, display_start):
        if not items:
            return
        lines = _wrap_words(items)
        text = "\n".join(lines)
        start = round(offset + display_start, 6)
        end = round(offset + items[-1]["end_seconds"], 6)
        duration = max(1e-6, end - start)
        char_count = len(text.replace("\n", " "))
        cues.append({
            "text": text,
            "start_seconds": start,
            "end_seconds": end,
            "chars_per_second": char_count / duration,
            "word_ids": [w["word_id"] for w in items],
        })

    display_start = words[0]["start_seconds"]
    for word in words:
        start = _finite_nonnegative_seconds(word["start_seconds"])
        end = _finite_nonnegative_seconds(word["end_seconds"])
        if end <= start:
            raise SpeechContractError("invalid_word_alignment_timing")
        candidate = [*current_words, word]
        lines = _wrap_words(candidate)
        duration = candidate[-1]["end_seconds"] - candidate[0]["start_seconds"]
        pause = bool(current_words) and start - current_words[-1]["end_seconds"] >= 0.18
        if current_words and (len(lines) > max_lines or duration > max_cue_seconds or pause):
            split, next_start = len(current_words), start
            if max_chars_per_second and not pause and len(lines) > max_lines:
                # Rewrap a fast run at a word that leaves enough reading time. Never
                # advance the next phrase or skip its first spoken word. The original
                # word times still drive highlighting within the visible caption.
                for cut in range(split, 1, -1):
                    following = candidate[cut]
                    count = len(" ".join(w["text"] for w in candidate[:cut]))
                    boundary = max(following["start_seconds"], display_start + count / max_chars_per_second + .001)
                    if (boundary - following["start_seconds"] <= 1 / 3
                            and end - boundary <= max_cue_seconds
                            and boundary <= following["end_seconds"] - 1 / 30
                            and boundary - display_start <= max_cue_seconds
                            and len(_wrap_words(candidate[cut:])) <= max_lines):
                        split, next_start = cut, boundary
                        break
            _flush(candidate[:split], display_start)
            current_words = candidate[split:]
            display_start = next_start
        else:
            current_words = candidate
    _flush(current_words, display_start)
    return cues


def text_sha256(text):
    if not isinstance(text, str) or not text.strip():
        raise SpeechContractError("empty_spoken_input")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def file_artifact(path):
    path = Path(path)
    if path.is_symlink() or path.parent.is_symlink():
        raise SpeechContractError("unsafe_speech_artifact")
    value = hashlib.sha256()
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode) or before.st_size <= 0:
                raise SpeechContractError("missing_or_empty_speech_artifact")
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                value.update(chunk)
            after = os.fstat(stream.fileno())
            current = path.stat()
        identity = lambda item: (item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns)
        if identity(before) != identity(after) or identity(after) != identity(current):
            raise SpeechContractError("speech_artifact_changed_during_read")
    except OSError:
        raise SpeechContractError("speech_artifact_unavailable") from None
    return {"path": str(path.resolve()), "sha256": value.hexdigest(), "size_bytes": after.st_size}


def _identifier(value, *, nullable=False):
    if value is None and nullable:
        return
    if (not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_./:-]{0,159}", value) or
            "sk-" in value.lower() or value.lower().startswith(("bearer:", "token:"))):
        raise SpeechContractError("invalid_speech_identity")


def validate_speed(speed):
    if type(speed) not in {int, float} or not math.isfinite(speed) or not .25 <= speed <= 4:
        raise SpeechContractError("invalid_speech_speed")


def edge_rate_from_speed(speed):
    validate_speed(speed)
    return f"{int(round((speed - 1) * 100)):+d}%"


def validate_speech_result(
    result,
    spoken_text,
    expected_audio_path,
    *,
    prepared_section=None,
    max_duration_seconds=None,
):
    keys = {"schema_version", "provider", "model", "voice", "settings", "identity_basis", "spoken_text_sha256",
            "audio", "timing_capability", "raw_alignment", "normalized_alignment"}
    if not isinstance(result, dict) or set(result) != keys or type(result.get("schema_version")) is not int or result["schema_version"] != 1:
        raise SpeechContractError("invalid_speech_result_schema")
    _identifier(result["provider"])
    _identifier(result["model"], nullable=True)
    _identifier(result["voice"])
    if result["identity_basis"] != IDENTITY_BASIS or result["spoken_text_sha256"] != text_sha256(spoken_text):
        raise SpeechContractError("speech_input_or_identity_binding_mismatch")
    settings = result["settings"]
    if not isinstance(settings, dict) or set(settings) not in ({"response_format", "speed"}, {"response_format", "speed", "rate"}):
        raise SpeechContractError("invalid_speech_settings")
    validate_speed(settings["speed"])
    if settings["response_format"] != "mp3":
        raise SpeechContractError("unsupported_speech_format")
    if "rate" in settings and settings["rate"] != edge_rate_from_speed(settings["speed"]):
        raise SpeechContractError("inconsistent_speech_rate")
    if result["provider"] == "edge-tts" and (result["model"] is not None or "rate" not in settings):
        raise SpeechContractError("edge_model_is_unreported")
    if result["provider"] == "openai" and (result["model"] is None or "rate" in settings):
        raise SpeechContractError("invalid_openai_speech_settings")
    if result["provider"] == "kokoro" and (result["model"] is None or "rate" in settings):
        raise SpeechContractError("invalid_kokoro_speech_settings")
    if result["provider"] in {"openai", "edge-tts", "kokoro"}:
        if result["timing_capability"] != "none" or result["raw_alignment"] is not None or result["normalized_alignment"] is not None:
            raise SpeechContractError("alignment_not_collected_by_mp3_adapter")
    elif result["timing_capability"] == "none":
        if result["raw_alignment"] is not None or result["normalized_alignment"] is not None:
            raise SpeechContractError("unexpected_speech_alignment")
    elif result["timing_capability"] == "character_aligned":
        if result["raw_alignment"] is None or result["normalized_alignment"] is None:
            raise SpeechContractError("missing_character_alignment")
        expected_raw = normalize_raw_character_alignment(
            result["raw_alignment"], spoken_text, max_duration_seconds=max_duration_seconds
        )
        section_id = (
            result["normalized_alignment"].get("section_id", "section_0")
            if isinstance(result["normalized_alignment"], dict)
            else "section_0"
        )
        section_ref = prepared_section if prepared_section is not None else spoken_text
        expected_norm = aggregate_character_alignment(
            section_ref, expected_raw, section_id=section_id, max_duration_seconds=max_duration_seconds
        )
        if result["raw_alignment"] != expected_raw or result["normalized_alignment"] != expected_norm:
            raise SpeechContractError("speech_alignment_binding_mismatch")
    else:
        raise SpeechContractError("invalid_timing_capability")
    expected = {**file_artifact(expected_audio_path), "format": "mp3", "stage": "provider_output"}
    if result["audio"] != expected:
        raise SpeechContractError("speech_audio_binding_mismatch")
    return result


def speech_result(
    spoken_text,
    audio_path,
    *,
    provider,
    model,
    voice,
    settings,
    timing_capability="none",
    raw_alignment=None,
    prepared_section=None,
    section_id="section_0",
    max_duration_seconds=None,
):
    normalized_raw = None
    normalized_alignment = None
    if timing_capability == "character_aligned" and provider not in {"openai", "edge-tts", "kokoro"}:
        normalized_raw = normalize_raw_character_alignment(
            raw_alignment, spoken_text, max_duration_seconds=max_duration_seconds
        )
        section_ref = prepared_section if prepared_section is not None else spoken_text
        normalized_alignment = aggregate_character_alignment(
            section_ref, normalized_raw, section_id=section_id, max_duration_seconds=max_duration_seconds
        )
    elif raw_alignment is not None:
        normalized_raw = deepcopy(raw_alignment)
    result = {"schema_version": SPEECH_SCHEMA_VERSION, "provider": provider, "model": model, "voice": voice,
              "settings": deepcopy(settings), "identity_basis": IDENTITY_BASIS,
              "spoken_text_sha256": text_sha256(spoken_text),
              "audio": {**file_artifact(audio_path), "format": "mp3", "stage": "provider_output"},
              "timing_capability": timing_capability, "raw_alignment": normalized_raw,
              "normalized_alignment": normalized_alignment}
    return validate_speech_result(
        result,
        spoken_text,
        audio_path,
        prepared_section=prepared_section,
        max_duration_seconds=max_duration_seconds,
    )


def speech_identity(result):
    # Section pacing is recorded in settings but intentionally varies per scene.
    return result["provider"], result["model"], result["voice"]


def _relative_artifact(artifact, job_dir):
    result = deepcopy(artifact)
    try:
        result["path"] = Path(artifact["path"]).resolve().relative_to(Path(job_dir).resolve()).as_posix()
    except ValueError:
        raise SpeechContractError("speech_artifact_outside_job") from None
    return result


def archive_provider_speech(result, spoken_text, source_path, raw_path):
    validate_speech_result(result, spoken_text, source_path)
    source_path, raw_path = Path(source_path), Path(raw_path)
    if raw_path.is_symlink() or raw_path.parent.is_symlink():
        raise SpeechContractError("unsafe_speech_artifact")
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    if raw_path.is_symlink() or raw_path.parent.is_symlink():
        raise SpeechContractError("unsafe_speech_artifact")
    try:
        with os.fdopen(os.open(source_path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as src:
            fd = os.open(raw_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "wb") as dst:
                for chunk in iter(lambda: src.read(1024 * 1024), b""):
                    dst.write(chunk)
                dst.flush()
                os.fsync(dst.fileno())
    except OSError:
        raise SpeechContractError("speech_artifact_unavailable") from None
    archived = deepcopy(result)
    archived["audio"] = {**file_artifact(raw_path), "format": "mp3", "stage": "provider_output"}
    if archived["audio"]["sha256"] != result["audio"]["sha256"] or archived["audio"]["size_bytes"] != result["audio"]["size_bytes"]:
        raise SpeechContractError("speech_artifact_changed_during_read")
    return validate_speech_result(archived, spoken_text, raw_path)


def speech_receipt(
    result,
    spoken_text,
    job_dir,
    *,
    processed_path=None,
    processing_filter=None,
    normalization_outcome=None,
    timing_transform=None,
    decode_status="not_run",
    alignment_status="not_run",
):
    validate_speech_result(result, spoken_text, result["audio"]["path"])
    if normalization_outcome not in {"applied_unmeasured", "applied_measured", "failed", "identity", "unknown"}:
        raise SpeechContractError("incomplete_speech_processing")
    if decode_status not in {"not_run", "pass"} or alignment_status not in {"not_run", "pass"}:
        raise SpeechContractError("unqualified_speech_verification")
    saved = deepcopy(result)
    saved["audio"] = _relative_artifact(saved["audio"], job_dir)
    processed = _relative_artifact(file_artifact(processed_path), job_dir) if processed_path is not None else None
    return {
        "schema_version": 1,
        "speech": saved,
        "processed_audio": processed,
        "processing": {
            "requested_filter": processing_filter,
            "normalization_outcome": normalization_outcome,
            "timing_transform": deepcopy(timing_transform),
        },
        "verification": {
            "byte_binding": "pass",
            "decode": decode_status,
            "speech_fidelity": "not_run",
            "alignment": alignment_status,
        },
    }


def inspect_speech_receipt(
    job_dir,
    section_index,
    spoken_text,
    processing_filter,
    *,
    expected_speed=None,
    expected_identity=None,
):
    """Inspect per-section byte provenance, settings, and decode status."""
    root = Path(job_dir)
    path = root / "audio" / f"section_{section_index}.speech.json"
    unknown = {"provenance_status": "legacy_untracked", "receipt_path": None, "provider": None,
               "model": None, "voice": None, "timing_capability": "unknown"}
    if not path.is_symlink() and not path.exists():
        return unknown
    try:
        if root.is_symlink() or (root / "audio").is_symlink() or (root / "audio/raw").is_symlink():
            raise SpeechContractError("unsafe_speech_artifact")
        if path.stat().st_size > MAX_RECEIPT_BYTES:
            raise SpeechContractError("speech_receipt_too_large")
        record = read_json(path)
        if (type(record.get("schema_version")) is not int or record["schema_version"] != 1 or
                set(record) != {"schema_version", "speech", "processed_audio", "processing", "verification"}):
            raise SpeechContractError("invalid_speech_receipt")
        raw_path = root / "audio/raw" / f"section_{section_index}.mp3"
        processed_path = root / "audio" / f"section_{section_index}.mp3"
        saved = deepcopy(record["speech"])
        if saved["audio"]["path"] != raw_path.relative_to(root).as_posix():
            raise SpeechContractError("unexpected_provider_audio_path")
        saved["audio"]["path"] = str(raw_path.resolve())
        validate_speech_result(saved, spoken_text, raw_path)
        processed_artifact = _relative_artifact(file_artifact(processed_path), root)
        if record["processed_audio"] != processed_artifact:
            raise SpeechContractError("processed_speech_binding_mismatch")
        processing = record["processing"]
        if (
            not isinstance(processing, dict)
            or set(processing) != {"requested_filter", "normalization_outcome", "timing_transform"}
            or processing.get("requested_filter") != processing_filter
        ):
            raise SpeechContractError("unknown_speech_transform")
        if processing["normalization_outcome"] not in {"applied_unmeasured", "applied_measured", "failed", "identity", "unknown"}:
            raise SpeechContractError("incomplete_speech_processing")
        tx = processing.get("timing_transform")
        if tx is not None and (not isinstance(tx, dict) or tx.get("inferred_from_filter") is not False):
            raise SpeechContractError("unknown_speech_transform")
        ver = record["verification"]
        if (
            not isinstance(ver, dict)
            or set(ver) != {"byte_binding", "decode", "speech_fidelity", "alignment"}
            or ver.get("byte_binding") != "pass"
            or ver.get("decode") not in {"not_run", "pass"}
            or ver.get("speech_fidelity") != "not_run"
            or ver.get("alignment") not in {"not_run", "pass"}
        ):
            raise SpeechContractError("unqualified_speech_verification")
        settings_match = "not_checked"
        if expected_speed is not None:
            validate_speed(expected_speed)
            actual_speed = float(saved["settings"].get("speed", -1.0))
            if abs(actual_speed - float(expected_speed)) > 1e-6:
                raise SpeechContractError("speech_speed_setting_mismatch")
            if saved["provider"] == "edge-tts" and saved["settings"].get("rate") != edge_rate_from_speed(expected_speed):
                raise SpeechContractError("speech_rate_setting_mismatch")
            settings_match = "match"
        if expected_identity is not None:
            if (saved["provider"], saved["model"], saved["voice"]) != tuple(expected_identity):
                raise SpeechContractError("speech_identity_setting_mismatch")
            settings_match = "match"
        return {
            "provenance_status": "byte_bound",
            "receipt_path": path.relative_to(root).as_posix(),
            "receipt_sha256": file_artifact(path)["sha256"],
            "raw_audio_sha256": saved["audio"]["sha256"],
            "processed_audio_sha256": processed_artifact["sha256"],
            "provider": saved["provider"],
            "model": saved["model"],
            "voice": saved["voice"],
            "settings": deepcopy(saved["settings"]),
            "timing_capability": saved["timing_capability"],
            "normalized_alignment": deepcopy(saved.get("normalized_alignment")),
            "normalization_outcome": processing["normalization_outcome"],
            "timing_transform": deepcopy(tx),
            "decode_status": ver["decode"],
            "alignment_status": ver["alignment"],
            "current_settings_match": settings_match,
        }
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError, RecursionError):
        return {**unknown, "provenance_status": "invalid_or_stale", "receipt_path": path.relative_to(root).as_posix()}


def summarize_speech_provenance(
    job_dir,
    prepared_sections,
    processing_filter,
    *,
    audio_cached=False,
    expected_speeds=None,
    expected_identity=None,
):
    """Aggregate section receipts; restore cached identity only when all are valid and consistent."""
    if not isinstance(prepared_sections, list) or not prepared_sections:
        raise SpeechContractError("empty_spoken_input")
    sections = []
    for index, section in enumerate(prepared_sections):
        if not isinstance(section, dict) or not isinstance(section.get("id"), str) or not section["id"].strip():
            raise SpeechContractError("invalid_speech_section")
        text = section.get("text")
        exp_speed = (
            expected_speeds[index]
            if isinstance(expected_speeds, list) and index < len(expected_speeds)
            else None
        )
        entry = inspect_speech_receipt(
            job_dir,
            index,
            text,
            processing_filter,
            expected_speed=exp_speed,
            expected_identity=expected_identity,
        )
        sections.append({"section_index": index, "id": section["id"],
                         "spoken_text_sha256": text_sha256(text), **entry})
    statuses = [item["provenance_status"] for item in sections]
    identities = {(item["provider"], item["model"], item["voice"]) for item in sections if item["provenance_status"] == "byte_bound"}
    if all(status == "byte_bound" for status in statuses) and len(identities) == 1:
        provider, model, voice = next(iter(identities))
        provenance_status = "byte_bound"
        voice_consistent = True
        timing_capability = sections[0]["timing_capability"]
        byte_binding = "pass"
        all_decoded = all(item.get("decode_status") == "pass" for item in sections)
        decode_status = "pass" if all_decoded else "not_run"
        alignment_status = (
            "pass"
            if timing_capability == "character_aligned" and all(item.get("alignment_status") == "pass" for item in sections)
            else "not_run"
        )
        cache_reuse_qualified = bool(all_decoded and voice_consistent is True)
    elif all(status == "legacy_untracked" for status in statuses):
        provider = model = voice = voice_consistent = None
        provenance_status = "legacy_untracked"
        timing_capability = "unknown"
        byte_binding = "unknown"
        decode_status = "not_run"
        alignment_status = "not_run"
        cache_reuse_qualified = False
    else:
        provider = model = voice = None
        voice_consistent = False if all(status == "byte_bound" for status in statuses) and len(identities) > 1 else None
        provenance_status = "invalid_or_stale"
        timing_capability = "unknown"
        byte_binding = "fail"
        decode_status = "not_run"
        alignment_status = "not_run"
        cache_reuse_qualified = False
    return {
        "schema_version": 1,
        "identity_basis": IDENTITY_BASIS,
        "audio_cached": bool(audio_cached),
        "provenance_status": provenance_status,
        "provider": provider,
        "model": model,
        "voice": voice,
        "voice_consistent": voice_consistent,
        "timing_capability": timing_capability,
        "processing_filter": processing_filter,
        "verification": {
            "byte_binding": byte_binding,
            "decode": decode_status,
            "speech_fidelity": "not_run",
            "alignment": alignment_status,
            "cache_reuse_qualified": cache_reuse_qualified,
            "upload_qualified": False,
        },
        "sections": sections,
    }
