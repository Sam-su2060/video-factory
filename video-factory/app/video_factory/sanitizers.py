"""Pure stdlib narration, command, diagram, and panel payload sanitizers."""

import math
import re
from typing import Any, Optional

from .constants import (
    MAX_KEY_POINT_CHARS,
    NODE_KIND_SHAPES,
    SECTION_MAX_TRAILING_SILENCE_SECONDS,
)
from .seo import _unique_preserve_order
from .stages.beats import is_placeholder_diagram_label
from .stages.thumbnail import clean_trailing_connectors
from .stages.verifier import complete_metaphor, infer_stat_contrast_tone


def normalize_key_points(value: Any) -> list[str]:
    """Coerce key_points into a clean list, tolerating an n8n string field.

    Accepts a list, or a single string separated by newlines, semicolons, or commas
    (bullet markers stripped). Trims, dedupes order-preserving, caps at 8 items.
    """
    items: list[str] = []
    if isinstance(value, (list, tuple)):
        items = [str(v) for v in value]
    elif isinstance(value, str):
        items = re.split(r"[\n;,]+", value)
    elif value is not None:
        items = [str(value)]
    cleaned = [re.sub(r"^[\s\-*••]+", "", s).strip()[:MAX_KEY_POINT_CHARS] for s in items]
    return _unique_preserve_order([s for s in cleaned if s])[:8]


_FILLER_OPENERS_RE = re.compile(
    r"^(?:Exactly|Absolutely|Sure|Alright|Well|Great|Right|So|Now|Next|Then|Finally|Furthermore|Moreover|Ultimately|OK|Okay|Indeed|Certainly|Of course|Definitely)"
    r"\b[,\.!\s]*",  # Whole words only: "Some" must not lose its "So".
    re.IGNORECASE,
)

_SPACED_CAPS_RE = re.compile(
    r"\b([A-Z])(?:\s([A-Z])){1,7}\b",
)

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


def _rejoin_spaced_acronyms(text: str) -> str:
    """Rejoin space-separated capital letters (H T T P -> HTTP)."""
    def _rejoin_match(m: re.Match) -> str:
        return m.group(0).replace(" ", "")
    return _SPACED_CAPS_RE.sub(_rejoin_match, text)


def _sanitize_tts_text(text: str) -> str:
    """Post-process LLM narration text to remove filler openers and fix phoneticizations."""
    if not text:
        return text

    # Strip filler word openers (Exactly, Absolutely, Sure, ...)
    text = _FILLER_OPENERS_RE.sub("", text).strip()
    # Capitalize the first letter after stripping
    if text and text[0].islower():
        text = text[0].upper() + text[1:]

    # Rejoin space-separated capital letters (H T T P -> HTTP, T L S -> TLS)
    text = _rejoin_spaced_acronyms(text)

    # Fix common phoneticizations that the LLM may still produce
    text = re.sub(r"\bsoo\s+doo\b", "sudo", text, flags=re.IGNORECASE)
    text = re.sub(r"\bw\s+get\b", "wget", text, flags=re.IGNORECASE)
    text = re.sub(r"\bch\s+mod\b", "chmod", text, flags=re.IGNORECASE)
    text = re.sub(r"\bslash\s+etsy\b", "/etc", text, flags=re.IGNORECASE)
    text = re.sub(r"\bslash\s+etc\b", "/etc", text, flags=re.IGNORECASE)

    return text


def _describe_inline_shell_command(command: str) -> Optional[str]:
    command = " ".join(command.strip().split())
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


def _summarize_inline_shell_commands_for_tts(text: str) -> str:
    """Replace backtick shell commands with spoken summaries while preserving visual text elsewhere."""
    def _replace_action(m: re.Match) -> str:
        label = _describe_inline_shell_command(m.group(2))
        if not label:
            return m.group(0)
        return f"{m.group(1)} the {label}"

    def _replace_command_noun(m: re.Match) -> str:
        label = _describe_inline_shell_command(m.group(2))
        if not label:
            return m.group(0)
        return f"{m.group(1)} {label}"

    def _replace_remaining(m: re.Match) -> str:
        label = _describe_inline_shell_command(m.group(1))
        return f"the {label}" if label else m.group(0)

    text = re.sub(r"\b([Rr]unning|[Uu]sing|[Ee]xecuting) the command\s+`([^`]+)`", _replace_action, text)
    text = re.sub(r"\b([Tt]he) command\s+`([^`]+)`", _replace_command_noun, text)
    return re.sub(r"`([^`]+)`", _replace_remaining, text)


