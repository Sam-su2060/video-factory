# Local English word alignment

The optional worker reads final processed English Kokoro MP3s and the exact prepared script. It loads one WhisperX alignment model per job. Existing provider timing wins. Each accepted section uses the shared normalized alignment contract. The private `local_alignment.json` lists statuses, model and input hashes. A rejection, missing installation or timeout leaves the existing pause estimates available.

For a separate Linux CPU test installation, choose a new private directory, install FFmpeg and run these commands there. Provisioning needs network access. The job itself uses local weights and tokenizer data. The worker also uses the same wav2vec2 weights to recognize speech without supplying the script. It needs neither a separate Whisper transcription model nor diarization.

```bash
uv venv --python 3.11 align-env
uv pip install --python align-env/bin/python --index https://download.pytorch.org/whl/cpu torch==2.8.0+cpu torchaudio==2.8.0+cpu
uv pip install --python align-env/bin/python --no-deps whisperx==3.8.6
uv pip install --python align-env/bin/python transformers==4.57.6 pandas==2.3.3 nltk==3.10.4 huggingface-hub==0.36.2
TORCH_HOME="$PWD/models/torch" NLTK_DATA="$PWD/models/nltk" align-env/bin/python -I - <<'PY'
import nltk, os
from whisperx.alignment import load_align_model
nltk.download("punkt_tab", download_dir=os.environ["NLTK_DATA"], raise_on_error=True)
load_align_model("en", "cpu")
PY
```

For local tests, set `VIDEO_FACTORY_ALIGNER_HOME` to the absolute directory containing `align-env` and `models`. Verify that the service can read the files and execute the interpreter. Keep the environment and models outside the release tree.

The worker checks the pinned English checkpoint digest before inference. Sections over 90 seconds or 4,000 characters stay on estimates. The parent checks every word, monotonic bounds, mean alignment score and audio identity. These checks reject malformed timings but cannot prove exact onset or pronunciation. Review representative recordings before broad activation.

## Production configuration and rollback

The service drop-in `/etc/systemd/system/video-factory.service.d/30-word-alignment.conf` sets `CONTAINERS_CONF_OVERRIDE` to `/var/lib/video-factory/aligners/whisperx-3.8.6-cpu-488fd4f16de8.conf`. This applies only to Video Factory. The Podman configuration mounts the adjacent versioned directory at `/opt/video-factory-aligner` with `ro,nosuid,nodev` and sets `VIDEO_FACTORY_ALIGNER_HOME` to that path inside the container.

The directory contains a private Python 3.11 runtime, the CPU environment, the pinned weights and English tokenizer files. Run `sha256sum --check --quiet SHA256SUMS` inside the directory to verify its inventory. The host owns the runtime and model as root. Only the `models/nltk` subtree belongs to `openclawsvc`, with directories at 0555 and files at 0444. Rootless Podman maps that account to the container user. NLTK refuses tokenizer files owned by an unmapped account. Keep the mount read-only and retain NLTK's ownership checks.

The service configuration survives a release rollback. For an approved change to disable the worker, move just the drop-in to a new private backup directory outside the unit search path and run `sudo systemctl daemon-reload`. Then choose one guarded activation from the repository root.

- To keep the code, run `sudo env RELEASE="$(readlink -f /var/lib/video-factory/current)" bash scripts/deploy_video_factory_overrides.sh`. Selecting the same release retains the previous pointer.
- To restore the previous code too, verify the target of `/var/lib/video-factory/previous` first and run `sudo env ROLLBACK=1 bash scripts/deploy_video_factory_overrides.sh`.

Check that the new container has neither the worker environment variable nor the mount. Verify health, open admission and a Studio preview plan. To re-enable the worker, verify the inventory, restore the drop-in, reload systemd and repeat the guarded activation of the current release. Test accepted word timings and recognition on known audio before relying on the results.

## Reading the review

- Alignment matches the supplied words to the audio. A second pass decodes the recording without the script. The two passes share a model and can share errors.
- The worker compares ordered English numbers, spoken decimals and selected capitalized names or acronyms. It records `speech_check` in each private section report and discards the full recognition transcript after comparison.
- `review` points to a possible discrepancy. `unmeasured` means recognition was unavailable. `not_applicable` means there were no recognized targets in the script. `no_discrepancy` means this check matched the targets it could extract. None of these statuses certifies the take.
- Listen to the original phrase before changing it. For a confirmed mismatch, separate the count and total into short sentences, retain claim links, regenerate the affected take and rebuild timing, captions and reviews. Confirm the result by listening.
- The timeline records the caption reading limit. Embedded captions and SRT use the same display windows. A fast phrase can extend into a pause or up to a third of a second into the next word while that word is still audible. Original word onsets remain available for highlighting. A cue that cannot fit still reports excess reading speed.
