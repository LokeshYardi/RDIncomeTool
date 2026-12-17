from __future__ import annotations

import json
import logging
import re
import time

import requests

from .config import USER_AGENT, http_ssl_verify, nominatim_enabled
from .utils import building_dedupe_key, geoid5_matches_state, normalize_text

logger = logging.getLogger(__name__)

CENSUS_GEOCODER_URL = "https://geocoding.geo.census.gov/geocoder/geographies/address"
CENSUS_COORDINATES_URL = "https://geocoding.geo.census.gov/geocoder/geographies/coordinates"
NOMINATIM_SEARCH_URL = "https://nominatim.openstreetmap.org/search"
HUD_ILDS_SUMMARY_YEARS = (2026, 2025, 2024)


class CountyLookupService:
    def __init__(self) -> None:
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": USER_AGENT})
        self._verify = http_ssl_verify()
        self._summary_cache: dict[str, str] = {}
        self._row_cache: dict[str, tuple[str, str]] = {}
        self._nominatim_disabled = not nominatim_enabled()

    @property
    def unique_lookup_count(self) -> int:
        return len(self._row_cache)

    def lookup_row(self, street: str, city: str, state: str, zip_code: str) -> tuple[str, str]:
        street = (street or "").strip()
        city = (city or "").strip()
        state = (state or "").strip()
        zip_code = (zip_code or "").strip()
        if not street and not city:
            return "", ""
        cache_key = building_dedupe_key(street or city, city, state, zip_code)
        if cache_key and cache_key in self._row_cache:
            return self._row_cache[cache_key]
        if not street:
            street = city

        resp = self._census_address(street, city, state, zip_code)
        geoid5 = _geoid5_from_census_json(resp)
        if len(geoid5) != 5:
            resp = self._census_place(city, state, zip_code) or resp
            geoid5 = _geoid5_from_census_json(resp)
        if len(geoid5) != 5:
            alt = self._census_from_nominatim(city, state, zip_code)
            if alt:
                resp = alt
                geoid5 = _geoid5_from_census_json(resp)

        if len(geoid5) == 5 and not geoid5_matches_state(geoid5, state):
            resp = self._census_place(city, state, zip_code) or ""
            geoid5 = _geoid5_from_census_json(resp)
            if len(geoid5) == 5 and not geoid5_matches_state(geoid5, state):
                geoid5 = ""
                resp = ""

        county = _county_label_from_census_json(resp, state) if resp else ""
        hud_area = ""
        if len(geoid5) == 5:
            hud_area = self._hud_summary_area(geoid5)
        time.sleep(1.0)
        result = (county, hud_area)
        if cache_key:
            self._row_cache[cache_key] = result
        return result

    def _safe_get(self, url: str, **kwargs) -> requests.Response | None:
        try:
            return self._session.get(url, verify=self._verify, **kwargs)
        except requests.RequestException as exc:
            logger.warning("HTTP request failed for %s: %s", url, exc)
            if "nominatim" in url:
                self._nominatim_disabled = True
            return None

    def _census_address(self, street: str, city: str, state: str, zip_code: str) -> str:
        params = {
            "street": street,
            "city": city,
            "state": state,
            "zip": zip_code,
            "benchmark": "Public_AR_Current",
            "vintage": "Current_Current",
            "format": "json",
        }
        r = self._safe_get(CENSUS_GEOCODER_URL, params=params, timeout=60)
        if r is None or r.status_code != 200:
            return ""
        return r.text

    def _census_place(self, city: str, state: str, zip_code: str) -> str:
        """City + state + ZIP only (no street) — avoids OpenStreetMap on corporate networks."""
        if not city and not zip_code:
            return ""
        params = {
            "city": city,
            "state": state,
            "zip": zip_code,
            "benchmark": "Public_AR_Current",
            "vintage": "Current_Current",
            "format": "json",
        }
        r = self._safe_get(CENSUS_GEOCODER_URL, params=params, timeout=60)
        if r is None or r.status_code != 200:
            return ""
        return r.text

    def _census_from_nominatim(self, city: str, state: str, zip_code: str) -> str:
        if self._nominatim_disabled:
            return ""
        q = ", ".join(p for p in [city, state, zip_code, "USA"] if p)
        if not q:
            return ""
        params = {"q": q, "format": "json", "limit": 1}
        r = self._safe_get(NOMINATIM_SEARCH_URL, params=params, timeout=60)
        if r is None or r.status_code != 200:
            return ""
        try:
            data = r.json()
        except ValueError:
            return ""
        if not data:
            return ""
        lat = data[0].get("lat")
        lon = data[0].get("lon")
        if not lat or not lon:
            return ""
        time.sleep(1.0)
        params = {
            "x": lon,
            "y": lat,
            "benchmark": "Public_AR_Current",
            "vintage": "Current_Current",
            "format": "json",
        }
        r2 = self._safe_get(CENSUS_COORDINATES_URL, params=params, timeout=60)
        if r2 is None or r2.status_code != 200:
            return ""
        return r2.text

    def _hud_summary_area(self, geoid5: str) -> str:
        if geoid5 in self._summary_cache:
            return self._summary_cache[geoid5]
        state_num = int(geoid5[:2])
        area = ""
        for year in HUD_ILDS_SUMMARY_YEARS:
            base = f"https://www.huduser.gov/datasets/il/il{year}/summary"
            url = (
                f"{base}?year={year}&reporttype=county"
                f"&states={state_num}&counties={geoid5}99999"
            )
            r = self._safe_get(url, timeout=90, allow_redirects=True)
            if r is None or r.status_code != 200 or not (r.text or "").strip():
                continue
            area = _area_name_from_summary_html(r.text)
            if area:
                break
        self._summary_cache[geoid5] = area
        return area


def _geoid5_from_census_json(text: str) -> str:
    if not text:
        return ""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return ""
    matches = data.get("result", {}).get("addressMatches") or []
    if not matches:
        return ""
    counties = matches[0].get("geographies", {}).get("Counties") or []
    if not counties:
        return ""
    geoid = str(counties[0].get("GEOID") or "")
    if len(geoid) >= 5:
        return geoid[:5]
    return ""


def _county_label_from_census_json(text: str, state: str) -> str:
    if not text:
        return ""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return ""
    matches = data.get("result", {}).get("addressMatches") or []
    if not matches:
        return ""
    counties = matches[0].get("geographies", {}).get("Counties") or []
    if counties:
        name = (counties[0].get("NAME") or counties[0].get("BASENAME") or "").strip()
        st = (state or "").strip().upper()[:2]
        if name and st and "," not in name:
            return f"{name}, {st}"
        return name
    return ""


def _area_name_from_summary_html(html: str) -> str:
    patterns = (
        r'data-export="areaname"[^>]*>([^<]+)</td>',
        r'NAME=areaname VALUE="([^"]+)"',
        r'id="areaname"[^>]*>([^<]+)<',
        r"areaname[^>]*>\s*([^<]{3,120})\s*<",
    )
    for pat in patterns:
        m = re.search(pat, html, re.I)
        if m:
            text = " ".join(m.group(1).split())
            if text and text.lower() not in ("areaname", "area name"):
                return text
    return ""
