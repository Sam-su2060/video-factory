"""Pure stdlib SEO metadata, subtitle formatting, and thumbnail copy helpers."""

import hashlib
import math
from pathlib import Path
import re
import textwrap
from typing import Any, Optional

from .constants import parse_description_footer
from .stages.critic import PROMISE_RE, numeric_facts, numeric_tokens
from .stages.thumbnail import (
    clean_trailing_connectors,
    derive_subject_thumbnail_hook,
    is_generic_thumbnail_hook,
    sanitize_thumbnail_banner,
    sanitize_visual_prompt,
)
from .stages.timeline import strip_editorial_markup, timeline_chapters
from .timing import build_composition_timing


def _slugify_fragment(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.strip().lower())
    return slug.strip("-") or "section"


SEO_STOP_WORDS = {
    "a", "about", "after", "all", "an", "and", "are", "as", "at", "be", "before", "but", "by",
    "for", "from", "how", "in", "inside", "into", "is", "it", "its", "not", "of", "off", "on",
    "or", "our", "out", "over", "that", "the", "their", "this", "to", "under", "use", "using",
    "versus", "vs", "was", "were", "what", "when", "where", "which", "who", "why", "with", "your",
}


def _seo_words(text: str) -> list[str]:
    words = re.findall(r"[A-Za-z][A-Za-z0-9+.-]{1,}", text)
    return [word for word in words if word.lower() not in SEO_STOP_WORDS]


