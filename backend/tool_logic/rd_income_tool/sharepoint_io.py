from __future__ import annotations

import base64
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

import requests
from requests.exceptions import SSLError

from .config import USER_AGENT, http_ssl_verify

_CACHE_DIR = Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir())) / "RDIncomeTool" / "sharepoint_cache"
_ssl_insecure_retry_used = False
_workbook_source_notes: dict[str, str] = {}


def workbook_source_note(cache_name: str) -> str:
    """Human-readable note when a non-SharePoint copy was used (OneDrive sync / local folder)."""
    return _workbook_source_notes.get(cache_name, "")


def ssl_insecure_retry_used() -> bool:
    """True if SharePoint download succeeded only after skipping TLS verify (corporate proxy)."""
    return _ssl_insecure_retry_used


def _ssl_auto_insecure_retry() -> bool:
    v = os.environ.get("RD_INCOME_TOOL_SSL_AUTO_INSECURE", "1").strip().lower()
    return v not in ("0", "false", "no", "off")


def _use_onedrive_sync_fallback() -> bool:
    v = os.environ.get("RD_INCOME_TOOL_USE_ONEDRIVE_SYNC", "1").strip().lower()
    return v not in ("0", "false", "no", "off")


def _is_ssl_verify_failure(exc: BaseException) -> bool:
    if isinstance(exc, SSLError):
        return True
    return "certificate verify failed" in str(exc).lower()


def _verify_modes() -> list[bool]:
    if http_ssl_verify():
        modes = [True]
        if _ssl_auto_insecure_retry():
            modes.append(False)
        return modes
    return [False]


def normalize_sharepoint_file_url(url: str) -> str:
    """Turn a browser :x:/r/ sharing link into a direct site file URL (same as Excel macro)."""
    url = (url or "").strip()
    if "/:x:/r/" in url:
        host, rest = url.split("/:x:/r/", 1)
        path_part = rest.split("?", 1)[0].lstrip("/")
        return f"{host.rstrip('/')}/{path_part}"
    if "sharepoint.com" in url.lower():
        return url.split("?", 1)[0]
    return url


def cache_filename_for_url(url: str) -> str:
    path = unquote(urlparse(normalize_sharepoint_file_url(url)).path)
    name = Path(path).name
    return name or "workbook.xlsx"


def _local_override_path(env_key: str) -> Path | None:
    raw = os.environ.get(env_key, "").strip()
    if not raw:
        return None
    p = Path(raw)
    return p if p.is_file() else None


def _negotiate_auth():
    try:
        from requests_negotiate_sspi import HttpNegotiateAuth

        return HttpNegotiateAuth()
    except ImportError:
        return None


def _bearer_headers() -> dict[str, str]:
    token = os.environ.get("RD_INCOME_TOOL_SP_ACCESS_TOKEN", "").strip()
    if not token:
        return {}
    return {"Authorization": f"Bearer {token}"}


def _is_xlsx_bytes(data: bytes) -> bool:
    return len(data) > 4 and data[:2] == b"PK"


def _is_html_response(data: bytes) -> bool:
    head = data[:800].lstrip().lower()
    return head.startswith(b"<!") or b"<html" in head[:400]


def _site_and_server_relative(direct_url: str) -> tuple[str, str]:
    parsed = urlparse(direct_url)
    host = f"{parsed.scheme}://{parsed.netloc}"
    server_relative = unquote(parsed.path)
    parts = [p for p in server_relative.split("/") if p]
    if len(parts) >= 2 and parts[0].lower() == "sites":
        site_url = f"{host}/sites/{parts[1]}"
    else:
        site_url = host
    return site_url, server_relative


def _odata_path_literal(server_relative: str) -> str:
    return server_relative.replace("'", "''")


def _graph_share_id(share_url: str) -> str:
    encoded = base64.urlsafe_b64encode(share_url.encode("utf-8")).decode("ascii").rstrip("=")
    return "u!" + encoded.replace("/", "_").replace("+", "-")