def _summarize_quoted_shell_commands_for_tts(text: str) -> str:
    quoted_command_pattern = r"(?P<quote>[`'\"])(?P<command>(?:[$#>]\s*)?(?:kubectl|journalctl|systemctl|curl)\b[^`'\"]{0,160})(?P=quote)"

    def _replace_action(m: re.Match) -> str:
        label = _describe_inline_shell_command(m.group("command"))
        if not label:
            return m.group(0)
        return f"{m.group('verb')} the {label}"

    def _replace_command_noun(m: re.Match) -> str:
        label = _describe_inline_shell_command(m.group("command"))
        if not label:
            return m.group(0)
        return f"{m.group('article')} {label}"

    def _replace(m: re.Match) -> str:
        label = _describe_inline_shell_command(m.group("command"))
        return f"the {label}" if label else m.group(0)

    text = re.sub(
        rf"\b(?P<verb>[Rr]unning|[Uu]sing|[Ee]xecuting) the command\s+{quoted_command_pattern}",
        _replace_action,
        text,
    )
    text = re.sub(
        rf"\b(?P<article>[Tt]he) command\s+{quoted_command_pattern}",
        _replace_command_noun,
        text,
    )
    return re.sub(
        quoted_command_pattern,
        _replace,
        text,
        flags=re.IGNORECASE,
    )


def _summarize_plain_shell_commands_for_tts(text: str) -> str:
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


def _prepare_tts_text(text: str) -> str:
    """Convert CLI spellings to speech-friendly forms without changing visual text."""
    text = _sanitize_tts_text(text)
    text = _summarize_inline_shell_commands_for_tts(text)
    text = _summarize_quoted_shell_commands_for_tts(text)
    text = _summarize_plain_shell_commands_for_tts(text)

    def _replace_command(m: re.Match) -> str:
        token = m.group(0)
        replacement = COMMAND_PRONUNCIATIONS.get(token.lower())
        if replacement:
            return replacement
        if token.lower().endswith("ctl") and len(token) > 3:
            return f"{token[:-3]} control"
        return token

    command_pattern = r"\b(?:" + "|".join(re.escape(cmd) for cmd in COMMAND_PRONUNCIATIONS) + r"|[A-Za-z][A-Za-z0-9_-]*ctl)\b"
    return re.sub(command_pattern, _replace_command, text, flags=re.IGNORECASE)


def composition_section_duration(section: dict[str, Any], measured_duration: float) -> float:
    requested_duration = section.get("duration_seconds", measured_duration)
    try:
        requested_duration = float(requested_duration)
    except Exception:
        requested_duration = measured_duration
    if measured_duration <= 0:
        return max(3.0, min(120.0, requested_duration))
    # The requested duration acts as a visual floor, but only up to a short
    # trailing pause; stretching further leaves dead air between sections.
    silence_cap = measured_duration + SECTION_MAX_TRAILING_SILENCE_SECONDS
    return max(3.0, min(120.0, max(measured_duration, min(requested_duration, silence_cap))))


def _sanitize_label_text(text: str) -> str:
    """Clean up diagram labels: rejoin spaced acronyms and fix phoneticizations."""
    if not text:
        return text
    text = _rejoin_spaced_acronyms(text)
    text = re.sub(r"\bsoo\s+doo\b", "sudo", text, flags=re.IGNORECASE)
    text = re.sub(r"\bw\s+get\b", "wget", text, flags=re.IGNORECASE)
    text = re.sub(r"\bch\s+mod\b", "chmod", text, flags=re.IGNORECASE)
    return text


def _sanitize_command_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    cleaned: list[str] = []
    for item in value:
        text = _normalize_command(str(item).strip())
        if text:
            cleaned.append(text)
        if len(cleaned) >= 6:
            break
    return cleaned


