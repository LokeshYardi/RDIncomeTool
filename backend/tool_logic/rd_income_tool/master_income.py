from __future__ import annotations

import re

import pandas as pd

from .config import YEARS_ORDER
from .excel_io import read_excel_sheet
from .workbook_sources import resolve_income_master_workbook
from .home_codes import DUPLICATE_RENT_LIMIT, BuildingRow
from .utils import normalize_text

_SKIP_STATUS = frozenset({
    "NO PDF FOR YEAR",
    "MASTER NOT FOUND",
    "PDF NOT FOUND",
    "NOT FOUND",
})


class MasterIncomeService:
    def __init__(self) -> None:
        self._df: pd.DataFrame | None = None
        self._df_by_state: dict[str, pd.DataFrame] = {}
        self.source_label: str = ""

    def reload(self, *, refresh: bool = False) -> None:
        resolved = resolve_income_master_workbook(refresh=refresh)
        self.source_label = resolved.source_label
        self._df = read_excel_sheet(
            resolved.path, resolved.sheet, force_refresh=refresh
        )
        self._rebuild_state_index()

    def _rebuild_state_index(self) -> None:
        self._df_by_state = {}
        if self._df is None or self._df.empty or "State" not in self._df.columns:
            return
        states = self._df["State"].astype(str).str.upper().str.strip()
        for st, idx in states.groupby(states).groups.items():
            if st:
                self._df_by_state[st] = self._df.loc[idx]

    def ensure_loaded(self, *, refresh: bool = False) -> None:
        if self._df is None or refresh:
            self.reload(refresh=refresh)

    @property
    def dataframe(self) -> pd.DataFrame:
        if self._df is None:
            self.reload()
        return self._df

    def populate_for_rows(self, rows: list[BuildingRow]) -> tuple[dict[str, pd.DataFrame], list[str]]:
        df = self.dataframe
        year_col = "Year"

        unique: dict[str, tuple[str, str, str]] = {}
        for row in rows:
            code = (row.home_code or "").strip().upper()
            if not code or code == DUPLICATE_RENT_LIMIT:
                continue
            if code not in unique:
                unique[code] = (
                    (row.state or "").strip().upper()[:2],
                    (row.voyager_hud or "").strip(),
                    (row.hud_area or "").strip(),
                )

        result: dict[str, pd.DataFrame] = {}
        skipped: list[str] = []

        for code, (st, display_metro, hud_metro) in unique.items():
            if not st or not display_metro:
                skipped.append(f"{code}: missing state or Voyager / display metro name")
                continue
            matched = self._match_consolidated_rows(df, st, display_metro, hud_metro)
            if matched.empty:
                skipped.append(
                    f"{code}: no master rows for {st} + display metro '{display_metro}'"
                )
                continue
            if "Status" in matched.columns:
                status = matched["Status"].astype(str).str.strip().str.upper()
                matched = matched[~status.isin(_SKIP_STATUS)]
            if matched.empty:
                skipped.append(f"{code}: all years missing or invalid in master (Status)")
                continue
            matched[year_col] = pd.to_numeric(matched[year_col], errors="coerce")
            matched = matched[matched[year_col].isin(YEARS_ORDER)]
            matched["_year_sort"] = matched[year_col].map({y: i for i, y in enumerate(YEARS_ORDER)})
            matched = matched.sort_values("_year_sort").drop(columns=["_year_sort"])
            result[code] = matched

        return result, skipped

    def _match_consolidated_rows(
        self,
        df: pd.DataFrame,
        st: str,
        display_metro: str,
        hud_metro: str,
    ) -> pd.DataFrame:
        st_key = st.upper()
        scoped = self._df_by_state.get(st_key)
        if scoped is None or scoped.empty:
            return df.iloc[0:0]
        candidates = [
            ("Display Metro Area Name", display_metro),
            ("Display Metro Area Name", _strip_metro_suffix(display_metro)),
            ("Metro Area Name", hud_metro),
            ("Metro Area Name", display_metro),
            ("Display Metro Area Name", hud_metro),
        ]
        seen_norm: set[str] = set()
        for col, value in candidates:
            if not (value or "").strip():
                continue
            key = f"{col}|{normalize_text(value)}"
            if key in seen_norm:
                continue
            seen_norm.add(key)
            if col not in scoped.columns:
                continue
            val_n = normalize_text(value)
            mask = scoped[col].astype(str).map(normalize_text) == val_n
            if mask.any():
                return scoped.loc[mask].copy()
        disp_n = normalize_text(display_metro)
        if "(" in display_metro and "Display Metro Area Name" in scoped.columns:
            mask = scoped["Display Metro Area Name"].astype(str).map(normalize_text) == disp_n
            if mask.any():
                return scoped.loc[mask].copy()
        return scoped.iloc[0:0]


def _strip_metro_suffix(label: str) -> str:
    return re.sub(r"\s*\(metro\)\s*$", "", (label or "").strip(), flags=re.IGNORECASE)