def _download_attempt_urls(original_url: str, direct: str) -> list[tuple[str, dict[str, str]]]:
    """Ordered list of (GET url, extra headers)."""
    site_url, server_rel = _site_and_server_relative(direct)
    odata_path = _odata_path_literal(server_rel)
    attempts: list[tuple[str, dict[str, str]]] = []

    rest = (
        f"{site_url}/_api/web/GetFileByServerRelativePath"
        f"(decodedurl='{odata_path}')/$value"
    )
    attempts.append((rest, {"Accept": "application/octet-stream"}))

    legacy = (
        f"{site_url}/_api/web/GetFileByServerRelativeUrl"
        f"('{odata_path}')/$value"
    )
    attempts.append((legacy, {"Accept": "application/octet-stream"}))

    attempts.append(
        (
            f"{site_url}/_layouts/15/download.aspx?SourceUrl={quote(direct, safe='')}",
            {},
        )
    )

    orig = (original_url or "").strip()
    if orig and orig != direct:
        attempts.append((orig, {}))

    attempts.append((direct, {}))
    attempts.append((f"{direct}?download=1", {}))

    token = os.environ.get("RD_INCOME_TOOL_SP_ACCESS_TOKEN", "").strip()
    if token and orig:
        graph_url = (
            f"https://graph.microsoft.com/v1.0/shares/{_graph_share_id(orig)}/driveItem/content"
        )
        attempts.append((graph_url, {}))

    return attempts


def _powershell_download_to_file(url: str, dest: Path, verify_ssl: bool) -> bool:
    if os.name != "nt":
        return False
    import subprocess

    url_esc = url.replace("'", "''")
    dest_esc = str(dest).replace("'", "''")
    tls = (
        ""
        if verify_ssl
        else "[System.Net.ServicePointManager]::ServerCertificateValidationCallback = {$true}; "
    )
    ps = (
        f"{tls}"
        f"try {{ Invoke-WebRequest -Uri '{url_esc}' -OutFile '{dest_esc}' "
        f"-UseDefaultCredentials -MaximumRedirection 8; exit 0 }} catch {{ exit 1 }}"
    )
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True,
            timeout=180,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    if proc.returncode != 0 or not dest.is_file():
        return False
    try:
        return _is_xlsx_bytes(dest.read_bytes())
    except OSError:
        return False


def _excel_download_enabled() -> bool:
    v = os.environ.get("RD_INCOME_TOOL_DISABLE_EXCEL_DOWNLOAD", "").strip().lower()
    return v not in ("1", "true", "yes", "on")


def _unique_urls(*candidates: str) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for u in candidates:
        u = (u or "").strip()
        if not u or u in seen:
            continue
        seen.add(u)
        out.append(u)
        direct = normalize_sharepoint_file_url(u)
        if direct != u and direct not in seen:
            seen.add(direct)
            out.append(direct)
        dl = f"{direct}?download=1"
        if dl not in seen:
            seen.add(dl)
            out.append(dl)
    return out


def _excel_open_urls(original_url: str, direct: str, extra_urls: tuple[str, ...] = ()) -> list[str]:
    return _unique_urls(*extra_urls, original_url, direct)


def _download_via_excel_com(
    original_url: str,
    direct: str,
    dest: Path,
    extra_urls: tuple[str, ...] = (),
) -> bool:
    """
    Same mechanism as the Excel macro: Workbooks.Open(SharePoint URL) using Office M365 sign-in.
    """
    if os.name != "nt" or not _excel_download_enabled():
        return False
    try:
        import win32com.client  # pywin32 (installed with requests-negotiate-sspi)
    except ImportError:
        return False

    dest = dest.resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_file():
        try:
            dest.unlink()
        except OSError:
            pass

    excel = None
    try:
        excel = win32com.client.DispatchEx("Excel.Application")
        excel.Visible = False
        excel.DisplayAlerts = False
        for attempt in _excel_open_urls(original_url, direct, extra_urls):
            wb = None
            try:
                wb = excel.Workbooks.Open(
                    attempt,
                    ReadOnly=True,
                    UpdateLinks=0,
                    IgnoreReadOnlyRecommended=True,
                )
                wb.SaveAs(str(dest), FileFormat=51)  # xlOpenXMLWorkbook
                wb.Close(SaveChanges=False)
                wb = None
                if dest.is_file() and _is_xlsx_bytes(dest.read_bytes()):
                    return True
            except Exception:
                if wb is not None:
                    try:
                        wb.Close(SaveChanges=False)
                    except Exception:
                        pass
            finally:
                if dest.is_file() and not _is_xlsx_bytes(dest.read_bytes()):
                    try:
                        dest.unlink()
                    except OSError:
                        pass
    finally:
        if excel is not None:
            try:
                excel.Quit()
            except Exception:
                pass
    return False


