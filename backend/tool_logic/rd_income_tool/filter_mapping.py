from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .excel_io import read_excel_sheet
from .workbook_sources import resolve_filter_workbook
from .utils import (
    county_basename,
    county_match_aliases,
    format_filter_county_display,
    normalize_text,
    normalize_town_basename,
)

VOY_NO_MATCH = "NOT FOUND"

_FILTER_SHEET_NAMES = ("Filter_Values", "Sheet1")

_CANONICAL_FILTER_COLUMNS = (
    "State Abbreviation",
    "County Name",
    "County Town",
    "2026 Metro Area Name",
    "sDisplay Metro Area Name",
)

_HEADER_TO_CANONICAL: dict[str, str] = {
    "state code": "State Abbreviation",
    "state abbreviation": "State Abbreviation",
    "county name": "County Name",
    "county town": "County Town",
    "hud area name": "2026 Metro Area Name",
    "2026 metro area name": "2026 Metro Area Name",
    "metro area name": "2026 Metro Area Name",
    "voyager hud area name": "sDisplay Metro Area Name",
    "sdisplay metro area name": "sDisplay Metro Area Name",
    "display metro area name": "sDisplay Metro Area Name",
}


def _header_key(column: str) -> str:
    return normalize_text(column).replace("_", " ").lower()


def canonicalize_filter_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """SharePoint RD Filter Sheet..xlsx uses State_Code / HUD_Area_Name; legacy uses State Abbreviation."""
    out = df.copy()
    rename: dict[str, str] = {}
    for col in out.columns:
        key = _header_key(str(col))
        target = _HEADER_TO_CANONICAL.get(key)
        if target:
            rename[col] = target
    if rename:
        out = out.rename(columns=rename)
    missing = [c for c in _CANONICAL_FILTER_COLUMNS if c not in out.columns]
    if missing:
        raise KeyError(
            "Filter workbook column headers were not recognized.\n\n"
            "Expected SharePoint RD columns (State_Code, County_Name, County_Town, "
            "HUD_Area_Name, Voyager_HUD_Area_Name) or legacy Filter.xlsx headers.\n\n"
            f"Missing: {', '.join(missing)}\n"
            f"Found: {', '.join(str(c) for c in df.columns)}"
        )
    return out


def load_filter_dataframe(path, *, force_refresh: bool = False) -> pd.DataFrame:
    last_error: Exception | None = None
    for sheet in _FILTER_SHEET_NAMES:
        try:
            raw = read_excel_sheet(path, sheet, force_refresh=force_refresh)
            raw.columns = [str(c).strip() for c in raw.columns]
            return canonicalize_filter_dataframe(raw)
        except ValueError as exc:
            last_error = exc
            continue
    msg = f"Could not read worksheet Filter_Values or Sheet1 from:\n{path}"
    raise RuntimeError(msg) from last_error


@dataclass
class FilterMapResult:
    voyager_hud: str
    hud_area_name: str
    message: str = ""

    @property
    def ok(self) -> bool:
        return bool(self.voyager_hud) and self.voyager_hud != VOY_NO_MATCH


@dataclass
class CityTownFilterResult:
    county_town: str
    county_name: str
    hud_area_name: str
    voyager_hud: str