def _unique_preserve_order(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        cleaned = str(value).strip()
        key = cleaned.lower()
        if cleaned and key not in seen:
            seen.add(key)
            result.append(cleaned)
    return result


def _format_chapter_time(seconds: float) -> str:
    total = max(0, int(seconds))
    return f"{total // 60:02d}:{total % 60:02d}"


def _youtube_chapters(timing: dict[str, Any]) -> list[str]:
    return timeline_chapters(timing)


def _build_seo_metadata(script_data: dict[str, Any], topic: str, duration_minutes: int) -> dict[str, Any]:
    title = strip_editorial_markup(script_data.get("title") or topic or "Video Factory Render").strip()
    subtitle = strip_editorial_markup(script_data.get("subtitle") or "").strip()
    sections = script_data.get("sections") if isinstance(script_data.get("sections"), list) else []
    title_words = _seo_words(title)
    thumbnail_text = " ".join(title_words[:3]) or title[:48]
    base_text = " ".join(
        [
            title,
            subtitle,
            str(topic or ""),
            " ".join(strip_editorial_markup(section.get("section_title", "")) for section in sections if isinstance(section, dict)),
        ]
    )
    keyword_candidates = _unique_preserve_order(_seo_words(base_text))
    base_low = base_text.lower()
    contextual_tags: list[str] = []
    if re.search(r"\b(ai|llm|gpt|claude|gemini|model|neural)\b", base_low):
        contextual_tags.append("AI")
    if re.search(r"\b(automation|workflow|agent|pipeline|n8n)\b", base_low):
        contextual_tags.append("Automation")
    if re.search(r"\b(devops|sre|incident|kubernetes|docker|infrastructure|terraform|ops)\b", base_low):
        contextual_tags.extend(["DevOps", "SRE"])
    if len(keyword_candidates) + len(contextual_tags) < 6:
        contextual_tags.extend(["Tech", "Explainer"])
    tags = _unique_preserve_order(keyword_candidates[:12] + contextual_tags)[:15]
    hashtags = [f"#{re.sub(r'[^A-Za-z0-9]', '', tag)}" for tag in tags[:5]]
    hashtags = [tag for tag in hashtags if len(tag) > 1]
    chapters = _youtube_chapters(build_composition_timing(sections))
    search_keywords = _unique_preserve_order(
        [" ".join(title_words[:3]).lower(), title.lower()] + [tag.lower() for tag in tags]
    )
    # A requested runtime (including ranges in the brief) is not measured media.
    description_parts = [subtitle or f"A generated explainer about {title}."]
    if chapters:
        description_parts.extend(["", "Chapters", *chapters])
    if hashtags:
        description_parts.extend(["", " ".join(hashtags)])
    return {
        "youtube_title": title[:95],
        "youtube_description": "\n".join(description_parts).strip(),
        "youtube_tags": tags,
        "hashtags": hashtags,
        "chapters": chapters,
        "pinned_comment": f"Which part of {title} should we expand next?",
        "thumbnail_text": thumbnail_text[:48],
        "search_keywords": search_keywords[:12],
    }


def _merge_seo_metadata(baseline: dict[str, Any], llm: dict[str, Any]) -> dict[str, Any]:
    """Overlay LLM SEO fields on the deterministic baseline.

    Timing-derived chapters always come from the baseline (the LLM cannot know exact
    section timings); the LLM contributes the hook, title, tags, hashtags, thumbnail.
    """
    if not llm:
        return baseline
    merged = dict(baseline)
    llm_title = strip_editorial_markup(llm.get("youtube_title") or "").strip()
    if llm_title:
        merged["youtube_title"] = llm_title[:95]
    llm_thumb = strip_editorial_markup(llm.get("thumbnail_text") or "").strip()
    if llm_thumb and not is_generic_thumbnail_hook(llm_thumb):
        merged["thumbnail_text"] = llm_thumb[:48]
    alternates = llm.get("thumbnail_text_alternates")
    if isinstance(alternates, list):
        merged["thumbnail_text_alternates"] = [strip_editorial_markup(str(a)).strip()[:48] for a in alternates[:3]]
    llm_banner = sanitize_thumbnail_banner(llm.get("thumbnail_banner"), max_chars=24)
    if llm_banner:
        merged["thumbnail_banner"] = llm_banner
    llm_visual_prompt = sanitize_visual_prompt(llm.get("thumbnail_visual_prompt"), max_chars=500)
    if llm_visual_prompt:
        merged["thumbnail_visual_prompt"] = llm_visual_prompt
    llm_pinned = strip_editorial_markup(llm.get("pinned_comment") or "").strip()
    if llm_pinned and len(llm_pinned) >= 12:
        merged["pinned_comment"] = llm_pinned[:180]
    llm_tags = llm.get("youtube_tags")
    if isinstance(llm_tags, list) and llm_tags:
        topic_tags = _unique_preserve_order([str(t).strip() for t in llm_tags if str(t).strip()])
        # Single title words only pad a list that is too short to describe the video.
        merged["youtube_tags"] = (topic_tags if len(topic_tags) >= 5 else
                                  _unique_preserve_order(topic_tags + list(baseline.get("youtube_tags", []))))[:15]
        phrases = [re.findall(r"[A-Za-z0-9]+", tag) for tag in topic_tags]
        hashtags = ["#" + "".join(w[0].upper() + w[1:] for w in words) for words in phrases
                    if 0 < len(words) <= 3 and not words[0][0].isdigit()]
        if len(hashtags) >= 3:
            merged["hashtags"] = _unique_preserve_order(hashtags)[:5]
    llm_desc = str(llm.get("youtube_description") or "").strip()
    if llm_desc:
        parts = [llm_desc]
        chapters = baseline.get("chapters") or []
        if chapters:
            parts.extend(["", "Chapters", *chapters])
        hashtags = merged.get("hashtags") or []
        if hashtags:
            parts.extend(["", " ".join(hashtags)])
        merged["youtube_description"] = "\n".join(parts).strip()
    merged["seo_source"] = "llm"
    return merged


def _format_srt_time(seconds: float) -> str:
    total_ms = max(0, math.floor(seconds * 1000 + 0.5))
    total_seconds, ms = divmod(total_ms, 1000)
    h, remainder = divmod(total_seconds, 3600)
    m, s = divmod(remainder, 60)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _subtitle_chunks(text: str, duration: float) -> list[str]:
    text = " ".join(text.split())
    # Aim for five-second phrases, never more than two 42-character lines.
    width = max(12, min(83, int(len(text) * 5 / duration)))
    chunks = []
    for phrase in textwrap.wrap(text, width=width, break_on_hyphens=False):
        lines = textwrap.wrap(phrase, width=42, break_on_hyphens=False)
        chunks.extend("\n".join(lines[i:i + 2]) for i in range(0, len(lines), 2))
    return chunks


def _fit_ascii_lines(
    text: str,
    *,
    columns: int,
    rows: int,
    fallback: str = "",
    trim_connectors: bool = False,
) -> str:
    """Fit text into ThumbnailStill's printable-ASCII column/row budget without failing."""
    raw = str(text or "").encode("ascii", errors="ignore").decode("ascii")
    words = [w for w in re.split(r"\s+", raw.strip()) if w]
    if not words and fallback:
        words = [fallback]
    fitted_words: list[str] = []
    for word in words:
        if len(word) <= columns:
            fitted_words.append(word)
        else:
            fitted_words.append(word[:columns])
    lines: list[str] = []
    consumed = 0
    for word in fitted_words:
        if lines and len(lines[-1]) + 1 + len(word) <= columns:
            lines[-1] += f" {word}"
            consumed += 1
        elif len(lines) < rows:
            lines.append(word)
            consumed += 1
        else:
            break
    joined = " ".join(lines).strip()
    if trim_connectors and joined:
        truncated = consumed < len(fitted_words)
        if truncated or len(joined.split()) >= 3 or joined[-1] in ",;:-/|(":
            cleaned = clean_trailing_connectors(joined)
            if cleaned:
                return cleaned
    return joined


def coerce_thumbnail_props(title: str, subtitle: str) -> dict[str, str]:
    """Return literal printable-ASCII props compatible with ThumbnailStill.tsx."""
    return {
        "title": _fit_ascii_lines(title, columns=16, rows=3, fallback="Video Summary"),
        "subtitle": _fit_ascii_lines(subtitle, columns=32, rows=2, fallback="", trim_connectors=True),
    }


def ground_thumbnail_copy(seo: dict[str, Any], composition: dict[str, Any], topic: str = "") -> dict[str, Any]:
    """Reject unsupported automatic promises before SEO checks and still generation."""
    result = dict(seo)
    sections = [s for s in composition.get("sections") or [] if isinstance(s, dict)
                and str(s.get("content_kind") or "").strip().lower() != "illustrative"]
    linked = {cid for s in sections for cid in s.get("claim_ids") or []}
    claims = [str(c.get("text") or "") for c in composition.get("claim_catalog") or []
              if isinstance(c, dict) and c.get("claim_id") in linked]
    # The question a video was asked to answer may quote its own figure ("stop at 80%?").
    evidence = [numeric_facts(text) for text in [*claims, topic]]
    title = strip_editorial_markup(str(composition.get("title") or ""))
    # A legacy title may be the only record of the product name. Preserve
    # the exact hyphenated model identifier, never a detached number or claim.
    product = re.compile(r"\b[a-z][a-z0-9]*(?:[-‑][a-z][a-z0-9]*)*[-‑]v?\d+(?:\.\d+)+\b", re.I)
    legacy_models = {m.casefold() for m in product.findall(title)} if "claim_catalog" not in composition else set()

    def supported(copy: str) -> bool:
        if PROMISE_RE.search(copy):
            return False
        if legacy_models:
            copy = product.sub(lambda m: "" if m[0].casefold() in legacy_models else m[0], copy)
        numbers = numeric_facts(re.sub(r"\bzero[- ]trust\b", "", copy, flags=re.I))
        return not numbers or any(numbers <= values for values in evidence)

    if not supported(str(result.get("thumbnail_banner") or "")):
        result.pop("thumbnail_banner", None)
    if not supported(str(result.get("thumbnail_text") or "")):
        # Prefer a complete subject phrase over a clipped possessive or leading verb.
        subject = re.split(r"['’]s\s+", title, maxsplit=1)[-1].split(":")[0]
        tail = subject.split()[-3:]
        candidates = [str(a) for a in result.get("thumbnail_text_alternates") or []]
        # The end of a title is a usable name only when it is a phrase of its own.
        if not any(re.sub(r"\W", "", word).lower() in SEO_STOP_WORDS for word in tail):
            candidates.append(" ".join(tail))
        candidates.extend(str(point) for sec in sections for point in (sec.get("key_points") or []))
        candidates.append(" ".join(w for w in _seo_words(title) if not numeric_tokens(w))[:36])
        candidates.append("HOW IT WORKS")
        result["thumbnail_text"] = next((c.upper() for c in candidates if c and len(c) <= 36
                                         and supported(c) and not is_generic_thumbnail_hook(c)), "")
    return result


def select_thumbnail_copy(
    seo_metadata: Optional[dict[str, Any]],
    composition_data: Optional[dict[str, Any]],
    topic: str,
) -> tuple[str, str]:
    """Select punchy thumbnail headline (preferring seo_metadata.thumbnail_text) and descriptor subtitle."""
    seo = seo_metadata if isinstance(seo_metadata, dict) else {}
    comp = composition_data if isinstance(composition_data, dict) else {}
    seo = ground_thumbnail_copy(seo, comp, topic)
    comp_title = str(comp.get("title") or topic or "").strip()
    comp_sub = str(comp.get("subtitle") or "").strip()
    yt_title = str(seo.get("youtube_title") or "").strip()
    raw_hook = str(seo.get("thumbnail_text") or "").strip()
    if raw_hook and is_generic_thumbnail_hook(raw_hook):
        raw_hook = derive_subject_thumbnail_hook(topic, yt_title or comp_title)
    fitted_hook = _fit_ascii_lines(raw_hook, columns=16, rows=3, fallback="")
    if fitted_hook:
        sub_candidate = comp_title if comp_title and comp_title.lower() != raw_hook.lower() else (yt_title or comp_sub)
        if sub_candidate.lower().startswith(raw_hook.lower()):
            tail = sub_candidate[len(raw_hook):]
            if not tail or tail[0] in ":—–-| \t":
                remainder = re.sub(r"^[\s:|\-–—]+", "", tail).strip()
                if len(remainder) >= 4:
                    sub_candidate = remainder
                elif yt_title and not yt_title.lower().startswith(raw_hook.lower()):
                    sub_candidate = yt_title
                else:
                    sub_candidate = comp_sub
        if sub_candidate.lower() == raw_hook.lower():
            sub_candidate = comp_sub
        return raw_hook, sub_candidate
    return comp_title or str(topic or "").strip(), comp_sub


def compute_thumbnail_sha256(thumbnail_path: Optional[Path]) -> Optional[str]:
    """Return SHA-256 hex digest of an existing thumbnail file, else None."""
    if thumbnail_path and thumbnail_path.exists():
        return hashlib.sha256(thumbnail_path.read_bytes()).hexdigest()
    return None


def _append_sources_to_description(description: str, sources: list[str]) -> str:
    """Append a 'Sources' block (credibility + attribution) to a YouTube description."""
    seen: set[str] = set()
    clean: list[str] = []
    for raw in sources:
        url = str(raw or "").strip()
        if not url:
            continue
        norm = url.rstrip("/").lower()
        if norm not in seen:
            seen.add(norm)
            clean.append(url)
        if len(clean) >= 8:
            break
    if not clean:
        return description
    block = "\n".join(["", "Sources", *clean])
    return (description.rstrip() + "\n" + block).strip()


def _append_footer_to_description(description: str, footer: str) -> str:
    """Append operator-supplied links/disclaimer cleanly below chapters and sources."""
    clean = parse_description_footer(footer)
    if not clean:
        return description
    return (description.rstrip() + "\n\n" + clean).strip() if description.strip() else clean