def _excel_download_bytes(
    original_url: str,
    direct: str,
    extra_urls: tuple[str, ...] = (),
) -> bytes | None:
    tmp = Path(tempfile.gettempdir()) / f"rd_income_excel_{os.getpid()}.xlsx"
    try:
        if _download_via_excel_com(original_url, direct, tmp, extra_urls):
            return tmp.read_bytes()
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
    return None


def _powershell_download_bytes(url: str, verify_ssl: bool) -> bytes | None:
    tmp = Path(tempfile.gettempdir()) / f"rd_income_sp_{os.getpid()}.xlsx"
    try:
        if _powershell_download_to_file(url, tmp, verify_ssl):
            return tmp.read_bytes()
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
    return None


def _request_file(
    url: str,
    extra_headers: dict[str, str],
    auth,
    verify: bool,
) -> bytes | None:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "*/*",
        **_bearer_headers(),
        **extra_headers,
    }
    resp = requests.get(
        url,
        headers=headers,
        auth=auth,
        timeout=180,
        verify=verify,
        allow_redirects=True,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"HTTP {resp.status_code} from {url}")
    data = resp.content
    if _is_xlsx_bytes(data):
        return data
    if _is_html_response(data):
        raise RuntimeError(
            "SharePoint returned a web page (sign-in or preview), not the .xlsx file."
        )
    raise RuntimeError("HTTP 200 but response is not an Excel (.xlsx) file.")


def _download_bytes(url: str, alternate_urls: tuple[str, ...] = ()) -> bytes:
    global _ssl_insecure_retry_used

    primary = (url or "").strip()
    all_primaries = _unique_urls(primary, *alternate_urls)
    if not all_primaries:
        raise RuntimeError("No SharePoint URL configured.")

    last_err: Exception | None = None
    for original_url in all_primaries:
        direct = normalize_sharepoint_file_url(original_url)
        extras = tuple(u for u in all_primaries if u != original_url)

        excel_data = _excel_download_bytes(original_url, direct, extras)
        if excel_data is not None:
            return excel_data

        try:
            return _download_bytes_http(original_url, direct, extras)
        except RuntimeError as exc:
            last_err = exc

    raise last_err or RuntimeError("SharePoint download failed.")


def _download_bytes_http(
    original_url: str,
    direct: str,
    extra_urls: tuple[str, ...] = (),
) -> bytes:
    global _ssl_insecure_retry_used

    auth = _negotiate_auth()
    attempts = _download_attempt_urls(original_url, direct)
    for extra in extra_urls:
        attempts.extend(_download_attempt_urls(extra, normalize_sharepoint_file_url(extra)))
    last_err: Exception | None = None
    ssl_failed = False

    for verify in _verify_modes():
        if not verify:
            try:
                import urllib3

                urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
            except Exception:
                pass
        retry_verify = False
        for attempt_url, extra_headers in attempts:
            try:
                data = _request_file(attempt_url, extra_headers, auth, verify)
                if data is not None:
                    if not verify:
                        _ssl_insecure_retry_used = True
                    return data
            except requests.RequestException as exc:
                last_err = exc
                if verify and _is_ssl_verify_failure(exc):
                    ssl_failed = True
                    retry_verify = True
                    break
            except RuntimeError as exc:
                last_err = exc
        if retry_verify:
            continue

    if os.name == "nt":
        for verify in _verify_modes():
            for attempt_url, _extra in attempts:
                if "/_api/" not in attempt_url and "download.aspx" not in attempt_url:
                    continue
                data = _powershell_download_bytes(attempt_url, verify_ssl=verify)
                if data is not None:
                    if not verify:
                        _ssl_insecure_retry_used = True
                    return data

    ssl_hint = ""
    if ssl_failed or (last_err and _is_ssl_verify_failure(last_err)):
        ssl_hint = (
            "\n\nSSL / proxy: set RD_INCOME_TOOL_SSL_VERIFY=0 before starting the tool if needed.\n"
        )

    raise RuntimeError(
        "Could not download the workbook from SharePoint.\n\n"
        "The site answered with a web page instead of the Excel file. "
        "Sign in to Microsoft 365 in Excel on this PC (same as the macro tool), "
        "open the file in SharePoint once, and stay on VPN if required.\n\n"
        "The tool tries Excel Workbooks.Open first (like the macro), then HTTP download.\n"
        "Install: python -m pip install requests-negotiate-sspi pywin32\n\n"
        "If the Shared Master File folder is synced in OneDrive, the tool can use that copy "
        "(RD_INCOME_TOOL_USE_ONEDRIVE_SYNC=1, default on).\n\n"
        "Or set RD_INCOME_TOOL_FILTER_PATH / RD_INCOME_TOOL_INCOME_MASTER_PATH to a local .xlsx."
        f"{ssl_hint}\n"
        f"File: {Path(unquote(urlparse(direct).path)).name}\n"
        f"Detail: {last_err}"
    )


