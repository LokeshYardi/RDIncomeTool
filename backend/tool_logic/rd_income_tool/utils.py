import re
from html import unescape

STATE_NAME_TO_CODE = {
    "alabama": "AL",
    "alaska": "AK",
    "arizona": "AZ",
    "arkansas": "AR",
    "california": "CA",
    "colorado": "CO",
    "connecticut": "CT",
    "delaware": "DE",
    "florida": "FL",
    "georgia": "GA",
    "hawaii": "HI",
    "idaho": "ID",
    "illinois": "IL",
    "indiana": "IN",
    "iowa": "IA",
    "kansas": "KS",
    "kentucky": "KY",
    "louisiana": "LA",
    "maine": "ME",
    "maryland": "MD",
    "massachusetts": "MA",
    "michigan": "MI",
    "minnesota": "MN",
    "mississippi": "MS",
    "missouri": "MO",
    "montana": "MT",
    "nebraska": "NE",
    "nevada": "NV",
    "new hampshire": "NH",
    "new jersey": "NJ",
    "new mexico": "NM",
    "new york": "NY",
    "north carolina": "NC",
    "north dakota": "ND",
    "ohio": "OH",
    "oklahoma": "OK",
    "oregon": "OR",
    "pennsylvania": "PA",
    "rhode island": "RI",
    "south carolina": "SC",
    "south dakota": "SD",
    "tennessee": "TN",
    "texas": "TX",
    "utah": "UT",
    "vermont": "VT",
    "virginia": "VA",
    "washington": "WA",
    "west virginia": "WV",
    "wisconsin": "WI",
    "wyoming": "WY",
    "district of columbia": "DC",
}

STATE_CODE_TO_FIPS: dict[str, str] = {
    "AL": "01",
    "AK": "02",
    "AZ": "04",
    "AR": "05",
    "CA": "06",
    "CO": "08",
    "CT": "09",
    "DE": "10",
    "DC": "11",
    "FL": "12",
    "GA": "13",
    "HI": "15",
    "ID": "16",
    "IL": "17",
    "IN": "18",
    "IA": "19",
    "KS": "20",
    "KY": "21",
    "LA": "22",
    "ME": "23",
    "MD": "24",
    "MA": "25",
    "MI": "26",
    "MN": "27",
    "MS": "28",
    "MO": "29",
    "MT": "30",
    "NE": "31",
    "NV": "32",
    "NH": "33",
    "NJ": "34",
    "NM": "35",
    "NY": "36",
    "NC": "37",
    "ND": "38",
    "OH": "39",
    "OK": "40",
    "OR": "41",
    "PA": "42",
    "PR": "72",
    "RI": "44",
    "SC": "45",
    "SD": "46",
    "TN": "47",
    "TX": "48",
    "UT": "49",
    "VT": "50",
    "VA": "51",
    "VI": "78",
    "WA": "53",
    "WV": "54",
    "WI": "55",
    "WY": "56",
}


def state_to_code(value: str) -> str:
    s = (value or "").strip()
    if len(s) == 2:
        return s.upper()
    code = STATE_NAME_TO_CODE.get(s.lower())
    return code if code else s


def normalize_text(value) -> str:
    if value is None:
        return ""
    t = unescape(str(value))
    t = t.replace("\r\n", " ").replace("\r", " ").replace("\n", " ")
    t = t.replace("\t", " ").replace("\xa0", " ")
    t = re.sub(r"<br\s*/?>", " ", t, flags=re.I)
    t = " ".join(t.split())
    return t.upper()


def county_basename(county_norm: str) -> str:
    base = county_norm
    if "," in base:
        base = base.split(",", 1)[0].strip()
    if base.endswith(" COUNTY"):
        base = base[: -len(" COUNTY")].strip()
    return base.strip()


def geoid5_matches_state(geoid5: str, state: str) -> bool:
    st = state_to_code(state)
    fips = STATE_CODE_TO_FIPS.get(st)
    if not fips or len(geoid5) != 5:
        return True
    return geoid5[:2] == fips


def format_filter_county_display(county_name: str) -> str:
    """RD filter uses 'Name,ST' — display as 'Name, ST'."""
    c = (county_name or "").strip()
    if "," in c and ", " not in c:
        left, right = c.split(",", 1)
        return f"{left.strip()}, {right.strip().upper()}"
    return c


def county_match_aliases(county: str, state: str = "") -> set[str]:
    """
    Labels for matching Census county names to RD Filter Sheet County_Name
    (e.g. 'Los Angeles County, CA' vs 'Los Angeles County,CA').
    """
    st = normalize_text(state)[:2] if state else ""
    co = normalize_text(county)
    if not co:
        return set()
    compact = co.replace(", ", ",").replace(" ,", ",")
    out = {co, compact, co.replace(",", ", ")}
    base = county_basename(co)
    if base:
        for label in (
            base,
            f"{base} COUNTY",
            f"{base} COUNTY, {st}" if st else f"{base} COUNTY,",
            f"{base} COUNTY,{st}" if st else f"{base} COUNTY,",
        ):
            out.add(normalize_text(label))
            out.add(normalize_text(label.replace(", ", ",")))
    return {x for x in out if x}


def primary_alpha_run(s: str) -> str:
    t = (s or "").strip().replace("-", "").replace(" ", "").replace("'", "")
    return "".join(ch for ch in t.upper() if "A" <= ch <= "Z")


def normalize_location_part(value: str) -> str:
    """Normalize address/city for duplicate detection (matches macro intent across files)."""
    t = normalize_text(value)
    t = re.sub(r"[.,#]", "", t)
    return t.strip()


def zip5(value: str) -> str:
    digits = re.sub(r"\D", "", str(value or ""))
    return digits[:5] if digits else ""


def normalize_town_basename(name: str) -> str:
    """Match compliance City to Filter 'County Town' (e.g. Andover vs Andover town)."""
    t = normalize_text(name)
    for suffix in (" TOWN", " CITY", " BOROUGH", " VILLAGE", " CDP"):
        if t.endswith(suffix):
            return t[: -len(suffix)].strip()
    return t


def building_dedupe_key(address: str, city: str, state: str, zip_code: str) -> str:
    st = state_to_code(state)
    addr = normalize_location_part(address)
    if not addr:
        return ""
    return "|".join(
        [
            addr,
            normalize_location_part(city),
            st,
            zip5(zip_code),
        ]
    )
