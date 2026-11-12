# Video Factory Offline Shiki Token, Diff/Line Focus, and Terminal Recording Trial (G1e)

## Purpose & Scope

`tests/run_code_terminal_trial.py` (`g1e-offline-code-terminal-v1`) is an offline, test-only trial helper that evaluates:

1. **Precomputed Shiki-Compatible Token Artifacts (`shiki-precomputed-tokens-v1`):**
   - Verifies that `video-factory/remotion/package-lock.json` remains unchanged (`locked_package_count: 233`, `shiki_installed: false`, `xterm_installed: false`, `asciinema_installed: false`) without unapproved package installations or network fetches.
   - Precomputes deterministic `ThemedToken` arrays (`content`, `#RRGGBB` `color`, `font_style` `0..7`, `scope`) under `github-dark-default` for allowlisted languages (`python`, `typescript`, `yaml`, `json`, `bash`, `sql`, `rust`, `toml`, `dockerfile`).
   - Enforces **exact source reconstruction**: concatenating token `content` across all lines must match the original source text and `source_sha256` byte-for-byte, preserving blank lines and indentation while refusing ellipsis (`...` / `…`) truncation.
   - Enforces the phone-reading density budget from `video-factory/remotion/src/theme/tokens.ts` (`FONT_SIZE_BODY = 36`, `width = 1430`, `max_lines = 10`, `rows = 8`).
   - Validates unified diff annotations (`diff_op` in `context`, `add`, `remove`, `modify`) and progressive beat focus windows (`start_line..end_line` and `diff_focus_lines`), producing **63** semantic colored tokens on the 14-line atomic-publication sample compared with **6** colored tokens from the existing regex splitter (`renderHighlightedCode`).

2. **Maintained Deterministic Terminal Recordings & Approved-Command Sandboxing (`terminal-recording-v1`):**
   - **Never executes arbitrary generated commands:** `validate_command_admission` rejects any string or command spec not bound to `APPROVED_TERMINAL_FIXTURES`, explicitly refusing shell metacharacters (`;`, `|`, `&&`, `` ` ``, `$(`, `>`, `<`), network tools (`curl`, `wget`, `ssh`, `nc`), container/socket access (`docker`, `podman`, `kubectl`, `docker.sock`, `podman.sock`), secret inspection (`bws`, `printenv`, `env`, `/run/video-factory`, `OPENAI_API_KEY`), and destructive commands (`rm`, `mv`, `cp`, `dd`, `chmod`).
   - Validates asciicast-v2-compatible deterministic terminal recordings (`width: 88`, `height: 18`, `timestamp: 0`, `env: {"LANG": "C.UTF-8", "TERM": "xterm-256color"}`), rejecting non-monotonic timestamps, raw ANSI cursor/clear escapes, secret/socket substrings, and lines exceeding the `FONT_SIZE_BODY = 36` terminal row density budget (`width = 1480`, `max_lines = 2`).
   - Executes approved deterministic fixtures inside the pinned container image under `--pull=never --network=none --http-proxy=false --read-only --read-only-tmpfs=false --userns=host --user=1000:1000 --cap-drop=ALL --security-opt=no-new-privileges` with a clean environment allowlist (`PATH`, `HOME`, `LANG`, `TERM`, `TZ`, `SOURCE_DATE_EPOCH`) and zero host-secret or socket mounts.

## Reproduction

Run the unit test suite (no container or network required):

```bash
python3 -B -m unittest tests/test_code_terminal_trial.py -v
```

Run the isolated container trial against the pinned local image:

```bash
python3 -B tests/run_code_terminal_trial.py \
  --image sha256:981bc8b117c2e757b652bb36d77727fa1a9df938a3842e24f58c5755c28c2079
```

## Verified Trial Summary (2026-11-12)

- **Report Path (ephemeral):** `/tmp/opencode/code-terminal-trial-44plztlu/report.json`
- **Report SHA256:** `377c23f889c2850310816b48b925d3098398872eb9f0ab4e53a7868e12bafece`
- **Report Digest:** `6d48b49bc075fd03656f5359b29551a0a05a41073129816e64d8a73795144dbd`
- **Bound Source Hashes:**
  - `AgentSkillsVideo.tsx`: `2d1ccd96ffbba72123232d7aa03912163a91492fcd1fde0f5c43f0980f9a2651`
  - `ProgressiveFocus.tsx`: `dcff9fa46366894275fda690849da22bae60b7603461a85124337791c0ee24b9`
  - `package-lock.json`: `934f842bd22583bbf0d22a655dfcb9f521e43e8b54bf18800ddb5628afddb1f2`
  - `package.json`: `dee67460453cff544e6bf37e25b6b2b77e255b405d3665bc4540989334363874`
  - `run_code_terminal_trial.py`: `09f726cfdc5ecfc5de700f0cb27b767a0938bb09c875ac9799bd1011f9a8eb13`
  - `tokens.ts`: `fc2008a1d6f6bbf3b1a8c670e0ac43f6ff252268c9b04368551dbf2c868945e8`
  - `visualBeats.ts`: `46f9778ca2a30ad915cae19167933bc3fee1a80a20be57717f3a72d5d12618c1`
- **Key Measurements:**
  - **Shiki Token & Diff Focus:** `artifact_sha256: 214eebd2c3dd5bef2ddae308e106ba97fce5cf05118f2298e3403ce448e00d10`, `14` lines, `63` semantic tokens vs `6` regex baseline tokens, `beat_focus_1` (`window 2-9/14`, lines `4..8`, diff focus `[6, 8]`, `markup_sha256: 5c9cc6d788df...`) -> `beat_focus_2` (`window 6-13/14`, lines `8..13`, diff focus `[8..13]`, `markup_sha256: 58129cda27f6...`).
  - **Deterministic Terminal Recording:** `recording_sha256: 51210b38372abf485cbda6602e7716be1089912f634ca755cee5ee54b46a50bb`, `2` approved fixtures (`vf-lease-verify-v1` stdout SHA256 `a54d18d1407a...`, `vf-bundle-key-verify-v1` stdout SHA256 `f03e53c23692...`) matching identically across repeated host and isolated container runs; `7` unsafe command classes refused.
  - **Container Isolation & Remotion React SSR:** Confirmed `uid: 1000`, `gid: 1000`, `root_readonly: true`, `cap_eff: true` (`CapEff == 0`), `no_new_privs: true`, `interfaces: ["lo"]`, `leaked_env_keys: []`, `visible_sockets: []`, and real Node 24 + TypeScript + React `renderToStaticMarkup` verification (`mode: "node_react_ssr"`, `font_size_body: 36`, `code_focus_shifted: true`, `term_focus_shifted: true`).
  - **Qualification Status:** `status: "unknown"`, `upload_eligible: false`, `production_adoption_recommended: null`, all live/human/OCR/adoption checks `not_run`.
