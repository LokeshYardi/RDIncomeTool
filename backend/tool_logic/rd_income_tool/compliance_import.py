from __future__ import annotations

import re
import warnings
from pathlib import Path

warnings.filterwarnings(
    "ignore",
    message="Data Validation extension is not supported",
    module="openpyxl",
)

from dataclasses import dataclass, field

from .excel_io import load_openpyxl_workbook
from .home_codes import BuildingRow
from .utils import building_dedupe_key, normalize_location_part, normalize_text, state_to_code


@dataclass
class ImportSummary:
    rows: list[BuildingRow] = field(default_factory=list)
    skipped_dupes: int = 0
    files_processed: int = 0
    file_row_counts: dict[str, int] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


def import_building_folder(folder: Path) -> ImportSummary:
    """Import every compliance .xls/.xlsx in the folder (and subfolders), like the Excel macro."""
    summary = ImportSummary()
    seen: set[str] = set()
    paths = sorted(
        p
        for p in folder.rglob("*.xls*")
        if p.is_file() and not p.name.startswith("~$")
    )
    for path in paths:
        try:
            imported = _import_workbook(path)
        except Exception as exc:
            summary.errors.append(f"{path.name}: {exc}")
            continue
        summary.files_processed += 1
        added = 0
        for row in imported:
            key = _import_dedupe_key(row)
            if not key:
                continue
            if key in seen:
                summary.skipped_dupes += 1
                continue
            seen.add(key)
            summary.rows.append(row)
            added += 1
        summary.file_row_counts[path.name] = added
    if summary.errors and not summary.rows:
        raise RuntimeError("Could not read compliance file(s):\n" + "\n".join(summary.errors))
    return summary


def _import_dedupe_key(row: BuildingRow) -> str:
    """Excel macro: dedupe by address; include building id when present (multi-building sites)."""
    addr = normalize_location_part(row.address)
    if not addr:
        return building_dedupe_key(row.address, row.city, row.state, row.zip)
    bid = normalize_text(getattr(row, "building_id", "") or "")
    if bid:
        return f"{addr}|{bid}"
    return addr


def _import_workbook(path: Path) -> list[BuildingRow]:
    # read_only=False so hyperlinks and merged layouts work (standard compliance templates).
    wb = load_openpyxl_workbook(path, data_only=True)
    out: list[BuildingRow] = []
    if "Building Info" in wb.sheetnames:
        out.extend(_import_building_info_sheet(wb["Building Info"]))
    else:
        for name in wb.sheetnames:
            if "building" in name.lower() and "info" in name.lower():
                out.extend(_import_building_info_sheet(wb[name]))
                break
    county_by_address = _county_from_building_info_hyperlinks(wb)
    for row in out:
        key = (row.address or "").strip().upper()
        if key and key in county_by_address and not (row.county or "").strip():
            row.county = county_by_address[key]
    wb.close()
    return out


def _import_building_info_sheet(ws) -> list[BuildingRow]:
    header_row = _find_building_info_header_row(ws, max_row=40)
    headers = _header_map_on_row(ws, header_row)
    addr_col = _pick_column(headers, ("building address", "address"))
    city_col = _pick_column(headers, ("building city", "city"))
    state_col = _pick_column(headers, ("building state", "state"))
    zip_col = _pick_column(headers, ("building zip", "building zip code", "zip", "zip code"))
    county_col = _pick_column(headers, ("building county", "county"))
    building_id_col = _pick_column(headers, ("voyager building id", "building id"))
    if not all([addr_col, city_col, state_col, zip_col]):
        return []

    last_row = _last_used_row(ws, [addr_col, city_col, state_col, zip_col])
    rows: list[BuildingRow] = []
    for r in range(header_row + 1, last_row + 1):
        addr = _cell(ws, r, addr_col)
        if not str(addr).strip():
            continue
        city = str(_cell(ws, r, city_col)).strip()
        state = state_to_code(str(_cell(ws, r, state_col)))
        zip_code = _format_zip(_cell(ws, r, zip_col))
        building_id = ""
        if building_id_col:
            building_id = str(_cell(ws, r, building_id_col)).strip()
        county_raw = str(_cell(ws, r, county_col)).strip() if county_col else ""
        county = _format_county_from_sheet(county_raw, str(_cell(ws, r, state_col)))
        rows.append(
            BuildingRow(
                address=str(addr).strip(),
                city=city,
                state=state,
                zip=zip_code,
                county=county,
                building_id=building_id,
            )
        )
    return rows