def _score_workbook_path(path: Path, filename: str) -> int:
    s = str(path).lower()
    name = filename.lower()
    score = 0
    if "shared master file rd" in s.replace("\\", "/"):
        score += 160
    elif "shared master file" in s and "/rd/" in s.replace("\\", "/"):
        score += 140
    elif "shared master file" in s:
        score += 120
    if "income" in s and "rent" in s and "limit" in s:
        score += 80
    if name == "filter.xlsx" and r"\filter\filter.xlsx" in s.replace("/", "\\"):
        score += 40
    if "home rent" in s:
        score += 25
    if "desktop" in s:
        score += 15
    if " copy" in s or "\\copy\\" in s.replace("/", "\\"):
        score -= 30
    return score


def _discover_workbook(filename: str) -> Path | None:
    if not _use_onedrive_sync_fallback():
        return None
    candidates: list[Path] = []
    home = Path.home()
    for od in home.glob("OneDrive*"):
        try:
            for hit in od.rglob(filename):
                if hit.is_file():
                    candidates.append(hit)
        except OSError:
            continue
    if not candidates:
        return None
    candidates.sort(key=lambda p: _score_workbook_path(p, filename), reverse=True)
    return candidates[0]


def _apply_fallback_copy(
    cached: Path,
    meta: Path,
    source_path: Path,
    cache_name: str,
    label: str,
) -> Path:
    shutil.copy2(source_path, cached)
    meta.write_text(f"{label}:{source_path}", encoding="utf-8")
    _workbook_source_notes[cache_name] = f"Using {label}: {source_path}"
    return cached


def _resolve_fallback_paths(
    cache_name: str,
    local_fallback: Path | None,
) -> list[tuple[str, Path]]:
    out: list[tuple[str, Path]] = []
    if local_fallback is not None and local_fallback.is_file():
        out.append(("local tool folder", local_fallback))
    discovered = _discover_workbook(cache_name)
    if discovered is not None:
        out.append(("OneDrive copy", discovered))
    return out


def ensure_local_copy(
    source: str | Path,
    *,
    force_refresh: bool = False,
    env_override_key: str | None = None,
    local_fallback: Path | None = None,
    allow_file_fallbacks: bool = True,
    alternate_urls: tuple[str, ...] = (),
) -> Path:
    """
    Resolve a SharePoint URL or local path to a readable .xlsx on disk.
    SharePoint files are cached under %LOCALAPPDATA%\\RDIncomeTool\\sharepoint_cache.
    """
    if isinstance(source, Path):
        path = source
        if not path.is_file():
            raise FileNotFoundError(f"Workbook not found:\n{path}")
        return path

    src = str(source).strip()
    if not src.lower().startswith(("http://", "https://")):
        path = Path(src)
        if not path.is_file():
            raise FileNotFoundError(f"Workbook not found:\n{path}")
        return path

    if env_override_key:
        override = _local_override_path(env_override_key)
        if override is not None:
            return override

    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_name = cache_filename_for_url(src)
    cached = _CACHE_DIR / cache_name
    meta = _CACHE_DIR / f"{cache_name}.url.txt"

    if cached.is_file() and not force_refresh:
        try:
            if meta.is_file():
                if meta.read_text(encoding="utf-8").strip() == normalize_sharepoint_file_url(src):
                    return cached
            elif cached.stat().st_size > 0:
                return cached
        except OSError:
            pass

    try:
        data = _download_bytes(src, alternate_urls)
    except RuntimeError:
        if allow_file_fallbacks:
            for label, path in _resolve_fallback_paths(cache_name, local_fallback):
                return _apply_fallback_copy(cached, meta, path, cache_name, label)
        raise

    _workbook_source_notes.pop(cache_name, None)
    tmp = cached.with_suffix(".tmp.xlsx")
    tmp.write_bytes(data)
    shutil.move(str(tmp), str(cached))
    meta.write_text(normalize_sharepoint_file_url(src), encoding="utf-8")
    cached.touch()
    return cached


def cache_age_hours(path: Path) -> float | None:
    if not path.is_file():
        return None
    mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    return (datetime.now(timezone.utc) - mtime).total_seconds() / 3600.0