def _normalize_command(command: str) -> str:
    value = _normalize_command_text(command)
    if not value:
        return ""

    lower = value.lower()
    if lower in {"obsidian sync", "markdown readme.md"}:
        return ""
    if re.search(r"\bgit\s+clone\s+github-copilot\b", value, flags=re.IGNORECASE):
        return ""
    if re.search(r"\bollama\s+run\s+\S+\s+--input\b", value, flags=re.IGNORECASE):
        return ""

    value = value.replace("$HOME/.cfg/--work-tree", "$HOME/.cfg --work-tree")
    value = re.sub(r"\bgit\s+add\.$", "git add .", value, flags=re.IGNORECASE)
    if re.match(r"^rg\s+", value) and value.endswith("."):
        value = value[:-1].rstrip()
    value = re.sub(r"\b(feat|fix|docs|chore|refactor|test|perf):(?=\S)", r"\1: ", value)
    return value


def _normalize_command_text(command: str) -> str:
    value = " ".join(command.strip().split())
    if not value:
        return ""

    value = re.sub(r"\bsoo\s+doo\b", "sudo", value, flags=re.IGNORECASE)
    value = re.sub(r"\bw\s+get\b", "wget", value, flags=re.IGNORECASE)
    value = re.sub(r"\bch\s+mod\b", "chmod", value, flags=re.IGNORECASE)
    value = re.sub(r"\bexclamation\s+mark\b", "bang", value, flags=re.IGNORECASE)

    tools = {
        "kubectl",
        "docker",
        "podman",
        "git",
        "npm",
        "pnpm",
        "yarn",
        "python",
        "pip",
        "pip3",
        "psql",
        "mysql",
        "sqlite3",
        "curl",
        "terraform",
        "ansible",
        "aws",
        "gcloud",
        "az",
        "make",
        "go",
        "cargo",
        "mvn",
        "gradle",
        "node",
        "deno",
        "helm",
    }
    stop_words = {
        "to",
        "and",
        "or",
        "with",
        "for",
        "from",
        "into",
        "on",
        "in",
        "the",
        "a",
        "an",
        "then",
        "while",
    }

    tokens = value.split()
    out: list[str] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        low = tok.lower()

        if low in {"dash", "minus"}:
            long_opt = False
            if i + 1 < len(tokens) and tokens[i + 1].lower() in {"dash", "minus"}:
                long_opt = True
                i += 1
            i += 1

            opt_parts: list[str] = []
            while i < len(tokens):
                nxt = tokens[i].strip().strip(",.;:!?")
                nl = nxt.lower()
                if not nxt:
                    i += 1
                    continue
                if nl in stop_words or nl in {"dash", "minus", "slash", "bang", "dot", "colon", "equals", "underscore"}:
                    break
                if nl in tools and opt_parts:
                    break

                cleaned = re.sub(r"[^A-Za-z0-9_-]", "", nxt)
                if not cleaned:
                    break

                if len(cleaned) == 1 and cleaned.isalnum():
                    opt_parts.append(cleaned.lower())
                    i += 1
                    continue

                if not opt_parts:
                    opt_parts.append(cleaned)
                    i += 1
                break

            prefix = "--" if long_opt else "-"
            out.append(prefix + ("".join(opt_parts) if opt_parts else ""))
            continue

        if low == "slash":
            out.append("/")
            i += 1
            continue
        if low in {"bang", "exclamation"}:
            out.append("!")
            i += 1
            continue
        if low == "dot":
            out.append(".")
            i += 1
            continue
        if low == "colon":
            out.append(":")
            i += 1
            continue
        if low in {"equals", "equal"}:
            out.append("=")
            i += 1
            continue
        if low == "underscore":
            out.append("_")
            i += 1
            continue

        out.append(tok)
        i += 1

    result = " ".join(out)
    # Collapse accidental spaces around colons only in URLs, spoken "colon" tokens, or explicit host:port
    # (never strip the space after error prefixes like "APIError: 400" or "Process terminated: exit code 1").
    result = re.sub(r"(?i)\b(https?|ftp|ssh|file)\s*:\s*//", r"\1://", result)
    result = re.sub(r"\s+:\s*", ":", result)
    result = re.sub(
        r"\b(localhost|\d{1,3}(?:\.\d{1,3}){3}|[a-z0-9-]+(?:\.[a-z0-9-]+)+):\s*(\d{2,5})(?=$|\s|/)",
        r"\1:\2",
        result,
    )
    result = re.sub(r"\s*=\s*", "=", result)
    # Collapse spaces around dots only between alphanumeric tokens (e.g. "foo . bar" -> "foo.bar"),
    # NEVER gluing a preceding flag to a relative path like "--parse-dir ./media_tools" or "git add .".
    result = re.sub(r"(?<=[A-Za-z0-9])\s*\.\s*(?=[A-Za-z0-9])", ".", result)
    result = re.sub(r"/\s+([A-Za-z0-9._-])", r"/\1", result)
    prev = None
    while prev != result:
        prev = result
        result = re.sub(r"/([A-Za-z0-9._-]+)\s*/\s*([A-Za-z0-9._-]+)", r"/\1/\2", result)
    result = result.replace("/ /", "//")
    result = re.sub(r"\s{2,}", " ", result).strip()
    return result


