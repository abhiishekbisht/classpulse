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

## 3. Split Discipline

- **Development / diagnostic:** `Nw4R3HwwiUY.mp4` (`35.9 min`), `MIT B2` (`59` verified frames), `mass_doe` (`28` verified frames).
- **Holdout:** `HyDTdzEc6mA.mp4` (`27.7 min`) — untouched during `v4_exp1` / `v4_exp2` design.
