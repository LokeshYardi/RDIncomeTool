# RD Income Limit Package Generator (Web)

**Angular 19** + **FastAPI** with **bundled Python logic** under `backend/tool_logic/` (same behavior as the desktop `RD_Income_Limit_Tool`).

## Quick start

1. Python 3.11+ and Node.js LTS.
2. `scripts\setup.bat` (once).
3. `scripts\start.bat`.
4. Open http://localhost:4211 (API on http://127.0.0.1:8011).

SharePoint master files download on first use when signed in to Microsoft 365 on Windows. On a VM without SharePoint, set `RD_INCOME_TOOL_ALLOW_LOCAL_MASTERS=1` in `backend\.env` (see `.env.example`).

## VM / single-folder deploy

Copy the whole `angular-rd-income-tool` folder. It includes:

- `frontend/` — Angular UI (build to `frontend/dist/` for production)
- `backend/tool_logic/` — `rd_income_tool` + local master `.xlsx` fallbacks
- `backend/app/` — FastAPI routes and session layer

No sibling `RD_Income_Limit_Tool` directory is required.

Refresh bundled logic from desktop:

```text
scripts\sync_desktop_logic.bat
```

## Production

```text
scripts\build-production.bat
```

Then run the API with `RD_INCOME_SERVE_FRONTEND=1` and `RD_INCOME_ENV=production`. See `backend\.env.example`.

## Tests

```text
cd backend
.venv\Scripts\activate
python -m pytest ..\tests -q
```