def _extract_inline_commands(text: str) -> list[str]:
    tools = {
        "kubectl",
        "docker",
        "podman",
        "git",
        "npm",
        "pnpm",
        "yarn",
        "python",
        "pip",
        "pip3",
        "psql",
        "mysql",
        "sqlite3",
        "curl",
        "terraform",
        "ansible",
        "aws",
        "gcloud",
        "az",
        "make",
        "go",
        "cargo",
        "mvn",
        "gradle",
        "node",
        "deno",
        "helm",
    }
    stop_words = {
        "to",
        "and",
        "or",
        "with",
        "for",
        "from",
        "into",
        "on",
        "in",
        "the",
        "a",
        "an",
        "then",
        "while",
    }

    def _normalize_candidate(candidate: str) -> str:
        parts = candidate.strip().split()
        if len(parts) < 2:
            return ""
        out = [parts[0]]
        for token in parts[1:]:
            t = token.strip().strip(",.;:!?")
            low = t.lower()
            if not t:
                continue
            if low in stop_words:
                break
            if low in tools and len(out) > 1:
                break
            out.append(t)
            if len(out) >= 6:
                break
        return " ".join(out) if len(out) >= 2 else ""

    pattern = re.compile(
        r"\b(kubectl|docker|podman|git|npm|pnpm|yarn|python|pip|pip3|psql|mysql|sqlite3|curl|terraform|ansible|aws|gcloud|az|make|go|cargo|mvn|gradle|node|deno|helm)\b(?:\s+[a-zA-Z0-9_./:=@%+\-]+){1,7}",
        re.IGNORECASE,
    )
    normalized = text.replace('"', " ").replace("'", " ")
    out: list[str] = []
    seen: set[str] = set()
    for m in pattern.finditer(normalized):
        cmd = _normalize_candidate(m.group(0))
        cmd = _normalize_command_text(cmd)
        if cmd and cmd not in seen:
            seen.add(cmd)
            out.append(cmd)
        if len(out) >= 6:
            break
    return out