def _county_from_building_info_hyperlinks(wb) -> dict[str, str]:
    """Map normalized address -> county label parsed from USPS/county hyperlinks."""
    if "Building Info" not in wb.sheetnames:
        return {}
    ws = wb["Building Info"]
    header_row = _find_building_info_header_row(ws, max_row=40)
    headers = _header_map_on_row(ws, header_row)
    addr_col = _pick_column(headers, ("building address", "address"))
    county_col = _pick_column(headers, ("building county", "county"))
    if not addr_col or not county_col:
        return {}
    out: dict[str, str] = {}
    for r in range(header_row + 1, (ws.max_row or 0) + 1):
        addr = str(_cell(ws, r, addr_col)).strip()
        if not addr:
            continue
        cell = ws.cell(r, county_col)
        hyperlink = getattr(cell, "hyperlink", None)
        target = ""
        if hyperlink is not None:
            target = (hyperlink.target or "") + " " + (hyperlink.location or "")
        display = str(cell.value or "").strip()
        county = _county_from_link_text(target) or _format_county_from_display(display, "")
        if county:
            out[addr.upper()] = county
    return out


def _county_from_link_text(text: str) -> str:
    m = re.search(r"county=([^&]+)", text, re.I)
    if m:
        return m.group(1).replace("+", " ").strip()
    m2 = re.search(r"/([A-Za-z0-9_+-]+%20[A-Za-z]+)_County", text, re.I)
    if m2:
        return m2.group(1).replace("%20", " ").replace("_", " ") + " County"
    return ""


def _normalize_header(text: str) -> str:
    return " ".join(str(text).strip().lower().split())


def _find_building_info_header_row(ws, max_row: int) -> int:
    targets = {_normalize_header(h) for h in ("building address", "address")}
    for r in range(1, max_row + 1):
        for c in range(1, (ws.max_column or 1) + 1):
            v = ws.cell(r, c).value
            if v is not None and _normalize_header(v) in targets:
                return r
    return 1


def _header_map_on_row(ws, header_row: int) -> dict[str, int]:
    out: dict[str, int] = {}
    for c in range(1, (ws.max_column or 1) + 1):
        v = ws.cell(header_row, c).value
        if v is None:
            continue
        key = _normalize_header(v)
        if key and key not in out:
            out[key] = c
    return out


def _last_used_row(ws, columns: list[int]) -> int:
    last = 1
    max_r = ws.max_row or 1
    for col in columns:
        for r in range(max_r, 0, -1):
            if str(_cell(ws, r, col)).strip():
                last = max(last, r)
                break
    return last


def _pick_column(headers: dict[str, int], candidates: tuple[str, ...]) -> int | None:
    for name in candidates:
        col = headers.get(_normalize_header(name))
        if col:
            return col
    return None


def _format_zip(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value == int(value):
        return str(int(value))
    return str(value).strip()


def _format_county_from_sheet(county: str, state_raw: str) -> str:
    if not county:
        return ""
    st = state_to_code(state_raw)
    return _format_county_from_display(county, st)


def _format_county_from_display(county: str, st: str) -> str:
    c = (county or "").strip()
    if not c:
        return ""
    low = c.lower()
    has_county_word = "county" in low
    has_other_unit = any(
        token in low
        for token in (
            " borough",
            " census area",
            " municipality",
            " parish",
            " city and borough",
            " planning region",
        )
    )
    if not has_county_word and not has_other_unit and st:
        c = f"{c} County, {st}"
    elif "," not in c and st:
        c = f"{c}, {st}"
    return c


def _cell(ws, row: int, col: int):
    return ws.cell(row, col).value or ""
