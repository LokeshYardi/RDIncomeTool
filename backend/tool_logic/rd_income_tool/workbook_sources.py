from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from .config import (
    ENV_FILTER_PATH,
    ENV_HUD_MAPPING_PATH,
    ENV_INCOME_MASTER_PATH,
    FILTER_FILE_LABEL,
    HUD_MAPPING_FILE_LABEL,
    INCOME_MASTER_FILE_LABEL,
    sharepoint_allow_local_fallback,
    sharepoint_download_urls,
    sharepoint_force_refresh,
)
from .sharepoint_io import ensure_local_copy


@dataclass(frozen=True)
class ResolvedWorkbook:
    path: Path
    sheet: str
    source_label: str


def _env_path(key: str) -> Path | None:
    raw = os.environ.get(key, "").strip()
    if not raw:
        return None
    p = Path(raw)
    return p if p.is_file() else None


def _from_sharepoint(
    file_label: str,
    sheet: str,
    label: str,
    *,
    env_override_key: str,
    refresh: bool,
) -> ResolvedWorkbook:
    urls = sharepoint_download_urls(file_label)
    if not urls:
        raise RuntimeError(f"No SharePoint URL configured for {file_label}")
    path = ensure_local_copy(
        urls[0],
        alternate_urls=urls[1:],
        force_refresh=refresh,
        env_override_key=env_override_key,
        local_fallback=None,
        allow_file_fallbacks=sharepoint_allow_local_fallback(),
    )
    return ResolvedWorkbook(path, sheet, label)


def _resolve_master(
    *,
    file_label: str,
    sheet: str,
    sp_label: str,
    env_override_key: str,
    refresh: bool | None,
) -> ResolvedWorkbook:
    if refresh is None:
        refresh = sharepoint_force_refresh()

    override = _env_path(env_override_key)
    if override is not None:
        return ResolvedWorkbook(override, sheet, f"Local override ({env_override_key})")

    return _from_sharepoint(
        file_label,
        sheet,
        f"SharePoint — {sp_label} (cached)",
        env_override_key=env_override_key,
        refresh=refresh,
    )


def resolve_filter_workbook(*, refresh: bool | None = None) -> ResolvedWorkbook:
    return _resolve_master(
        file_label=FILTER_FILE_LABEL,
        sheet="Sheet1",
        sp_label="RD Filter Sheet",
        env_override_key=ENV_FILTER_PATH,
        refresh=refresh,
    )


def resolve_income_master_workbook(*, refresh: bool | None = None) -> ResolvedWorkbook:
    return _resolve_master(
        file_label=INCOME_MASTER_FILE_LABEL,
        sheet="Sheet1",
        sp_label="RD income limits 2020–2026",
        env_override_key=ENV_INCOME_MASTER_PATH,
        refresh=refresh,
    )


def resolve_hud_mapping_workbook(*, refresh: bool | None = None) -> ResolvedWorkbook:
    return _resolve_master(
        file_label=HUD_MAPPING_FILE_LABEL,
        sheet="Sheet1",
        sp_label="HUD metro area names",
        env_override_key=ENV_HUD_MAPPING_PATH,
        refresh=refresh,
    )
