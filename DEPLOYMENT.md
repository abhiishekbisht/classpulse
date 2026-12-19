# ClassPulse HTTPS demo on macOS

This deployment keeps the existing Studio on port 8000 separate. Only the isolated production instance on port 8800 may be published. Use a dedicated PostgreSQL database and role, a separate filesystem root, one Uvicorn worker, and authorized demonstration material. The shipped smoke fixture is generated color bars with no people or audio.

## Start the prepared instance

From the repository root, run in a terminal:

```sh
cd private-data/funnel-demo
../../.venv/bin/python -m uvicorn classpulse.server:app \
  --host 127.0.0.1 --port 8800 --workers 1 \
  --proxy-headers --forwarded-allow-ips 127.0.0.1 \
  --limit-concurrency 16 --timeout-keep-alive 5 --ws-max-size 65536
```

In a second terminal, check the exact hostname returned by `tailscale status --json`. Set `CLASSPULSE_PUBLIC_ORIGIN` in the demo's private `.env` to the HTTPS origin for that hostname. Confirm `tailscale funnel status` shows no conflicting listener, then run:

```sh
tailscale funnel --bg --https=443 http://127.0.0.1:8800
tailscale funnel status
```

If prompted, sign in as a tailnet administrator through the CLI's approval link and approve Funnel for this Mac. Use the compatible macOS Tailscale client with MagicDNS and tailnet HTTPS. No router port forwarding is required. The Mac must remain awake, online and connected to Tailscale. [Tailscale Funnel setup and limitations](https://tailscale.com/docs/features/tailscale-funnel)

## Exposure controls

- Production disables demo/evaluation authentication and OpenAPI pages. The dedicated database has a unique MFA-protected administrator. Keep its credentials and MFA material in the prepared private store with restrictive file permissions. Share the URL separately from credentials and provision individual accounts for authorized operators.
- Keep FastAPI loopback-only. Trusted proxies are restricted to loopback. Host and upload/stream origins use the exact public origin, and mutating routes require CSRF tokens. Session cookies require HTTPS.
- The demo flag blocks host frame-folder imports. An empty camera CIDR list blocks all camera connections on this instance. The upload allowlist contains only the SHA-256 of explicitly approved demonstration footage. A missing list rejects all uploads.
- Current limits are 64 MiB per recording, one concurrent upload, 10 GiB disk reserve, one active inference session, and 1 GiB available-memory admission reserve. The reserve is checked when accepting work. Use short demo clips on the 8 GB M2.

## Verify, restart and stop

From outside the tailnet, load the HTTPS URL and verify the sign-in page and locked recording endpoint. Run the prepared smoke check from the repository root to verify authenticated Studio, upload, validation, MPS inference, WebSocket/SSE, and completed PDF/CSV/JSON reports over the HTTPS listener.

```sh
.venv/bin/python private-data/funnel-demo/private-data/smoke.py --public
```

Restart the app with Ctrl+C in its terminal and run the same Uvicorn command. Recheck its health and the HTTPS endpoint. Stop public access before shutting down the app:

```sh
tailscale funnel --https=443 off
tailscale funnel status
```

Press Ctrl+C in the Uvicorn terminal. PostgreSQL and the existing local Studio can stay running.

## Verified deployment

The public Funnel relay served the login page with a verified TLS certificate and returned 401 for anonymous recording access. Chrome loaded authenticated Studio through the public relay. A complete isolated smoke run uploaded the authorized fixture, validated it, ran both models on MPS, received WebSocket and SSE updates, and fetched persisted PDF, CSV and JSON. Wrong-origin and unapproved uploads were rejected. The original local Studio and its PostgreSQL database remained separate.
