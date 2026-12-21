#!/usr/bin/env python3
"""Render the inactive hardened production export: python3 scripts/build_production_workflow.py > workflows/video-factory-production.json."""

from __future__ import annotations

import json
from uuid import NAMESPACE_URL, uuid5


NAMESPACE = uuid5(NAMESPACE_URL, "video-factory/production/v1")
STAGES_JS = (
    "['queue','decision','research','architect','script','polish','verify','text_checks','audio',"
    "'diagram','render','compress','enhance','mix_diagnostics','visual_qc','finalize']"
)
JOB_ID_JS = (
    "typeof $node[\"Check Status\"].json.job_id === 'string' "
    "&& $node[\"Check Status\"].json.job_id.length === 12 "
    "&& /^job_[0-9a-f]{8}$/.test($node[\"Check Status\"].json.job_id) "
    "? $node[\"Check Status\"].json.job_id : ''"
)
SRC_JS = "(typeof $node !== 'undefined' && $node['Capture Trigger Input']?.json?.trigger_source) || 'manual'"
INP_JS = "(typeof $node !== 'undefined' && $node['Capture Trigger Input']?.json?.payload != null ? $node['Capture Trigger Input'].json.payload : $json)"
DEF_JS = "($json && typeof $json.defaults === 'object' && $json.defaults !== null ? $json.defaults : {})"


def _src_js(capture_node_name: str = "Capture Trigger Input") -> str:
    return f"(typeof $node !== 'undefined' && $node[{capture_node_name!r}]?.json?.trigger_source) || 'manual'"


def _inp_js(capture_node_name: str = "Capture Trigger Input") -> str:
    return (
        f"(typeof $node !== 'undefined' && $node[{capture_node_name!r}]?.json?.payload != null "
        f"? $node[{capture_node_name!r}].json.payload : $json)"
    )


def _uid(key: str) -> str:
    return str(uuid5(NAMESPACE, key))


def _assignment(node_name: str, field_name: str, field_type: str, value) -> dict:
    return {
        "id": _uid(f"{node_name}/{field_name}"),
        "name": field_name,
        "type": field_type,
        "value": value,
    }


def _http_options(*, timeout: int, response_format: str | None = None, never_error: bool = False) -> dict:
    response: dict[str, object] = {"neverError": never_error}
    if response_format == "file":
        response = {"responseFormat": "file", "outputPropertyName": "data", "neverError": never_error}
    return {
        "timeout": timeout,
        "allowUnauthorizedCerts": False,
        "redirect": {"redirect": {"followRedirects": False}},
        "response": {"response": response},
    }


def _form_text_field(
    field_name: str,
    label: str,
    *,
    field_type: str = "text",
    default_value: str = "",
    placeholder: str = "",
    required: bool = False,
) -> dict:
    entry = {
        "fieldName": field_name,
        "fieldLabel": label,
        "fieldType": field_type,
        "requiredField": required,
    }
    if default_value:
        entry["defaultValue"] = default_value
    if placeholder:
        entry["placeholder"] = placeholder
    return entry


def _form_dropdown_field(
    field_name: str,
    label: str,
    options: list[str],
    *,
    default_value: str | None = None,
    required: bool = False,
) -> dict:
    return {
        "fieldName": field_name,
        "fieldLabel": label,
        "fieldType": "dropdown",
        "defaultValue": default_value if default_value is not None else options[0],
        "fieldOptions": {"values": [{"option": opt} for opt in options]},
        "requiredField": required,
    }


def _coalesce_string_expr(field_name: str, *, capture_node_name: str = "Capture Trigger Input") -> str:
    src_js = _src_js(capture_node_name)
    inp_js = _inp_js(capture_node_name)
    return (
        f"={{{{ (() => {{ const src = {src_js}; const inp = {inp_js}; const defs = {DEF_JS}; "
        f"if (src === 'studio_webhook' && inp.{field_name} !== undefined) return String(inp.{field_name} ?? '').trim(); "
        f"const raw = String(inp.{field_name} ?? '').trim(); "
        f"return raw || String(defs.{field_name} ?? '').trim(); }})() }}}}"
    )


def _coalesce_token_expr(
    field_name: str,
    *,
    lowercase: bool = True,
    auto_words: tuple[str, ...] = ("auto", "default"),
    capture_node_name: str = "Capture Trigger Input",
) -> str:
    src_js = _src_js(capture_node_name)
    inp_js = _inp_js(capture_node_name)
    norm = ".toLowerCase()" if lowercase else ""
    auto_checks = " && ".join(f"tok.toLowerCase() !== '{word}'" for word in auto_words)
    def_checks = " && ".join(f"dtok.toLowerCase() !== '{word}'" for word in auto_words)
    return (
        f"={{{{ (() => {{ const src = {src_js}; const inp = {inp_js}; const defs = {DEF_JS}; "
        f"const tok = String(inp.{field_name} ?? '').trim().split(/\\s+/)[0]{norm}; "
        f"if (src === 'studio_webhook' && inp.{field_name} !== undefined) return tok && {auto_checks} ? tok : ''; "
        "if (tok === 'auto') return ''; "
        f"if (tok && {auto_checks}) return tok; "
        f"const dtok = String(defs.{field_name} ?? '').trim().split(/\\s+/)[0]{norm}; "
        f"return dtok && {def_checks} ? dtok : ''; }})() }}}}"
    )


def _coalesce_bool_expr(
    field_name: str,
    *,
    default_true: bool = False,
    capture_node_name: str = "Capture Trigger Input",
) -> str:
    inp_js = _inp_js(capture_node_name)
    fallback = "true" if default_true else "false"
    return (
        f"={{{{ (() => {{ const inp = {inp_js}; const defs = {DEF_JS}; "
        f"const raw = inp.{field_name}; "
        f"if (typeof raw === 'boolean') return raw; "
        f"const tok = String(raw ?? '').trim().split(/\\s+/)[0].toLowerCase(); "
        f"if (tok === 'true') return true; "
        f"if (tok === 'false') return false; "
        f"if (typeof defs.{field_name} === 'boolean') return defs.{field_name}; "
        f"return {fallback}; }})() }}}}"
    )


def _build_capture_assignments(node_name: str) -> list[dict]:
    return [
        _assignment(
            node_name,
            "trigger_source",
            "string",
            "={{ ($json && typeof $json.body === 'object' && $json.body !== null && ('headers' in $json || 'webhookUrl' in $json || $json.body._source === 'video_factory_studio')) ? 'studio_webhook' : (($json && ('formMode' in $json || 'submittedAt' in $json || 'target_duration_seconds' in $json || 'topic' in $json)) ? 'production_form' : 'manual') }}",
        ),
        _assignment(
            node_name,
            "payload",
            "object",
            "={{ ($json && typeof $json.body === 'object' && $json.body !== null && ('headers' in $json || 'webhookUrl' in $json || $json.body._source === 'video_factory_studio')) ? $json.body : ($json || {}) }}",
        ),
        _assignment(
            node_name,
            "_unauthorized_webhook",
            "boolean",
            "={{ (() => { const isWh = Boolean($json && typeof $json.body === 'object' && $json.body !== null && ('headers' in $json || 'webhookUrl' in $json || $json.body._source === 'video_factory_studio')); if (!isWh) return false; const h = $json.headers || {}; const studioHdr = String(h['x-video-factory-studio'] ?? '').trim() === '1'; const ctOk = String(h['content-type'] ?? '').toLowerCase().startsWith('application/json'); const noOrigin = !h['origin']; const sfs = String(h['sec-fetch-site'] ?? '').trim().toLowerCase(); const sfsOk = sfs === '' || sfs === 'none'; return !(studioHdr && ctOk && noOrigin && sfsOk); })() }}",
        ),
    ]


