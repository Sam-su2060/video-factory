# Video Factory Studio — Tailnet Preview, Persistent Defaults & Outbound Telegram

`scripts/video_factory_studio.py` provides a Tailnet-only web UI (`127.0.0.1:50094`, intended behind Caddy Tailnet ACL at `https://clawsrv.tail6629b1.ts.net:50494`), atomic persistent production defaults, HTTP `Range`-capable media streaming (`video.mp4`, `thumbnail.png`, `subtitles.srt`, `subtitles.vtt`), decoupled private YouTube upload submission, and outbound-only Telegram notifications.

## Finding your way around Studio

| Section | What you can do |
| --- | --- |
| **Create** | Write the brief, choose the audience, switch between landscape and Short, set the voice and preview the plan. |
| **Topics** | Browse the queue, check sources and choose an audience for each story. **Load in Form** replaces the topic and key points in Create and previews the new brief. |
| **Videos** | Search recent jobs by topic, status or ID. Select one to see its player, downloads, plan, checks and execution log. Completed jobs also offer thumbnail editing and a separate private upload step. |
| **YouTube style** | Turn guidance on or off, review patterns and manage reference channels. The approval policy is a separate control. |

Changing sections in the same tab keeps the current brief until you reload or replace it. The **Tools** menu contains the voice gallery, saved defaults status and Telegram test. Links to `/jobs/<job_id>` open the selected video. The topic and playbook digests still open `/#topics` and `/#style-playbook`.

## How Studio chooses a plan

In **Create**, give the viewer a question to answer and add essential facts or examples under **Key points**. **Format & voice** holds duration, burned-in captions, voice and narration speed. Switching formats resets an incompatible duration to Auto. **More settings** groups story and visuals, writing and research, audio and branding, and export and upload defaults. Its summary shows which creative choices are fixed.

Edits normally apply to this video. To keep them, select **Save as defaults** under **More settings** or check **Save settings as defaults on generation**. **Restore built-in defaults** asks for confirmation before replacing saved settings.

**Preview plan** calls the private, CSRF-protected `POST /api/jobs/plan` endpoint. It validates the same brief as **Generate video** and reads applicable local style guidance. It makes no provider call, queues no work, and ignores the save-defaults checkbox. Changing the brief clears the estimate. Loading a trending topic runs this preview automatically.

| Choice | What drives it |
| --- | --- |
| Format and fixed options | Studio merges saved settings with edits for this run. Explicit options win within format and compatibility limits. Switching formats clears incompatible inherited durations. In the n8n form, explicitly choosing Auto clears the corresponding saved creative choice. Omitted manual-trigger fields can still inherit defaults. |
| Auto duration | The director considers subject, scope, audience, format and key points. The landscape range is 60–600 seconds and Shorts allow 45–90. The exact target reaches both writing passes and is retained for retries. The encoded duration depends on the recorded speech and transitions. |
| Narrative and visuals | During generation, an optional AI director proposes an angle, research queries, a demonstration and production settings. The service validates these choices. The storyboard and script receive the same demonstration. Evidence, available assets and display constraints determine which scenes survive. An automatic narrative structure is advisory. |
| Motion and 3D | A queue walkthrough can follow a request through the system. A comparison can highlight one criterion at a time. Automatic 3D needs motion and a suitable spatial explanation. Drafts, Shorts and brief landscape videos skip automatic 3D. An enabled option permits relevant scenes without guaranteeing a scene count. |
| Research, design and recent work | The live job can refine the estimate with configured research, approved style guidance, applicable lessons and recent videos in the same format. It can vary the palette and design while respecting fixed choices. |
| Voice and timing | The selected voice and speed provide the baseline. Wording, punctuation and section type guide delivery. Speech timing controls reveals. Matching labels can keep their positions across compatible scenes. |

For example, with Auto settings and no extra points, try **PostgreSQL vs SQLite for offline apps** and then **Deep dive into distributed request routing through queues and worker pools**. The local estimates use different stories, visual focus and timing. Switch to 9:16 to see the shorter budget, or set a fixed target and preview again.

### Reading a job

In **Videos**, open **Plan & quality** for the resolved target, fixed and automatic settings, available rationale and matching YouTube guidance. It distinguishes an AI plan from a rules-based fallback. A match shows eligibility. The model may use only some of the guidance. Check the actual video for scene use and compare its measured length with the target. Older jobs may lack provenance fields.

