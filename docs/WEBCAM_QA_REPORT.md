# ClassPulse Studio 3.0 — Phase 2B Webcam QA Report

## Environment
- **Server:** Isolated Uvicorn on `http://127.0.0.1:8012` (stopped after QA).
- **Browser:** Google Chrome (headless) via Playwright.
- **Simulated Camera Input:** Chrome `--use-fake-ui-for-media-stream --use-fake-device-for-media-stream --use-file-for-fake-video-capture=/tmp/mit_a1_cam.y4m` (20s Y4M stream from `mit_a1.mp4`) driving **real** `E02` + `yolo11n` + `ByteTrack` + `Hybrid G` inference on Apple Silicon `mps`.
- **Note on Hardware Scope:** Automated QA validates browser `getUserMedia`, frame capture, real MPS inference, and overlay alignment using Chrome's fake video capture device; physical built-in/USB webcam hardware was not attached in headless QA.

## Browser Test Results (`private-data/external-testing/reports/webcam_qa_results.json`)
| Test Case | Result | Observed Evidence |
|---|---|---|
| Camera permission denied (`NotAllowedError`) | **PASS** | `#state-label` = `Camera permission denied`; `#monitor-start` disabled. |
| Camera preview & device enumeration | **PASS** | `#studio-video.srcObject` active with `videoWidth > 0`; `#webcam-device` populated (`1` option). |
| Real MPS neural inference (`5 FPS` capture) | **PASS** | `35` frames analyzed, `0` dropped, `actual_device_teacher="mps"`, `actual_device_person="mps"`, `mean_latency_ms=64.01 ms`, `effective_fps=4.96 FPS`, `peak_rss_mb=359.75 MB`, `metric_role="Candidate (1)"`, `metric_people="1"`, `state_label="Uncertain teaching role"`. |
| Mirror toggle & bounding-box sync | **PASS** | `#studio-video.style.transform = "scaleX(-1)"`; box `T0005 · Candidate 92.4%` (`1440×900`) aligned with mirrored subject. |
| Overlay canvas dimension alignment | **PASS** | Video client dims `1050×788` match overlay canvas `1050×788`. |
| Responsive layouts (`1280×800`, `390×844`) | **PASS** | `0` horizontal overflow at `1280×800` and `390×844`; mobile stacked cleanly (`T0005 · Candidate 93.2%`). |
| Stop & repeated Start | **PASS** | `Stop` cleared overlay and set `active=false`; second `Start` resumed (`active=true`, `8` frames analyzed). |
| Source switch cleanup (`Webcam` -> `Upload video`) | **PASS** | `srcObject` cleared (`false`), backend stopped (`active=false`). |
| Uploaded-video & `/legacy` regressions | **PASS** | `mit_a1.mp4` upload reached `Authorization required`; `/legacy` returned `HTTP 200`. |

## Captured Screenshots (`private-data/external-testing/reports/screenshots/`)
- `webcam_permission_denied.png`
- `webcam_preview.png`
- `webcam_active_1440x900.png`
- `webcam_mirrored.png`
- `webcam_1280x800.png`
- `webcam_mobile_390x844.png`
- `webcam_legacy_regression.png`