def _build_inputs_assignments(node_name: str, capture_node_name: str) -> list[dict]:
    src_js = _src_js(capture_node_name)
    inp_js = _inp_js(capture_node_name)
    return [
        _assignment(
            node_name,
            "_from_studio_webhook",
            "boolean",
            f"={{{{ ({src_js}) === 'studio_webhook' }}}}",
        ),
        _assignment(
            node_name,
            "_unauthorized_webhook",
            "boolean",
            f"={{{{ typeof $node !== 'undefined' && $node[{capture_node_name!r}]?.json?._unauthorized_webhook === true }}}}",
        ),
        _assignment(
            node_name,
            "topic",
            "string",
            f'={{{{ (() => {{ const inp = {inp_js}; return inp.topic != null && String(inp.topic).trim() ? String(inp.topic).trim() : "AI Agents in Production: From Demo Magic to Reliable Systems"; }})() }}}}',
        ),
        _assignment(
            node_name,
            "target_duration_seconds",
            "number",
            f"={{{{ (() => {{ const inp = {inp_js}; const defs = {DEF_JS}; const raw = inp.target_duration_seconds; if (typeof raw === 'number' && Number.isFinite(raw)) return raw; const m = String(raw ?? '').trim().match(/^(\\d+)/); if (m) return Number(m[1]); if (typeof defs.target_duration_seconds === 'number' && Number.isFinite(defs.target_duration_seconds)) return defs.target_duration_seconds; return 0; }})() }}}}",
        ),
        _assignment(
            node_name,
            "duration_minutes",
            "number",
            f"={{{{ (() => {{ const inp = {inp_js}; return typeof inp.duration_minutes === 'number' && Number.isFinite(inp.duration_minutes) ? inp.duration_minutes : 0; }})() }}}}",
        ),
        _assignment(node_name, "spine_template", "string", _coalesce_token_expr("spine_template", capture_node_name=capture_node_name)),
        _assignment(node_name, "visual_focus", "string", _coalesce_token_expr("visual_focus", auto_words=("auto",), capture_node_name=capture_node_name)),
        _assignment(node_name, "theme_palette", "string", _coalesce_token_expr("theme_palette", auto_words=("auto",), capture_node_name=capture_node_name)),
        _assignment(node_name, "frame_color", "string", _coalesce_token_expr("frame_color", capture_node_name=capture_node_name)),
        _assignment(node_name, "aspect_ratio", "string", _coalesce_token_expr("aspect_ratio", auto_words=("auto", "default"), capture_node_name=capture_node_name)),
        _assignment(node_name, "source_job_id", "string", _coalesce_string_expr("source_job_id", capture_node_name=capture_node_name)),
        _assignment(
            node_name,
            "idempotency_key",
            "string",
            f"={{{{ (() => {{ const inp = {_inp_js(capture_node_name)}; const k = String(inp.idempotency_key ?? '').trim(); return /^studio:[A-Za-z0-9_:x-]{{1,200}}$/.test(k) ? k : ''; }})() }}}}",
        ),
        _assignment(node_name, "script_model", "string", _coalesce_token_expr("script_model", lowercase=False, capture_node_name=capture_node_name)),
        _assignment(node_name, "reasoning_effort", "string", _coalesce_token_expr("reasoning_effort", capture_node_name=capture_node_name)),
        _assignment(
            node_name,
            "research_enabled",
            "string",
            f"={{{{ (() => {{ const src = {src_js}; const inp = {inp_js}; const defs = {DEF_JS}; if (typeof inp.research_enabled === 'boolean') return String(inp.research_enabled); const rawEnabled = String(inp.research_enabled ?? '').trim().toLowerCase(); if (rawEnabled === 'true' || rawEnabled === 'false') return rawEnabled; const tok = String(inp.research_mode ?? '').trim().split(/\\s+/)[0].toLowerCase(); if (tok === 'auto') return ''; if (tok === 'off') return 'false'; if (tok.startsWith('on_')) return 'true'; if (src === 'studio_webhook' && (inp.research_mode !== undefined || inp.research_enabled !== undefined)) return ''; const dtok = String(defs.research_mode ?? '').trim().toLowerCase(); if (dtok === 'off') return 'false'; if (dtok.startsWith('on_')) return 'true'; return ''; }})() }}}}",
        ),
        _assignment(
            node_name,
            "research_recency_days",
            "number",
            f"={{{{ (() => {{ const src = {src_js}; const inp = {inp_js}; const defs = {DEF_JS}; if (typeof inp.research_recency_days === 'number' && Number.isInteger(inp.research_recency_days) && inp.research_recency_days >= 0) return inp.research_recency_days; const tok = String(inp.research_mode ?? '').trim().split(/\\s+/)[0].toLowerCase(); const m = tok.match(/^on_(\\d+)d$/); if (m) return Number(m[1]); if (tok === 'auto') return 0; if (src === 'studio_webhook' && inp.research_mode !== undefined) return 0; const dtok = String(defs.research_mode ?? '').trim().toLowerCase(); const dm = dtok.match(/^on_(\\d+)d$/); return dm ? Number(dm[1]) : 0; }})() }}}}",
        ),
        _assignment(node_name, "audience", "string", _coalesce_string_expr("audience", capture_node_name=capture_node_name)),
        _assignment(
            node_name,
            "key_points",
            "array",
            f"={{{{ (() => {{ const inp = {inp_js}; return Array.isArray(inp.key_points) ? inp.key_points : (inp.key_points ? String(inp.key_points).split(/\\r?\\n|;/).map(s => s.trim()).filter(Boolean) : []); }})() }}}}",
        ),
        _assignment(node_name, "tone", "string", _coalesce_string_expr("tone", capture_node_name=capture_node_name)),
        _assignment(
            node_name,
            "tts_voice",
            "string",
            f"={{{{ (() => {{ const src = {src_js}; const inp = {inp_js}; const defs = {DEF_JS}; const custom = String(inp.tts_voice_custom ?? '').trim(); if (custom) return custom; const raw = String(inp.tts_voice ?? '').trim(); if (src === 'studio_webhook' && inp.tts_voice !== undefined) {{ const tok = raw.split(/\\s+/)[0]; return !tok || tok === 'server_default' ? '' : tok; }} if (raw) {{ const tok = raw.split(/\\s+/)[0]; return tok === 'server_default' ? '' : tok; }} if (defs.tts_voice !== undefined) {{ const dv = String(defs.tts_voice ?? '').trim().split(/\\s+/)[0]; return dv === 'server_default' ? '' : dv; }} return 'am_liam'; }})() }}}}",
        ),
        _assignment(
            node_name,
            "tts_speed",
            "number",
            f"={{{{ (() => {{ const inp = {inp_js}; const defs = {DEF_JS}; const raw = inp.tts_speed; if (typeof raw === 'number' && Number.isFinite(raw)) return raw; const tok = String(raw ?? '').trim().split(/\\s+/)[0]; const n = tok ? Number(tok) : NaN; if (Number.isFinite(n)) return n; if (typeof defs.tts_speed === 'number' && Number.isFinite(defs.tts_speed)) return defs.tts_speed; return 1.1; }})() }}}}",
        ),
        _assignment(node_name, "tts_provider", "string", _coalesce_token_expr("tts_provider", auto_words=("auto",), capture_node_name=capture_node_name)),
        _assignment(node_name, "presenter", "string", _coalesce_string_expr("presenter", capture_node_name=capture_node_name)),
        _assignment(node_name, "call_to_action", "string", _coalesce_string_expr("call_to_action", capture_node_name=capture_node_name)),
        _assignment(node_name, "description_footer", "string", _coalesce_string_expr("description_footer", capture_node_name=capture_node_name)),
        _assignment(node_name, "seed_sources", "array", []),
        _assignment(node_name, "draft", "boolean", _coalesce_bool_expr("draft", capture_node_name=capture_node_name)),
        _assignment(node_name, "background_music", "boolean", _coalesce_bool_expr("background_music", capture_node_name=capture_node_name)),
        _assignment(node_name, "captions_enabled", "boolean", _coalesce_bool_expr("captions_enabled", default_true=False, capture_node_name=capture_node_name)),
        _assignment(
            node_name,
            "motion_mode",
            "string",
            f"={{{{ (() => {{ const src = {src_js}; const inp = {inp_js}; const defs = {DEF_JS}; const tok = String(inp.motion_mode ?? '').trim().split(/\\s+/)[0].toLowerCase(); if (src === 'studio_webhook' && inp.motion_mode !== undefined) return ['auto','on','off'].includes(tok) ? tok : 'auto'; if (['auto','on','off'].includes(tok)) return tok; const dtok = String(defs.motion_mode ?? '').trim().split(/\\s+/)[0].toLowerCase(); return ['auto','on','off'].includes(dtok) ? dtok : 'auto'; }})() }}}}",
        ),
        _assignment(
            node_name,
            "three_d_mode",
            "string",
            f"={{{{ (() => {{ const src = {src_js}; const inp = {inp_js}; const defs = {DEF_JS}; const tok = String(inp.three_d_mode ?? '').trim().split(/\\s+/)[0].toLowerCase(); if (src === 'studio_webhook' && inp.three_d_mode !== undefined) return ['auto','on','off'].includes(tok) ? tok : 'auto'; if (['auto','on','off'].includes(tok)) return tok; const leg = String(inp.three_pilot_enabled ?? '').trim().split(/\\s+/)[0].toLowerCase(); if (inp.three_pilot_enabled === true || leg === 'true') return 'on'; if (inp.three_pilot_enabled === false || leg === 'false') return 'off'; const dtok = String(defs.three_d_mode ?? '').trim().split(/\\s+/)[0].toLowerCase(); if (['auto','on','off'].includes(dtok)) return dtok; return defs.three_pilot_enabled === true ? 'on' : 'auto'; }})() }}}}",
        ),
        _assignment(
            node_name,
            "diagram_engine",
            "string",
            f"={{{{ (() => {{ const src = {src_js}; const inp = {inp_js}; const defs = {DEF_JS}; const tok = String(inp.diagram_engine ?? '').trim().split(/\\s+/)[0].toLowerCase(); if (src === 'studio_webhook' && inp.diagram_engine !== undefined) return ['auto','remotion_elk','drawio','off'].includes(tok) ? tok : 'auto'; if (['auto','remotion_elk','drawio','off'].includes(tok)) return tok; const leg = String(inp.render_drawio_diagrams ?? '').trim().split(/\\s+/)[0].toLowerCase(); if (inp.render_drawio_diagrams === true || leg === 'true') return 'drawio'; const dtok = String(defs.diagram_engine ?? '').trim().split(/\\s+/)[0].toLowerCase(); if (['auto','remotion_elk','drawio','off'].includes(dtok)) return dtok; return defs.render_drawio_diagrams === true ? 'drawio' : 'auto'; }})() }}}}",
        ),
        _assignment(
            node_name,
            "thumbnail_mode",
            "string",
            _coalesce_token_expr("thumbnail_mode", capture_node_name=capture_node_name),
        ),
        _assignment(
            node_name,
            "three_pilot_enabled",
            "boolean",
            f"={{{{ (() => {{ const inp = {inp_js}; const defs = {DEF_JS}; const tok = String(inp.three_d_mode ?? '').trim().split(/\\s+/)[0].toLowerCase(); if (tok === 'on') return true; if (tok === 'off' || tok === 'auto') return false; const leg = String(inp.three_pilot_enabled ?? '').trim().split(/\\s+/)[0].toLowerCase(); if (inp.three_pilot_enabled === true || leg === 'true') return true; if (inp.three_pilot_enabled === false || leg === 'false') return false; const dtok = String(defs.three_d_mode ?? '').trim().split(/\\s+/)[0].toLowerCase(); if (dtok === 'on') return true; if (dtok === 'off' || dtok === 'auto') return false; return defs.three_pilot_enabled === true; }})() }}}}",
        ),
        _assignment(
            node_name,
            "render_drawio_diagrams",
            "boolean",
            f"={{{{ (() => {{ const inp = {inp_js}; const defs = {DEF_JS}; const tok = String(inp.diagram_engine ?? '').trim().split(/\\s+/)[0].toLowerCase(); if (tok === 'drawio') return true; if (['off','remotion_elk','auto'].includes(tok)) return false; const leg = String(inp.render_drawio_diagrams ?? '').trim().split(/\\s+/)[0].toLowerCase(); if (inp.render_drawio_diagrams === true || leg === 'true') return true; if (inp.render_drawio_diagrams === false || leg === 'false') return false; const dtok = String(defs.diagram_engine ?? '').trim().split(/\\s+/)[0].toLowerCase(); if (dtok === 'drawio') return true; if (['off','remotion_elk','auto'].includes(dtok)) return false; return defs.render_drawio_diagrams === true; }})() }}}}",
        ),
        _assignment(node_name, "delivery_targets", "array", []),
        _assignment(node_name, "telegram_chat_id", "string", ""),
        _assignment(node_name, "download_mp4", "boolean", True),
        _assignment(
            node_name,
            "upload_to_youtube",
            "boolean",
            f"={{{{ (() => {{ const src = {src_js}; const inp = {inp_js}; if (src !== 'production_form') return false; return typeof inp.upload_to_youtube === 'boolean' ? inp.upload_to_youtube : String(inp.upload_to_youtube ?? '').trim().split(/\\s+/)[0].toLowerCase() === 'true'; }})() }}}}",
        ),
        _assignment(node_name, "upload_thumbnail", "boolean", _coalesce_bool_expr("upload_thumbnail", default_true=True, capture_node_name=capture_node_name)),
        _assignment(node_name, "upload_captions", "boolean", _coalesce_bool_expr("upload_captions", default_true=True, capture_node_name=capture_node_name)),
        _assignment(node_name, "youtube_privacy_status", "string", "private"),
        _assignment(
            node_name,
            "youtube_category_id",
            "string",
            f"={{{{ (() => {{ const inp = {inp_js}; const defs = {DEF_JS}; const tok = String(inp.youtube_category_id ?? '').trim().split(/\\s+/)[0]; if (/^\\d{{1,2}}$/.test(tok)) return tok; const dtok = String(defs.youtube_category_id ?? '').trim().split(/\\s+/)[0]; return /^\\d{{1,2}}$/.test(dtok) ? dtok : '28'; }})() }}}}",
        ),
        _assignment(
            node_name,
            "caption_language",
            "string",
            f"={{{{ (() => {{ const inp = {inp_js}; const defs = {DEF_JS}; const tok = String(inp.caption_language ?? '').trim().split(/\\s+/)[0]; if (tok) return tok; const dtok = String(defs.caption_language ?? '').trim().split(/\\s+/)[0]; return dtok || 'en'; }})() }}}}",
        ),
        _assignment(
            node_name,
            "caption_name",
            "string",
            f"={{{{ (() => {{ const inp = {inp_js}; const defs = {DEF_JS}; const explicit = String(inp.caption_name ?? '').trim(); if (explicit) return explicit; const rawLang = String(inp.caption_language ?? '').trim(); const m = rawLang.match(/\\(([^)]+)\\)/); if (m) return m[1].trim(); const dname = String(defs.caption_name ?? '').trim(); return dname || 'English'; }})() }}}}",
        ),
        _assignment(node_name, "youtube_made_for_kids", "boolean", False),
        _assignment(node_name, "youtube_dry_run", "boolean", False),
        _assignment(node_name, "poll_started_at_ms", "number", "={{ Date.now() }}"),
    ]


