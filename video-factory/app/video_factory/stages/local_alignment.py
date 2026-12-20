"""Optional English forced alignment on final section audio. Heavy imports stay in the worker."""
from collections import Counter
import hashlib
import json
import math
import os
import re
import subprocess
from pathlib import Path
import sys

MODEL = "wav2vec2_fairseq_base_ls960_asr_ls960.pth"
SHA256 = "488fd4f16de84438ffc945334278c1b9fb9b7159a806c1080b16111a958c945d"


_ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
_CARDINAL = {word: i for i, word in enumerate(_ONES)}
_CARDINAL.update({word: 20 + i * 10 for i, word in enumerate(_TENS)})


def _numbers(text):
    """Keep values in order. Do not guess at a missing or ambiguous word."""
    tokens = re.findall(r"[a-z]+|\d+(?:\.\d+)*", text.casefold())
    values = []
    i = 0
    while i < len(tokens):
        word = tokens[i]
        i += 1
        if word in _CARDINAL:
            value = _CARDINAL[word]
            if word in _TENS and i < len(tokens) and 0 < _CARDINAL.get(tokens[i], 10) < 10:
                value += _CARDINAL[tokens[i]]
                i += 1
            word = str(value)
        elif not word[0].isdigit():
            continue
        if i + 1 < len(tokens) and tokens[i] == "point" and tokens[i+1] in _ONES[:10]:
            word += "."
            i += 1
            while i < len(tokens) and tokens[i] in _ONES[:10]:
                word += str(_CARDINAL[tokens[i]])
                i += 1
        values.append(word)
    return values