[WhisperX](../video-factory-local-alignment.md) is optional and requires a provisioned worker. When a report exists, Studio shows how many sections accepted local alignment. Other sections retain their available timing. The audiovisual review checks timeline consistency and decoded speech timing. It cannot judge factual accuracy, the meaning of a scene or the naturalness of a voice. Remotion remains the compositor. [HyperFrames scenes](../../video-factory/remotion/pilots/hyperframes/README.md) and [sound accents](../video-factory-accents.md) remain offline experiments.

### Choosing topics and using YouTube guidance

New trending candidates with a valid AI fit score combine 60% source signals and 40% editorial judgment. The first part uses freshness, engagement, source coverage, topic relevance and any available capped YouTube demand signal. Without a valid AI score the source score stands alone. This is an editorial ranking. Verify single-source stories before relying on them. Loading the story copies its audience-specific brief into the form. Existing queue entries retain their saved scores.

When generating directly from a topic card, the card's audience and the chosen format take precedence over an open draft. Studio lists other edits carried over from Create. A direct Short uses burned-in captions and defaults to a public-facing angle. Choose **Builders** or **Deep Tech** for a technical angle.

**YouTube style → Use YouTube guidance** is a shared setting. It saves immediately and starts enabled to preserve existing behavior. Switching it off excludes playbook patterns from new plans and removes the YouTube demand signal from future topic rankings. Existing jobs, saved scores, channels, pattern approvals and scout schedules stay intact. Switch it back on to use eligible patterns again. **Pattern approval** controls how new suggestions become eligible, independently of this switch.

The YouTube Style Playbook uses metadata and thumbnail observations. Approved or pinned patterns match the topic category and video format, including wildcard rules. Title and thumbnail guidance belongs to packaging. Hook, pacing and design advice can inform planning. The scout cannot infer the actual sequence of shots, spoken emphasis or audience retention from metadata.

## Security & Network Boundary

- **Zero public webhooks / zero Tailscale Funnel:** Telegram notifications are outbound-only (`POST https://api.telegram.org/bot.../sendPhoto` or `sendMessage`). Clicking **Open Tailnet Preview** opens `https://clawsrv.tail6629b1.ts.net:50494/jobs/<job_id>` directly in your Tailnet-connected browser.
- **CSRF protection:** Mutating UI routes (`PUT/POST /api/defaults`, `POST /api/defaults/reset`, `POST /api/jobs/start`, `POST /api/jobs/{id}/upload`, `POST /api/telegram/test`) require `X-Video-Factory-Studio: 1`, reject cross-site `Sec-Fetch-Site` headers, and verify any supplied `Origin` or `Referer` matches the request `Host`. No wildcard CORS headers are emitted.
- **Webhook boundary hardening:** Studio sends `X-Video-Factory-Studio: 1` (and optional `X-Studio-Webhook-Token` via `STUDIO_WEBHOOK_TOKEN`) to loopback n8n webhooks (`127.0.0.1:5678`); both `Studio Webhook` and `Upload Webhook` reject requests missing `X-Video-Factory-Studio: 1`, non-JSON `Content-Type`, or browser `Origin`/`Sec-Fetch-Site` headers. Also block external `/webhook/video-factory-studio*` and `/webhook/video-factory-upload*` paths on Caddy `:51443` (`respond @studio_webhooks "Forbidden" 403`).
- **Internal notification auth:** `POST /internal/notify/telegram` strictly requires `X-N8N-Bridge-Token` (`hmac.compare_digest`, fail-closed unless `STUDIO_ALLOW_INSECURE=true`).
- **Optional proxy secret (`STUDIO_PROXY_SECRET`):** Studio listens on `127.0.0.1`, so with `STUDIO_UI_ENABLED=true` and no secret any local process on this multi-user host can call its APIs (startup logs a warning). When the secret is set in an env file the Studio unit loads, UI API and media requests must carry `X-Studio-Proxy-Secret` (injected by Caddy, which overwrites any client-sent value) or a valid `X-N8N-Bridge-Token` (the n8n `Fetch Studio Defaults` nodes already send it). `/health` and the static page stay open; the CSRF checks still apply. Enable it in this order: add `header_up X-Studio-Proxy-Secret {$STUDIO_PROXY_SECRET}` to the Caddy `:50494` site and reload Caddy, then set the secret for Studio and restart it.
- **Topic start reservation:** Studio takes one start slot per topic and format in `topics.sqlite` (`topic_generation_requests`) before calling n8n, and sends a `studio:*` idempotency key that the production workflow passes to the bridge. If n8n's reply is lost, the next click adopts the job the factory recorded for that key. A start that stays unconfirmed is released only after `TOPIC_START_SETTLE_SECONDS` (5 minutes) with no factory record. Until the updated production workflow is imported, n8n ignores the key, so a lost reply only clears after that window.
- **Loopback webhook hygiene:** Calls from Studio to n8n (`http://127.0.0.1:5678/webhook/video-factory-studio` and `/webhook/video-factory-upload`) never include `N8N_BRIDGE_TOKEN` headers.
- **Upload gate preservation:** `upload_to_youtube` and `youtube_privacy_status` cannot be saved into `defaults.json`; private upload stays gated behind explicit operator confirmation (`confirm: true`), YouTube OAuth (`uM1kJq7q9N4HB3yG`), and `video_factory/upload_qc.py` (`QUALIFIED_PROFILES`).

