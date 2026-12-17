# Bundled RD Income Limit tool logic

Runtime copy of the desktop `RD_Income_Limit_Tool` data layer (no Tk UI required for the web API):

- `rd_income_tool/` — import, county/HUD, filter mapping, income masters, package SQL
- `Filter/Filter.xlsx` — local filter master fallback (optional; SharePoint is default)
- `RD_IncomeLimits_Consolidated_2020-2026.xlsx` — income master fallback
- `Master_Sheet_Hud_Metro_Area_Names.xlsx` — HUD mapping fallback
- `assets/` — logo files for `/api/branding/yardi-logo-white`

FastAPI loads `rd_income_tool` from here via `app/paths.py`. Deploy **only** `angular-rd-income-tool` to a VM; no sibling `RD_Income_Limit_Tool` folder is required.

Refresh from the desktop tree on your dev PC:

```text
scripts\sync_desktop_logic.bat
```

On a VM without SharePoint, set `RD_INCOME_TOOL_ALLOW_LOCAL_MASTERS=1` in `backend\.env` so the bundled `.xlsx` files are used.