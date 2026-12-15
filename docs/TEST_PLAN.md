# ClassPulse — Test Plan

## 1. Strategy
- **Isolated Test DB:** Always run pytest against `CLASSPULSE_DB_NAME=classpulse_test` (`CLASSPULSE_ENV=test`) to protect local production data.
- **Unit & API Integration:** `pytest` covering auth, RBAC, CSRF, calibration, Hybrid G/G2 intelligence, punctuality boundaries, bulk imports, and error handling.
- **Live RTSP & Browser E2E:** MediaMTX `v1.22.1` + FFmpeg publishing `rtsp://127.0.0.1:8554/classroom` + Playwright Chrome verifying 0 console/page/HTTP errors.

## 2. Automation Commands
```bash
# 1. Start RTSP test fixture (in terminal 1)
./scripts/rtsp_fixture.sh

# 2. Run complete pytest regression suite (148 tests, 10 subtests)
CLASSPULSE_ENV=test CLASSPULSE_DB_NAME=classpulse_test CLASSPULSE_DEV_HTTP_COOKIES=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q

# 3. Start ClassPulse in Local Demo Mode
CLASSPULSE_DEMO_MODE=1 CLASSPULSE_DEV_HTTP_COOKIES=1 .venv/bin/uvicorn classpulse.server:app --host 127.0.0.1 --port 8000
```

## 3. Acceptance Criteria
- 0 unresolved P0/P1 defects.
- 100% pass rate on `pytest -q` with live RTSP fixture.
- 0 browser console errors, 0 uncaught JS exceptions, and 0 unexpected 4xx/5xx responses in Chrome E2E.