## Live Deployment Checklist (Operator Approval Required)

1. **Stage & activate an immutable release** (includes `helpers/video_factory_studio.py`, `systemd/video-factory-studio.service`, and both workflows):
   ```bash
   IMAGE_ID=$(sudo -u openclawsvc XDG_RUNTIME_DIR=/run/openclaw/xdg HOME=/var/lib/zeroclaw-workspace podman image inspect --format 'sha256:{{.Id}}' localhost/video-factory:latest)
   RELEASE=$(sudo python3 /home/user3/n8n_srv/scripts/video_factory_release.py stage --releases /var/lib/video-factory/releases --image "${IMAGE_ID#sha256:sha256:}")
   RELEASE="${RELEASE}" sudo -E bash /home/user3/n8n_srv/scripts/deploy_video_factory_overrides.sh
   ```

2. **Deploy updated BWS fetch script & refresh Telegram secrets** (`TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID` or `ZEROCLAW_TELEGRAM_CHAT_ID` from Bitwarden Secrets Vault into `/run/video-factory/telegram.env`):
   ```bash
   sudo install -m 0755 -o root -g root /home/user3/n8n_srv/scripts/fetch_video_factory_env.sh /usr/local/libexec/video-factory/fetch_video_factory_env.sh
   sudo systemctl restart video-factory-secrets.service
   ```
   *(This keeps `TELEGRAM_BOT_TOKEN` out of the `video-factory` container's `/run/video-factory/video-factory.env` and writes `/run/video-factory/telegram.env` with mode `0640 root:openclawsvc`.)*

3. **Install & start `video-factory-studio.service`:**
   ```bash
   sudo cp /home/user3/n8n_srv/systemd/video-factory-studio.service /etc/systemd/system/
   sudo systemctl daemon-reload
   sudo systemctl enable --now video-factory-studio.service
   curl -fsS http://127.0.0.1:50094/health
   ```

4. **Expose `:50494` on Tailnet only via Caddy (`/etc/caddy/Caddyfile`):**
   ```caddyfile
   https://clawsrv.tail6629b1.ts.net:50494 {
       @outside_tailnet not remote_ip 127.0.0.1 ::1 100.64.0.0/10 fd7a:115c:a1e0::/48
       respond @outside_tailnet "Forbidden" 403
       reverse_proxy 127.0.0.1:50094
   }
   ```
   Validate and reload: `sudo caddy validate --config /etc/caddy/Caddyfile && sudo systemctl reload caddy`.

5. **Render & push updated workflows to live n8n:**
   - Render token-injected copies to `/tmp` using `scripts/import_video_factory_workflow.py` for:
     - `workflows/video-factory-production.json` -> `PUT /api/v1/workflows/zE0sWycroyhXqhzh` (keep active so `/form/video-factory` and `/webhook/video-factory-studio` work).
     - `workflows/video-factory-upload-approved.json` -> `POST /api/v1/workflows` (and activate so `/webhook/video-factory-upload` is registered).
   - Never commit token-rendered JSON into the repository.

6. **Verify:**
   - Open `https://clawsrv.tail6629b1.ts.net:50494/` over Tailscale.
   - Use **Tools → Test Telegram** to confirm outbound delivery.
   - Save persistent defaults in **Create → More settings → Save as defaults** and verify they survive a browser refresh and service restart.
