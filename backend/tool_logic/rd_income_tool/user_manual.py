from __future__ import annotations

import tkinter as tk
from pathlib import Path

import customtkinter as ctk

from .config import APP_CREDIT, APP_TITLE, install_root, resource_root

_UI_ACCENT = "#1976D2"
_UI_ACCENT_DARK = "#1565C0"
_UI_ACCENT_LIGHT = "#E8F1FB"
_UI_BORDER = "#D0D7DE"
_UI_CANVAS = "#F0F4F8"
_UI_TEXT = "#1E293B"
_UI_SURFACE = "#FFFFFF"

_WORKFLOW = """Buildings  →  Fetch HUD  →  Map Voyager  →  Income Limits tab  →  Populate  →  Generate Package

Do one step at a time. Check the table after each step before you continue."""


def _sections() -> list[tuple[str, str]]:
    return [
        (
            "Start here (first-time users)",
            f"This tool ({APP_TITLE}) imports compliance buildings, fills county and HUD fields, "
            "maps Voyager metro names from the SharePoint RD Filter Sheet, assigns RD income limit codes, "
            "loads 2020–2026 limits from the SharePoint consolidated master, and exports a Voyager SQL package (.pkg).\n\n"
            "Master workbooks download from SharePoint (Shared Master File RD/) into a local cache on first use. "
            "Sign in to Microsoft 365 on this PC (same as Excel). Set RD_INCOME_TOOL_FORCE_SP_REFRESH=1 to re-download.\n\n"
            "Follow these steps in order:\n\n"
            "1. Open Building & Voyager Mapping (breadcrumb at the top).\n\n"
            "2. Click List Building Details and choose the folder with your compliance Excel files.\n\n"
            "3. Click Fetch County / HUD and wait until the status bar finishes.\n\n"
            "4. Click Map Voyager (Filter). Review Voyager HUD Area and RD Code on each row.\n\n"
            "5. Open Income Limits & Package from the breadcrumb.\n\n"
            "6. Click Populate Template, then pick an RD Code from the dropdown to preview limits.\n\n"
            "7. Click Generate Package and choose where to save the .pkg file.\n\n"
            "Tip: Only one background task runs at a time. Watch the status bar at the bottom.",
        ),
        (
            "Building / County table — columns",
            "Address — Street address.\n"
            "City — City.\n"
            "State Code — Two-letter state (example: CA).\n"
            "ZIP — ZIP code.\n"
            "County Name — County for the property.\n"
            "County Town — Town used for Filter mapping (often filled automatically).\n"
            "HUD Area Name — HUD area for the address.\n"
            "Voyager HUD Area — Display metro from Filter.xlsx.\n"
            "RD Code — Eight-character RD prefix code for income limits.\n\n"
            "Scroll horizontally or vertically if needed. Click a cell to edit a value.",
        ),
        (
            "Search, sort, and refresh",
            "Search — Type in the search box above the table. Matching is case-insensitive across "
            "address, city, state, ZIP, county, HUD fields, and RD Code. Delete the search text to show all rows again.\n\n"
            "Column sort — Click a column header to sort A→Z (▲). Click the same header again for Z→A (▼). "
            "Other columns show ⇅ until you sort them.",
        ),
        (
            "Buttons on Building & Voyager Mapping",
            "List Building Details — Imports rows from compliance workbooks (Building Info sheet).\n\n"
            "Fetch County / HUD — Looks up county and HUD area using address data.\n\n"
            "Map Voyager (Filter) — Applies Filter.xlsx and assigns Voyager HUD Area and RD Code.",
        ),
        (
            "Income Limits & Package tab",
            "RD Code dropdown — Choose which code to preview in the limit table.\n\n"
            "Populate Template — Loads 2020–2026 RD income limits from the consolidated master.\n\n"
            "Generate Package — Writes ss_RD_Insert_Income_Limits.pkg (or your chosen name) with "
            "wlinclimit / wlinclimitdet rows for Voyager.\n\n"
            "Clear List — Removes all buildings and limit data (confirmation required).\n\n"
            "The preview table shows effective dates and CLIMIT1–CLIMIT8 amounts by household size.",
        ),
        (
            "When something looks wrong",
            "NOT FOUND (Voyager HUD Area) — Fix county, city, or County Town, then Map Voyager again.\n\n"
            "DUPLICATE INC LIMIT (yellow row) — Two buildings share the same RD Code; fix mapping first.\n\n"
            "Blank HUD fields — Verify the address, run Fetch again, or type the value in the grid.\n\n"
            "Populate or Generate errors — Ensure Map Voyager completed and SharePoint masters downloaded "
            "(status message shows the source). For offline-only testing set RD_INCOME_TOOL_ALLOW_LOCAL_MASTERS=1.\n\n"
            "Busy message — Wait for the current job to finish before clicking again.",
        ),
    ]