def _sanitize_diagram_nodes(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    cleaned: list[dict[str, str]] = []
    for idx, node in enumerate(value):
        if not isinstance(node, dict):
            continue
        node_id = str(node.get("id", f"n{idx+1}")).strip() or f"n{idx+1}"
        label = _sanitize_label_text(str(node.get("label", "")).strip())
        tone = str(node.get("tone", "")).strip().lower()
        kind = str(node.get("kind", "")).strip().lower()
        if not label or is_placeholder_diagram_label(label):
            continue
        data: dict[str, str] = {"id": node_id, "label": label}
        if tone in {"control", "infra", "workload"}:
            data["tone"] = tone
        elif kind in NODE_KIND_SHAPES:
            if kind in {"database", "storage", "cache"}:
                data["tone"] = "workload"
            elif kind in {"gateway", "decision", "control", "monitor", "security", "user", "client", "actor", "team"}:
                data["tone"] = "control"
            else:
                data["tone"] = "infra"
        if kind in NODE_KIND_SHAPES:
            data["kind"] = kind
        cleaned.append(data)
        if len(cleaned) >= 5:
            break
    return cleaned


def _sanitize_diagram_edges(value: Any, valid_node_ids: set[str]) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    cleaned: list[dict[str, str]] = []
    for edge in value:
        if not isinstance(edge, dict):
            continue
        src = str(edge.get("from", "")).strip()
        dst = str(edge.get("to", "")).strip()
        label = _sanitize_label_text(str(edge.get("label", "")).strip())
        if not src or not dst:
            continue
        if valid_node_ids and (src not in valid_node_ids or dst not in valid_node_ids):
            continue
        data: dict[str, str] = {"from": src, "to": dst}
        if label:
            data["label"] = label
        cleaned.append(data)
        if len(cleaned) >= 8:
            break
    return cleaned


# "This hypothetical" names no idea; the narration already discloses the example.
_BARE_DISCLOSURE_RE = re.compile(r"(?:(?:this|the|a|our)\s+)?hypothetical[.!]?", re.IGNORECASE)


def _sanitize_key_points(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    cleaned: list[str] = []
    for item in value:
        text = str(item).strip()
        if not text or _BARE_DISCLOSURE_RE.fullmatch(text):
            continue
        cleaned.append(text[:48])
        if len(cleaned) >= 4:
            break
    return cleaned


def _sanitize_table_headers(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    headers: list[str] = []
    for item in value:
        text = str(item).strip()
        if text:
            headers.append(text[:28])
        if len(headers) >= 4:
            break
    return headers


def _clean_table_cell(raw: Any, column_count: int) -> str:
    """Truncate table cells on word boundaries per column width and drop unclosed parentheticals."""
    text = " ".join(str(raw or "").split()).strip()
    if not text:
        return ""
    max_chars = 56 if column_count <= 2 else (40 if column_count == 3 else 30)
    shortened = False
    if len(text) > max_chars:
        text = _truncate_on_word_boundary(text, max_chars)
        shortened = True
    if text.count("(") > text.count(")"):
        text = re.sub(r"\s*\([^)]*$", "", text).rstrip(" ,;:-").strip()
        shortened = True
    if shortened:
        text = clean_trailing_connectors(text) or text
    return text[:max_chars].strip()


def _sanitize_table_rows(value: Any, column_count: int) -> list[list[str]]:
    if not isinstance(value, list) or column_count <= 0:
        return []
    rows: list[list[str]] = []
    for raw_row in value:
        if not isinstance(raw_row, list):
            continue
        row = [_clean_table_cell(cell, column_count) for cell in raw_row[:column_count]]
        if len(row) < column_count:
            row.extend([""] * (column_count - len(row)))
        if any(cell for cell in row):
            rows.append(row)
        if len(rows) >= 5:
            break
    return rows


def _sanitize_comparison_items(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    items: list[dict[str, str]] = []
    for raw_item in value:
        if not isinstance(raw_item, dict):
            continue
        label = _truncate_on_word_boundary(str(raw_item.get("label", "")).strip(), 28)
        item_value = _truncate_on_word_boundary(str(raw_item.get("value", "")).strip(), 36)
        detail = _truncate_on_word_boundary(str(raw_item.get("detail", "")).strip(), 80)
        if label and (item_value or detail):
            items.append({"label": label, "value": item_value, "detail": detail})
        if len(items) >= 4:
            break
    return items


def _sanitize_benchmark_chart(value: Any) -> Optional[dict[str, Any]]:
    if not isinstance(value, dict):
        return None
    raw_items = value.get("items")
    if not isinstance(raw_items, list):
        return None
    items: list[dict[str, Any]] = []
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        label = str(raw.get("label", "")).strip()[:40]
        raw_val = raw.get("value")
        try:
            num_val = float(raw_val)
        except (TypeError, ValueError):
            continue
        if not label or not math.isfinite(num_val) or num_val < 0:
            continue
        entry: dict[str, Any] = {"label": label, "value": num_val}
        if raw.get("display_value") is not None and str(raw.get("display_value")).strip():
            entry["display_value"] = str(raw["display_value"]).strip()[:24]
        # A note too long for its space is left out: half a sentence can say the opposite.
        tag = " ".join(str(raw.get("tag") or "").split())
        if 0 < len(tag) <= 36:
            entry["tag"] = tag
        if raw.get("delta") is not None and str(raw.get("delta")).strip():
            entry["delta"] = str(raw["delta"]).strip()[:18]
        if raw.get("highlight") is True:
            entry["highlight"] = True
        items.append(entry)
        if len(items) >= 6:
            break
    if len(items) < 2:
        return None
    title = str(value.get("title", "")).strip()[:80] or "Benchmark Comparison"
    orientation = "vertical" if str(value.get("orientation", "")).strip().lower() == "vertical" else "horizontal"
    chart: dict[str, Any] = {"title": title, "orientation": orientation, "items": items}
    if value.get("subtitle") and str(value["subtitle"]).strip():
        chart["subtitle"] = str(value["subtitle"]).strip()[:90]
    if value.get("unit") and str(value["unit"]).strip():
        chart["unit"] = str(value["unit"]).strip()[:24]
    return chart


def _sanitize_leaderboard_items(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    items: list[dict[str, Any]] = []
    for idx, raw in enumerate(value, start=1):
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("name", "")).strip()[:40]
        score = str(raw.get("score", "")).strip()[:24]
        if not name or not score:
            continue
        raw_rank = raw.get("rank", idx)
        try:
            rank = int(raw_rank)
        except (TypeError, ValueError):
            rank = idx
        rank = max(1, min(99, rank))
        entry: dict[str, Any] = {"rank": rank, "name": name, "score": score}
        tag = " ".join(str(raw.get("tag") or "").split())
        if 0 < len(tag) <= 32:
            entry["tag"] = tag
        if raw.get("highlight") is True:
            entry["highlight"] = True
        items.append(entry)
        if len(items) >= 6:
            break
    return items if len(items) >= 2 else []


def _sanitize_metric_cards(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    items: list[dict[str, str]] = []
    for raw in value:
        if not isinstance(raw, dict):
            continue
        label = str(raw.get("label", "")).strip()[:36]
        val = str(raw.get("value", "")).strip()[:28]
        if not label or not val:
            continue
        entry: dict[str, str] = {"label": label, "value": val}
        if raw.get("sublabel") and str(raw["sublabel"]).strip():
            entry["sublabel"] = str(raw["sublabel"]).strip()[:64]
        if raw.get("badge") and str(raw["badge"]).strip():
            entry["badge"] = str(raw["badge"]).strip()[:28]
        tone = str(raw.get("tone", "")).strip().lower()
        if tone in {"hero", "risk", "accent", "neutral"}:
            entry["tone"] = tone
        items.append(entry)
        if len(items) >= 4:
            break
    return items if len(items) >= 2 else []


def _sanitize_editorial_clipping(value: Any) -> Optional[dict[str, str]]:
    if not isinstance(value, dict):
        return None
    excerpt = " ".join(str(value.get("excerpt", "")).split()).strip()[:300]
    source_label = " ".join(str(value.get("source_label", "")).split()).strip()[:74]
    if not excerpt or not source_label:
        return None
    clipping: dict[str, str] = {"excerpt": excerpt, "source_label": source_label}
    if value.get("headline") and str(value["headline"]).strip():
        clipping["headline"] = str(value["headline"]).strip()[:96]
    if value.get("highlight_phrase") and str(value["highlight_phrase"]).strip():
        clipping["highlight_phrase"] = str(value["highlight_phrase"]).strip()[:140]
    tone = str(value.get("highlight_tone", "")).strip().lower()
    if tone in {"blue", "crimson", "amber"}:
        clipping["highlight_tone"] = tone
    if value.get("published_label") and str(value["published_label"]).strip():
        clipping["published_label"] = str(value["published_label"]).strip()[:36]
    return clipping


def _sanitize_code_callouts(value: Any, max_lines: int) -> list[dict[str, Any]]:
    if not isinstance(value, list) or max_lines < 1:
        return []
    callouts: list[dict[str, Any]] = []
    for raw in value:
        if not isinstance(raw, dict):
            continue
        try:
            line = int(raw.get("line", 0))
        except (TypeError, ValueError):
            continue
        label = str(raw.get("label", "")).strip()[:40]
        if not 1 <= line <= max_lines or not label:
            continue
        entry: dict[str, Any] = {"line": line, "label": label}
        tone = str(raw.get("tone", "")).strip().lower()
        if tone in {"risk", "accent", "info"}:
            entry["tone"] = tone
        callouts.append(entry)
        if len(callouts) >= 4:
            break
    return callouts


def _sanitize_stat_contrast(value: Any) -> Optional[dict[str, str]]:
    if not isinstance(value, dict):
        return None
    before_label = " ".join(str(value.get("before_label", "")).split()).strip()[:58]
    before_value = " ".join(str(value.get("before_value", "")).split()).strip()[:32]
    after_label = " ".join(str(value.get("after_label", "")).split()).strip()[:58]
    after_value = " ".join(str(value.get("after_value", "")).split()).strip()[:32]
    kicker = " ".join(str(value.get("kicker", "")).split()).strip()[:110]
    if not (before_label and before_value and after_label and after_value and kicker):
        return None
    out: dict[str, str] = {
        "before_label": before_label,
        "before_value": before_value,
        "after_label": after_label,
        "after_value": after_value,
        "kicker": kicker,
    }
    delta_badge = " ".join(str(value.get("delta_badge", "")).split()).strip()[:32]
    if delta_badge:
        out["delta_badge"] = delta_badge
    tone = str(value.get("tone", "")).strip().lower()
    if tone in {"positive", "warning", "neutral"}:
        out["tone"] = tone
    else:
        out["tone"] = infer_stat_contrast_tone(delta_badge, kicker)
    return out


def _sanitize_quote_wall(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    quotes: list[dict[str, str]] = []
    for raw in value:
        if not isinstance(raw, dict):
            continue
        quote = " ".join(str(raw.get("quote", "")).split()).strip()[:175]
        author = " ".join(str(raw.get("author", "")).split()).strip()[:54]
        if not quote or not author:
            continue
        entry: dict[str, str] = {"quote": quote, "author": author}
        role = " ".join(str(raw.get("role", "")).split()).strip()[:60]
        if role:
            entry["role"] = role
        source = " ".join(str(raw.get("source", "")).split()).strip()[:60]
        if source:
            entry["source"] = source
        highlight_phrase = " ".join(str(raw.get("highlight_phrase", "")).split()).strip()[:80]
        if highlight_phrase:
            entry["highlight_phrase"] = highlight_phrase
        quotes.append(entry)
        if len(quotes) >= 3:
            break
    return quotes


def _sanitize_scoreboard(value: Any) -> Optional[dict[str, Any]]:
    if not isinstance(value, dict):
        return None
    left_name = " ".join(str(value.get("left_name", "")).split()).strip()[:38]
    right_name = " ".join(str(value.get("right_name", "")).split()).strip()[:38]
    raw_rounds = value.get("rounds")
    if not left_name or not right_name or not isinstance(raw_rounds, list):
        return None
    rounds: list[dict[str, str]] = []
    computed_left = 0
    computed_right = 0
    for raw in raw_rounds:
        if not isinstance(raw, dict):
            continue
        category = " ".join(str(raw.get("category", "")).split()).strip()[:58]
        winner = str(raw.get("winner", "")).strip().lower()
        if not category or winner not in {"left", "right", "tie"}:
            continue
        if winner == "left":
            computed_left += 1
        elif winner == "right":
            computed_right += 1
        r_entry: dict[str, str] = {"category": category, "winner": winner}
        note = " ".join(str(raw.get("note", "")).split()).strip()[:72]
        if note:
            r_entry["note"] = note
        rounds.append(r_entry)
        if len(rounds) >= 5:
            break
    if not rounds:
        return None
    try:
        left_score = int(value.get("left_score")) if value.get("left_score") is not None else computed_left
    except (TypeError, ValueError):
        left_score = computed_left
    try:
        right_score = int(value.get("right_score")) if value.get("right_score") is not None else computed_right
    except (TypeError, ValueError):
        right_score = computed_right
    if (
        left_score < 0
        or right_score < 0
        or left_score > len(rounds)
        or right_score > len(rounds)
        or (left_score + right_score) > len(rounds)
        or (computed_left + computed_right > 0 and (left_score != computed_left or right_score != computed_right))
    ):
        left_score = computed_left
        right_score = computed_right
    out: dict[str, Any] = {
        "left_name": left_name,
        "right_name": right_name,
        "left_score": left_score,
        "right_score": right_score,
        "rounds": rounds,
    }
    verdict = " ".join(str(value.get("verdict", "")).split()).strip()[:120]
    if verdict:
        out["verdict"] = verdict
    return out


def _sanitize_metaphor(value: Any) -> Optional[dict[str, Any]]:
    if not isinstance(value, dict):
        return None
    kind = str(value.get("kind", "")).strip().lower()
    headline = " ".join(str(value.get("headline", "")).split()).strip()[:96]
    if kind not in {"ratio_strip", "radial_timer", "replaces_crossing"} or not headline:
        return None
    out: dict[str, Any] = {"kind": kind, "headline": headline}
    sublabel = " ".join(str(value.get("sublabel", "")).split()).strip()[:110]
    if sublabel:
        out["sublabel"] = sublabel
    if value.get("ratio_total") is not None:
        try:
            ratio_total = max(2, min(8, int(value["ratio_total"])))
            out["ratio_total"] = ratio_total
        except (TypeError, ValueError):
            pass
    if value.get("ratio_filled") is not None:
        try:
            cap = int(out.get("ratio_total", 8))
            ratio_filled = max(1, min(cap, int(value["ratio_filled"])))
            out["ratio_filled"] = ratio_filled
        except (TypeError, ValueError):
            pass
    timer_value = " ".join(str(value.get("timer_value", "")).split()).strip()[:24]
    if timer_value:
        out["timer_value"] = timer_value
    timer_unit = " ".join(str(value.get("timer_unit", "")).split()).strip()[:36]
    if timer_unit:
        out["timer_unit"] = timer_unit
    legacy_label = " ".join(str(value.get("legacy_label", "")).split()).strip()[:64]
    if legacy_label:
        out["legacy_label"] = legacy_label
    modern_label = " ".join(str(value.get("modern_label", "")).split()).strip()[:64]
    if modern_label:
        out["modern_label"] = modern_label
    raw_items = value.get("items")
    if isinstance(raw_items, list):
        items = [" ".join(str(x).split()).strip()[:48] for x in raw_items if str(x or "").strip()][:6]
        if items:
            out["items"] = items
    return complete_metaphor(out)


def _sanitize_stinger_data(value: Any) -> Optional[dict[str, str]]:
    if not isinstance(value, dict):
        return None
    chapter_title = " ".join(str(value.get("chapter_title", "")).split()).strip()[:60]
    if not chapter_title:
        return None
    out: dict[str, str] = {"chapter_title": chapter_title}
    chapter_number = " ".join(str(value.get("chapter_number", "")).split()).strip()[:12]
    if chapter_number:
        out["chapter_number"] = chapter_number
    kicker = " ".join(str(value.get("kicker", "")).split()).strip()[:110]
    if kicker:
        out["kicker"] = kicker
    surface = str(value.get("surface", "")).strip().lower()
    if surface in {"cream", "accent", "dark"}:
        out["surface"] = surface
    return out


_TRAILING_DANGLING_WORDS = frozenset({
    "a", "an", "and", "as", "at", "by", "for", "from", "how", "in", "into",
    "of", "on", "or", "the", "to", "via", "vs", "what", "when", "where",
    "which", "who", "why", "with",
})


def _truncate_on_word_boundary(value: str, max_chars: int) -> str:
    """Shorten text to at most max_chars without cutting inside a word or leaving dangling connectors."""
    cleaned = " ".join(str(value or "").split()).strip()
    if not cleaned or len(cleaned) <= max_chars:
        return cleaned
    cut = cleaned.rfind(" ", 0, max_chars + 1)
    if cut >= max(1, max_chars // 2):
        trimmed = cleaned[:cut].rstrip(" ,:;-–—/·")
    else:
        trimmed = cleaned[:max_chars].rstrip(" ,:;-–—/·")
    words = trimmed.split()
    while len(words) > 2:
        tail = words[-1].strip(" ,:;-–—/·?!").lower()
        if tail in _TRAILING_DANGLING_WORDS:
            words.pop()
            if words:
                words[-1] = words[-1].rstrip(" ,:;-–—/·")
        else:
            break
    final = " ".join(words).rstrip(" ,:;-–—/·")
    return final or trimmed or cleaned[:max_chars].rstrip(" ,:;-–—/·")


def _sanitize_source_citation(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return _truncate_on_word_boundary(value, 100)
