"""Prepare optional, quiet synthesized effects for a private offline comparison."""
import io
import math
from pathlib import Path
import struct
import uuid
import wave

from ..state import atomic_write_json, read_json
from .av_review import review_picture
from .normalize import video_manifest
from .sound import ACCENT_VERSION, POLICY, SoundMixError, _artifact, _local

# Start and end frequencies in Hz. Smooth attacks keep consonants intelligible.
TONES = {"send": (440, 620), "transfer": (440, 620), "store": (540, 330),
         "inspect": (560, 680), "reduce": (660, 440)}
SAMPLES = 4800


def accent_cues(timeline):
    events = []
    previous = -60
    for section in timeline["sections"]:
        if section["timing_mode"] != "word_aligned":
            continue
        for cue in section["narration_cues"]:
            action = cue.get("action") or {}
            if action.get("kind") not in TONES:
                continue
            frame = action["frame"]
            if frame - previous < 60 or frame + 3 > section["end_frame"]:
                continue
            events.append({"asset_id": action["kind"], "start_frame": frame, "source_start_sample": 0,
                           "duration_samples": SAMPLES, "gain_db": -26 if action["kind"] == "reduce" else -29})
            previous = frame
    cap = POLICY["max_sfx_cues"]
    if len(events) > cap:
        return [events[round(i * (len(events) - 1) / (cap - 1))] for i in range(cap)]
    return events


def _tone(kind):
    start, stop = TONES[kind]
    raw = bytearray()
    for n in range(SAMPLES):
        p = n / (SAMPLES - 1)
        phase = 2 * math.pi * n / 48000 * (start + (stop - start) * p / 2)
        envelope = math.sin(math.pi * min(1, p / .12) / 2) ** 2 * (1 - p) ** 3
        value = round(20000 * envelope * math.sin(phase))
        raw.extend(struct.pack("<hh", value, value))
    data = io.BytesIO()
    with wave.open(data, "wb") as stream:
        stream.setparams((2, 2, 48000, 0, "NONE", ""))
        stream.writeframes(raw)
    return data.getvalue()


def prepare_accents(job_dir, narration, runner):
    """Caller holds the inactive job lock and explicitly identifies a narration-only master."""
    root = Path(job_dir).resolve()
    master = _local(root, narration, r"[A-Za-z0-9_-][A-Za-z0-9_.-]*\.mp4")
    binding = _artifact(master, 2 * 1024**3)
    timeline = read_json(root / "timeline.json")
    if review_picture(timeline, read_json(root / "props.json"))["status"] != "pass":
        raise SoundMixError("inconsistent_accent_timeline")
    cues = accent_cues(timeline)
    if not cues:
        raise SoundMixError("no_aligned_accent_events")
    frames = video_manifest(master, runner, 60)["frames"]
    if (frames not in (timeline["total_duration_frames"], timeline["outro"]["start_frame"])
            or frames < 90 or binding != _artifact(master, 2 * 1024**3)):
        raise SoundMixError("accent_master_mismatch")
    for name in ("licenses", "assets"):
        directory = root / name
        if directory.is_symlink():
            raise SoundMixError("unsafe_accent_directory")
        directory.mkdir(mode=0o700, exist_ok=True)
    batch = "accents-" + uuid.uuid4().hex
    note = root / "licenses" / (batch + ".txt")
    with note.open("xb") as out:
        out.write(b"Original sine sweeps synthesized locally for offline listening tests. No third-party samples. No rights review.\n")
    rights = dict(license_id="LicenseRef-Synthetic-Preview", license_path=str(note.relative_to(root)),
                  license_sha256=_artifact(note, 65536)["sha256"], rightsholder="Unverified",
                  attribution="Generated sine sweeps", usage_declaration="Private offline comparison only",
                  review_status="not_run")
    assets = []
    for kind in sorted({cue["asset_id"] for cue in cues}):
        audio = root / "assets" / f"{batch}-{kind}.wav"
        with audio.open("xb") as out:
            out.write(_tone(kind))
        assets.append(dict(id=kind, path=str(audio.relative_to(root)), role="sfx", rights=rights,
                           sha256=_artifact(audio, 65536)["sha256"], origin="synthetic_fixture"))
    manifest = root / f"{batch}.json"
    atomic_write_json(manifest, dict(schema_version=1, manifest_version=ACCENT_VERSION, mode="offline_fixture",
        narration=dict(path=narration, sha256=binding["sha256"], content_declaration="narration_only",
                       total_frames=frames), assets=assets, music=None, sfx=cues))
    return manifest
