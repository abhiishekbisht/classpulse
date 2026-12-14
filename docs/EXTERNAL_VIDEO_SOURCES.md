# External Video Sources & Download Inventory

Manifests stored in Git-ignored storage:
- `private-data/external-testing/manifests/sources.json`
- `private-data/external-testing/manifests/video_inventory.csv`
- `private-data/external-testing/manifests/download_log.json`

## Permitted & Downloaded Sources
| Dataset | URL | License / Terms | Downloaded | Status |
|---|---|---|---|---|
| **MIT OCW 18.06SC** | `https://archive.org/details/MIT18.06SCF11` | CC BY-NC-SA 4.0 | 5 lecture/recitation MP4s (`115.2 MB`) | Approved open license |
| **OUC-CGE** | `https://osf.io/brd2c/` | OSF Open-Access Non-Commercial Research | 24 multi-view clips (`high_sample.zip` 33.9 MB, `low_sample.zip` 7.95 MB) | Approved open license |

## Partial / Pending Sources (Not Bypassed)
| Dataset | URL | Status | Reason |
|---|---|---|---|
| **EVENT-CLASS** | `https://drive.upm.es/index.php/s/ysIHOCIFNrmF96O` | Partial transfer | `Readme.txt` downloaded; large 360° WebDAV MP4s (~315 KB/s) timed out on initial transfer |
| **OUC-CGE `mid_sample.zip`** | `https://osf.io/download/dnex8/` | Timed out | Read timeout during download; skipped to stay within time/storage budget |
| **TBU** | `https://github.com/cai-KU/TBU` | `pending_approval` | Full dataset requires author application |
| **EduNet** | `https://github.com/vijetait/Classroom-Monitoring-Action-Dataset` | `pending_approval` | No direct unauthenticated video download endpoints |

Total `private-data/external-testing` footprint: **473 MB** (`17 GiB` free remaining on `/System/Volumes/Data`, above the `15 GiB` floor).
