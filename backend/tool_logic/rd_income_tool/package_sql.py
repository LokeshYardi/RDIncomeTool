from __future__ import annotations

import re
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from .config import DEFAULT_PKG_NAME
from .home_codes import DUPLICATE_RENT_LIMIT, BuildingRow

# Voyager WLINCLIMIT / WLINCLIMITDET (validated on client DB):
# - Headers: SCODE, SDESC, IPERCENTINCOMELIMIT (e.g. HUDSLO50 / HUDSLO80, TCOR50).
# - Detail: HINCLIMIT, DTLIMITEFFECTIVE, DTLIMITEXPIRATION, CLIMIT1..CLIMIT8.
LIMIT_BANDS: tuple[tuple[int, str], ...] = (
    (50, "vli_"),
    (80, "li_"),
)

SDESC_MAX = 100
_OPEN_ENDED_EXPIRATION = date(2100, 1, 1)


def voyager_scode_for_band(building_code: str, ipct: int) -> str:
    """Six-character root + 50/80 suffix (matches HUDSLO50 / HUDSLO80 in Voyager)."""
    root = re.sub(r"\d+$", "", (building_code or "").strip().upper())
    if not root:
        root = (building_code or "").strip().upper()
    root = root[:6]
    return f"{root}{ipct}"[:8]


def generate_package(
    rows: list[BuildingRow],
    income_by_code: dict[str, pd.DataFrame],
    save_path: Path | None = None,
    *,
    include_xref: bool = False,
) -> tuple[str, list[str]]:
    voyager_by_code = _voyager_lookup(rows)
    sections: list[str] = []
    codes: list[str] = []
    skip: list[str] = []

    for code, df in income_by_code.items():
        if code.startswith("_"):
            continue
        if code == DUPLICATE_RENT_LIMIT:
            continue
        try:
            _validate_building_code(code)
        except ValueError as e:
            skip.append(f"{code} - {e}")
            continue
        voy = voyager_by_code.get(code.upper())
        if not voy:
            skip.append(f"{code} - no Voyager HUD on building list")
            continue
        if "Effective Date" not in df.columns:
            skip.append(f"{code} - missing Effective Date column")
            continue
        try:
            col_maps = _resolve_column_maps(df)
        except ValueError as e:
            skip.append(f"{code} - {e}")
            continue
        if len(df) < 1:
            skip.append(f"{code} - no data rows")
            continue

        for ipct, prefix in LIMIT_BANDS:
            scode = voyager_scode_for_band(code, ipct)
            try:
                _validate_voyager_scode(scode)
            except ValueError as e:
                skip.append(f"{code} ({ipct}%): {e}")
                continue
            section_idx = len(codes) + 1
            sections.append(
                _build_single_limit_section(
                    scode,
                    voy,
                    df,
                    col_maps,
                    ipct,
                    prefix,
                    section_idx,
                    include_xref=include_xref,
                )
            )
            codes.append(scode)

    if not sections:
        return "", skip

    sql = _header(DEFAULT_PKG_NAME, ", ".join(codes)) + "".join(sections) + _footer()
    if save_path:
        save_path.write_text(sql, encoding="utf-8")
    return sql, skip


def _voyager_lookup(rows: list[BuildingRow]) -> dict[str, str]:
    out: dict[str, str] = {}
    for row in rows:
        code = (row.home_code or "").strip().upper()
        if code and code != DUPLICATE_RENT_LIMIT:
            out[code] = (row.voyager_hud or "").strip()
    return out


def _validate_building_code(code: str) -> None:
    if not code:
        raise ValueError("RD Income Limit Code cannot be blank")
    if len(code) > 8:
        raise ValueError("RD Income Limit Code length exceeds 8 characters")


def _validate_voyager_scode(scode: str) -> None:
    if not scode or len(scode) > 8:
        raise ValueError(f"Derived Voyager SCODE invalid: {scode!r}")


def _resolve_column_maps(df: pd.DataFrame) -> dict[tuple[int, str], str]:
    cols = {str(c): c for c in df.columns}
    maps: dict[tuple[int, str], str] = {}
    for ipct, prefix in LIMIT_BANDS:
        for hs in range(1, 9):
            name = f"{prefix}{hs}"
            if name not in cols:
                raise ValueError(f'Missing column header "{name}"')
            maps[(ipct, name)] = cols[name]
    return maps


def _sorted_detail_rows(df: pd.DataFrame, eff_col: str) -> list[pd.Series]:
    work = df.copy()
    work["_eff_sort"] = pd.to_datetime(work[eff_col], errors="coerce")
    work = work.dropna(subset=["_eff_sort"])
    work = work.sort_values("_eff_sort")
    return [work.loc[idx] for idx in work.index]


def _expiration_sql(eff_dates: list[pd.Timestamp], index: int) -> str:
    if index + 1 < len(eff_dates):
        end = eff_dates[index + 1].to_pydatetime().date() - timedelta(days=1)
        return f"'{end.isoformat()}'"
    return f"'{_OPEN_ENDED_EXPIRATION.isoformat()}'"


