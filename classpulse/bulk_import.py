"""XLSX/CSV bulk import with preview, validation, idempotency, and transactional commit for Classrooms & Timetable."""
from __future__ import annotations

import csv
from datetime import date, datetime, timedelta, timezone
import io
import json
import re
from typing import Any
import uuid
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape
import zipfile

from sqlalchemy import select
from sqlalchemy.orm import Session

from .calibration import CameraCalibration
from .classroom_timetable import _occurrence_bounds, _parse_hhmm, _zone
from .database import get_engine
from .live_feed import sanitize_stream_url, validate_stream_url
from .models import Classroom, LectureOccurrence, TimetableSchedule

DAYS_MAP = {
    "mon": 0, "monday": 0, "0": 0,
    "tue": 1, "tuesday": 1, "1": 1,
    "wed": 2, "wednesday": 2, "2": 2,
    "thu": 3, "thursday": 3, "3": 3,
    "fri": 4, "friday": 4, "4": 4,
    "sat": 5, "saturday": 5, "5": 5,
    "sun": 6, "sunday": 6, "6": 6,
}


def _col_index(ref: str) -> int:
    letters = "".join(ch for ch in ref if ch.isalpha()).upper()
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return max(0, idx - 1)


def parse_xlsx_rows(data: bytes) -> list[list[str]]:
    try:
        zf_ctx = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ValueError("Invalid or corrupted XLSX workbook.") from exc
    with zf_ctx as zf:
        try:
            shared: list[str] = []
            if "xl/sharedStrings.xml" in zf.namelist():
                root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in root.findall("{*}si"):
                    shared.append("".join(t.text or "" for t in si.iter() if t.tag.endswith("}t")))
            sheet_names = sorted(n for n in zf.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
            if not sheet_names:
                raise ValueError("XLSX workbook contains no worksheet.")
            s_root = ET.fromstring(zf.read(sheet_names[0]))
        except (ET.ParseError, KeyError, UnicodeDecodeError) as exc:
            raise ValueError("Invalid or corrupted XLSX worksheet XML.") from exc
        rows: list[list[str]] = []
        for row_el in s_root.findall(".//{*}sheetData/{*}row"):
            row_map: dict[int, str] = {}
            max_col = -1
            for c_el in row_el.findall("{*}c"):
                ref = c_el.attrib.get("r", "")
                col = _col_index(ref) if ref else (max_col + 1)
                max_col = max(max_col, col)
                ctype = c_el.attrib.get("t", "")
                v_el = c_el.find("{*}v")
                is_el = c_el.find("{*}is")
                val = ""
                if ctype == "s" and v_el is not None and v_el.text is not None:
                    val = shared[int(v_el.text)]
                elif ctype == "inlineStr" and is_el is not None:
                    val = "".join(t.text or "" for t in is_el.iter() if t.tag.endswith("}t"))
                elif v_el is not None and v_el.text is not None:
                    val = v_el.text
                row_map[col] = val.strip()
            if max_col >= 0:
                row_vals = [row_map.get(i, "") for i in range(max_col + 1)]
                if any(row_vals):
                    rows.append(row_vals)
        return rows


def _to_24h(time_str: str) -> str:
    m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*(am|pm)?\s*", time_str.lower())
    if not m:
        raise ValueError(f"Unrecognized time: {time_str!r}")
    hh, mm, ap = int(m.group(1)), int(m.group(2)), m.group(3)
    if ap == "pm" and hh != 12:
        hh += 12
    elif ap == "am" and hh == 12:
        hh = 0
    return f"{hh:02d}:{mm:02d}"


def parse_pdf_timetable_rows(
    data: bytes,
    *,
    default_timezone: str = "Asia/Kolkata",
    merge_consecutive_practicals: bool = True,
) -> list[list[str]]:
    """Parse college grid timetable PDF (e.g. GGI Connect layout) into standard timetable rows."""
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise ValueError("PDF import requires pypdf.") from exc
    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as exc:
        raise ValueError("Invalid or corrupted PDF file.") from exc
    if not reader.pages:
        raise ValueError("PDF contains no pages.")

    items: list[tuple[float, float, str]] = []
    for page in reader.pages:
        def visitor(text, cm, tm, _font_dict, _font_size):
            t = (text or "").strip()
            if t:
                x = cm[0] * tm[4] + cm[2] * tm[5] + cm[4]
                y = cm[1] * tm[4] + cm[3] * tm[5] + cm[5]
                items.append((float(x), float(y), t))
        page.extract_text(visitor_text=visitor)

    # Locate period columns (P1..P8) and their time ranges
    periods: list[tuple[str, float, str, str]] = []
    time_ranges = [(x, y, t) for x, y, t in items if re.search(r"\d{1,2}:\d{2}\s*(am|pm)?\s*-\s*\d{1,2}:\d{2}\s*(am|pm)?", t, re.I)]
    for x, y, t in items:
        if re.fullmatch(r"P\d+", t, re.I):
            # Find nearest time range below this period header
            nearest = min(
                (tr for tr in time_ranges if abs(tr[0] - x) < 45 and tr[1] <= y + 5),
                key=lambda tr: abs(tr[0] - x) + abs(y - tr[1]),
                default=None,
            )
            if nearest:
                parts = re.split(r"\s*-\s*", nearest[2])
                periods.append((t.upper(), x, _to_24h(parts[0]), _to_24h(parts[1])))
    if not periods:
        raise ValueError("No period headers (P1..P8 with time ranges) found in PDF.")
    periods.sort(key=lambda p: p[1])

    # Locate day rows
    day_names = {"monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"}
    days = sorted(
        ((y, t.capitalize()) for x, y, t in items if t.lower() in day_names and x < 90),
        key=lambda d: -d[0],
    )
    if not days:
        raise ValueError("No weekday rows found in PDF.")

    # Assign cell items to (day, period)
    def nearest_day(y: float) -> str | None:
        best = min(days, key=lambda d: abs(d[0] - y), default=None)
        return best[1] if best and abs(best[0] - y) <= 35 else None

    def nearest_period(x: float) -> tuple[str, float, str, str] | None:
        best = min(periods, key=lambda p: abs(p[1] - x), default=None)
        return best if best and abs(best[1] - x) <= 55 else None

    cells: dict[tuple[str, str], list[tuple[float, str]]] = {}
    skip_tokens = day_names | {"day", "lecture", "practical / tutorial", "timetable coordinator", "hod", "associate dean", "dean"}
    for x, y, t in items:
        if t.lower() in skip_tokens or re.fullmatch(r"P\d+", t, re.I) or "am -" in t.lower() or "pm -" in t.lower():
            continue
        if y > days[0][0] + 35 or y < days[-1][0] - 35 or x < 65:
            continue
        d = nearest_day(y)
        p = nearest_period(x)
        if d and p:
            cells.setdefault((d, p[0]), []).append((y, t))

    parsed_entries: list[dict[str, str]] = []
    for _, day_label in days:
        for p_id, _px, st, et in periods:
            toks = [t for _, t in sorted(cells.get((day_label, p_id), []), key=lambda r: -r[0])]
            if not toks:
                continue
            # Split parallel G1/G2 blocks inside one cell
            blocks: list[list[str]] = []
            cur: list[str] = []
            for tok in toks:
                cur.append(tok)
                if re.fullmatch(r"G\d+", tok, re.I):
                    blocks.append(cur)
                    cur = []
            if cur:
                blocks.append(cur)
            for blk in blocks:
                grp = ""
                if blk and re.fullmatch(r"G\d+", blk[-1], re.I):
                    grp = blk[-1].upper()
                    blk = blk[:-1]
                if not blk:
                    continue
                if len(blk) >= 3:
                    subj, fac, room = blk[0], blk[1], blk[2]
                elif len(blk) == 2:
                    subj, fac, room = blk[0], blk[1], ""
                else:
                    subj, fac, room = blk[0], "Unassigned", ""
                if grp:
                    subj = f"{subj} ({grp})"
                parsed_entries.append({
                    "room_code": room,
                    "subject": subj,
                    "assigned_faculty": fac,
                    "schedule_kind": "weekly",
                    "day_of_week": day_label,
                    "occurrence_date": "",
                    "start_time": st,
                    "end_time": et,
                    "timezone": default_timezone,
                })

    if merge_consecutive_practicals and parsed_entries:
        merged: list[dict[str, str]] = []
        for entry in parsed_entries:
            prev = next(
                (
                    m for m in reversed(merged)
                    if m["day_of_week"] == entry["day_of_week"]
                    and m["room_code"] == entry["room_code"]
                    and m["subject"] == entry["subject"]
                    and m["assigned_faculty"] == entry["assigned_faculty"]
                    and m["end_time"] == entry["start_time"]
                ),
                None,
            )
            if prev is not None:
                prev["end_time"] = entry["end_time"]
            else:
                merged.append(entry)
        parsed_entries = merged

    header = ["room_code", "subject", "assigned_faculty", "schedule_kind", "day_of_week", "occurrence_date", "start_time", "end_time", "timezone"]
    rows = [header]
    for e in parsed_entries:
        rows.append([e[k] for k in header])
    return rows


def parse_table_bytes(filename: str, data: bytes) -> list[list[str]]:
    ext = (filename or "").lower().rsplit(".", 1)[-1] if "." in (filename or "") else ""
    if ext == "xlsx":
        return parse_xlsx_rows(data)
    if ext == "pdf":
        return parse_pdf_timetable_rows(data)
    if ext == "csv":
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError("CSV file must be UTF-8 encoded text.") from exc
        return [[c.strip() for c in r] for r in csv.reader(io.StringIO(text)) if any(c.strip() for c in r)]
    raise ValueError("Unsupported file format. Upload a .csv, .xlsx, or .pdf file.")


def build_xlsx_bytes(headers: list[str], rows: list[list[Any]]) -> bytes:
    all_rows = [headers] + [["" if v is None else str(v) for v in r] for r in rows]
    sheet_rows = []
    for r_idx, r_vals in enumerate(all_rows, start=1):
        cells = []
        for c_idx, val in enumerate(r_vals):
            col_name = ""
            n = c_idx
            while True:
                col_name = chr(ord("A") + (n % 26)) + col_name
                n = n // 26 - 1
                if n < 0:
                    break
            cells.append(f'<c r="{col_name}{r_idx}" t="inlineStr"><is><t>{escape(val)}</t></is></c>')
        sheet_rows.append(f'<row r="{r_idx}">{"".join(cells)}</row>')
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(sheet_rows)}</sheetData></worksheet>'
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            "</Types>",
        )
        zf.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>",
        )
        zf.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>',
        )
        zf.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            "</Relationships>",
        )
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buf.getvalue()