class FilterMapper:
    """VBA MapCountyListToVoyager / VoyLoadFilterDictionary equivalent for Filter_Values."""

    def __init__(self) -> None:
        self._df: pd.DataFrame | None = None
        self._dict: dict[str, str] | None = None
        self.source_label: str = ""

    def reload(self, *, refresh: bool = False) -> None:
        resolved = resolve_filter_workbook(refresh=refresh)
        self.source_label = resolved.source_label
        self._df = load_filter_dataframe(resolved.path, force_refresh=refresh)
        self._dict = self._build_dictionary(self._df)

    def ensure_loaded(self) -> None:
        if self._df is None or self._dict is None:
            self.reload()

    def _ensure_loaded(self) -> None:
        self.ensure_loaded()

    @property
    def dataframe(self) -> pd.DataFrame:
        if self._df is None:
            self.reload()
        return self._df

    def map_row(
        self,
        state: str,
        county: str,
        county_town: str,
        hud_area: str,
    ) -> FilterMapResult:
        self._ensure_loaded()
        st = (state or "").strip().upper()[:2]
        if not st:
            return FilterMapResult(VOY_NO_MATCH, "", "Missing state")

        hud = (hud_area or "").strip()
        co = (county or "").strip()
        town = (county_town or "").strip()

        # County Town rows use unique sDisplay values (e.g. "... MSA (Lyme town)") — not dict "(metro)".
        if town:
            town_rows = self._match_town_key(self.dataframe, st, town)
            if not town_rows.empty:
                narrowed = self._narrow_by_hud(town_rows, hud)
                picked = self._result_from_filter_rows(narrowed if not narrowed.empty else town_rows, hud)
                if picked.ok:
                    return picked

        if hud:
            voy = self._lookup_dict(st, co, hud)
            if voy:
                return FilterMapResult(voy, hud, "")
            if town:
                voy = self._lookup_dict(st, town, hud)
                if voy:
                    return FilterMapResult(voy, hud, "")

        candidates = self._rows_for_county_or_town(st, co, town)
        if candidates.empty:
            return FilterMapResult(VOY_NO_MATCH, "", "No filter row for county/town + state")

        narrowed = self._narrow_by_hud(candidates, hud)
        if not narrowed.empty:
            candidates = narrowed
        return self._result_from_filter_rows(
            candidates,
            hud,
            multi_msg=f"Multiple filter matches ({len(candidates)}); enter County Town or run Fetch County / HUD",
        )

    def lookup_voyager(
        self,
        state: str,
        county: str,
        county_town: str,
        hud_area: str,
    ) -> tuple[str, str]:
        res = self.map_row(state, county, county_town, hud_area)
        return res.voyager_hud, res.message

    def canonical_filter_labels(
        self,
        state: str,
        county: str,
        county_town: str,
        hud_area: str,
    ) -> tuple[str, str] | None:
        """Single matching RD filter row — canonical County_Name / County_Town for the grid."""
        self._ensure_loaded()
        st = (state or "").strip().upper()[:2]
        if not st:
            return None
        candidates = self._rows_for_county_or_town(st, (county or "").strip(), (county_town or "").strip())
        if candidates.empty:
            return None
        narrowed = self._narrow_by_hud(candidates, hud_area)
        if len(narrowed) == 1:
            pick = narrowed
        elif len(candidates) == 1:
            pick = candidates
        else:
            return None
        row = pick.iloc[0]
        county_disp = format_filter_county_display(str(row.get("County Name") or ""))
        town = str(row.get("County Town") or "").strip()
        if not county_disp:
            return None
        return county_disp, town

    def resolve_from_county_town(self, state: str, county_town: str) -> CityTownFilterResult | None:
        self._ensure_loaded()
        st = (state or "").strip().upper()[:2]
        return self._row_to_town_result(self._match_town_key(self.dataframe, st, county_town))

    def resolve_from_city(self, state: str, city: str) -> CityTownFilterResult | None:
        """No county on compliance: match City to Filter Sheet1 County Town."""
        self._ensure_loaded()
        st = (state or "").strip().upper()[:2]
        city_base = normalize_town_basename(city)
        if not st or not city_base:
            return None

        df = self.dataframe
        mask = df["State Abbreviation"].astype(str).str.upper().str.strip() == st
        subset = df[mask]
        if subset.empty:
            return None

        town_bases = subset["County Town"].astype(str).map(normalize_town_basename)
        hits = subset[town_bases == city_base]
        if hits.empty:
            town_col_norm = subset["County Town"].astype(str).map(normalize_text)
            hits = subset[town_col_norm == normalize_text(city)]
        return self._row_to_town_result(hits)

    def _row_to_town_result(self, hits: pd.DataFrame) -> CityTownFilterResult | None:
        if hits is None or hits.empty:
            return None
        metros = hits["2026 Metro Area Name"].astype(str).str.strip().unique()
        voyagers = hits["sDisplay Metro Area Name"].astype(str).str.strip().unique()
        if len(metros) > 1 or len(voyagers) > 1:
            return None
        row = hits.iloc[0]
        county_town = str(row["County Town"]).strip()
        county_name = str(row.get("County Name", "") or "").strip()
        metro = str(row["2026 Metro Area Name"]).strip()
        voy = str(row["sDisplay Metro Area Name"]).strip()
        if not county_town or not metro or not voy:
            return None
        return CityTownFilterResult(
            county_town=county_town,
            county_name=county_name,
            hud_area_name=metro,
            voyager_hud=voy,
        )

    def _narrow_by_hud(self, candidates: pd.DataFrame, hud: str) -> pd.DataFrame:
        if candidates.empty:
            return candidates
        if not (hud or "").strip():
            return candidates
        hud_n = normalize_text(hud)
        narrowed = candidates[
            candidates["2026 Metro Area Name"]
            .astype(str)
            .map(lambda v: normalize_text(v) == hud_n)
        ]
        if narrowed.empty:
            narrowed = candidates[
                candidates["2026 Metro Area Name"]
                .astype(str)
                .map(lambda v: hud_n in normalize_text(v) or normalize_text(v) in hud_n)
            ]
        return narrowed

    def _result_from_filter_rows(
        self,
        candidates: pd.DataFrame,
        hud: str,
        multi_msg: str = "Multiple filter matches",
    ) -> FilterMapResult:
        if candidates.empty:
            return FilterMapResult(VOY_NO_MATCH, "", "No filter row for county/town + state")
        if len(candidates) == 1:
            row = candidates.iloc[0]
            metro = str(row["2026 Metro Area Name"]).strip()
            voy = str(row["sDisplay Metro Area Name"]).strip()
            return FilterMapResult(voy or VOY_NO_MATCH, metro or hud, "")
        voyagers = sorted(
            set(candidates["sDisplay Metro Area Name"].astype(str).str.strip()) - {""}
        )
        if len(voyagers) == 1:
            row = candidates.iloc[0]
            metro = str(row["2026 Metro Area Name"]).strip()
            return FilterMapResult(voyagers[0], metro or hud, "")
        return FilterMapResult(VOY_NO_MATCH, "", multi_msg)

    def _build_dictionary(self, df: pd.DataFrame) -> dict[str, str]:
        d: dict[str, str] = {}
        for _, row in df.iterrows():
            st = row.get("State Abbreviation")
            county = row.get("County Name")
            town = row.get("County Town")
            hud = row.get("2026 Metro Area Name")
            out = row.get("sDisplay Metro Area Name")
            if pd.isna(st) or pd.isna(county) or pd.isna(hud) or pd.isna(out):
                continue
            self._dict_add_aliases(d, st, county, hud, out)
            if town is not None and str(town).strip():
                self._dict_add_aliases(d, st, town, hud, out)
        return d

    def _dict_add_aliases(
        self,
        d: dict[str, str],
        state_val,
        county_val,
        hud_val,
        out_val,
    ) -> None:
        st = normalize_text(state_val)
        co = normalize_text(county_val)
        hud = normalize_text(hud_val)
        if not st or not co or not hud:
            return
        out = str(out_val).strip() if out_val is not None else ""
        for co_alias in county_match_aliases(co, st):
            self._dict_store(d, f"{st}|{co_alias}|{hud}", out)
        base = county_basename(co)
        if not base:
            return
        for co_alias in county_match_aliases(f"{base} COUNTY", st):
            self._dict_store(d, f"{st}|{co_alias}|{hud}", out)

    @staticmethod
    def _dict_store(d: dict[str, str], key: str, value: str) -> None:
        if key:
            d[key] = value

    def _lookup_dict(self, state: str, county: str, hud: str) -> str:
        if self._dict is None:
            self.reload()
        d = self._dict or {}
        key = f"{normalize_text(state)}|{normalize_text(county)}|{normalize_text(hud)}"
        if key in d:
            return d[key]
        base = county_basename(normalize_text(county))
        if not base:
            return ""
        st = normalize_text(state)
        hud_n = normalize_text(hud)
        for k in (
            f"{st}|{base} COUNTY, {st}|{hud_n}",
            f"{st}|{base} COUNTY|{hud_n}",
            f"{st}|{base}|{hud_n}",
        ):
            if k in d:
                return d[k]
        return ""

    def _rows_for_county_or_town(self, st: str, county: str, county_town: str) -> pd.DataFrame:
        df = self.dataframe
        mask = df["State Abbreviation"].astype(str).str.upper().str.strip() == st
        subset = df[mask]
        if county_town:
            town_hits = self._match_town_key(subset, st, county_town)
            if not town_hits.empty:
                return town_hits
        if county:
            return self._match_county_key(subset, st, county)
        return df.iloc[0:0]

    def _match_county_key(self, df: pd.DataFrame, st: str, county: str) -> pd.DataFrame:
        want = county_match_aliases(county, st)
        if not want:
            return df.iloc[0:0]

        def row_matches(filter_county: str) -> bool:
            fc = normalize_text(filter_county)
            if fc in want:
                return True
            return bool(want & county_match_aliases(fc, st))

        county_col = df["County Name"].astype(str)
        mask = county_col.map(row_matches)
        return df[mask]

    def _match_town_key(self, df: pd.DataFrame, st: str, county_town: str) -> pd.DataFrame:
        town_norm = normalize_text(county_town)
        if not town_norm:
            return df.iloc[0:0]
        mask = df["State Abbreviation"].astype(str).str.upper().str.strip() == st
        town_col = df["County Town"].astype(str).map(normalize_text)
        return df[mask & (town_col == town_norm)]
