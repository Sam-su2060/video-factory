# Video Factory Studio — Tailnet Preview, Persistent Defaults & Outbound Telegram

`scripts/video_factory_studio.py` provides a Tailnet-only web UI (`127.0.0.1:50094`, intended behind Caddy Tailnet ACL at `https://clawsrv.tail6629b1.ts.net:50494`), atomic persistent production defaults, HTTP `Range`-capable media streaming (`video.mp4`, `thumbnail.png`, `subtitles.srt`, `subtitles.vtt`), decoupled private YouTube upload submission, and outbound-only Telegram notifications.

## Security & Network Boundary

- **Zero public webhooks / zero Tailscale Funnel:** Telegram notifications are outbound-only (`POST https://api.telegram.org/bot.../sendPhoto` or `sendMessage`). Clicking **Open Tailnet Preview** opens `https://clawsrv.tail6629b1.ts.net:50494/jobs/<job_id>` directly in your Tailnet-connected browser.
- **CSRF protection:** Mutating UI routes (`PUT/POST /api/defaults`, `POST /api/defaults/reset`, `POST /api/jobs/start`, `POST /api/jobs/{id}/upload`, `POST /api/telegram/test`) require `X-Video-Factory-Studio: 1`, reject cross-site `Sec-Fetch-Site` headers, and verify any supplied `Origin` or `Referer` matches the request `Host`. No wildcard CORS headers are emitted.
- **Webhook boundary hardening:** Studio sends `X-Video-Factory-Studio: 1` (and optional `X-Studio-Webhook-Token` via `STUDIO_WEBHOOK_TOKEN`) to loopback n8n webhooks (`127.0.0.1:5678`); both `Studio Webhook` and `Upload Webhook` reject requests missing `X-Video-Factory-Studio: 1`, non-JSON `Content-Type`, or browser `Origin`/`Sec-Fetch-Site` headers. Also block external `/webhook/video-factory-studio*` and `/webhook/video-factory-upload*` paths on Caddy `:51443` (`respond @studio_webhooks "Forbidden" 403`).
- **Internal notification auth:** `POST /internal/notify/telegram` strictly requires `X-N8N-Bridge-Token` (`hmac.compare_digest`, fail-closed unless `STUDIO_ALLOW_INSECURE=true`).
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
   - Click **Test Telegram** to confirm outbound delivery.
   - Save persistent defaults in **Edit Persistent Defaults** and verify they survive a browser refresh and service restart.