class UserManualWindow(ctk.CTkToplevel):
    def __init__(self, master: ctk.CTk) -> None:
        super().__init__(master)
        self.title(f"{APP_TITLE} - User Manual")
        self.geometry("760x680")
        self.minsize(520, 440)
        self.configure(fg_color=_UI_CANVAS)

        icon_path = resource_root() / "RD_Income_Limit_Tool.ico"
        if not icon_path.is_file():
            icon_path = install_root() / "RD_Income_Limit_Tool.ico"
        if icon_path.is_file():
            try:
                self.iconbitmap(default=str(icon_path))
            except tk.TclError:
                pass

        self._font_title = ctk.CTkFont(family="Arial", size=18, weight="bold")
        self._font_section = ctk.CTkFont(family="Arial", size=14, weight="bold")
        self._font_body = ctk.CTkFont(family="Arial", size=12)
        self._font_workflow = ctk.CTkFont(family="Arial", size=12)
        self._font_btn = ctk.CTkFont(family="Arial", size=12, weight="bold")

        title_band = ctk.CTkFrame(self, fg_color=_UI_ACCENT_LIGHT, corner_radius=0)
        title_band.pack(fill="x")
        ctk.CTkLabel(
            title_band,
            text=f"{APP_TITLE} — User Manual",
            font=self._font_title,
            text_color=_UI_ACCENT_DARK,
            anchor="w",
        ).pack(anchor="w", padx=20, pady=14)

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=16, pady=(12, 8))
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=1)

        scroll = ctk.CTkScrollableFrame(
            body,
            fg_color=_UI_SURFACE,
            border_color=_UI_BORDER,
            border_width=1,
            corner_radius=6,
        )
        scroll.grid(row=0, column=0, sticky="nsew")
        scroll.grid_columnconfigure(0, weight=1)

        pad_x = 16
        row = 0

        ctk.CTkLabel(
            scroll,
            text="Simple workflow",
            font=self._font_section,
            text_color=_UI_ACCENT_DARK,
            anchor="w",
        ).grid(row=row, column=0, sticky="w", padx=pad_x, pady=(14, 6))
        row += 1
        ctk.CTkLabel(
            scroll,
            text=_WORKFLOW,
            font=self._font_workflow,
            text_color=_UI_TEXT,
            anchor="w",
            justify="left",
            wraplength=660,
        ).grid(row=row, column=0, sticky="w", padx=pad_x, pady=(0, 16))
        row += 1

        for heading, text in _sections():
            ctk.CTkLabel(
                scroll,
                text=heading,
                font=self._font_section,
                text_color=_UI_ACCENT_DARK,
                anchor="w",
            ).grid(row=row, column=0, sticky="w", padx=pad_x, pady=(12, 4))
            row += 1
            ctk.CTkLabel(
                scroll,
                text=text,
                font=self._font_body,
                text_color=_UI_TEXT,
                anchor="w",
                justify="left",
                wraplength=660,
            ).grid(row=row, column=0, sticky="w", padx=pad_x, pady=(0, 8))
            row += 1

        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.pack(fill="x", padx=20, pady=(4, 16))
        ctk.CTkLabel(
            footer,
            text=APP_CREDIT,
            font=ctk.CTkFont(size=11),
            text_color=_UI_TEXT,
        ).pack(side="left")
        ctk.CTkButton(
            footer,
            text="Close",
            width=120,
            height=38,
            corner_radius=10,
            font=self._font_btn,
            fg_color=_UI_ACCENT,
            hover_color=_UI_ACCENT_DARK,
            command=self.destroy,
        ).pack(side="right")

        self.transient(master)
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.after(50, self.focus)


def open_user_manual(master: ctk.CTk, existing: UserManualWindow | None) -> UserManualWindow:
    if existing is not None and existing.winfo_exists():
        existing.deiconify()
        existing.lift()
        existing.focus()
        return existing
    return UserManualWindow(master)
