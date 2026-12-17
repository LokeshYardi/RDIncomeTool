from __future__ import annotations

import hashlib
import os
import pickle
import shutil
import tempfile
from pathlib import Path

import pandas as pd
import openpyxl

from .sharepoint_io import ensure_local_copy


def _sheet_cache_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
    return Path(base) / "RDIncomeTool" / "sheet_cache"


def _read_cached_frame(path: Path, sheet_name: str) -> pd.DataFrame | None:
    try:
        mtime = path.stat().st_mtime_ns
    except OSError:
        return None
    key = f"{path.resolve()}|{sheet_name}|{mtime}"
    tag = hashlib.sha256(key.encode("utf-8")).hexdigest()[:28]
    cache_file = _sheet_cache_dir() / f"{tag}.pkl"
    if not cache_file.is_file():
        return None
    try:
        with cache_file.open("rb") as fh:
            return pickle.load(fh)
    except (OSError, pickle.PickleError, EOFError):
        return None


def _write_cached_frame(path: Path, sheet_name: str, df: pd.DataFrame) -> None:
    try:
        mtime = path.stat().st_mtime_ns
    except OSError:
        return
    key = f"{path.resolve()}|{sheet_name}|{mtime}"
    tag = hashlib.sha256(key.encode("utf-8")).hexdigest()[:28]
    cache_file = _sheet_cache_dir() / f"{tag}.pkl"
    try:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        with cache_file.open("wb") as fh:
            pickle.dump(df, fh, protocol=pickle.HIGHEST_PROTOCOL)
    except OSError:
        pass


def read_excel_sheet(
    source: str | Path,
    sheet_name: str,
    *,
    force_refresh: bool = False,
    env_override_key: str | None = None,
    local_fallback: Path | None = None,
) -> pd.DataFrame:
    """
    Read one sheet from a local .xlsx or SharePoint URL (cached under %LOCALAPPDATA%).
    If the file is locked (open in Excel), try a temp copy once, then raise a clear error.
    """
    path = Path(
        ensure_local_copy(
            source,
            force_refresh=force_refresh,
            env_override_key=env_override_key,
            local_fallback=local_fallback,
        )
    )

    if not force_refresh:
        cached = _read_cached_frame(path, sheet_name)
        if cached is not None:
            return cached

    try:
        df = pd.read_excel(path, sheet_name=sheet_name, engine="openpyxl")
        _write_cached_frame(path, sheet_name, df)
        return df
    except PermissionError:
        tmp = Path(tempfile.gettempdir()) / f"rd_income_tool_{path.stem}.xlsx"
        try:
            shutil.copy2(path, tmp)
            df = pd.read_excel(tmp, sheet_name=sheet_name, engine="openpyxl")
            _write_cached_frame(path, sheet_name, df)
            return df
        except (PermissionError, OSError):
            raise PermissionError(
                "Cannot read this workbook — it is open in Excel or locked by OneDrive.\n\n"
                "Close the file in Microsoft Excel, wait a few seconds for sync, then click "
                "the action again (or restart the tool).\n\n"
                f"File: {path}"
            ) from None


def load_openpyxl_workbook(path: Path, **kwargs):
    """Open .xlsx for compliance import; temp copy if Excel has the file open."""
    path = Path(path)
    try:
        return openpyxl.load_workbook(path, **kwargs)
    except PermissionError:
        tmp = Path(tempfile.gettempdir()) / f"rd_income_tool_{path.stem}.xlsx"
        try:
            shutil.copy2(path, tmp)
            return openpyxl.load_workbook(tmp, **kwargs)
        except (PermissionError, OSError) as exc:
            raise PermissionError(
                "Cannot read this workbook — close it in Excel and wait for OneDrive sync.\n\n"
                f"File: {path}"
            ) from exc
