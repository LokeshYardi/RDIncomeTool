from __future__ import annotations

from dataclasses import dataclass

from .utils import normalize_text, primary_alpha_run

HOME_CODE_PREFIX = "RD"
DUPLICATE_RENT_LIMIT = "DUPLICATE INC LIMIT"


@dataclass
class BuildingRow:
    address: str = ""
    city: str = ""
    state: str = ""
    zip: str = ""
    county: str = ""
    county_town: str = ""
    building_id: str = ""
    hud_area: str = ""
    voyager_hud: str = ""
    home_code: str = ""
    limit_pct: str = "50"

    def has_address(self) -> bool:
        return bool((self.address or "").strip() or (self.city or "").strip())


def _zip_as_letters(z: str) -> str:
    out = []
    for ch in (z or ""):
        if ch.isdigit():
            out.append(chr(65 + int(ch)))
    return "".join(out)


def _hud_primary_before_comma(hud_name: str) -> str:
    hud_name = (hud_name or "").strip()
    if not hud_name:
        return ""
    if "," in hud_name:
        return hud_name.split(",", 1)[0].strip()
    return hud_name


def _body_letters_variant(hud: str, county: str, city: str, z: str, row_num: int, try_idx: int) -> str:
    hud = (hud or "").strip()
    if not hud:
        return ""
    if try_idx == 0:
        prim = primary_alpha_run(_hud_primary_before_comma(hud))
        return (prim + "XXXX")[:4]
    pool = primary_alpha_run(_hud_primary_before_comma(hud))
    pool += primary_alpha_run(county)
    pool += primary_alpha_run(city)
    pool += _zip_as_letters(z)
    if len(pool) < 8:
        pool += pool
    if len(pool) < 4:
        pool += "XXXXXXXX"
    doubled = pool + pool
    span = len(pool) or 1
    st = 1 + ((try_idx * 11 + row_num * 13) % span)
    if st + 3 > len(doubled):
        st = 1
    return doubled[st - 1 : st + 3]


def _row_suffix_letters4(n: int) -> str:
    return "".join(chr(65 + ((n + i * 7) % 26)) for i in range(1, 5))


def _emergency_code(st2: str, row_num: int, used: set[str]) -> str:
    k = 0
    while k < 100000:
        c = (HOME_CODE_PREFIX + st2 + _row_suffix_letters4(row_num + k))[:8]
        if c not in used:
            return c
        k += 1
    return (HOME_CODE_PREFIX + st2 + "ZZZZ")[:8]


def _unique_try(st: str, hud: str, county: str, city: str, z: str, row_num: int, try_idx: int) -> str:
    st2 = (st or "").strip().upper()[:2]
    if len(st2) < 2 or not st2.isalpha():
        return ""
    if not (hud or "").strip():
        return ""
    body = _body_letters_variant(hud, county, city, z, row_num, try_idx)
    return (HOME_CODE_PREFIX + st2 + body)[:8]


def assign_home_codes(rows: list[BuildingRow]) -> None:
    used: set[str] = set()
    triple_seen: set[str] = set()
    for idx, row in enumerate(rows, start=2):
        st = (row.state or "").strip()
        hud = (row.hud_area or "").strip()
        if len(st) < 2 or not hud:
            row.home_code = ""
            continue
        triple = "|".join(
            [
                normalize_text(row.county),
                normalize_text(hud),
                normalize_text(row.voyager_hud),
            ]
        )
        if triple in triple_seen:
            row.home_code = DUPLICATE_RENT_LIMIT
            continue
        triple_seen.add(triple)
        code = ""
        try_idx = 0
        while try_idx < 5000:
            code = _unique_try(st, hud, row.county, row.city, row.zip, idx, try_idx)
            if code and code not in used:
                break
            try_idx += 1
        if code and code not in used:
            used.add(code)
            row.home_code = code
        elif code:
            emerg = _emergency_code(st[:2].upper(), idx, used)
            used.add(emerg)
            row.home_code = emerg
        else:
            row.home_code = ""
