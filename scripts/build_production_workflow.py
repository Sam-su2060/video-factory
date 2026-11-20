#!/usr/bin/env python3
"""Render the inactive hardened production export: python3 scripts/build_production_workflow.py > workflows/video-factory-production.json."""

from __future__ import annotations

import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5


NAMESPACE = uuid5(NAMESPACE_URL, "video-factory/production/v1")
STAGES_JS = (
    "['queue','research','architect','script','polish','text_checks','audio',"
    "'diagram','render','compress','enhance','mix_diagnostics','visual_qc','finalize']"
)
JOB_ID_JS = (
    "typeof $node[\"Check Status\"].json.job_id === 'string' "
    "&& $node[\"Check Status\"].json.job_id.length === 12 "
    "&& /^job_[0-9a-f]{8}$/.test($node[\"Check Status\"].json.job_id) "
    "? $node[\"Check Status\"].json.job_id : ''"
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


def _http_options(*, timeout: int, response_format: str | None = None) -> dict:
    response = {"neverError": False}
    if response_format == "file":
        response = {"responseFormat": "file", "outputPropertyName": "data", "neverError": False}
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


def _bool_dropdown_expr(field_name: str, *, default_true: bool = False) -> str:
    if default_true:
        return (
            f"={{{{ typeof $json.{field_name} === 'boolean' ? $json.{field_name} "
            f": ($json.{field_name} == null || String($json.{field_name}).trim() === '' "
            f"? true : String($json.{field_name}).trim().split(/\\s+/)[0].toLowerCase() === 'true') }}}}"
        )
    return (
        f"={{{{ typeof $json.{field_name} === 'boolean' ? $json.{field_name} "
        f": String($json.{field_name} ?? '').trim().split(/\\s+/)[0].toLowerCase() === 'true' }}}}"
    )


def build_workflow() -> dict:
    inputs_assignments = [
        _assignment(
            "Production Inputs",
            "topic",
            "string",
            '={{ $json.topic != null && String($json.topic).trim() ? String($json.topic).trim() : "AI Agents in Production: From Demo Magic to Reliable Systems" }}',
        ),
        _assignment(
            "Production Inputs",
            "target_duration_seconds",
            "number",
            "={{ (() => { const raw = $json.target_duration_seconds; if (typeof raw === 'number' && Number.isFinite(raw)) return raw; const m = String(raw ?? '').trim().match(/^(\\d+)/); return m ? Number(m[1]) : 60; })() }}",
        ),
        _assignment(
            "Production Inputs",
            "duration_minutes",
            "number",
            "={{ typeof $json.duration_minutes === 'number' && Number.isFinite($json.duration_minutes) ? $json.duration_minutes : 0 }}",
        ),
        _assignment(
            "Production Inputs",
            "spine_template",
            "string",
            "={{ (() => { const tok = String($json.spine_template ?? '').trim().split(/\\s+/)[0].toLowerCase(); return !tok || tok === 'auto' || tok === 'default' ? '' : tok; })() }}",
        ),
        _assignment(
            "Production Inputs",
            "visual_focus",
            "string",
            "={{ (() => { const tok = String($json.visual_focus ?? '').trim().split(/\\s+/)[0].toLowerCase(); return !tok || tok === 'auto' ? '' : tok; })() }}",
        ),
        _assignment(
            "Production Inputs",
            "theme_palette",
            "string",
            "={{ (() => { const tok = String($json.theme_palette ?? '').trim().split(/\\s+/)[0].toLowerCase(); return !tok || tok === 'auto' ? '' : tok; })() }}",
        ),
        _assignment(
            "Production Inputs",
            "script_model",
            "string",
            "={{ (() => { const tok = String($json.script_model ?? '').trim().split(/\\s+/)[0]; return !tok || tok === 'default' || tok === 'auto' ? '' : tok; })() }}",
        ),
        _assignment(
            "Production Inputs",
            "research_enabled",
            "string",
            "={{ (() => { if (typeof $json.research_enabled === 'boolean') return String($json.research_enabled); const tok = String($json.research_mode ?? '').trim().split(/\\s+/)[0].toLowerCase(); if (tok === 'off') return 'false'; if (tok.startsWith('on_')) return 'true'; return ''; })() }}",
        ),
        _assignment(
            "Production Inputs",
            "research_recency_days",
            "number",
            "={{ (() => { if (typeof $json.research_recency_days === 'number' && Number.isInteger($json.research_recency_days)) return $json.research_recency_days; const tok = String($json.research_mode ?? '').trim().split(/\\s+/)[0].toLowerCase(); const m = tok.match(/^on_(\\d+)d$/); return m ? Number(m[1]) : 0; })() }}",
        ),
        _assignment("Production Inputs", "audience", "string", "={{ String($json.audience ?? '').trim() }}"),
        _assignment(
            "Production Inputs",
            "key_points",
            "array",
            "={{ Array.isArray($json.key_points) ? $json.key_points : ($json.key_points ? String($json.key_points).split(/\\r?\\n|;/).map(s => s.trim()).filter(Boolean) : []) }}",
        ),
        _assignment("Production Inputs", "tone", "string", "={{ String($json.tone ?? '').trim() }}"),
        _assignment(
            "Production Inputs",
            "tts_voice",
            "string",
            "={{ (() => { const custom = String($json.tts_voice_custom ?? '').trim(); if (custom) return custom; const raw = String($json.tts_voice ?? '').trim(); if (!raw) return 'am_liam'; const tok = raw.split(/\\s+/)[0]; return tok === 'server_default' ? '' : tok; })() }}",
        ),
        _assignment(
            "Production Inputs",
            "tts_speed",
            "number",
            "={{ (() => { const raw = $json.tts_speed; if (typeof raw === 'number' && Number.isFinite(raw)) return raw; const tok = String(raw ?? '').trim().split(/\\s+/)[0]; const n = tok ? Number(tok) : NaN; return Number.isFinite(n) ? n : 1.1; })() }}",
        ),
        _assignment(
            "Production Inputs",
            "tts_provider",
            "string",
            "={{ (() => { const tok = String($json.tts_provider ?? '').trim().split(/\\s+/)[0].toLowerCase(); return !tok || tok === 'auto' ? '' : tok; })() }}",
        ),
        _assignment("Production Inputs", "presenter", "string", "={{ String($json.presenter ?? '').trim() }}"),
        _assignment("Production Inputs", "call_to_action", "string", "={{ String($json.call_to_action ?? '').trim() }}"),
        _assignment("Production Inputs", "description_footer", "string", "={{ String($json.description_footer ?? '').trim() }}"),
        _assignment("Production Inputs", "seed_sources", "array", []),
        _assignment("Production Inputs", "draft", "boolean", _bool_dropdown_expr("draft")),
        _assignment("Production Inputs", "background_music", "boolean", _bool_dropdown_expr("background_music")),
        _assignment("Production Inputs", "captions_enabled", "boolean", _bool_dropdown_expr("captions_enabled", default_true=True)),
        _assignment("Production Inputs", "three_pilot_enabled", "boolean", _bool_dropdown_expr("three_pilot_enabled")),
        _assignment("Production Inputs", "render_drawio_diagrams", "boolean", _bool_dropdown_expr("render_drawio_diagrams")),
        _assignment("Production Inputs", "delivery_targets", "array", []),
        _assignment("Production Inputs", "telegram_chat_id", "string", ""),
        _assignment("Production Inputs", "download_mp4", "boolean", True),
        _assignment("Production Inputs", "upload_to_youtube", "boolean", _bool_dropdown_expr("upload_to_youtube")),
        _assignment("Production Inputs", "upload_thumbnail", "boolean", True),
        _assignment("Production Inputs", "upload_captions", "boolean", True),
        _assignment("Production Inputs", "youtube_privacy_status", "string", "private"),
        _assignment(
            "Production Inputs",
            "youtube_category_id",
            "string",
            "={{ (() => { const tok = String($json.youtube_category_id ?? '').trim().split(/\\s+/)[0]; return /^\\d{1,2}$/.test(tok) ? tok : '28'; })() }}",
        ),
        _assignment(
            "Production Inputs",
            "caption_language",
            "string",
            "={{ (() => { const tok = String($json.caption_language ?? '').trim().split(/\\s+/)[0]; return tok || 'en'; })() }}",
        ),
        _assignment(
            "Production Inputs",
            "caption_name",
            "string",
            "={{ (() => { const explicit = String($json.caption_name ?? '').trim(); if (explicit) return explicit; const rawLang = String($json.caption_language ?? '').trim(); const m = rawLang.match(/\\(([^)]+)\\)/); return m ? m[1].trim() : 'English'; })() }}",
        ),
        _assignment("Production Inputs", "youtube_made_for_kids", "boolean", False),
        _assignment("Production Inputs", "youtube_dry_run", "boolean", False),
        _assignment("Production Inputs", "poll_started_at_ms", "number", "={{ Date.now() }}"),
    ]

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
                "0 (Auto - let Architect decide)",
                "60 (1 min)",
                "90 (1.5 min)",
                "120 (2 min)",
                "180 (3 min)",
                "240 (4 min)",
                "300 (5 min)",
                "420 (7 min)",
                "600 (10 min)",
            ],
            default_value="60 (1 min)",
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
            ],
        ),
        _form_dropdown_field(
            "script_model",
            "Script LLM Model",
            [
                "default (Server default - GPT-4o)",
                "openai/gpt-4o",
                "openai/gpt-4o-mini",
                "anthropic/claude-sonnet-4",
                "google/gemini-2.5-pro",
                "google/gemini-2.5-flash",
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
            "captions_enabled",
            "Burned-in Captions",
            ["true (On - Burned-in captions)", "false (Off)"],
        ),
        _form_dropdown_field(
            "three_pilot_enabled",
            "3D Architecture Scenes (Experimental, slower)",
            [
                "false (Off - Fast 2D render, default)",
                "true (On - Experimental 3D scene, slower)",
            ],
        ),
        _form_dropdown_field(
            "render_drawio_diagrams",
            "Diagram Engine",
            [
                "false (Off - Sleek Remotion diagrams, default)",
                "true (On - Static Draw.io assets)",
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

    start_body = """={{ JSON.stringify($execution?.id && $workflow?.id ? {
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
    ...($json.script_model && String($json.script_model).trim() && !['auto', 'default'].includes(String($json.script_model).trim().toLowerCase()) ? { script_model: String($json.script_model).trim() } : {}),
    ...($json.research_enabled === true || String($json.research_enabled ?? '').trim().toLowerCase() === 'true' ? { research_enabled: true } : ($json.research_enabled === false || String($json.research_enabled ?? '').trim().toLowerCase() === 'false' ? { research_enabled: false } : {})),
    ...(typeof $json.research_recency_days === 'number' && Number.isInteger($json.research_recency_days) && $json.research_recency_days > 0 ? { research_recency_days: $json.research_recency_days } : {}),
    ...($json.visual_focus && String($json.visual_focus).trim() && String($json.visual_focus).trim().toLowerCase() !== 'auto' ? { visual_focus: String($json.visual_focus).trim().toLowerCase() } : {}),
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
  } : {}) }}"""

    upload_body = """={{ JSON.stringify({
    job_id: $json.job_id,
    privacy_status: "private",
    category_id: $node["Production Inputs"].json["youtube_category_id"] || "28",
    caption_language: $node["Production Inputs"].json["caption_language"] || "en",
    caption_name: $node["Production Inputs"].json["caption_name"] || "English",
    made_for_kids: $node["Production Inputs"].json["youtube_made_for_kids"] === true,
    dry_run: $node["Production Inputs"].json["youtube_dry_run"] === true,
    upload_thumbnail: $node["Production Inputs"].json["upload_thumbnail"] === true,
    upload_captions: $node["Production Inputs"].json["upload_captions"] === true,
    timeout: 600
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
            "position": [220, 140],
            "webhookId": _uid("Production Form/webhook"),
        },
        {
            "parameters": {},
            "id": _uid("Manual Trigger"),
            "name": "Manual Trigger",
            "type": "n8n-nodes-base.manualTrigger",
            "typeVersion": 1,
            "position": [220, 420],
        },
        {
            "parameters": {"options": {}, "assignments": {"assignments": inputs_assignments}},
            "id": _uid("Production Inputs"),
            "name": "Production Inputs",
            "type": "n8n-nodes-base.set",
            "typeVersion": 3.4,
            "position": [540, 300],
            "notes": (
                "Hardened production workflow (inactive template; upload_to_youtube defaults false, private-only, bounded 85m poll limit). "
                "If Published/Active: open https://clawsrv.tail6629b1.ts.net:51443/form/video-factory directly (no timeout, runs full workflow). "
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
            "position": [820, 300],
            "retryOnFail": False,
        },
        {
            "parameters": {"amount": 90, "unit": "seconds"},
            "id": _uid("Wait"),
            "name": "Wait",
            "type": "n8n-nodes-base.wait",
            "typeVersion": 1,
            "position": [1080, 300],
        },
        {
            "parameters": {
                "method": "GET",
                "url": '=http://10.0.2.2:50092/videojob/status/{{$node["Start Video Job"].json["job_id"]}}?view=preview',
                "sendHeaders": True,
                "headerParameters": bridge_headers,
                "options": _http_options(timeout=30000),
            },
            "id": _uid("Check Status"),
            "name": "Check Status",
            "type": "n8n-nodes-base.httpRequest",
            "typeVersion": 4.2,
            "position": [1340, 300],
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
            "position": [1600, 300],
        },
        {
            "parameters": {
                "conditions": {
                    "boolean": [{
                        "value1": "={{ ['queued', 'processing', 'running'].includes($json.status) && Number.isFinite($node[\"Production Inputs\"].json.poll_started_at_ms) && Date.now() - $node[\"Production Inputs\"].json.poll_started_at_ms < 5100000 && $runIndex < 55 }}",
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
            "position": [2160, 500],
        },
        {
            "parameters": {
                "errorMessage": "Video Factory production job did not complete. Check job_id, stage, and outcome in Job Failed.",
            },
            "id": _uid("Stop Failed Production"),
            "name": "Stop Failed Production",
            "type": "n8n-nodes-base.stopAndError",
            "typeVersion": 1,
            "position": [2400, 500],
        },
        {
            "parameters": {
                "conditions": {
                    "boolean": [{
                        "value1": '={{ $node["Production Inputs"].json["download_mp4"] === true }}',
                        "value2": True,
                    }],
                },
            },
            "id": _uid("Should Download MP4?"),
            "name": "Should Download MP4?",
            "type": "n8n-nodes-base.if",
            "typeVersion": 1,
            "position": [1740, 180],
        },
        {
            "parameters": {
                "url": '=http://10.0.2.2:50092/videojob/download/{{$node["Start Video Job"].json["job_id"]}}',
                "sendHeaders": True,
                "headerParameters": bridge_headers,
                "options": _http_options(timeout=600000, response_format="file"),
            },
            "id": _uid("Download MP4"),
            "name": "Download MP4",
            "type": "n8n-nodes-base.httpRequest",
            "typeVersion": 4.2,
            "position": [1880, 300],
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
            "position": [2160, 300],
        },
        {
            "parameters": {
                "conditions": {
                    "boolean": [{
                        "value1": '={{ $node["Production Inputs"].json["upload_to_youtube"] === true }}',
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
        "Production Form": {"main": [[{"node": "Production Inputs", "type": "main", "index": 0}]]},
        "Manual Trigger": {"main": [[{"node": "Production Inputs", "type": "main", "index": 0}]]},
        "Production Inputs": {"main": [[{"node": "Start Video Job", "type": "main", "index": 0}]]},
        "Start Video Job": {"main": [[{"node": "Wait", "type": "main", "index": 0}]]},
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
        "Job Failed": {"main": [[{"node": "Stop Failed Production", "type": "main", "index": 0}]]},
        "Should Download MP4?": {
            "main": [
                [{"node": "Download MP4", "type": "main", "index": 0}],
                [{"node": "Production Summary", "type": "main", "index": 0}],
            ]
        },
        "Download MP4": {"main": [[{"node": "Production Summary", "type": "main", "index": 0}]]},
        "Production Summary": {"main": [[{"node": "Should Upload to YouTube?", "type": "main", "index": 0}]]},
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
