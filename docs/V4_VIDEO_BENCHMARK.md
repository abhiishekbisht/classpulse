# Phase V4 — Classroom Video Benchmark Inventory

**Date:** 2026-12-19
**Source Root:** `private-data/` (Git-ignored; no video data committed, no synthetic/fabricated footage counted as originals)

## 1. Discovered Video Inventory

- **Total video files on disk:** `92` (including normalized copies, QA fixtures, and historical experiment outputs).
- **Distinct authorized original classroom recordings:** **`45`**

| Dataset Group | Count | Format / Size Range | Role |
| --- | ---: | --- | --- |
| `external-testing/originals/mass_doe` | **14** | Full classroom lessons (`29.6–94.8 MB`, `11.6–35.9 min`) | Primary development & holdout long-duration benchmark (`Nw4R3HwwiUY` dev, `HyDTdzEc6mA` holdout) |
| `external-testing/originals/ouc_cge/high_sample/high` | **12** | Elevated/high-angle classroom clips (`2.1–3.4 MB`) | Fixed CCTV viewpoint evaluation |
| `external-testing/originals/ouc_cge/low_sample/low` | **12** | Low-angle classroom clips (`0.5–0.8 MB`) | Alternate CCTV viewpoint evaluation |
| `external-testing/originals/mit_ocw` | **5** | Lecture recordings (`16.8–28.6 MB`) | Arrival/absence benchmark (`MIT B2`) |
| `external-testing/originals/event_class` | **2** | 30s panoramic classroom clips (`159–201 MB`) | Wide-angle multi-person evaluation |
| **Total distinct originals** | **45** | — | — |

## 2. Human-Verified Annotation Status

- **Total annotation template files:** `17` (`480` frame slots)
- **Human-verified frames:** **`87`** (`pos=65, neg=22, unc=0`)
  - `MIT18_06SC_110526_B2_300k`: **`59 / 60`** reviewed (`pos=42, neg=17, unc=0`)
  - `WJVd0RmibbM`: `8 / 30` reviewed (`pos=5, neg=3, unc=0`)
  - `d7YA0Dd6Hn0`: `7 / 30` reviewed (`pos=6, neg=1, unc=0`)
  - `gDT5xFGBXUw`: `7 / 30` reviewed (`pos=6, neg=1, unc=0`)
  - `hTAa4DLiml0`: `3 / 30` reviewed (`pos=3, neg=0, unc=0`)
  - `t8t3axJytqI`: `2 / 30` reviewed (`pos=2, neg=0, unc=0`)
  - `vvAOyVVy67A`: `1 / 30` reviewed (`pos=1, neg=0, unc=0`)
- **Pending human review (blocker):** **`393`** frames (`392` Mass DOE + `1` MIT B2) plus `2` interval-only college CCTV templates (`Day25_CamD_1`, `Mar31_CamD_1_Credits`, source videos not present on disk).

### Review queue grouping

The current 393 pending frame slots have no scenario tags or uncertainty labels, so they are grouped as **unclassified — human triage required**, not as positive, negative, or uncertain predictions. The annotation UI now groups manifests by collection, exposes per-recording pending counts, filters the unreviewed queue by existing/reviewer-entered scenario tags, and wraps **Next Unreviewed** within the selected queue.

| Collection / recording | Pending frames | Existing uncertainty/scenario tags |
| --- | ---: | --- |
| Mass DOE `9KWX452cEvk` | 30 | None; triage required |
| Mass DOE `HyDTdzEc6mA` | 30 | None; triage required |
| Mass DOE `ITU0OXmefyg` | 30 | None; triage required |
| Mass DOE `Jyh3M8SCB3M` | 30 | None; triage required |
| Mass DOE `Nw4R3HwwiUY` | 30 | None; triage required |
| Mass DOE `QuK-LS21c_k` | 30 | None; triage required |
| Mass DOE `RW7TfIi8Npw` | 30 | None; triage required |
| Mass DOE `Sl72MXNBEZ4` | 30 | None; triage required |
| Mass DOE `WJVd0RmibbM` | 22 | None; triage required |
| Mass DOE `d7YA0Dd6Hn0` | 23 | None; triage required |
| Mass DOE `gDT5xFGBXUw` | 23 | None; triage required |
| Mass DOE `hTAa4DLiml0` | 27 | None; triage required |
| Mass DOE `t8t3axJytqI` | 28 | None; triage required |
| Mass DOE `vvAOyVVy67A` | 29 | None; triage required |
| MIT B2 `MIT18_06SC_110526_B2_300k` | 1 | None; triage required |
| **Total frame annotations pending** | **393** | **393 unclassified** |

The 45-original inventory includes 24 fixed-view OUC-CGE recordings and 2 panoramic Event Class recordings, but the current frame-annotation templates do not cover those sets. They are the next diversity priorities after/alongside the current queue: include non-MIT institutional footage, fixed viewpoints, civil-dress teachers, occlusion, competing candidates, and teacher-absent/student-only cases. The new UI offers corresponding reviewer tags; it does not prelabel any frame. The two college CCTV temporal templates remain blocked until their source videos are available.

## 3. Split Discipline

- **Development / diagnostic:** `Nw4R3HwwiUY.mp4` (`35.9 min`), `MIT B2` (`59` verified frames), `mass_doe` (`28` verified frames).
- **Holdout:** `HyDTdzEc6mA.mp4` (`27.7 min`) — untouched during `v4_exp1` / `v4_exp2` design.