def _cardinal(n):
    if n < 20:
        return [_ONES[n]]
    if n < 100:
        return [_TENS[n // 10 - 2]] + ([_ONES[n % 10]] if n % 10 else [])
    for size, name in ((1_000_000, "million"), (1000, "thousand"), (100, "hundred")):
        if n >= size:
            return _cardinal(n // size) + [name] + (_cardinal(n % size) if n % size else [])


def spoken_token(token):
    """The words heard for one written token. The aligner's alphabet has no digits, so it would skip them."""
    if not re.search(r"[0-9]", token):
        return [token]
    unit = next((name for sign, name in (("$", "dollars"), ("\u00a3", "pounds"), ("\u20ac", "euros")) if sign in token), "")
    said = []
    for number, other in re.findall(r"([0-9][0-9,]*(?:\.[0-9]+)?)|([^\W\d_]+|%)", token):
        if other:
            said.append("percent" if other == "%" else other)
            continue
        whole, _, decimals = number.replace(",", "").partition(".")
        if len(whole) > 9 or (whole[0] == "0" and len(whole) > 1):
            said.extend(_ONES[int(d)] for d in whole)
        elif not decimals and "," not in number and re.fullmatch(r"(?:1[1-9]|20[1-9])[0-9]{1,2}", whole) and len(whole) == 4:
            said.extend(_cardinal(int(whole[:2])) + (_cardinal(int(whole[2:])) if whole[2:] != "00" else ["hundred"]))
        else:
            said.extend(_cardinal(int(whole)))
        if len(decimals) == 2 and unit and decimals != "00":
            said.extend([unit, "and"] + _cardinal(int(decimals)) + ["cents" if unit != "pounds" else "pence"])
            unit = ""
        elif decimals:
            said.append("point")
            said.extend(_ONES[int(d)] for d in decimals)
    return said + ([unit] if unit else [])


def joined_words(tokens, groups, words):
    """Fold the timings of the spoken words back onto the written tokens they came from."""
    if len(words) != sum(len(g) for g in groups):
        return words
    at, result = 0, []
    for token, group in zip(tokens, groups):
        part = words[at:at + len(group)]
        at += len(group)
        result.append(dict(word=token, start=part[0]["start"], end=part[-1]["end"],
                           score=sum(w["score"] for w in part) / len(part)))
    return result


def easily_confused(text):
    """Values that differ only by -teen or -ty. Other recognizer differences are mostly spelling."""
    return Counter(v for v in _numbers(text) if v.isdigit() and (13 <= int(v) <= 19 or int(v) in range(30, 100, 10)))


def speech_check(text, transcript):
    """Advisory comparison against blind recognition. Never certify pronunciation."""
    if not isinstance(transcript, str) or not transcript.strip() or len(transcript) > 16000:
        return {"status": "unmeasured"}
    expected = _numbers(text)
    names = re.findall(r"\b[A-Za-z]{2,32}\b", text)
    names = sorted({n for n in names if sum(c.isupper() for c in n) >= 2})
    if not expected and not names:
        return {"status": "not_applicable"}
    heard = _numbers(transcript)
    letters = re.sub("[^a-z]", "", transcript.casefold())
    missing = [n for n in names if n.casefold() not in letters]
    if expected != heard or missing:
        return {"status": "review", "expected": expected, "recognized": heard, "missing_names": missing,
                "misheard_numbers": sorted((easily_confused(text) - easily_confused(transcript)).elements())}
    return {"status": "no_discrepancy", "misheard_numbers": []}


def _validated(prep, result, duration):
    from ..providers.tts import ALIGNMENT_SCHEMA_VERSION, validate_normalized_alignment

    records = result["words"]
    if not isinstance(records, list) or len(records) != len(prep["words"]) or not records:
        raise ValueError("word_count")
    words = []
    scores = []
    for expected, record in zip(prep["words"], records):
        if not isinstance(record, dict) or record["word"] != expected["text"]:
            raise ValueError("word_text")
        start, end, score = (record[k] for k in ("start", "end", "score"))
        if (not all(type(x) in (int, float) and math.isfinite(x) for x in (start, end, score))
                or not 0 <= score <= 1 or not 0 <= start < end <= duration):
            raise ValueError("word_timing")
        scores.append(score)
        word = {k: expected[k] for k in ("word_id", "index", "text", "spoken_span",
                                         "display_span", "display_text", "mapping_id")}
        words.append(dict(word, start_seconds=start, end_seconds=end))
    # Conservative section guard. A high score alone cannot certify pronunciation.
    if sum(scores) / len(scores) < 0.5:
        raise ValueError("low_confidence")
    # Narration is trimmed, so speech left over after the last word means the words were placed too early.
    if duration - words[-1]["end_seconds"] > 2:
        raise ValueError("unplaced_speech")
    alignment = {k: prep[k] for k in ("display_text_sha256", "spoken_text_sha256",
                                      "glossary_version", "glossary_sha256")}
    alignment.update(schema_version=ALIGNMENT_SCHEMA_VERSION, section_id=prep["id"], words=words,
                     word_count=len(words), start_seconds=words[0]["start_seconds"],
                     end_seconds=words[-1]["end_seconds"])
    return validate_normalized_alignment(alignment, prep, max_duration_seconds=duration)


def align_sections(sections, prepared, audio_dir, *, home, runner, language, only=None):
    """Apply accepted sections independently. Provider timing and speech receipts stay intact."""
    from ..providers.tts import file_artifact, SpeechContractError

    report = {"engine": "whisperx-en", "model_sha256": SHA256, "sections": []}
    tasks = []
    for index, section in enumerate(sections):
        entry = {"id": section["id"], "status": "estimated"}
        report["sections"].append(entry)
        prep = prepared[index]
        if only is not None and index not in only:
            entry["reason"] = "not_requested"
            continue
        if section.get("normalized_alignment") or prep.get("normalized_alignment"):
            entry["status"] = "provider"
            continue
        if language.split("-")[0].lower() != "en":
            entry["reason"] = "unsupported_language"
            continue
        duration = section.get("audio_duration_seconds", 0)
        if (prep["id"] != section["id"] or not 0 < duration <= 90 or len(prep["text"]) > 4000):
            entry["reason"] = "ineligible"
            continue
        try:
            info = file_artifact(audio_dir / f"section_{index}.mp3")
        except SpeechContractError:
            entry["reason"] = "audio_unavailable"
            continue
        tasks.append(dict(index=index, text=prep["text"], **info))
        entry.update(audio_sha256=info["sha256"], spoken_text_sha256=prep["spoken_text_sha256"],
                     reason="worker_unavailable")
    if not tasks:
        return report
    root = Path(home)
    python = root / "align-env/bin/python"
    if not root.is_absolute() or not python.is_file():
        return report
    try:
        process = runner([str(python), "-I", str(Path(__file__).resolve()), str(root / "models")],
                         min(300, 45 + len(tasks) * 8), input_text=json.dumps(tasks))
        if process.returncode or len(process.stdout) > 4_000_000:
            return report
        results = json.loads(process.stdout)
        if not isinstance(results, list) or len(results) != len(tasks):
            return report
    except (OSError, ValueError, subprocess.SubprocessError):
        return report
    for task, result in zip(tasks, results):
        i = task["index"]
        entry = report["sections"][i]
        try:
            if (not isinstance(result, dict) or result["index"] != i or result["sha256"] != task["sha256"]
                    or file_artifact(audio_dir / f"section_{i}.mp3")["sha256"] != task["sha256"]):
                raise ValueError("changed_input")
            section = sections[i]
            entry["speech_check"] = speech_check(task["text"], result.get("transcript"))
            aligned = _validated(prepared[i], result, section["audio_duration_seconds"])
        except (KeyError, TypeError, ValueError, SpeechContractError):
            entry["reason"] = "rejected_alignment"
            continue
        section.update(normalized_alignment=aligned, alignment_source="processed_audio")
        entry.pop("reason")
        entry.update(status="aligned", words=len(aligned["words"]))
    return report


def _worker(root):
    # This path uses provisioned, hash-checked weights only. No model downloads in a job.
    weights = root / "torch/hub/checkpoints" / MODEL
    with weights.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != SHA256:
            raise ValueError("model_hash")
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["NLTK_DATA"] = str(root / "nltk")
    import nltk
    import torch
    from whisperx.alignment import align, load_align_model, load_audio

    nltk.data.path[:] = [os.environ["NLTK_DATA"]]
    nltk.data.load("tokenizers/punkt_tab/english.pickle")
    torch.set_num_threads(min(3, os.cpu_count() or 1))
    model, metadata = load_align_model("en", "cpu", model_name="WAV2VEC2_ASR_BASE_960H",
                                       model_dir=str(weights.parent), model_cache_only=True)
    labels = {v: k for k, v in metadata["dictionary"].items()}
    results = []
    for task in json.load(sys.stdin):
        try:
            path = Path(task["path"])
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            if digest != task["sha256"]:
                raise ValueError("audio_hash")
            pcm = load_audio(str(path))
            tokens = task["text"].split()
            groups = [spoken_token(token) for token in tokens]
            segment = {"text": " ".join(w for g in groups for w in g), "start": 0, "end": len(pcm) / 16000}
            with torch.inference_mode():
                words = align([segment], model, metadata, pcm, "cpu")["word_segments"]
            words = joined_words(tokens, groups, words)
            # Decode the take without the script. Keep timing if recognition fails.
            transcript = None
            try:
                with torch.inference_mode():
                    scores = model(torch.from_numpy(pcm).unsqueeze(0))[0][0]
                    ids = scores.argmax(dim=-1).unique_consecutive().tolist()
                    transcript = "".join(labels[i] for i in ids if i).replace("|", " ")
            except (RuntimeError, ValueError, KeyError, IndexError):
                pass
            results.append(dict(index=task["index"], sha256=digest, words=words, transcript=transcript))
        except (OSError, ValueError, RuntimeError, KeyError, IndexError):
            results.append(None)
    json.dump(results, sys.stdout, allow_nan=False)


if __name__ == "__main__":
    _worker(Path(sys.argv[1]))
