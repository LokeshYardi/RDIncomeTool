@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0.."

set "SRC="
for %%D in (
  "..\RD_Income_Limit_Tool"
  "..\..\RD_Income_Limit_Tool"
) do (
  if not defined SRC if exist %%~D\rd_income_tool\__init__.py set "SRC=%%~D"
)

if not defined SRC (
  echo No RD_Income_Limit_Tool folder found next to this project.
  echo Copy rd_income_tool, Filter, and master .xlsx files into backend\tool_logic manually.
  exit /b 1
)

set "DEST=backend\tool_logic"
echo Syncing from:
echo   %SRC%
echo to:
echo   %DEST%
echo.

if not exist "%DEST%\rd_income_tool" mkdir "%DEST%\rd_income_tool"
xcopy /Y /Q "%SRC%\rd_income_tool\*.py" "%DEST%\rd_income_tool\" >nul
if exist "%SRC%\Filter" (
  if not exist "%DEST%\Filter" mkdir "%DEST%\Filter"
  xcopy /Y /Q "%SRC%\Filter\*" "%DEST%\Filter\" >nul
)
for %%F in (
  "RD_IncomeLimits_Consolidated_2020-2026.xlsx"
  "Master_Sheet_Hud_Metro_Area_Names.xlsx"
) do (
  if exist "%SRC%\%%~F" copy /Y "%SRC%\%%~F" "%DEST%\" >nul
)
if exist "%SRC%\assets" (
  if not exist "%DEST%\assets" mkdir "%DEST%\assets"
  xcopy /Y /E /Q "%SRC%\assets\*" "%DEST%\assets\" >nul
)
if exist "%SRC%\YArdilogo.png" copy /Y "%SRC%\YArdilogo.png" "%DEST%\" >nul

echo Sync complete.
exit /b 0