def build_csv_bytes(headers: list[str], rows: list[list[Any]]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(headers)
    for r in rows:
        w.writerow(["" if v is None else v for v in r])
    return buf.getvalue().encode("utf-8")


CLASSROOM_TEMPLATE_HEADERS = [
    "room_code", "department", "camera_label", "stream_url", "credential_ref",
    "teaching_zone_json", "entrance_zone_json",
]
CLASSROOM_TEMPLATE_SAMPLE = [
    ["CS-101", "Computer Science", "Front Ceiling Cam", "rtsp://127.0.0.1:8554/classroom", "cam_cs101",
     "[[0.1,0.15],[0.55,0.15],[0.55,0.8],[0.1,0.8]]", "[[0.7,0.15],[0.92,0.15],[0.92,0.7],[0.7,0.7]]"],
]

TIMETABLE_TEMPLATE_HEADERS = [
    "room_code", "subject", "assigned_faculty", "day_or_date", "start_time", "end_time",
    "timezone", "effective_from", "effective_to",
]
TIMETABLE_TEMPLATE_SAMPLE = [
    ["CS-101", "Linear Algebra", "Dr. A. Sharma", "2026-12-30", "09:00", "10:00", "Asia/Kolkata", "", ""],
    ["CS-101", "Algorithms", "Prof. R. Verma", "Monday", "11:00", "12:00", "Asia/Kolkata", "2026-12-28", "2027-01-04"],
]


def _norm_header(h: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (h or "").strip().lower()).strip("_")


def _extract_classroom_records(raw_rows: list[list[str]], column_map: dict[str, str] | None = None) -> list[dict[str, Any]]:
    if len(raw_rows) < 2:
        raise ValueError("Import file must include a header row and at least one data row.")
    headers = [_norm_header(h) for h in raw_rows[0]]
    aliases = {
        "room": "room_code", "classroom": "room_code", "room_id": "room_code", "room_code": "room_code",
        "dept": "department", "department": "department",
        "camera": "camera_label", "camera_label": "camera_label",
        "stream": "stream_url", "rtsp_url": "stream_url", "camera_stream_url": "stream_url", "stream_url": "stream_url",
        "cred_ref": "credential_ref", "camera_credential_ref": "credential_ref", "credential_ref": "credential_ref",
        "teaching_zone": "teaching_zone_json", "teaching_zone_json": "teaching_zone_json",
        "entrance_zone": "entrance_zone_json", "entrance_zone_json": "entrance_zone_json",
    }
    if column_map:
        aliases.update({_norm_header(k): v for k, v in column_map.items()})

    col_idx: dict[str, int] = {}
    for i, h in enumerate(headers):
        target = aliases.get(h)
        if target and target not in col_idx:
            col_idx[target] = i

    out = []
    for row_num, r in enumerate(raw_rows[1:], start=2):
        def get(key: str) -> str:
            idx = col_idx.get(key)
            return r[idx].strip() if (idx is not None and idx < len(r)) else ""
        out.append({
            "row_number": row_num,
            "room_code": get("room_code"),
            "department": get("department"),
            "camera_label": get("camera_label") or None,
            "stream_url": get("stream_url") or None,
            "credential_ref": get("credential_ref") or None,
            "teaching_zone_json": get("teaching_zone_json") or None,
            "entrance_zone_json": get("entrance_zone_json") or None,
        })
    return out


def preview_classroom_import(filename: str, data: bytes, *, column_map: dict[str, str] | None = None) -> dict[str, Any]:
    raw_rows = parse_table_bytes(filename, data)
    records = _extract_classroom_records(raw_rows, column_map)
    engine = get_engine()
    with Session(engine) as db:
        existing_map = {c.room_code: c for c in db.scalars(select(Classroom))}

    seen_codes: set[str] = set()
    preview_rows: list[dict[str, Any]] = []
    counts = {"create": 0, "update": 0, "unchanged": 0, "error": 0}

    for rec in records:
        errors: list[str] = []
        code = rec["room_code"]
        dept = rec["department"]
        if not code:
            errors.append("Missing room_code.")
        if not dept:
            errors.append("Missing department.")
        if code and code in seen_codes:
            errors.append(f"Duplicate room_code '{code}' in file.")
        if code:
            seen_codes.add(code)

        sanitized_url = None
        if rec["stream_url"]:
            try:
                sanitized_url = sanitize_stream_url(validate_stream_url(rec["stream_url"]))
            except ValueError as exc:
                errors.append(str(exc))

        cal_dict = None
        tz_raw = rec["teaching_zone_json"]
        ez_raw = rec["entrance_zone_json"]
        if tz_raw or ez_raw:
            try:
                cal_payload: dict[str, Any] = {
                    "schema_version": 2,
                    "camera_id": code or "pending",
                    "calibration_id": f"import-{code or 'room'}",
                    "overlaps": [],
                }
                if tz_raw:
                    cal_payload["teaching_zone"] = json.loads(tz_raw)
                if ez_raw:
                    cal_payload["entry_exit_doorway"] = json.loads(ez_raw)
                CameraCalibration.from_dict(cal_payload)
                cal_dict = cal_payload
            except Exception as exc:
                errors.append(f"Invalid calibration polygon: {exc}")

        cal_status = "calibrated" if cal_dict else "missing"
        cred_status = "configured" if rec["credential_ref"] else "missing"

        if errors:
            action = "error"
        elif code in existing_map:
            ex = existing_map[code]
            same = (
                ex.department == dept
                and ex.camera_label == rec["camera_label"]
                and ex.camera_stream_url == sanitized_url
                and ex.camera_credential_ref == rec["credential_ref"]
                and (cal_dict is None or ex.calibration_json == cal_dict)
            )
            action = "unchanged" if same else "update"
        else:
            action = "create"
        counts[action] += 1
        preview_rows.append({
            "row_number": rec["row_number"],
            "room_code": code,
            "department": dept,
            "camera_label": rec["camera_label"],
            "stream_url": sanitized_url,
            "credential_ref": rec["credential_ref"],
            "calibration": cal_dict,
            "calibration_status": cal_status,
            "credentials_status": cred_status,
            "action": action,
            "errors": errors,
        })

    return {"rows": preview_rows, "counts": counts, "valid": counts["error"] == 0}


def commit_classroom_import(
    filename: str,
    data: bytes,
    *,
    allow_updates: bool = False,
    column_map: dict[str, str] | None = None,
) -> dict[str, Any]:
    prev = preview_classroom_import(filename, data, column_map=column_map)
    if not prev["valid"]:
        raise ValueError("Fix row-level validation errors before confirming classroom import.")
    if prev["counts"]["update"] > 0 and not allow_updates:
        raise ValueError("Existing classrooms would be updated; confirm with allow_updates=true to proceed.")

    engine = get_engine()
    created = updated = unchanged = 0
    with Session(engine) as db, db.begin():
        existing_map = {c.room_code: c for c in db.scalars(select(Classroom))}
        for r in prev["rows"]:
            if r["action"] == "unchanged":
                unchanged += 1
                continue
            if r["action"] == "create":
                cls = Classroom(
                    room_code=r["room_code"],
                    department=r["department"],
                    camera_label=r["camera_label"],
                    camera_stream_url=r["stream_url"],
                    camera_credential_ref=r["credential_ref"],
                    calibration_json=r["calibration"],
                    calibration_updated_at=datetime.now(timezone.utc) if r["calibration"] else None,
                )
                db.add(cls)
                created += 1
            elif r["action"] == "update":
                cls = existing_map[r["room_code"]]
                cls.department = r["department"]
                cls.camera_label = r["camera_label"]
                cls.camera_stream_url = r["stream_url"]
                cls.camera_credential_ref = r["credential_ref"]
                if r["calibration"] is not None:
                    cls.calibration_json = r["calibration"]
                    cls.calibration_updated_at = datetime.now(timezone.utc)
                updated += 1
    return {"created": created, "updated": updated, "unchanged": unchanged}


def _extract_timetable_records(
    raw_rows: list[list[str]],
    *,
    column_map: dict[str, str] | None = None,
    default_room_code: str | None = None,
    default_timezone: str = "Asia/Kolkata",
) -> list[dict[str, Any]]:
    if len(raw_rows) < 2:
        raise ValueError("Timetable file must include a header row and at least one data row.")
    headers = [_norm_header(h) for h in raw_rows[0]]

    # Detect weekly grid layout: time slot column + weekday columns
    day_cols = [(i, DAYS_MAP[h]) for i, h in enumerate(headers) if h in DAYS_MAP]
    time_col = next((i for i, h in enumerate(headers) if h in {"time", "slot", "time_slot"}), None)
    if day_cols and time_col is not None and "subject" not in headers:
        grid_out: list[dict[str, Any]] = []
        for r_num, r in enumerate(raw_rows[1:], start=2):
            slot = r[time_col].strip() if time_col < len(r) else ""
            m = re.match(r"^(\d{2}:\d{2})\s*[-–to]+\s*(\d{2}:\d{2})$", slot)
            if not m:
                continue
            st_str, et_str = m.group(1), m.group(2)
            for c_idx, dow in day_cols:
                cell = r[c_idx].strip() if c_idx < len(r) else ""
                if not cell:
                    continue
                parts = [p.strip() for p in cell.split("|")]
                subj = parts[0] if len(parts) >= 1 else ""
                fac = parts[1] if len(parts) >= 2 else ""
                rc = parts[2] if len(parts) >= 3 else (default_room_code or "")
                grid_out.append({
                    "row_number": r_num,
                    "room_code": rc,
                    "subject": subj,
                    "assigned_faculty": fac,
                    "day_or_date": str(dow),
                    "start_time": st_str,
                    "end_time": et_str,
                    "timezone": default_timezone,
                    "effective_from": "",
                    "effective_to": "",
                })
        return grid_out

    aliases = {
        "room": "room_code", "classroom": "room_code", "room_code": "room_code",
        "subject": "subject", "course": "subject",
        "faculty": "assigned_faculty", "teacher": "assigned_faculty", "assigned_faculty": "assigned_faculty",
        "day": "day_or_date", "date": "day_or_date", "day_or_date": "day_or_date", "day_of_week": "day_or_date",
        "start": "start_time", "start_time": "start_time",
        "end": "end_time", "end_time": "end_time",
        "tz": "timezone", "timezone": "timezone",
        "effective_from": "effective_from", "effective_to": "effective_to",
    }
    if column_map:
        aliases.update({_norm_header(k): v for k, v in column_map.items()})

    col_idx: dict[str, int] = {}
    for i, h in enumerate(headers):
        target = aliases.get(h)
        if target and target not in col_idx:
            col_idx[target] = i

    out = []
    for r_num, r in enumerate(raw_rows[1:], start=2):
        def get(key: str) -> str:
            idx = col_idx.get(key)
            return r[idx].strip() if (idx is not None and idx < len(r)) else ""
        out.append({
            "row_number": r_num,
            "room_code": get("room_code") or (default_room_code or ""),
            "subject": get("subject"),
            "assigned_faculty": get("assigned_faculty"),
            "day_or_date": get("day_or_date"),
            "start_time": get("start_time"),
            "end_time": get("end_time"),
            "timezone": get("timezone") or default_timezone,
            "effective_from": get("effective_from"),
            "effective_to": get("effective_to"),
        })
    return out


def preview_timetable_import(
    filename: str,
    data: bytes,
    *,
    column_map: dict[str, str] | None = None,
    default_room_code: str | None = None,
    default_timezone: str = "Asia/Kolkata",
) -> dict[str, Any]:
    raw_rows = parse_table_bytes(filename, data)
    records = _extract_timetable_records(
        raw_rows, column_map=column_map, default_room_code=default_room_code, default_timezone=default_timezone,
    )
    engine = get_engine()
    with Session(engine) as db:
        rooms = {c.room_code: c for c in db.scalars(select(Classroom))}
        existing_scheds = list(db.scalars(select(TimetableSchedule)))

    counts = {"create": 0, "unchanged": 0, "error": 0}
    preview_rows: list[dict[str, Any]] = []
    sheet_items: list[dict[str, Any]] = []

    for rec in records:
        errors: list[str] = []
        rc = rec["room_code"]
        room = rooms.get(rc)
        if not rc or room is None:
            errors.append(f"Unknown classroom '{rc}'.")
        if not rec["subject"]:
            errors.append("Missing subject.")
        if not rec["assigned_faculty"]:
            errors.append("Missing assigned_faculty.")

        try:
            st = _parse_hhmm(rec["start_time"], "start_time")
            et = _parse_hhmm(rec["end_time"], "end_time")
            if et <= st:
                errors.append("end_time must be after start_time.")
        except ValueError as exc:
            errors.append(str(exc))

        try:
            _zone(rec["timezone"])
        except ValueError as exc:
            errors.append(str(exc))

        day_or_date = (rec["day_or_date"] or "").strip()
        kind = "dated"
        sched_date: date | None = None
        dow: int | None = None
        if day_or_date.lower() in DAYS_MAP:
            kind = "recurring"
            dow = DAYS_MAP[day_or_date.lower()]
        else:
            try:
                sched_date = date.fromisoformat(day_or_date)
            except ValueError:
                errors.append("day_or_date must be YYYY-MM-DD or a weekday name.")

        eff_from = eff_to = None
        if rec["effective_from"]:
            try:
                eff_from = date.fromisoformat(rec["effective_from"])
            except ValueError:
                errors.append("Invalid effective_from date.")
        if rec["effective_to"]:
            try:
                eff_to = date.fromisoformat(rec["effective_to"])
            except ValueError:
                errors.append("Invalid effective_to date.")

        action = "error"
        if not errors and room is not None:
            # Check exact idempotency against DB
            is_dup_db = any(
                s.classroom_id == room.id
                and s.subject == rec["subject"]
                and s.assigned_faculty == rec["assigned_faculty"]
                and s.schedule_kind == kind
                and s.schedule_date == sched_date
                and s.day_of_week == dow
                and s.start_time == rec["start_time"]
                and s.end_time == rec["end_time"]
                and s.timezone == rec["timezone"]
                for s in existing_scheds
            )
            if is_dup_db:
                action = "unchanged"
            else:
                # Check overlap against DB and earlier rows in sheet
                from .classroom_timetable import TimetableRepository
                for ex in existing_scheds:
                    if ex.classroom_id == room.id and TimetableRepository._schedules_conflict(kind, sched_date, dow, rec["start_time"], rec["end_time"], ex):
                        errors.append(f"Overlaps existing schedule '{ex.subject}' ({ex.start_time}–{ex.end_time}).")
                        break
                for prev_it in sheet_items:
                    if prev_it["classroom_id"] == room.id and prev_it["start_time"] < rec["end_time"] and rec["start_time"] < prev_it["end_time"]:
                        same_day = (
                            (kind == "dated" and prev_it["kind"] == "dated" and sched_date == prev_it["schedule_date"])
                            or (kind == "recurring" and prev_it["kind"] == "recurring" and dow == prev_it["day_of_week"])
                        )
                        if same_day:
                            errors.append(f"Duplicate/overlapping row in sheet with row {prev_it['row_number']}.")
                            break
                action = "error" if errors else "create"
                if action == "create":
                    sheet_items.append({
                        "row_number": rec["row_number"],
                        "classroom_id": room.id,
                        "kind": kind,
                        "schedule_date": sched_date,
                        "day_of_week": dow,
                        "start_time": rec["start_time"],
                        "end_time": rec["end_time"],
                    })

        counts[action] += 1
        preview_rows.append({
            "row_number": rec["row_number"],
            "room_code": rc,
            "classroom_id": str(room.id) if room else None,
            "subject": rec["subject"],
            "assigned_faculty": rec["assigned_faculty"],
            "schedule_kind": kind,
            "schedule_date": sched_date.isoformat() if sched_date else None,
            "day_of_week": dow,
            "start_time": rec["start_time"],
            "end_time": rec["end_time"],
            "timezone": rec["timezone"],
            "effective_from": eff_from.isoformat() if eff_from else None,
            "effective_to": eff_to.isoformat() if eff_to else None,
            "action": action,
            "errors": errors,
        })

    return {"rows": preview_rows, "counts": counts, "valid": counts["error"] == 0}


def commit_timetable_import(
    filename: str,
    data: bytes,
    *,
    column_map: dict[str, str] | None = None,
    default_room_code: str | None = None,
    default_timezone: str = "Asia/Kolkata",
) -> dict[str, Any]:
    prev = preview_timetable_import(
        filename, data, column_map=column_map, default_room_code=default_room_code, default_timezone=default_timezone,
    )
    if not prev["valid"]:
        raise ValueError("Fix row-level validation errors before confirming timetable import.")

    engine = get_engine()
    created_schedules = 0
    created_occurrences = 0
    unchanged = 0
    with Session(engine) as db, db.begin():
        for r in prev["rows"]:
            if r["action"] == "unchanged":
                unchanged += 1
                continue
            cid = uuid.UUID(r["classroom_id"])
            sched_date = date.fromisoformat(r["schedule_date"]) if r["schedule_date"] else None
            sched = TimetableSchedule(
                classroom_id=cid,
                subject=r["subject"],
                assigned_faculty=r["assigned_faculty"],
                schedule_kind=r["schedule_kind"],
                schedule_date=sched_date,
                day_of_week=r["day_of_week"],
                start_time=r["start_time"],
                end_time=r["end_time"],
                timezone=r["timezone"],
            )
            db.add(sched)
            db.flush()
            created_schedules += 1

            occ_dates: list[date] = []
            if r["schedule_kind"] == "dated" and sched_date is not None:
                occ_dates.append(sched_date)
            elif r["schedule_kind"] == "recurring" and r["effective_from"] and r["effective_to"]:
                cur = date.fromisoformat(r["effective_from"])
                end_d = date.fromisoformat(r["effective_to"])
                while cur <= end_d:
                    if cur.weekday() == r["day_of_week"]:
                        occ_dates.append(cur)
                    cur += timedelta(days=1)

            for od in occ_dates:
                s_at, e_at = _occurrence_bounds(od, r["start_time"], r["end_time"], r["timezone"])
                occ = LectureOccurrence(
                    schedule_id=sched.id,
                    classroom_id=cid,
                    subject=r["subject"],
                    assigned_faculty=r["assigned_faculty"],
                    occurrence_date=od,
                    timezone=r["timezone"],
                    scheduled_start_at=s_at,
                    scheduled_end_at=e_at,
                )
                db.add(occ)
                created_occurrences += 1

    return {
        "created_schedules": created_schedules,
        "created_occurrences": created_occurrences,
        "unchanged": unchanged,
    }
