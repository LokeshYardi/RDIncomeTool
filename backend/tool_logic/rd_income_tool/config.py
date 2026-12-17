import os
import sys
from pathlib import Path
from urllib.parse import quote

APP_DIR = Path(__file__).resolve().parent


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def install_root() -> Path:
    """Writable app folder (exe directory when packaged; project root in dev)."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return APP_DIR.parent


def resource_root() -> Path:
    """Bundled read-only files (PyInstaller _MEIPASS, or project root in dev)."""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", install_root()))
    return APP_DIR.parent


ROOT_DIR = install_root()
WORKSPACE_ROOT = install_root() if is_frozen() else APP_DIR.parent.parent


def implementation_root() -> Path:
    raw = os.environ.get("RD_INCOME_TOOL_IMPLEMENTATION_ROOT", "").strip()
    if raw:
        return Path(raw)
    if is_frozen():
        return install_root()
    default = Path(r"C:\OneDrive\OneDrive - Yardi Systems, Inc\Implementation")
    if default.is_dir():
        return default
    return WORKSPACE_ROOT


SHAREPOINT_SHARED_MASTER_RD_FOLDER = (
    "https://yardi365.sharepoint.com/sites/Affordable/Shared%20Documents/"
    "ATeamPune/Affordable%20Implementation/Income%20And%20Rent%20Limits/"
    "Shared%20Master%20File%20RD/"
)


def sharepoint_master_file_url(file_name: str) -> str:
    return f"{SHAREPOINT_SHARED_MASTER_RD_FOLDER}{quote(file_name)}"


FILTER_FILE_LABEL = "Filter Sheet..xlsx"
INCOME_MASTER_FILE_LABEL = "RD_IncomeLimits_Consolidated_2020-2026.xlsx"
HUD_MAPPING_FILE_LABEL = "Master_Sheet_Hud_Metro_Area_Names.xlsx"

SHAREPOINT_FILTER_URL = sharepoint_master_file_url(FILTER_FILE_LABEL)
SHAREPOINT_INCOME_MASTER_URL = sharepoint_master_file_url(INCOME_MASTER_FILE_LABEL)
SHAREPOINT_HUD_MAPPING_URL = sharepoint_master_file_url(HUD_MAPPING_FILE_LABEL)

SHAREPOINT_FILTER_SHARE_URL = (
    "https://yardi365.sharepoint.com/:x:/r/sites/Affordable/Shared%20Documents/"
    "ATeamPune/Affordable%20Implementation/Income%20And%20Rent%20Limits/"
    "Shared%20Master%20File%20RD/Filter%20Sheet..xlsx"
    "?d=wf504548ec5ee4e9b8f60a523dbdaaeff&csf=1&web=1&e=IoTHO8"
)
SHAREPOINT_INCOME_MASTER_SHARE_URL = (
    "https://yardi365.sharepoint.com/:x:/r/sites/Affordable/Shared%20Documents/"
    "ATeamPune/Affordable%20Implementation/Income%20And%20Rent%20Limits/"
    "Shared%20Master%20File%20RD/RD_IncomeLimits_Consolidated_2020-2026.xlsx"
    "?d=w30348314740a4c4e9714a3bd2d278821&csf=1&web=1&e=aUfmRX"
)
SHAREPOINT_HUD_MAPPING_SHARE_URL = (
    "https://yardi365.sharepoint.com/:x:/r/sites/Affordable/Shared%20Documents/"
    "ATeamPune/Affordable%20Implementation/Income%20And%20Rent%20Limits/"
    "Shared%20Master%20File%20RD/Master_Sheet_Hud_Metro_Area_Names.xlsx"
    "?d=w38b9ed9930c24d94a115c18498ebac24&csf=1&web=1&e=ihMdiz"
)


def sharepoint_download_urls(file_label: str) -> tuple[str, ...]:
    by_label = {
        FILTER_FILE_LABEL: (SHAREPOINT_FILTER_SHARE_URL, SHAREPOINT_FILTER_URL),
        INCOME_MASTER_FILE_LABEL: (
            SHAREPOINT_INCOME_MASTER_SHARE_URL,
            SHAREPOINT_INCOME_MASTER_URL,
        ),
        HUD_MAPPING_FILE_LABEL: (
            SHAREPOINT_HUD_MAPPING_SHARE_URL,
            SHAREPOINT_HUD_MAPPING_URL,
        ),
    }
    urls = by_label.get(file_label, ())
    seen: set[str] = set()
    out: list[str] = []
    for u in urls:
        u = (u or "").strip()
        if u and u not in seen:
            seen.add(u)
            out.append(u)
    return tuple(out)


def _bundled_or_install(*rel: str) -> Path:
    """One-file exe: masters live in _MEIPASS; dev: beside project folder."""
    bundled = resource_root().joinpath(*rel)
    if bundled.is_file():
        return bundled
    return install_root().joinpath(*rel)


LOCAL_FILTER_FILE = _bundled_or_install("Filter", "Filter.xlsx")
LOCAL_INCOME_MASTER_FILE = _bundled_or_install(INCOME_MASTER_FILE_LABEL)
LOCAL_HUD_MAPPING_FILE = _bundled_or_install(HUD_MAPPING_FILE_LABEL)

OUTPUT_INCOME_MASTER_FILE = WORKSPACE_ROOT / "Output" / INCOME_MASTER_FILE_LABEL
OUTPUT_HUD_MAPPING_FILE = WORKSPACE_ROOT / "Output" / HUD_MAPPING_FILE_LABEL

ENV_FILTER_PATH = "RD_INCOME_TOOL_FILTER_PATH"
ENV_INCOME_MASTER_PATH = "RD_INCOME_TOOL_INCOME_MASTER_PATH"
ENV_HUD_MAPPING_PATH = "RD_INCOME_TOOL_HUD_MAPPING_PATH"

APP_TITLE = "RD Income Limit Package Generator"
APP_CREDIT = "Created by Atharv Bandewar"

DEFAULT_PKG_NAME = "ss_RD_Insert_Income_Limits.pkg"

INCOME_YEAR_FIRST = 2020
INCOME_YEAR_LAST = 2026
YEARS_ORDER = list(range(INCOME_YEAR_FIRST, INCOME_YEAR_LAST + 1))

FINAL_INCOME_MASTER_FILE = WORKSPACE_ROOT / "Final Master Sheet" / INCOME_MASTER_FILE_LABEL

USER_AGENT = "Mozilla/5.0 (compatible; RD-IncomeLimitTool-Python/1.0)"


def http_ssl_verify() -> bool:
    v = os.environ.get("RD_INCOME_TOOL_SSL_VERIFY", "1").strip().lower()
    return v not in ("0", "false", "no", "off")


def sharepoint_force_refresh() -> bool:
    v = os.environ.get("RD_INCOME_TOOL_FORCE_SP_REFRESH", "0").strip().lower()
    return v in ("1", "true", "yes", "on")


def sharepoint_allow_local_fallback() -> bool:
    """When False (default), masters come from SharePoint only (cached under %LOCALAPPDATA%)."""
    v = os.environ.get("RD_INCOME_TOOL_ALLOW_LOCAL_MASTERS", "0").strip().lower()
    return v in ("1", "true", "yes", "on")


def nominatim_enabled() -> bool:
    v = os.environ.get("RD_INCOME_TOOL_DISABLE_NOMINATIM", "").strip().lower()
    return v not in ("1", "true", "yes", "on")