def _build_single_limit_section(
    scode: str,
    voyager_hud: str,
    df: pd.DataFrame,
    col_maps: dict[tuple[int, str], str],
    ipct: int,
    prefix: str,
    section_idx: int,
    *,
    include_xref: bool,
) -> str:
    sdesc = f"{ipct}% RD {voyager_hud.strip()}"
    if len(sdesc) > SDESC_MAX:
        sdesc = sdesc[:SDESC_MAX]
    var = f"@HINCLIMIT_{section_idx}"
    scode_sql = _sql_quote(scode.strip())
    scode_esc = scode.replace("'", "''")
    lines = [
        "",
        f"    /* --- SECTION: {scode_esc} ({ipct}%) --- */",
        "    IF NOT EXISTS (",
        "        SELECT 1",
        "        FROM wlinclimit",
        f"        WHERE RTRIM(SCODE) = {scode_sql}",
        "    )",
        "    BEGIN",
        "        INSERT INTO wlinclimit (SCODE, SDESC, IPERCENTINCOMELIMIT, HUSER)",
        f"        VALUES ({scode_sql}, {_sql_quote(sdesc)}, {ipct}, 0);",
        "",
        f"        DECLARE {var} INT = CAST(SCOPE_IDENTITY() AS INT);",
        "",
    ]
    eff_col = "Effective Date"
    detail_rows = _sorted_detail_rows(df, eff_col)
    if not detail_rows:
        raise ValueError(f"No valid effective dates for {scode}")
    eff_ts = [pd.to_datetime(r[eff_col]) for r in detail_rows]

    for i, row in enumerate(detail_rows):
        dt = _sql_date(row[eff_col])
        if not dt:
            raise ValueError(f"Missing or invalid Effective Date for {scode}")
        exp = _expiration_sql(eff_ts, i)
        limits = [
            _sql_number(row[col_maps[(ipct, f"{prefix}{hs}")]])
            for hs in range(1, 9)
        ]
        lines.append(
            "        INSERT INTO wlinclimitdet (HINCLIMIT, DTLIMITEFFECTIVE, DTLIMITEXPIRATION, HUSER, "
            "CLIMIT1, CLIMIT2, CLIMIT3, CLIMIT4, CLIMIT5, CLIMIT6, CLIMIT7, CLIMIT8) "
            f"VALUES ({var}, {dt}, {exp}, 0, "
            + ", ".join(limits)
            + ");"
        )

    if include_xref and voyager_hud.strip():
        cat = str(ipct)
        voy_sql = _sql_quote(voyager_hud.strip())
        lines.extend(
            [
                "",
                "        IF NOT EXISTS (",
                "            SELECT 1",
                "            FROM hmMasterIncomeLimitXRef",
                f"            WHERE hWLIncLimit = {var}",
                f"              AND sDisplayMetroAreaName = {voy_sql}",
                f"              AND sIncomeLimitCategory = {cat}",
                "        )",
                "        BEGIN",
                "            INSERT INTO hmMasterIncomeLimitXRef (",
                "                sDisplayMetroAreaName, sIncomeLimitType, sIncomeLimitCategory,",
                "                hWLIncLimit, bActive",
                "            )",
                f"            VALUES ({voy_sql}, 'Rural Development', {cat}, {var}, 1);",
                "        END;",
            ]
        )

    lines.append("    END;")
    return "\n".join(lines) + "\n"


def _header(pkg_name: str, code_list: str) -> str:
    today = date.today().strftime("%m/%d/%Y")
    return (
        f"//NOTES\n"
        f"  Name        : {pkg_name}\n"
        f"  Date        : {today}\n"
        f"  Created By  : \n"
        f"  Description : Inserts RD WLINCLIMIT/WLINCLIMITDET for SCODEs ({code_list}). "
        f"Each building produces {{root}}50 and {{root}}80 from the first 6 characters of the RD code. "
        f"Skipped if SCODE already exists.\n"
        f"  Notes       : This package is case-specific. Do not load it for another client.\n"
        f"//END NOTES\n\n"
        f"//SQL\n\n"
        f"SET NOCOUNT ON;\n\n"
        f"BEGIN TRY\n"
        f"    BEGIN TRAN;\n\n"
    )


def _footer() -> str:
    return (
        "    COMMIT TRAN;\n"
        "END TRY\n"
        "BEGIN CATCH\n"
        "    IF @@TRANCOUNT > 0\n"
        "        ROLLBACK TRAN;\n"
        "    ;THROW;\n"
        "END CATCH;\n"
        "//End SQL\n"
    )


def _sql_quote(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def _sql_date(v) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    if isinstance(v, pd.Timestamp):
        return f"'{v.strftime('%Y-%m-%d')}'"
    try:
        d = pd.to_datetime(v)
        return f"'{d.strftime('%Y-%m-%d')}'"
    except (ValueError, TypeError):
        return ""


def _sql_number(v) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "NULL"
    if isinstance(v, str) and not v.strip():
        return "NULL"
    try:
        f = float(v)
        if f == int(f):
            return str(int(f))
        return str(f)
    except (ValueError, TypeError):
        return "NULL"