def _build_branch_poll_context_assignments(node_name: str, inputs_node_name: str, start_node_name: str) -> list[dict]:
    return [
        _assignment(node_name, "job_id", "string", f"={{{{ typeof $json.job_id === 'string' && $json.job_id ? $json.job_id : ($node[{start_node_name!r}].json.job_id || '') }}}}"),
        _assignment(node_name, "poll_started_at_ms", "number", f"={{{{ $node[{inputs_node_name!r}].json.poll_started_at_ms }}}}"),
        _assignment(node_name, "download_mp4", "boolean", f"={{{{ $node[{inputs_node_name!r}].json.download_mp4 === true }}}}"),
        _assignment(node_name, "upload_to_youtube", "boolean", f"={{{{ $node[{inputs_node_name!r}].json.upload_to_youtube === true }}}}"),
        _assignment(node_name, "youtube_category_id", "string", f"={{{{ $node[{inputs_node_name!r}].json.youtube_category_id || '28' }}}}"),
        _assignment(node_name, "caption_language", "string", f"={{{{ $node[{inputs_node_name!r}].json.caption_language || 'en' }}}}"),
        _assignment(node_name, "caption_name", "string", f"={{{{ $node[{inputs_node_name!r}].json.caption_name || 'English' }}}}"),
        _assignment(node_name, "youtube_made_for_kids", "boolean", f"={{{{ $node[{inputs_node_name!r}].json.youtube_made_for_kids === true }}}}"),
        _assignment(node_name, "youtube_dry_run", "boolean", f"={{{{ $node[{inputs_node_name!r}].json.youtube_dry_run === true }}}}"),
        _assignment(node_name, "upload_thumbnail", "boolean", f"={{{{ $node[{inputs_node_name!r}].json.upload_thumbnail === true }}}}"),
        _assignment(node_name, "upload_captions", "boolean", f"={{{{ $node[{inputs_node_name!r}].json.upload_captions === true }}}}"),
    ]


def _build_job_poll_context_assignments(node_name: str) -> list[dict]:
    return [
        _assignment(node_name, "job_id", "string", "={{ typeof $json.job_id === 'string' ? $json.job_id : '' }}"),
        _assignment(node_name, "poll_started_at_ms", "number", "={{ $json.poll_started_at_ms }}"),
        _assignment(node_name, "download_mp4", "boolean", "={{ $json.download_mp4 === true }}"),
        _assignment(node_name, "upload_to_youtube", "boolean", "={{ $json.upload_to_youtube === true }}"),
        _assignment(node_name, "youtube_category_id", "string", "={{ $json.youtube_category_id || '28' }}"),
        _assignment(node_name, "caption_language", "string", "={{ $json.caption_language || 'en' }}"),
        _assignment(node_name, "caption_name", "string", "={{ $json.caption_name || 'English' }}"),
        _assignment(node_name, "youtube_made_for_kids", "boolean", "={{ $json.youtube_made_for_kids === true }}"),
        _assignment(node_name, "youtube_dry_run", "boolean", "={{ $json.youtube_dry_run === true }}"),
        _assignment(node_name, "upload_thumbnail", "boolean", "={{ $json.upload_thumbnail === true }}"),
        _assignment(node_name, "upload_captions", "boolean", "={{ $json.upload_captions === true }}"),
    ]


