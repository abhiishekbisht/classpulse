# Apple Silicon M2 Performance Benchmark

Hardware: **MacBook M2, 8 GB unified RAM, 256 GB SSD**, macOS, Python 3.11 (`torch==2.15.0`, `ultralytics==8.4.230`).
Source clip: `private-data/external-testing/normalized/development/mit_a1.mp4` (`60s` real classroom video).
Saved JSON: `private-data/external-testing/reports/m2_benchmark.json`.

## Measured Benchmark Modes (Dual-Model `E02` + `yolo11n`, Batch Size 1, MPS)

| Mode | Resolution | Target FPS | Actual Device | Wall Time | Effective Analysis FPS | Mean E02 (ms) | Mean Person (ms) | Peak RSS |
|---|---|---:|---|---:|---:|---:|---:|---:|
| **Fast** | 416 px | 5.0 | `mps / mps` | 10.446 s | **28.719 fps** | 22.44 | 11.63 | 548.94 MB |
| **Balanced** | 640 px | 5.0 | `mps / mps` | 9.152 s | **32.778 fps** | 15.08 | 14.69 | 556.30 MB |
| **Detailed** | 640 px | 10.0 | `mps / mps` | 19.512 s | **30.699 fps** | 15.98 | 16.11 | 556.30 MB |
| **Quality Offline** | 960 px | 2.0 | `mps / mps` | 6.624 s | **18.117 fps** | 27.71 | 25.51 | 556.30 MB |

## Target Verification
- **MPS acceleration (no silent CPU fallback):** Verified (`mps / mps` on all 4 modes).
- **Analysis FPS >= 5 FPS:** Verified (`18.1–32.8` effective FPS across all modes).
- **Peak memory < 3 GB:** Verified (`548.94–556.30 MB` peak RSS).
- **CoreML/ONNX:** Not required; PyTorch MPS already achieves `3.6×–6.5×` the target throughput.