def build_workflow() -> dict:
    capture_assignments = _build_capture_assignments("Capture Trigger Input")
    studio_capture_assignments = _build_capture_assignments("Capture Studio Input")
    inputs_assignments = _build_inputs_assignments("Production Inputs", "Capture Trigger Input")
    studio_inputs_assignments = _build_inputs_assignments("Studio Inputs", "Capture Studio Input")

    form_fields = [
        _form_text_field(
            "topic",
            "Video Topic / Prompt",
            field_type="textarea",
            default_value="AI Agents in Production: From Demo Magic to Reliable Systems",
            placeholder="Describe the topic or full production brief...",
            required=True,
        ),
        _form_dropdown_field(
            "target_duration_seconds",
            "Target Duration",
            [
                "0 (Auto - match topic and format)",
                "60 (1 min)",
                "90 (1.5 min)",
                "120 (2 min)",
                "180 (3 min)",
                "240 (4 min)",
                "300 (5 min)",
                "420 (7 min)",
                "600 (10 min)",
            ],
            default_value="0 (Auto - match topic and format)",
        ),
        _form_dropdown_field(
            "tts_voice",
            "Voice (Kokoro Gallery)",
            [
                "server_default (Use server setting)",
                "am_liam (US Male - Liam)",
                "am_michael (US Male - Michael)",
                "am_adam (US Male - Adam)",
                "am_echo (US Male - Echo)",
                "am_eric (US Male - Eric)",
                "af_heart (US Female - Heart)",
                "af_bella (US Female - Bella)",
                "af_nova (US Female - Nova)",
                "af_sky (US Female - Sky)",
                "bm_george (UK Male - George)",
                "bm_daniel (UK Male - Daniel)",
                "bm_lewis (UK Male - Lewis)",
                "bf_emma (UK Female - Emma)",
                "bf_alice (UK Female - Alice)",
            ],
            default_value="am_liam (US Male - Liam)",
        ),
        _form_text_field(
            "tts_voice_custom",
            "Custom Voice ID (optional, overrides dropdown)",
            placeholder="Any voice ID from Gallery (e.g. af_jessica)",
        ),
        _form_dropdown_field(
            "tts_speed",
            "Narration Speed",
            [
                "0 (Server default)",
                "0.85 (Slow / Clear)",
                "0.95 (Relaxed)",
                "1.0 (Natural)",
                "1.1 (Crisp / Default)",
                "1.2 (Energetic)",
                "1.3 (Fast)",
            ],
            default_value="1.1 (Crisp / Default)",
        ),
        _form_dropdown_field(
            "tts_provider",
            "TTS Provider",
            [
                "auto (Server default - Kokoro)",
                "kokoro (Local Kokoro-82M)",
                "openai (OpenAI TTS)",
                "edge-tts (Microsoft Edge TTS)",
            ],
        ),
        _form_dropdown_field(
            "spine_template",
            "Narrative Structure (Spine)",
            [
                "auto (Default)",
                "how_it_works (Problem -> Mechanism -> Example -> Takeaway)",
                "walkthrough (Goal -> Steps -> Verify -> Rollback)",
                "comparison (Decision -> Criteria -> Evidence -> Recommendation)",
                "release_explainer (What Changed -> Before/After -> Migration)",
                "incident_analysis (Symptom -> Evidence -> Cause -> Prevention)",
            ],
        ),
        _form_dropdown_field(
            "visual_focus",
            "Visual Style / Scene Focus",
            [
                "auto (Balanced studio mix)",
                "diagrams (Favor architecture & workflow diagrams)",
                "code (Favor code, YAML config & terminal walkthroughs)",
                "motion (Favor animated 2D motion graphics scenes)",
                "tables (Favor comparison cards & decision tables)",
                "editorial (Favor benchmark charts & split-screen evidence)",
            ],
        ),
        _form_dropdown_field(
            "theme_palette",
            "Color Theme Palette",
            [
                "auto (Topic-matched dark theme)",
                "midnight-cyan (Midnight Navy + Cyan)",
                "teal-frost (Deep Navy + Teal)",
                "indigo-violet (Royal Navy + Indigo)",
                "emerald-ops (Dark Slate + Emerald)",
                "purple-neon (Deep Violet + Purple)",
                "amber-incident (Slate Navy + Amber)",
                "rose-pulse (Plum Navy + Rose)",
                "editorial-obsidian (Matte Obsidian + Electric Blue)",
                "editorial-contrast (Matte Dark + Crisp White Cards)",
                "studio-cobalt (Royal Blue Studio + White Cards)",
            ],
        ),
        _form_dropdown_field(
            "frame_color",
            "Video Outer Frame Color",
            [
                "purple (Electric Purple - Default)",
                "cyan (Neon Cyan)",
                "emerald (Emerald Green)",
                "blue (Cobalt Blue)",
                "amber (Warm Amber)",
                "rose (Rose Pink)",
                "theme (Match Video Theme)",
                "none (No Frame)",
            ],
        ),
        _form_dropdown_field(
            "script_model",
            "Script LLM Model",
            [
                "default (Server default - GPT-6.2 Sol)",
                "openai/gpt-6.2-sol",
                "google/gemini-helium",
                "openai/gpt-6.1-terra",
                "google/gemini-3.8-flash",
                "google/gemini-4-hydrogen",
                "google/gemini-4-argon",
                "google/gemini-4-neon",
                "google/gemini-2.5-flash",
                "google/gemini-2.5-pro",
                "anthropic/claude-sonnet-4.5",
                "anthropic/claude-sonnet-4",
                "openai/gpt-4.1",
                "openai/gpt-4o",
                "openai/gpt-4o-mini",
                "deepseek/deepseek-chat",
            ],
        ),
        _form_dropdown_field(
            "reasoning_effort",
            "LLM Reasoning Effort",
            [
                "default (Server default - medium)",
                "minimal (Lowest thinking cost)",
                "low (Fast & low cost)",
                "medium (Recommended - most reliable)",
                "high (Deep reasoning)",
                "none (Disable reasoning)",
                "xhigh (Maximum reasoning)",
            ],
        ),
        _form_dropdown_field(
            "research_mode",
            "Web Research Grounding",
            [
                "auto (Server default)",
                "on_all (Enable - All time)",
                "on_7d (Enable - Last 7 days)",
                "on_30d (Enable - Last 30 days)",
                "on_90d (Enable - Last 90 days)",
                "off (Disable web research)",
            ],
        ),
        _form_text_field("audience", "Target Audience (optional)", placeholder="e.g. Platform engineers, DevOps teams"),
        _form_text_field("tone", "Tone / Brand Voice (optional)", placeholder="e.g. Practical, architecture-first"),
        _form_text_field(
            "key_points",
            "Key Points to Cover (optional)",
            field_type="textarea",
            placeholder="One point per line (or semicolon-separated)",
        ),
        _form_text_field("presenter", "Channel / Presenter Branding (optional)", placeholder="Default: Video Factory"),
        _form_text_field(
            "call_to_action",
            "Outro Call to Action (optional)",
            placeholder="Default: Thanks for watching",
        ),
        _form_text_field(
            "description_footer",
            "YouTube Description Footer (optional)",
            field_type="textarea",
            placeholder="Optional links, socials, or disclaimer appended below sources",
        ),
        _form_dropdown_field(
            "aspect_ratio",
            "Video Aspect Ratio",
            [
                "16:9 (Landscape YouTube)",
                "9:16 (Vertical YouTube Short)",
            ],
        ),
        _form_dropdown_field(
            "captions_enabled",
            "Burned-in Captions",
            [
                "false (Off - YouTube CC track only, default)",
                "true (On - Burned-in captions)",
            ],
        ),
        _form_dropdown_field(
            "motion_mode",
            "Motion Graphics",
            [
                "auto (Decision Engine decides)",
                "on (Allow animated motion scenes)",
                "off (Disable animated motion scenes)",
            ],
        ),
        _form_dropdown_field(
            "three_d_mode",
            "3D Architecture Scenes",
            [
                "auto (Decision Engine decides, bounded <=11s)",
                "on (Enable experimental 3D scene)",
                "off (Disable 3D scenes)",
            ],
        ),
        _form_dropdown_field(
            "diagram_engine",
            "Diagram Engine",
            [
                "auto (Decision Engine decides)",
                "remotion_elk (Animated Remotion ELK diagrams)",
                "drawio (Static Draw.io assets)",
                "off (Disable diagram scenes)",
            ],
        ),
        _form_dropdown_field(
            "draft",
            "Render Quality Mode",
            ["false (Production 1080p quality)", "true (Fast draft preview)"],
        ),
        _form_dropdown_field(
            "background_music",
            "Background Music",
            ["false (Off)", "true (On - Subtle music bed)"],
        ),
        _form_dropdown_field(
            "upload_to_youtube",
            "YouTube Private Preview Upload",
            [
                "false (Preview only - Do not upload)",
                "true (Upload as Private for YouTube preview)",
            ],
        ),
        _form_dropdown_field(
            "youtube_category_id",
            "YouTube Category",
            [
                "28 (Science & Technology)",
                "27 (Education)",
                "26 (Howto & Style)",
                "25 (News & Politics)",
                "22 (People & Blogs)",
            ],
        ),
        _form_dropdown_field(
            "caption_language",
            "Subtitle Language",
            [
                "en (English)",
                "es (Spanish)",
                "fr (French)",
                "de (German)",
                "pt (Portuguese)",
                "it (Italian)",
                "hi (Hindi)",
                "ar (Arabic)",
            ],
        ),
        _form_text_field(
            "caption_name",
            "Subtitle Track Label (optional)",
            placeholder="Defaults to selected language name (e.g. English)",
        ),
    ]

    start_body = """={{ JSON.stringify($json._unauthorized_webhook === true ? { topic: "" } : ($execution?.id && $workflow?.id ? {
    topic: $json.topic,
    duration_minutes: $json.duration_minutes,
    target_duration_seconds: $json.target_duration_seconds,
    spine_template: $json.spine_template,
    audience: $json.audience,
    key_points: $json.key_points,
    tone: $json.tone,
    ...($json.tts_voice && String($json.tts_voice).trim() ? { tts_voice: String($json.tts_voice).trim() } : {}),
    ...(typeof $json.tts_speed === 'number' && Number.isFinite($json.tts_speed) && $json.tts_speed > 0 ? { tts_speed: $json.tts_speed } : {}),
    ...($json.tts_provider && String($json.tts_provider).trim() ? { tts_provider: String($json.tts_provider).trim().toLowerCase() } : {}),
    ...($json.call_to_action && String($json.call_to_action).trim() ? { call_to_action: String($json.call_to_action).trim() } : {}),
    ...($json.presenter && String($json.presenter).trim() ? { presenter: String($json.presenter).trim() } : {}),
    ...($json.description_footer && String($json.description_footer).trim() ? { description_footer: String($json.description_footer).trim() } : {}),
    ...($json.theme_palette && String($json.theme_palette).trim() && String($json.theme_palette).trim().toLowerCase() !== 'auto' ? { theme_palette: String($json.theme_palette).trim().toLowerCase() } : {}),
    ...($json.frame_color && String($json.frame_color).trim() && !['auto', 'default'].includes(String($json.frame_color).trim().toLowerCase()) ? { frame_color: String($json.frame_color).trim().toLowerCase() } : {}),
    ...($json.script_model && String($json.script_model).trim() && !['auto', 'default'].includes(String($json.script_model).trim().toLowerCase()) ? { script_model: String($json.script_model).trim() } : {}),
    ...($json.reasoning_effort && String($json.reasoning_effort).trim() && !['auto', 'default'].includes(String($json.reasoning_effort).trim().toLowerCase()) ? { reasoning_effort: String($json.reasoning_effort).trim().toLowerCase() } : {}),
    ...($json.research_enabled === true || String($json.research_enabled ?? '').trim().toLowerCase() === 'true' ? { research_enabled: true } : ($json.research_enabled === false || String($json.research_enabled ?? '').trim().toLowerCase() === 'false' ? { research_enabled: false } : {})),
    ...(typeof $json.research_recency_days === 'number' && Number.isInteger($json.research_recency_days) && $json.research_recency_days > 0 ? { research_recency_days: $json.research_recency_days } : {}),
    ...($json.visual_focus && String($json.visual_focus).trim() && String($json.visual_focus).trim().toLowerCase() !== 'auto' ? { visual_focus: String($json.visual_focus).trim().toLowerCase() } : {}),
    motion_mode: $json.motion_mode || 'auto',
    three_d_mode: $json.three_d_mode || 'auto',
    diagram_engine: $json.diagram_engine || 'auto',
    ...($json.thumbnail_mode && String($json.thumbnail_mode).trim() && !['auto', 'default'].includes(String($json.thumbnail_mode).trim().toLowerCase()) ? { thumbnail_mode: String($json.thumbnail_mode).trim().toLowerCase() } : {}),
    ...($json.aspect_ratio && String($json.aspect_ratio).trim().toLowerCase() === '9:16' ? { aspect_ratio: '9:16' } : {}),
    ...($json.source_job_id && String($json.source_job_id).trim() ? { source_job_id: String($json.source_job_id).trim() } : {}),
    ...($json.idempotency_key && /^studio:[A-Za-z0-9_:x-]{1,200}$/.test(String($json.idempotency_key)) ? { idempotency_key: String($json.idempotency_key) } : {}),
    seed_sources: $json.seed_sources,
    draft: $json.draft === true,
    background_music: $json.background_music === true,
    captions_enabled: $json.captions_enabled === true,
    three_pilot_enabled: $json.three_pilot_enabled === true,
    render_drawio_diagrams: $json.render_drawio_diagrams === true,
    delivery_targets: $json.delivery_targets,
    telegram_chat_id: $json.telegram_chat_id,
    n8n_execution_id: String($execution.id),
    n8n_workflow_id: $workflow.id
  } : {})) }}"""

    upload_body = """={{ JSON.stringify({
    job_id: $json.job_id,
    privacy_status: "private",
    category_id: $node["Job Poll Context"].json["youtube_category_id"] || "28",
    caption_language: $node["Job Poll Context"].json["caption_language"] || "en",
    caption_name: $node["Job Poll Context"].json["caption_name"] || "English",
    made_for_kids: $node["Job Poll Context"].json["youtube_made_for_kids"] === true,
    dry_run: $node["Job Poll Context"].json["youtube_dry_run"] === true,
    upload_thumbnail: $node["Job Poll Context"].json["upload_thumbnail"] === true,
    upload_captions: $node["Job Poll Context"].json["upload_captions"] === true,
    timeout: 600
  }) }}"""

    notify_success_body = """={{ JSON.stringify({
    event: "completed",
    job_id: $json.job_id,
    stage: $json.stage,
    outcome: $json.outcome,
    requested_duration_seconds: $json.requested_duration_seconds,
    measured_duration_seconds: $json.measured_duration_seconds,
    total_elapsed_seconds: $json.total_elapsed_seconds,
    qc: {
      quality_diagnostic_status: $json.quality_diagnostic_status,
      mix_diagnostic_status: $json.mix_diagnostic_status,
      final_text_check_status: $json.final_text_check_status,
      upload_qc_status: $json.upload_qc_status
    }
  }) }}"""

    notify_failure_body = """={{ JSON.stringify({
    event: "failed",
    job_id: $json.job_id,
    stage: $json.stage,
    outcome: $json.outcome,
    status: $json.render_status
  }) }}"""

    summary_assignments = [
        _assignment("Production Summary", "preview_ready", "boolean", "={{ !!$binary?.data }}"),
        _assignment("Production Summary", "job_id", "string", f"={{{{ {JOB_ID_JS} }}}}"),
        _assignment(
            "Production Summary",
            "render_status",
            "string",
            "={{ ['queued','processing','running','completed','failed'].includes($node[\"Check Status\"].json.status) ? $node[\"Check Status\"].json.status : 'unknown' }}",
        ),
        _assignment(
            "Production Summary",
            "stage",
            "string",
            f"={{{{ {STAGES_JS}.includes($node[\"Check Status\"].json.stage) ? $node[\"Check Status\"].json.stage : 'unknown' }}}}",
        ),
        _assignment(
            "Production Summary",
            "outcome",
            "string",
            "={{ ['in_progress','completed','failed','expired'].includes($node[\"Check Status\"].json.outcome) ? $node[\"Check Status\"].json.outcome : 'unknown' }}",
        ),
        _assignment("Production Summary", "qc_assessment", "string", "reported_unverified"),
        _assignment(
            "Production Summary",
            "upload_qc_status",
            "string",
            "={{ ['blocked','pass','unknown'].includes($node[\"Check Status\"].json.qc?.upload_qc_status) ? $node[\"Check Status\"].json.qc.upload_qc_status : 'unknown' }}",
        ),
        _assignment(
            "Production Summary",
            "quality_status",
            "string",
            "={{ ['pass','fail','unknown','not_run'].includes($node[\"Check Status\"].json.qc?.quality_status) ? $node[\"Check Status\"].json.qc.quality_status : 'unknown' }}",
        ),
        _assignment(
            "Production Summary",
            "quality_diagnostic_status",
            "string",
            "={{ ['pass','fail','unknown','not_run'].includes($node[\"Check Status\"].json.qc?.quality_diagnostic_status) ? $node[\"Check Status\"].json.qc.quality_diagnostic_status : 'unknown' }}",
        ),
        _assignment(
            "Production Summary",
            "mix_diagnostic_status",
            "string",
            "={{ ['pass','fail','unknown','not_run'].includes($node[\"Check Status\"].json.qc?.mix_diagnostic_status) ? $node[\"Check Status\"].json.qc.mix_diagnostic_status : 'unknown' }}",
        ),
        _assignment(
            "Production Summary",
            "final_text_check_status",
            "string",
            "={{ ['pass','fail','unknown','not_run'].includes($node[\"Check Status\"].json.qc?.final_text_check_status) ? $node[\"Check Status\"].json.qc.final_text_check_status : 'unknown' }}",
        ),
        _assignment(
            "Production Summary",
            "thumbnail_status",
            "string",
            "={{ ['reported_present','reported_absent','unknown'].includes($node[\"Check Status\"].json.thumbnail_status) ? $node[\"Check Status\"].json.thumbnail_status : 'unknown' }}",
        ),
        _assignment(
            "Production Summary",
            "requested_duration_seconds",
            "number",
            "={{ typeof $node[\"Check Status\"].json.requested_duration_seconds === 'number' && Number.isFinite($node[\"Check Status\"].json.requested_duration_seconds) && $node[\"Check Status\"].json.requested_duration_seconds > 0 && $node[\"Check Status\"].json.requested_duration_seconds <= 3600 ? $node[\"Check Status\"].json.requested_duration_seconds : null }}",
        ),
        _assignment(
            "Production Summary",
            "measured_duration_seconds",
            "number",
            "={{ typeof $node[\"Check Status\"].json.measured_duration_seconds === 'number' && Number.isFinite($node[\"Check Status\"].json.measured_duration_seconds) && $node[\"Check Status\"].json.measured_duration_seconds > 0 && $node[\"Check Status\"].json.measured_duration_seconds <= 3600 ? $node[\"Check Status\"].json.measured_duration_seconds : null }}",
        ),
        _assignment(
            "Production Summary",
            "render_seconds",
            "number",
            "={{ typeof $node[\"Check Status\"].json.timing?.render_seconds === 'number' && Number.isFinite($node[\"Check Status\"].json.timing.render_seconds) && $node[\"Check Status\"].json.timing.render_seconds >= 0 && $node[\"Check Status\"].json.timing.render_seconds <= 86400 ? $node[\"Check Status\"].json.timing.render_seconds : null }}",
        ),
        _assignment(
            "Production Summary",
            "total_elapsed_seconds",
            "number",
            "={{ typeof $node[\"Check Status\"].json.timing?.total_elapsed_seconds === 'number' && Number.isFinite($node[\"Check Status\"].json.timing.total_elapsed_seconds) && $node[\"Check Status\"].json.timing.total_elapsed_seconds >= 0 && $node[\"Check Status\"].json.timing.total_elapsed_seconds <= 86400 ? $node[\"Check Status\"].json.timing.total_elapsed_seconds : null }}",
        ),
        _assignment(
            "Production Summary",
            "duration_assessment",
            "string",
            "Reported timeline estimate only; not media-probed, billed or certified",
        ),
        _assignment("Production Summary", "seo_assessment", "string", "unassessed"),
        _assignment(
            "Production Summary",
            "title_present",
            "boolean",
            "={{ $node[\"Check Status\"].json.seo?.title_present === true }}",
        ),
        _assignment(
            "Production Summary",
            "thumbnail_text_present",
            "boolean",
            "={{ $node[\"Check Status\"].json.seo?.thumbnail_text_present === true }}",
        ),
        _assignment(
            "Production Summary",
            "pinned_comment_present",
            "boolean",
            "={{ $node[\"Check Status\"].json.seo?.pinned_comment_present === true }}",
        ),
        _assignment(
            "Production Summary",
            "download_path",
            "string",
            "={{ typeof $node[\"Check Status\"].json.job_id === 'string' && $node[\"Check Status\"].json.job_id.length === 12 && /^job_[0-9a-f]{8}$/.test($node[\"Check Status\"].json.job_id) && $node[\"Check Status\"].json.status === 'completed' && $node[\"Check Status\"].json.download?.header_auth_required === true && $node[\"Check Status\"].json.download?.path === '/videojob/download/' + $node[\"Check Status\"].json.job_id ? '/videojob/download/' + $node[\"Check Status\"].json.job_id : '' }}",
        ),
        _assignment(
            "Production Summary",
            "thumbnail_download_path",
            "string",
            "={{ typeof $node[\"Check Status\"].json.job_id === 'string' && $node[\"Check Status\"].json.job_id.length === 12 && /^job_[0-9a-f]{8}$/.test($node[\"Check Status\"].json.job_id) && $node[\"Check Status\"].json.status === 'completed' && $node[\"Check Status\"].json.artifacts?.header_auth_required === true && $node[\"Check Status\"].json.artifacts?.thumbnail_path === '/videojob/thumbnail/' + $node[\"Check Status\"].json.job_id ? $node[\"Check Status\"].json.artifacts.thumbnail_path : '' }}",
        ),
        _assignment(
            "Production Summary",
            "subtitles_download_path",
            "string",
            "={{ typeof $node[\"Check Status\"].json.job_id === 'string' && $node[\"Check Status\"].json.job_id.length === 12 && /^job_[0-9a-f]{8}$/.test($node[\"Check Status\"].json.job_id) && $node[\"Check Status\"].json.status === 'completed' && $node[\"Check Status\"].json.artifacts?.header_auth_required === true && $node[\"Check Status\"].json.artifacts?.subtitles_path === '/videojob/subtitles/' + $node[\"Check Status\"].json.job_id ? $node[\"Check Status\"].json.artifacts.subtitles_path : '' }}",
        ),
        _assignment("Production Summary", "upload_eligible", "boolean", False),
    ]

    failed_assignments = [
        _assignment("Job Failed", "job_id", "string", f"={{{{ {JOB_ID_JS} }}}}"),
        _assignment(
            "Job Failed",
            "render_status",
            "string",
            "={{ ['queued','processing','running'].includes($json.status) || $json.status === 'failed' ? $json.status : 'unknown' }}",
        ),
        _assignment(
            "Job Failed",
            "stage",
            "string",
            f"={{{{ {STAGES_JS}.includes($json.stage) ? $json.stage : 'unknown' }}}}",
        ),
        _assignment(
            "Job Failed",
            "outcome",
            "string",
            "={{ ['in_progress','completed','failed','expired'].includes($json.outcome) ? $json.outcome : 'unknown' }}",
        ),
        _assignment(
            "Job Failed",
            "error_message",
            "string",
            "={{ ['queued','processing','running'].includes($json.status) ? 'production_poll_limit_reached_or_unavailable' : 'production_job_not_completed' }}",
        ),
        _assignment("Job Failed", "upload_eligible", "boolean", False),
    ]

    bridge_headers = {"parameters": [{"name": "X-N8N-Bridge-Token", "value": "__N8N_BRIDGE_TOKEN__"}]}
    nodes = [
        {
            "parameters": {
                "httpMethod": "POST",
                "path": "video-factory-studio",
                "responseMode": "responseNode",
                "options": {},
            },
            "id": _uid("Studio Webhook"),
            "name": "Studio Webhook",
            "type": "n8n-nodes-base.webhook",
            "typeVersion": 2,
            "position": [-80, -100],
            "webhookId": _uid("Studio Webhook/webhook"),
        },
        {
            "parameters": {
                "authentication": "none",
                "formTitle": "Video Factory — Create Production Video",
                "formDescription": (
                    'Configure topic, voice, pacing, visual style, and optional private YouTube upload. '
                    '<a href="https://clawsrv.tail6629b1.ts.net:50493/" target="_blank">Preview all 54 Kokoro voices</a>.'
                ),
                "formFields": {"values": form_fields},
                "responseMode": "onReceived",
                "options": {
                    "path": "video-factory",
                    "buttonLabel": "Start Video Job",
                    "appendAttribution": False,
                    "respondWithOptions": {
                        "values": {
                            "respondWith": "text",
                            "formSubmittedText": "Video job submitted! Track progress and preview/download in n8n Executions.",
                        }
                    },
                },
            },
            "id": _uid("Production Form"),
            "name": "Production Form",
            "type": "n8n-nodes-base.formTrigger",
            "typeVersion": 2.5,
            "position": [-80, 140],
            "webhookId": _uid("Production Form/webhook"),
        },
        {
            "parameters": {},
            "id": _uid("Manual Trigger"),
            "name": "Manual Trigger",
            "type": "n8n-nodes-base.manualTrigger",
            "typeVersion": 1,
            "position": [-80, 420],
        },
        {
            "parameters": {"options": {}, "assignments": {"assignments": studio_capture_assignments}},
            "id": _uid("Capture Studio Input"),
            "name": "Capture Studio Input",
            "type": "n8n-nodes-base.set",
            "typeVersion": 3.4,
            "position": [160, -100],
        },
        {
            "parameters": {
                "method": "GET",
                "url": "http://10.0.2.2:50094/api/defaults",
                "sendHeaders": True,
                "headerParameters": bridge_headers,
                "options": _http_options(timeout=5000, never_error=True),
            },
            "id": _uid("Fetch Studio Defaults"),
            "name": "Fetch Studio Defaults",
            "type": "n8n-nodes-base.httpRequest",
            "typeVersion": 4.2,
            "position": [360, -100],
            "onError": "continueRegularOutput",
        },
        {
            "parameters": {"options": {}, "assignments": {"assignments": studio_inputs_assignments}},
            "id": _uid("Studio Inputs"),
            "name": "Studio Inputs",
            "type": "n8n-nodes-base.set",
            "typeVersion": 3.4,
            "position": [560, -100],
        },
        {
            "parameters": {
                "method": "POST",
                "url": "http://10.0.2.2:50092/videojob/start",
                "sendHeaders": True,
                "headerParameters": bridge_headers,
                "sendBody": True,
                "specifyBody": "json",
                "jsonBody": start_body,
                "options": _http_options(timeout=30000),
            },
            "id": _uid("Start Studio Job"),
            "name": "Start Studio Job",
            "type": "n8n-nodes-base.httpRequest",
            "typeVersion": 4.2,
            "position": [780, -100],
            "retryOnFail": False,
        },
        {
            "parameters": {
                "respondWith": "json",
                "responseBody": '={{ JSON.stringify({ ok: /^job_[0-9a-f]{8}$/.test(String($node["Start Studio Job"].json.job_id || "")), job_id: $node["Start Studio Job"].json.job_id || "", status: $node["Start Studio Job"].json.status || "queued", preview_url: "https://clawsrv.tail6629b1.ts.net:50494/jobs/" + ($node["Start Studio Job"].json.job_id || "") }) }}',
                "options": {"responseCode": 200},
            },
            "id": _uid("Respond to Studio"),
            "name": "Respond to Studio",
            "type": "n8n-nodes-base.respondToWebhook",
            "typeVersion": 1.1,
            "position": [960, -100],
        },
        {
            "parameters": {"options": {}, "assignments": {"assignments": _build_branch_poll_context_assignments("Studio Poll Context", "Studio Inputs", "Start Studio Job")}},
            "id": _uid("Studio Poll Context"),
            "name": "Studio Poll Context",
            "type": "n8n-nodes-base.set",
            "typeVersion": 3.4,
            "position": [1120, -100],
        },
        {
            "parameters": {"options": {}, "assignments": {"assignments": capture_assignments}},
            "id": _uid("Capture Trigger Input"),
            "name": "Capture Trigger Input",
            "type": "n8n-nodes-base.set",
            "typeVersion": 3.4,
            "position": [160, 260],
        },
        {
            "parameters": {
                "method": "GET",
                "url": "http://10.0.2.2:50094/api/defaults",
                "sendHeaders": True,
                "headerParameters": bridge_headers,
                "options": _http_options(timeout=5000, never_error=True),
            },
            "id": _uid("Fetch Saved Defaults"),
            "name": "Fetch Saved Defaults",
            "type": "n8n-nodes-base.httpRequest",
            "typeVersion": 4.2,
            "position": [360, 260],
            "onError": "continueRegularOutput",
        },
        {
            "parameters": {"options": {}, "assignments": {"assignments": inputs_assignments}},
            "id": _uid("Production Inputs"),
            "name": "Production Inputs",
            "type": "n8n-nodes-base.set",
            "typeVersion": 3.4,
            "position": [560, 300],
            "notes": (
                "Hardened production workflow (inactive template; upload_to_youtube defaults false, private-only, bounded 85m poll limit). "
                "Supports Studio Webhook (Tailnet UI :50494), Production Form (/form/video-factory), and Manual Trigger, coalescing saved Studio defaults. "
                "If Inactive (test mode): use canvas bottom button 'Execute workflow' -> 'from Production Form' (NOT 'Execute step', which stops after the form node) and submit within 2 min (n8n test-webhook timeout). "
                "Voice Gallery: https://clawsrv.tail6629b1.ts.net:50493/"
            ),
            "notesInFlow": True,
        },
        {
            "parameters": {
                "method": "POST",
                "url": "http://10.0.2.2:50092/videojob/start",
                "sendHeaders": True,
                "headerParameters": bridge_headers,
                "sendBody": True,
                "specifyBody": "json",
                "jsonBody": start_body,
                "options": _http_options(timeout=30000),
            },
            "id": _uid("Start Video Job"),
            "name": "Start Video Job",
            "type": "n8n-nodes-base.httpRequest",
            "typeVersion": 4.2,
            "position": [780, 300],
            "retryOnFail": False,
        },
        {
            "parameters": {"options": {}, "assignments": {"assignments": _build_branch_poll_context_assignments("Form Poll Context", "Production Inputs", "Start Video Job")}},
            "id": _uid("Form Poll Context"),
            "name": "Form Poll Context",
            "type": "n8n-nodes-base.set",
            "typeVersion": 3.4,
            "position": [980, 300],
        },
        {
            "parameters": {"options": {}, "assignments": {"assignments": _build_job_poll_context_assignments("Job Poll Context")}},
            "id": _uid("Job Poll Context"),
            "name": "Job Poll Context",
            "type": "n8n-nodes-base.set",
            "typeVersion": 3.4,
            "position": [1160, 220],
        },
        {
            "parameters": {"amount": 90, "unit": "seconds"},
            "id": _uid("Wait"),
            "name": "Wait",
            "type": "n8n-nodes-base.wait",
            "typeVersion": 1,
            "position": [1320, 300],
        },
        {
            "parameters": {
                "method": "GET",
                "url": '=http://10.0.2.2:50092/videojob/status/{{$node["Job Poll Context"].json["job_id"]}}?view=preview',
                "sendHeaders": True,
                "headerParameters": bridge_headers,
                "options": _http_options(timeout=30000),
            },
            "id": _uid("Check Status"),
            "name": "Check Status",
            "type": "n8n-nodes-base.httpRequest",
            "typeVersion": 4.2,
            "position": [1480, 300],
            "retryOnFail": True,
            "maxTries": 2,
            "waitBetweenTries": 2000,
        },
        {
            "parameters": {
                "conditions": {
                    "string": [{"value1": "={{ $json.status }}", "value2": "completed"}],
                },
            },
            "id": _uid("Is Done?"),
            "name": "Is Done?",
            "type": "n8n-nodes-base.if",
            "typeVersion": 1,
            "position": [1640, 300],
        },
        {
            "parameters": {
                "conditions": {
                    "boolean": [{
                        "value1": "={{ ['queued', 'processing', 'running'].includes($json.status) && Number.isFinite($node[\"Job Poll Context\"].json.poll_started_at_ms) && Date.now() - $node[\"Job Poll Context\"].json.poll_started_at_ms < 5100000 && $runIndex < 55 }}",
                        "value2": True,
                    }],
                },
            },
            "id": _uid("Should Continue?"),
            "name": "Should Continue?",
            "type": "n8n-nodes-base.if",
            "typeVersion": 1,
            "position": [1880, 500],
        },
        {
            "parameters": {"options": {}, "assignments": {"assignments": failed_assignments}},
            "id": _uid("Job Failed"),
            "name": "Job Failed",
            "type": "n8n-nodes-base.set",
            "typeVersion": 3.4,
            "position": [2140, 500],
        },
        {
            "parameters": {
                "method": "POST",
                "url": "http://10.0.2.2:50094/internal/notify/telegram",
                "sendHeaders": True,
                "headerParameters": bridge_headers,
                "sendBody": True,
                "specifyBody": "json",
                "jsonBody": notify_failure_body,
                "options": _http_options(timeout=15000, never_error=True),
            },
            "id": _uid("Notify Telegram Failure"),
            "name": "Notify Telegram Failure",
            "type": "n8n-nodes-base.httpRequest",
            "typeVersion": 4.2,
            "position": [2340, 500],
            "retryOnFail": False,
            "onError": "continueRegularOutput",
        },
        {
            "parameters": {
                "errorMessage": "={{ ['queued','processing','running'].includes($node[\"Job Failed\"].json.render_status) ? 'Video Factory job ' + $node[\"Job Failed\"].json.job_id + ' is still ' + $node[\"Job Failed\"].json.render_status + ' after the poll limit; it was not uploaded by this run. Check it in Studio.' : 'Video Factory production job did not complete. Check job_id, stage, and outcome in Job Failed.' }}",
            },
            "id": _uid("Stop Failed Production"),
            "name": "Stop Failed Production",
            "type": "n8n-nodes-base.stopAndError",
            "typeVersion": 1,
            "position": [2540, 500],
        },
        {
            "parameters": {
                "conditions": {
                    "boolean": [{
                        "value1": '={{ $node["Job Poll Context"].json["download_mp4"] === true }}',
                        "value2": True,
                    }],
                },
            },
            "id": _uid("Should Download MP4?"),
            "name": "Should Download MP4?",
            "type": "n8n-nodes-base.if",
            "typeVersion": 1,
            "position": [1780, 180],
        },
        {
            "parameters": {
                "url": '=http://10.0.2.2:50092/videojob/download/{{$node["Job Poll Context"].json["job_id"]}}',
                "sendHeaders": True,
                "headerParameters": bridge_headers,
                "options": _http_options(timeout=600000, response_format="file"),
            },
            "id": _uid("Download MP4"),
            "name": "Download MP4",
            "type": "n8n-nodes-base.httpRequest",
            "typeVersion": 4.2,
            "position": [1940, 300],
            "retryOnFail": True,
            "maxTries": 3,
            "waitBetweenTries": 2000,
        },
        {
            "parameters": {
                "options": {"stripBinary": False},
                "assignments": {"assignments": summary_assignments},
                "includeOtherFields": True,
                "include": "selected",
                "includeFields": "",
            },
            "id": _uid("Production Summary"),
            "name": "Production Summary",
            "type": "n8n-nodes-base.set",
            "typeVersion": 3.4,
            "position": [2180, 300],
        },
        {
            "parameters": {
                "method": "POST",
                "url": "http://10.0.2.2:50094/internal/notify/telegram",
                "sendHeaders": True,
                "headerParameters": bridge_headers,
                "sendBody": True,
                "specifyBody": "json",
                "jsonBody": notify_success_body,
                "options": _http_options(timeout=15000, never_error=True),
            },
            "id": _uid("Notify Telegram"),
            "name": "Notify Telegram",
            "type": "n8n-nodes-base.httpRequest",
            "typeVersion": 4.2,
            "position": [2440, 120],
            "retryOnFail": False,
            "onError": "continueRegularOutput",
        },
        {
            "parameters": {
                "conditions": {
                    "boolean": [{
                        "value1": '={{ $node["Job Poll Context"].json["upload_to_youtube"] === true }}',
                        "value2": True,
                    }],
                },
            },
            "id": _uid("Should Upload to YouTube?"),
            "name": "Should Upload to YouTube?",
            "type": "n8n-nodes-base.if",
            "typeVersion": 1,
            "position": [2440, 300],
        },
        {
            "parameters": {
                "method": "POST",
                "url": "http://10.0.2.2:50092/youtube/upload",
                "authentication": "predefinedCredentialType",
                "nodeCredentialType": "youTubeOAuth2Api",
                "sendHeaders": True,
                "headerParameters": bridge_headers,
                "sendBody": True,
                "specifyBody": "json",
                "jsonBody": upload_body,
                "options": _http_options(timeout=900000),
            },
            "id": _uid("Upload to YouTube"),
            "name": "Upload to YouTube",
            "type": "n8n-nodes-base.httpRequest",
            "typeVersion": 4.2,
            "position": [2720, 220],
            "retryOnFail": False,
            "credentials": {
                "youTubeOAuth2Api": {
                    "id": "uM1kJq7q9N4HB3yG",
                    "name": "YouTube account",
                }
            },
        },
        {
            "parameters": {
                "options": {},
                "assignments": {
                    "assignments": [
                        _assignment("Upload Summary", "youtube_upload_attempted", "boolean", True),
                        _assignment("Upload Summary", "youtube_upload_result", "string", "reported_unverified"),
                        _assignment("Upload Summary", "job_id", "string", '={{ $node["Production Summary"].json.job_id }}'),
                        _assignment("Upload Summary", "youtube_privacy_status", "string", "private"),
                    ]
                },
            },
            "id": _uid("Upload Summary"),
            "name": "Upload Summary",
            "type": "n8n-nodes-base.set",
            "typeVersion": 3.4,
            "position": [3000, 220],
        },
    ]

    connections = {
        "Studio Webhook": {"main": [[{"node": "Capture Studio Input", "type": "main", "index": 0}]]},
        "Capture Studio Input": {"main": [[{"node": "Fetch Studio Defaults", "type": "main", "index": 0}]]},
        "Fetch Studio Defaults": {"main": [[{"node": "Studio Inputs", "type": "main", "index": 0}]]},
        "Studio Inputs": {"main": [[{"node": "Start Studio Job", "type": "main", "index": 0}]]},
        "Start Studio Job": {"main": [[{"node": "Respond to Studio", "type": "main", "index": 0}]]},
        "Respond to Studio": {"main": [[{"node": "Studio Poll Context", "type": "main", "index": 0}]]},
        "Studio Poll Context": {"main": [[{"node": "Job Poll Context", "type": "main", "index": 0}]]},
        "Production Form": {"main": [[{"node": "Capture Trigger Input", "type": "main", "index": 0}]]},
        "Manual Trigger": {"main": [[{"node": "Capture Trigger Input", "type": "main", "index": 0}]]},
        "Capture Trigger Input": {"main": [[{"node": "Fetch Saved Defaults", "type": "main", "index": 0}]]},
        "Fetch Saved Defaults": {"main": [[{"node": "Production Inputs", "type": "main", "index": 0}]]},
        "Production Inputs": {"main": [[{"node": "Start Video Job", "type": "main", "index": 0}]]},
        "Start Video Job": {"main": [[{"node": "Form Poll Context", "type": "main", "index": 0}]]},
        "Form Poll Context": {"main": [[{"node": "Job Poll Context", "type": "main", "index": 0}]]},
        "Job Poll Context": {"main": [[{"node": "Wait", "type": "main", "index": 0}]]},
        "Wait": {"main": [[{"node": "Check Status", "type": "main", "index": 0}]]},
        "Check Status": {"main": [[{"node": "Is Done?", "type": "main", "index": 0}]]},
        "Is Done?": {
            "main": [
                [{"node": "Should Download MP4?", "type": "main", "index": 0}],
                [{"node": "Should Continue?", "type": "main", "index": 0}],
            ]
        },
        "Should Continue?": {
            "main": [
                [{"node": "Wait", "type": "main", "index": 0}],
                [{"node": "Job Failed", "type": "main", "index": 0}],
            ]
        },
        "Job Failed": {"main": [[{"node": "Notify Telegram Failure", "type": "main", "index": 0}]]},
        "Notify Telegram Failure": {"main": [[{"node": "Stop Failed Production", "type": "main", "index": 0}]]},
        "Should Download MP4?": {
            "main": [
                [{"node": "Download MP4", "type": "main", "index": 0}],
                [{"node": "Production Summary", "type": "main", "index": 0}],
            ]
        },
        "Download MP4": {"main": [[{"node": "Production Summary", "type": "main", "index": 0}]]},
        "Production Summary": {
            "main": [[
                {"node": "Should Upload to YouTube?", "type": "main", "index": 0},
                {"node": "Notify Telegram", "type": "main", "index": 0},
            ]]
        },
        "Should Upload to YouTube?": {"main": [[{"node": "Upload to YouTube", "type": "main", "index": 0}], []]},
        "Upload to YouTube": {"main": [[{"node": "Upload Summary", "type": "main", "index": 0}]]},
    }

    return {
        "id": str(NAMESPACE),
        "name": "Video Factory - Production",
        "nodes": nodes,
        "pinData": {},
        "connections": connections,
        "active": False,
        "settings": {
            "executionTimeout": 5400,
            "saveExecutionProgress": True,
            "saveManualExecutions": True,
            "callerPolicy": "workflowsFromSameOwner",
        },
    }


if __name__ == "__main__":
    print(json.dumps(build_workflow(), indent=2, ensure_ascii=True))
