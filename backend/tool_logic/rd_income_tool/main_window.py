from __future__ import annotations

import threading
import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import filedialog, font as tkfont, messagebox, ttk

import customtkinter as ctk
import pandas as pd
from .compliance_import import import_building_folder
from .config import (
    APP_CREDIT,
    APP_TITLE,
    DEFAULT_PKG_NAME,
    INCOME_YEAR_FIRST,
    INCOME_YEAR_LAST,
    install_root,
    resource_root,
    sharepoint_force_refresh,
)
from .county_lookup import CountyLookupService
from .filter_mapping import FilterMapper
from .home_codes import DUPLICATE_RENT_LIMIT, BuildingRow, assign_home_codes
from .master_income import MasterIncomeService
from .building_grid import BuildingGrid
from .grid_autofit import content_column_widths
from .package_sql import generate_package, voyager_scode_for_band
from .ui_assets import (
    hero_logo_display_size,
    hero_yardi_logo_image,
    render_toolbar_icon,
)
from .user_manual import UserManualWindow, open_user_manual

COLUMNS = (
    "address",
    "city",
    "state",
    "zip",
    "county",
    "county_town",
    "hud_area",
    "voyager_hud",
    "home_code",
)
COLUMN_LABELS = {
    "address": "Address",
    "city": "City",
    "state": "State Code",
    "zip": "ZIP",
    "county": "County Name",
    "county_town": "County Town",
    "hud_area": "HUD Area Name",
    "voyager_hud": "Voyager HUD Area",
    "home_code": "RD Code",
}

RENT_TABLE_HIDE_COLUMNS = frozenset({"State Code", "State Name"})

_UI_ACCENT = "#0078D4"
_UI_ACCENT_DARK = "#006CBE"
_UI_ACCENT_LIGHT = "#E8F4FC"
_UI_HERO_BG = "#0078D4"
_UI_HERO_SUBTEXT = "#E6F2FC"
_UI_BORDER = "#DDE3EA"
_UI_MUTED = "#707070"
_UI_NAV_INACTIVE = "#707070"
_UI_SURFACE = "#FFFFFF"
_UI_CANVAS = "#F0F4F8"
_UI_ROW_ALT = "#F6F9FC"
_UI_DUP_ROW = "#FFF3CD"
_UI_SUCCESS = "#22C55E"
_TREE_STYLE = "RDIncome.Treeview"
_RENT_TREE_STYLE = "RDIncome.RentTreeview"
_PAGE_LABELS = ("Building & Voyager Mapping", "Income Limits & Package")


class MainApp(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        ctk.set_appearance_mode("light")
        ctk.set_default_color_theme("blue")

        self.title(APP_TITLE)
        self.geometry("1320x800")
        self.minsize(1024, 640)
        icon_path = resource_root() / "RD_Income_Limit_Tool.ico"
        if not icon_path.is_file():
            icon_path = install_root() / "RD_Income_Limit_Tool.ico"
        if icon_path.is_file():
            try:
                self.iconbitmap(default=str(icon_path))
            except tk.TclError:
                pass

        self.rows: list[BuildingRow] = []
        self.rent_by_code: dict[str, pd.DataFrame] = {}
        self._lookup = CountyLookupService()
        self._filter = FilterMapper()
        self._master = MasterIncomeService()
        self._busy = False
        self._toolbar_buttons: list[ctk.CTkFrame] = []
        self._toolbar_icon_cache: dict[tuple[str, bool], ctk.CTkImage] = {}
        self._crumb_segments: list[ctk.CTkButton] = []
        self._crumb_underlines: list[ctk.CTkFrame] = []
        self._current_page = 0
        self._search_var = tk.StringVar()
        self._sort_column: str | None = None
        self._sort_reverse = False
        self._user_manual_window: UserManualWindow | None = None

        self._build_ui()
        self._select_page(0, animate=False)
        self._update_building_empty_state()
        self.after(60, self._animate_toolbar_entrance)
        self.after(200, self._preload_masters_async)

    @staticmethod
    def _clone_treeview_layout(style: ttk.Style, style_name: str) -> None:
        """Custom ttk.Treeview style names need the default Treeview layout (Windows/clam)."""
        try:
            style.layout(style_name, style.layout("Treeview"))
        except tk.TclError:
            pass

    def _configure_ttk_styles(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        for tree_style in (_TREE_STYLE, _RENT_TREE_STYLE):
            self._clone_treeview_layout(style, tree_style)
        style.configure(
            _TREE_STYLE,
            background=_UI_SURFACE,
            fieldbackground=_UI_SURFACE,
            foreground="#1E293B",
            rowheight=28,
            borderwidth=0,
            font=("Arial", 11),
        )
        style.configure(
            f"{_TREE_STYLE}.Heading",
            background=_UI_SURFACE,
            foreground=_UI_ACCENT_DARK,
            relief="flat",
            borderwidth=0,
            font=("Arial", 12, "bold"),
            padding=(8, 6),
        )
        style.map(
            _TREE_STYLE,
            background=[("selected", _UI_ACCENT_LIGHT)],
            foreground=[("selected", _UI_ACCENT_DARK)],
        )
        style.map(
            f"{_TREE_STYLE}.Heading",
            background=[("active", _UI_SURFACE)],
            foreground=[("active", _UI_ACCENT_DARK)],
        )
        style.configure(
            _RENT_TREE_STYLE,
            background=_UI_SURFACE,
            fieldbackground=_UI_SURFACE,
            foreground="#1E293B",
            rowheight=32,
            borderwidth=0,
            font=("Arial", 11),
        )
        style.configure(
            f"{_RENT_TREE_STYLE}.Heading",
            background="#E8F1FB",
            foreground=_UI_ACCENT_DARK,
            relief="flat",
            borderwidth=0,
            font=("Arial", 11, "bold"),
            padding=(10, 8),
        )
        style.map(
            _RENT_TREE_STYLE,
            background=[("selected", _UI_ACCENT_LIGHT)],
            foreground=[("selected", _UI_ACCENT_DARK)],
        )
        style.map(
            f"{_RENT_TREE_STYLE}.Heading",
            background=[("active", "#E8F1FB")],
            foreground=[("active", _UI_ACCENT_DARK)],
        )

    def _section_shell(
        self,
        parent: ctk.CTkFrame,
        title: str,
        *,
        subtitle: str = "",
        icon_glyph: str = "🏢",
        icon_kind: str | None = None,
        expand_section: bool = True,
        grid_row: int | None = None,
        show_search: bool = False,
    ) -> tuple[ctk.CTkFrame, ctk.CTkFrame, ctk.CTkFrame]:
        shell = ctk.CTkFrame(
            parent,
            fg_color=_UI_SURFACE,
            corner_radius=14,
            border_width=1,
            border_color=_UI_BORDER,
        )
        if grid_row is not None:
            parent.grid_columnconfigure(0, weight=1)
            if expand_section:
                parent.grid_rowconfigure(grid_row, weight=1)
            shell.grid(row=grid_row, column=0, sticky="nsew", padx=2, pady=(0, 6))
        else:
            shell.pack(
                fill="both" if expand_section else "x",
                expand=expand_section,
                padx=2,
                pady=(0, 6),
            )

        header = ctk.CTkFrame(shell, fg_color="transparent")
        header.pack(fill="x", padx=18, pady=(16, 10))
        left = ctk.CTkFrame(header, fg_color="transparent")
        left.pack(side="left", fill="x", expand=True)
        icon_circle = ctk.CTkFrame(
            left, width=44, height=44, corner_radius=22, fg_color=_UI_ACCENT_LIGHT
        )
        icon_circle.pack(side="left")
        icon_circle.pack_propagate(False)
        if icon_kind:
            ctk.CTkLabel(
                icon_circle,
                image=self._toolbar_ctk_icon(icon_kind, primary=False),
                text="",
            ).place(relx=0.5, rely=0.5, anchor="center")
        else:
            ctk.CTkLabel(
                icon_circle,
                text=icon_glyph,
                font=ctk.CTkFont(size=20),
            ).place(relx=0.5, rely=0.5, anchor="center")
        titles = ctk.CTkFrame(left, fg_color="transparent")
        titles.pack(side="left", padx=(12, 0))
        ctk.CTkLabel(
            titles,
            text=title,
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color="#0F172A",
            anchor="w",
        ).pack(anchor="w")
        if subtitle:
            ctk.CTkLabel(
                titles,
                text=subtitle,
                font=ctk.CTkFont(size=12),
                text_color=_UI_MUTED,
                anchor="w",
            ).pack(anchor="w", pady=(2, 0))

        band_row = ctk.CTkFrame(header, fg_color="transparent")
        band_row.pack(side="right")
        if show_search:
            search_wrap = ctk.CTkFrame(
                band_row,
                fg_color=_UI_SURFACE,
                corner_radius=20,
                border_width=1,
                border_color="#D1D5DB",
            )
            search_wrap.pack(side="left", padx=(0, 8))
            ctk.CTkLabel(
                search_wrap, text="🔍", font=ctk.CTkFont(size=14), width=28, text_color=_UI_MUTED
            ).pack(side="left", padx=(12, 0))
            ctk.CTkEntry(
                search_wrap,
                textvariable=self._search_var,
                width=260,
                height=36,
                corner_radius=20,
                border_width=0,
                fg_color=_UI_SURFACE,
                placeholder_text="Search",
                font=ctk.CTkFont(size=13),
            ).pack(side="left", padx=(0, 14), pady=4)

        body = ctk.CTkFrame(shell, fg_color="transparent")
        body.pack(
            fill="both" if expand_section else "x",
            expand=expand_section,
            padx=14,
            pady=(0, 14),
        )
        return shell, body, band_row

    def _toolbar_ctk_icon(self, kind: str, *, primary: bool) -> ctk.CTkImage:
        key = (kind, primary)
        if key not in self._toolbar_icon_cache:
            pil = render_toolbar_icon(kind, on_primary=primary, size=20)
            self._toolbar_icon_cache[key] = ctk.CTkImage(
                light_image=pil,
                dark_image=pil,
                size=(20, 20),
            )
        return self._toolbar_icon_cache[key]

    @staticmethod
    def _hex_rgb(hex_color: str) -> tuple[int, int, int]:
        h = hex_color.lstrip("#")
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)

    @classmethod
    def _lerp_hex(cls, a: str, b: str, t: float) -> str:
        t = max(0.0, min(1.0, t))
        ar, ag, ab = cls._hex_rgb(a)
        br, bg, bb = cls._hex_rgb(b)
        r = int(ar + (br - ar) * t)
        g = int(ag + (bg - ag) * t)
        bl = int(ab + (bb - ab) * t)
        return f"#{r:02X}{g:02X}{bl:02X}"

    def _cancel_action_anim(self, card: ctk.CTkFrame) -> None:
        aid = getattr(card, "_anim_after_id", None)
        if aid is not None:
            try:
                self.after_cancel(aid)
            except tk.TclError:
                pass
        card._anim_after_id = None  # type: ignore[attr-defined]

    def _animate_color_prop(
        self,
        card: ctk.CTkFrame,
        prop: str,
        end: str,
        *,
        steps: int = 5,
        ms: int = 32,
        on_done: Callable[[], None] | None = None,
    ) -> None:
        self._cancel_action_anim(card)
        try:
            start = str(card.cget(prop))
        except tk.TclError:
            start = end
        if start == end:
            if on_done:
                on_done()
            return

        state = {"i": 0}

        def tick() -> None:
            state["i"] += 1
            t = state["i"] / steps
            try:
                card.configure(**{prop: self._lerp_hex(start, end, t)})
            except tk.TclError:
                return
            if state["i"] < steps:
                card._anim_after_id = self.after(ms, tick)  # type: ignore[attr-defined]
            else:
                card._anim_after_id = None  # type: ignore[attr-defined]
                if on_done:
                    on_done()

        tick()

    def _action_card(self, wrap: ctk.CTkFrame) -> ctk.CTkFrame:
        return getattr(wrap, "_action_card", wrap)

    def _make_action_button(
        self,
        parent: ctk.CTkFrame,
        icon_kind: str,
        label: str,
        command,
        *,
        primary: bool = False,
    ) -> ctk.CTkFrame:
        fg = _UI_ACCENT if primary else _UI_SURFACE
        hover = _UI_ACCENT_DARK if primary else "#E8F4FC"
        press = "#005A9E" if primary else "#DBEAFE"
        text_color = "white" if primary else _UI_ACCENT
        border_w = 0 if primary else 1
        border_c = _UI_ACCENT if primary else "#D1D5DB"
        icon_disc_fg = "#2895DE" if primary else _UI_ACCENT_LIGHT
        icon_disc_hover = "#35A0E8" if primary else "#D6EBFA"

        wrap = ctk.CTkFrame(parent, fg_color="transparent")
        card = ctk.CTkFrame(
            wrap,
            fg_color=fg,
            corner_radius=10,
            border_width=border_w,
            border_color=border_c,
        )
        card.pack()
        card._action_fg = fg  # type: ignore[attr-defined]
        card._action_hover = hover  # type: ignore[attr-defined]
        card._action_press = press  # type: ignore[attr-defined]
        card._action_border = border_c  # type: ignore[attr-defined]
        card._action_border_hover = _UI_ACCENT  # type: ignore[attr-defined]
        card._action_primary = primary  # type: ignore[attr-defined]
        card._action_pointer = False  # type: ignore[attr-defined]
        card._action_hovering = False  # type: ignore[attr-defined]
        card._action_pressed = False  # type: ignore[attr-defined]
        wrap._action_card = card  # type: ignore[attr-defined]

        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.pack(padx=(10, 14), pady=7)

        icon_disc = ctk.CTkFrame(
            inner,
            width=30,
            height=30,
            corner_radius=15,
            fg_color=icon_disc_fg if primary else _UI_ACCENT_LIGHT,
        )
        icon_disc.pack(side="left")
        icon_disc.pack_propagate(False)
        card._action_icon_disc = icon_disc  # type: ignore[attr-defined]
        card._action_icon_disc_fg = icon_disc_fg  # type: ignore[attr-defined]
        card._action_icon_disc_hover = icon_disc_hover  # type: ignore[attr-defined]

        ctk.CTkLabel(
            icon_disc,
            image=self._toolbar_ctk_icon(icon_kind, primary=primary),
            text="",
        ).place(relx=0.5, rely=0.5, anchor="center")

        ctk.CTkLabel(
            inner,
            text=label,
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color=text_color,
            anchor="w",
        ).pack(side="left", padx=(10, 0))

        def _run_command() -> None:
            command()

        def _on_press(_event=None) -> None:
            card._action_pointer = True  # type: ignore[attr-defined]
            card._action_pressed = True  # type: ignore[attr-defined]
            self._cancel_action_anim(card)
            self._animate_color_prop(card, "fg_color", press, steps=2, ms=24)

        def _on_release(_event=None) -> None:
            if not getattr(card, "_action_pressed", False):
                return
            card._action_pressed = False  # type: ignore[attr-defined]
            card._action_pointer = False  # type: ignore[attr-defined]
            target = hover if card._action_hovering else fg  # type: ignore[attr-defined]
            self._animate_color_prop(
                card, "fg_color", target, steps=3, ms=28, on_done=_run_command
            )

        def _bind_click(widget) -> None:
            widget.bind("<ButtonPress-1>", _on_press)
            widget.bind("<ButtonRelease-1>", _on_release)
            try:
                widget.configure(cursor="hand2")
            except tk.TclError:
                pass

        _bind_click(card)
        _bind_click(inner)
        for child in inner.winfo_children():
            if child is not icon_disc:
                _bind_click(child)
        _bind_click(icon_disc)
        for child in icon_disc.winfo_children():
            _bind_click(child)

        def _on_enter(_event=None) -> None:
            card._action_hovering = True  # type: ignore[attr-defined]
            if card._action_pointer:  # type: ignore[attr-defined]
                return
            self._animate_color_prop(card, "fg_color", hover, steps=5, ms=30)
            if not primary:
                self._animate_color_prop(
                    card, "border_color", card._action_border_hover, steps=5, ms=30  # type: ignore[attr-defined]
                )
            self._animate_color_prop(
                icon_disc, "fg_color", icon_disc_hover, steps=5, ms=30
            )

        def _on_leave(_event=None) -> None:
            card._action_hovering = False  # type: ignore[attr-defined]
            if card._action_pointer:  # type: ignore[attr-defined]
                return
            self._animate_color_prop(card, "fg_color", fg, steps=5, ms=30)
            if not primary:
                self._animate_color_prop(
                    card, "border_color", border_c, steps=5, ms=30
                )
            self._animate_color_prop(
                icon_disc, "fg_color", card._action_icon_disc_fg, steps=5, ms=30  # type: ignore[attr-defined]
            )

        card.bind("<Enter>", _on_enter)
        card.bind("<Leave>", _on_leave)
        return wrap

    def _update_voyager_codes_display(self, rd_code: str = "") -> None:
        if not hasattr(self, "_voyager_codes_label"):
            return
        code = (rd_code or self.code_var.get() or "").strip().upper()
        if not code or code == DUPLICATE_RENT_LIMIT:
            self._voyager_codes_label.configure(text="—")
            return
        vli_scode = voyager_scode_for_band(code, 50)
        li_scode = voyager_scode_for_band(code, 80)
        self._voyager_codes_label.configure(
            text=f"{vli_scode} (50% VLI)  ·  {li_scode} (80% LI)",
        )

    def _update_rent_stats(self, row_count: int | None = None) -> None:
        if not hasattr(self, "_rent_stats_inline"):
            return
        codes = len(self.rent_by_code)
        if row_count is None:
            code = self.code_var.get()
            df = self.rent_by_code.get(code) if code else None
            row_count = len(df) if df is not None and not df.empty else 0
        self._rent_stats_inline.configure(
            text=f"RD codes loaded: {codes}   ·   Rows in view: {row_count}",
        )
        if codes and row_count:
            self._rent_empty.place_forget()
        elif not codes:
            self._rent_empty.place(relx=0, rely=0, relwidth=1, relheight=1)

    def _animate_rent_panel_entrance(self) -> None:
        if not hasattr(self, "_rent_section"):
            return
        targets = (self._rent_section, self._rent_tree_frame)
        for frame in targets:
            frame.configure(border_color=_UI_ACCENT, border_width=2)
        self.after(180, lambda: self._rent_section.configure(border_color=_UI_BORDER, border_width=1))
        self.after(
            180,
            lambda: self._rent_tree_frame.configure(border_color=_UI_BORDER, border_width=1),
        )

    def _animate_rent_table_flash(self) -> None:
        if not hasattr(self, "_rent_tree_frame"):
            return
        f = self._rent_tree_frame
        f.configure(fg_color=_UI_ACCENT_LIGHT)
        self.after(120, lambda: f.configure(fg_color=_UI_SURFACE))
        f.configure(border_color=_UI_ACCENT)
        self.after(200, lambda: f.configure(border_color=_UI_BORDER))

    def _build_hero_header(self) -> None:
        hero = ctk.CTkFrame(self, fg_color=_UI_HERO_BG, corner_radius=0)
        hero.pack(fill="x")
        row = ctk.CTkFrame(hero, fg_color="transparent")
        row.pack(fill="x", padx=24, pady=(14, 14))
        row.grid_columnconfigure(1, weight=1)

        left = ctk.CTkFrame(row, fg_color="transparent")
        left.grid(row=0, column=0, sticky="w")

        logo_for_ctk = hero_yardi_logo_image(_UI_HERO_BG, target_height=32)
        if logo_for_ctk is not None:
            logo_size = hero_logo_display_size(logo_for_ctk, target_height=32)
            self._hero_logo = ctk.CTkImage(
                light_image=logo_for_ctk,
                dark_image=logo_for_ctk,
                size=logo_size,
            )
            ctk.CTkLabel(left, image=self._hero_logo, text="").pack(side="left")
        else:
            ctk.CTkLabel(
                left,
                text="YARDI",
                font=ctk.CTkFont(size=18, weight="bold"),
                text_color="white",
            ).pack(side="left")

        ctk.CTkFrame(left, width=1, height=42, fg_color="#5BA3E0").pack(
            side="left", padx=(16, 16)
        )

        titles = ctk.CTkFrame(left, fg_color="transparent")
        titles.pack(side="left")
        ctk.CTkLabel(
            titles,
            text=APP_TITLE,
            font=ctk.CTkFont(size=20, weight="bold"),
            text_color="white",
            anchor="w",
        ).pack(anchor="w")
        ctk.CTkLabel(
            titles,
            text="Import buildings, map Voyager filter, populate RD income limits, and export SQL packages.",
            font=ctk.CTkFont(size=12),
            text_color=_UI_HERO_SUBTEXT,
            anchor="w",
        ).pack(anchor="w", pady=(2, 0))

        header_actions = ctk.CTkFrame(row, fg_color="transparent")
        header_actions.grid(row=0, column=2, sticky="e")
        self._manual_btn = ctk.CTkButton(
            header_actions,
            text="?",
            command=self._open_user_manual,
            width=36,
            height=36,
            corner_radius=18,
            font=ctk.CTkFont(size=16, weight="bold"),
            fg_color="white",
            text_color=_UI_ACCENT,
            hover_color="#E8F4FC",
        )
        self._manual_btn.pack(side="right")

    def _build_tab_nav(self) -> None:
        nav_shell = ctk.CTkFrame(
            self,
            fg_color=_UI_SURFACE,
            corner_radius=0,
            border_width=0,
        )
        nav_shell.pack(fill="x")
        ctk.CTkFrame(nav_shell, height=1, fg_color=_UI_BORDER).pack(fill="x")
        nav = ctk.CTkFrame(nav_shell, fg_color="transparent")
        nav.pack(fill="x", padx=24, pady=(0, 0))
        crumbs = ctk.CTkFrame(nav, fg_color="transparent")
        crumbs.pack(side="left", fill="x", expand=True)
        for i, text in enumerate(_PAGE_LABELS):
            tab = ctk.CTkFrame(crumbs, fg_color="transparent")
            tab.pack(side="left", padx=(0 if i == 0 else 28, 0))
            btn = ctk.CTkButton(
                tab,
                text=text,
                fg_color="transparent",
                hover_color=_UI_SURFACE,
                text_color=_UI_NAV_INACTIVE,
                anchor="center",
                height=44,
                corner_radius=0,
                font=ctk.CTkFont(size=14),
                command=lambda idx=i: self._select_page(idx),
            )
            btn.pack(fill="x")
            underline = ctk.CTkFrame(tab, height=3, corner_radius=0, fg_color="transparent")
            underline.pack(fill="x")
            self._crumb_segments.append(btn)
            self._crumb_underlines.append(underline)
        self._nav_shell = nav_shell

    def _open_user_manual(self) -> None:
        self._user_manual_window = open_user_manual(self, self._user_manual_window)

    def _select_page(self, index: int, animate: bool = True) -> None:
        if index not in (0, 1):
            return
        self._current_page = index
        for i, btn in enumerate(self._crumb_segments):
            active = i == index
            btn.configure(
                text_color=_UI_ACCENT if active else _UI_NAV_INACTIVE,
                font=ctk.CTkFont(size=14, weight="bold" if active else "normal"),
            )
            if i < len(self._crumb_underlines):
                self._crumb_underlines[i].configure(
                    fg_color=_UI_ACCENT if active else "transparent"
                )
        self._page_mapping.grid_remove()
        self._page_rent.grid_remove()
        page = self._page_mapping if index == 0 else self._page_rent
        if animate:
            page.configure(fg_color=_UI_ACCENT_LIGHT)
            page.grid(row=0, column=0, sticky="nsew", padx=24, pady=(4, 8))
            self.after(70, lambda: page.configure(fg_color="transparent"))
        else:
            page.grid(row=0, column=0, sticky="nsew", padx=24, pady=(4, 8))
        self._toolbar_buttons = (
            self._page1_buttons if index == 0 else self._page2_buttons
        )
        if animate:
            self.after(80, self._animate_toolbar_entrance)
            if index == 1:
                self.after(120, self._animate_rent_panel_entrance)

    def _build_page_toolbar(
        self,
        parent: ctk.CTkFrame,
        button_specs: list[tuple[str, str, Callable[[], None], bool]],
        *,
        grid_row: int | None = None,
    ) -> tuple[ctk.CTkFrame, list[ctk.CTkFrame]]:
        bar = ctk.CTkFrame(parent, fg_color="transparent")
        if grid_row is not None:
            parent.grid_columnconfigure(0, weight=1)
            bar.grid(row=grid_row, column=0, sticky="w", pady=(0, 12))
        else:
            bar.pack(anchor="w", pady=(0, 12))
        inner = ctk.CTkFrame(bar, fg_color="transparent")
        inner.pack(anchor="w")
        btns: list[ctk.CTkFrame] = []
        for col, (icon_kind, label, cmd, primary) in enumerate(button_specs):
            b = self._make_action_button(
                inner, icon_kind, label, cmd, primary=primary
            )
            b.pack(side="left", padx=(0 if col == 0 else 10, 0))
            btns.append(b)
        return bar, btns

    def _build_ui(self) -> None:
        self.configure(fg_color=_UI_CANVAS)

        self._build_hero_header()
        self._build_tab_nav()

        self._page_container = ctk.CTkFrame(self, fg_color="transparent")
        self._page_container.pack(fill="both", expand=True)
        self._page_container.grid_rowconfigure(0, weight=1)
        self._page_container.grid_columnconfigure(0, weight=1)

        self._page_mapping = ctk.CTkFrame(self._page_container, fg_color="transparent")
        self._page_rent = ctk.CTkFrame(self._page_container, fg_color="transparent")

        _, page1_btns = self._build_page_toolbar(
            self._page_mapping,
            [
                ("building", "List Building Details", self._on_import, False),
                ("pin", "Fetch County / HUD", self._on_fetch_county, False),
                ("map", "Map Voyager (Filter)", self._on_map_voyager, True),
            ],
            grid_row=0,
        )
        self._page1_buttons = page1_btns

        _, top_body, _ = self._section_shell(
            self._page_mapping,
            "Building / County List",
            subtitle="View and manage building and county information for mapping.",
            icon_kind="building",
            show_search=True,
            grid_row=1,
        )
        self._configure_ttk_styles()
        top_body.grid_rowconfigure(0, weight=1)
        top_body.grid_columnconfigure(0, weight=1)
        grid_host = ctk.CTkFrame(top_body, fg_color="transparent")
        grid_host.grid(row=0, column=0, sticky="nsew")
        grid_host.grid_rowconfigure(0, weight=1)
        grid_host.grid_columnconfigure(0, weight=1)
        self._building_grid = BuildingGrid(
            grid_host,
            columns=COLUMNS,
            column_labels=COLUMN_LABELS,
            on_header_click=self._on_building_column_sort,
        )
        self._building_grid.grid(row=0, column=0, sticky="nsew")
        self._empty_overlay = ctk.CTkFrame(grid_host, fg_color=_UI_SURFACE, corner_radius=8)
        empty_inner = ctk.CTkFrame(self._empty_overlay, fg_color="transparent")
        empty_inner.place(relx=0.5, rely=0.45, anchor="center")
        ctk.CTkLabel(empty_inner, text="🔎", font=ctk.CTkFont(size=42)).pack()
        self._empty_title = ctk.CTkLabel(
            empty_inner,
            text="No Records Found",
            font=ctk.CTkFont(size=18, weight="bold"),
            text_color="#0F172A",
        )
        self._empty_title.pack(pady=(8, 4))
        self._empty_hint = ctk.CTkLabel(
            empty_inner,
            text="Use the buttons above to fetch data or map Voyager filters\nto view the building and county list.",
            font=ctk.CTkFont(size=12),
            text_color=_UI_MUTED,
            justify="center",
        )
        self._empty_hint.pack()
        self._search_var.trace_add("write", lambda *_: self._refresh_tree())
        self._page_mapping.grid_rowconfigure(1, weight=1)

        _, page2_btns = self._build_page_toolbar(
            self._page_rent,
            [
                ("populate", "Populate Template", self._on_populate, True),
                ("package", "Generate Package", self._on_generate, False),
                ("clear", "Clear List", self._on_clear, False),
            ],
            grid_row=0,
        )
        self._page2_buttons = page2_btns
        self._page_rent.grid_columnconfigure(0, weight=1)
        self._page_rent.grid_rowconfigure(1, weight=1)

        self._rent_section, rent_body, rent_band_row = self._section_shell(
            self._page_rent,
            "RD Income Limit sheet (2020–2026)",
            subtitle="Preview limits by RD code before generating the Voyager package.",
            icon_kind="chart",
            grid_row=1,
        )
        meta_row = ctk.CTkFrame(rent_band_row, fg_color="transparent")
        meta_row.pack(side="right")

        voyager_band = ctk.CTkFrame(
            meta_row,
            fg_color=_UI_SURFACE,
            corner_radius=10,
            border_width=1,
            border_color=_UI_BORDER,
        )
        voyager_band.pack(side="left", padx=(0, 10))
        voyager_inner = ctk.CTkFrame(voyager_band, fg_color="transparent")
        voyager_inner.pack(padx=12, pady=8)
        ctk.CTkLabel(
            voyager_inner,
            text="Standard Voyager Code:",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=_UI_MUTED,
        ).pack(side="left", padx=(0, 6))
        self._voyager_codes_label = ctk.CTkLabel(
            voyager_inner,
            text="—",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#0F172A",
        )
        self._voyager_codes_label.pack(side="left")

        stats_pill = ctk.CTkFrame(
            meta_row,
            fg_color=_UI_ACCENT_LIGHT,
            corner_radius=10,
            border_width=1,
            border_color="#BBDEFB",
        )
        stats_pill.pack(side="left", padx=(0, 10))
        self._rent_stats_inline = ctk.CTkLabel(
            stats_pill,
            text="RD codes loaded: 0   ·   Rows in view: 0",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=_UI_ACCENT_DARK,
        )
        self._rent_stats_inline.pack(padx=14, pady=10)

        code_band = ctk.CTkFrame(
            meta_row,
            fg_color=_UI_SURFACE,
            corner_radius=10,
            border_width=1,
            border_color=_UI_BORDER,
        )
        code_band.pack(side="left")
        code_inner = ctk.CTkFrame(code_band, fg_color="transparent")
        code_inner.pack(padx=12, pady=8)
        ctk.CTkLabel(
            code_inner,
            text="RD Code",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=_UI_MUTED,
        ).pack(side="left", padx=(0, 8))
        self.code_var = tk.StringVar()
        self.code_combo = ctk.CTkComboBox(
            code_inner,
            variable=self.code_var,
            values=[],
            command=self._on_code_selected,
            width=160,
            height=34,
            corner_radius=8,
            border_color=_UI_BORDER,
            fg_color=_UI_SURFACE,
            button_color=_UI_ACCENT,
            button_hover_color=_UI_ACCENT_DARK,
            dropdown_fg_color=_UI_SURFACE,
            font=ctk.CTkFont(size=12, weight="bold"),
        )
        self.code_combo.pack(side="left")

        self._rent_tree_frame = ctk.CTkFrame(
            rent_body,
            fg_color=_UI_SURFACE,
            corner_radius=12,
            border_width=1,
            border_color=_UI_BORDER,
        )
        self._rent_tree_frame.pack(fill="both", expand=True)
        rent_body.grid_rowconfigure(1, weight=1)

        tree_host = ctk.CTkFrame(self._rent_tree_frame, fg_color="transparent")
        tree_host.pack(fill="both", expand=True, padx=2, pady=2)
        tree_host.grid_rowconfigure(0, weight=1)
        tree_host.grid_columnconfigure(0, weight=1)

        self.rent_tree = ttk.Treeview(
            tree_host, show="headings", selectmode="browse", style=_RENT_TREE_STYLE
        )
        rent_vsb = ttk.Scrollbar(tree_host, orient="vertical", command=self.rent_tree.yview)
        rent_hsb = ttk.Scrollbar(tree_host, orient="horizontal", command=self.rent_tree.xview)
        self.rent_tree.configure(yscrollcommand=rent_vsb.set, xscrollcommand=rent_hsb.set)
        self.rent_tree.grid(row=0, column=0, sticky="nsew")
        rent_vsb.grid(row=0, column=1, sticky="ns")
        rent_hsb.grid(row=1, column=0, sticky="ew")
        self.rent_tree.tag_configure("odd", background=_UI_SURFACE)
        self.rent_tree.tag_configure("even", background=_UI_ROW_ALT)

        self._rent_empty = ctk.CTkFrame(self._rent_tree_frame, fg_color=_UI_SURFACE, corner_radius=10)
        rent_empty_inner = ctk.CTkFrame(self._rent_empty, fg_color="transparent")
        rent_empty_inner.place(relx=0.5, rely=0.45, anchor="center")
        ctk.CTkLabel(
            rent_empty_inner,
            image=self._toolbar_ctk_icon("chart", primary=False),
            text="",
        ).pack()
        ctk.CTkLabel(
            rent_empty_inner,
            text="No income limits loaded",
            font=ctk.CTkFont(size=17, weight="bold"),
            text_color="#0F172A",
        ).pack(pady=(10, 4))
        ctk.CTkLabel(
            rent_empty_inner,
            text="Run Populate Template to load 2020–2026 limits,\nthen pick an RD code to preview rows here.",
            font=ctk.CTkFont(size=12),
            text_color=_UI_MUTED,
            justify="center",
        ).pack()
        self._rent_empty.place(relx=0, rely=0, relwidth=1, relheight=1)

        self._rent_tree_columns: tuple[str, ...] = ()
        self._update_rent_stats()

        self._toolbar_buttons = self._page1_buttons

        status_bar = ctk.CTkFrame(
            self,
            fg_color=_UI_SURFACE,
            corner_radius=12,
            border_width=1,
            border_color=_UI_BORDER,
        )
        status_bar.pack(fill="x", padx=24, pady=(6, 14))
        status_bar.configure(height=44)
        status_bar.pack_propagate(False)
        status_left = ctk.CTkFrame(status_bar, fg_color="transparent")
        status_left.pack(side="left", fill="x", expand=True, padx=14, pady=8)
        self._ready_dot = ctk.CTkFrame(
            status_left, width=10, height=10, corner_radius=5, fg_color=_UI_SUCCESS
        )
        self._ready_dot.pack(side="left", padx=(0, 10))
        self._ready_dot.pack_propagate(False)
        self.status = ctk.CTkLabel(
            status_left,
            text="Ready  |  System is ready for your next action.",
            anchor="w",
            text_color=_UI_MUTED,
            font=ctk.CTkFont(size=12),
        )
        self.status.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(
            status_bar,
            text=APP_CREDIT,
            anchor="e",
            text_color=_UI_MUTED,
            font=ctk.CTkFont(size=11),
        ).pack(side="right", padx=16, pady=8)
        self._progress = ctk.CTkProgressBar(
            status_bar,
            mode="indeterminate",
            width=96,
            height=8,
            corner_radius=4,
            progress_color=_UI_ACCENT,
            fg_color=_UI_ACCENT_LIGHT,
        )

    @staticmethod
    def _row_search_blob(row: BuildingRow) -> str:
        return " ".join(
            [
                row.address or "",
                row.city or "",
                row.state or "",
                row.zip or "",
                row.county or "",
                row.county_town or "",
                row.hud_area or "",
                row.voyager_hud or "",
                row.home_code or "",
            ]
        ).casefold()

    def _ordered_rows_for_display(self) -> list[BuildingRow]:
        rows = list(self.rows)
        if self._sort_column:
            col = self._sort_column
            rows.sort(
                key=lambda r: (getattr(r, col) or "").strip().casefold(),
                reverse=self._sort_reverse,
            )
        q = self._search_var.get().strip().casefold()
        if not q:
            return rows
        return [r for r in rows if q in self._row_search_blob(r)]

    def _on_building_column_sort(self, col: str) -> None:
        self._building_grid.pull_edits()
        if self._sort_column == col:
            self._sort_reverse = not self._sort_reverse
        else:
            self._sort_column = col
            self._sort_reverse = False
        self._refresh_tree(pull_first=False)

    def _update_building_empty_state(self) -> None:
        if not hasattr(self, "_empty_overlay"):
            return
        q = self._search_var.get().strip()
        display = self._ordered_rows_for_display()
        has_data = any(r.has_address() for r in display)
        if has_data:
            self._empty_overlay.place_forget()
            return
        self._empty_overlay.place(relx=0, rely=0, relwidth=1, relheight=1)
        if self.rows and q:
            self._empty_title.configure(text="No Matching Records")
            self._empty_hint.configure(
                text="Try a different search term or clear the search filter."
            )
        else:
            self._empty_title.configure(text="No Records Found")
            self._empty_hint.configure(
                text="Use the buttons above to fetch data or map Voyager filters\n"
                "to view the building and county list."
            )

    def _set_status(self, text: str) -> None:
        if text.endswith(" complete") or text == "Ready":
            self._ready_dot.configure(fg_color=_UI_SUCCESS)
            if text == "Ready":
                self.status.configure(text="Ready  |  System is ready for your next action.")
                return
        elif text.endswith("…") or text.endswith(" failed"):
            self._ready_dot.configure(fg_color="#F59E0B")
        self.status.configure(text=text)

    def _show_busy_progress(self) -> None:
        self._progress.pack(side="right", padx=(0, 12), pady=8)
        self._progress.start()

    def _hide_busy_progress(self) -> None:
        self._progress.stop()
        self._progress.pack_forget()

    def _preload_masters_async(self) -> None:
        def work() -> None:
            try:
                self._filter.ensure_loaded()
                self._master.ensure_loaded(refresh=sharepoint_force_refresh())
            except (OSError, PermissionError, RuntimeError, ValueError):
                pass

        threading.Thread(target=work, daemon=True).start()

    def _animate_toolbar_entrance(self) -> None:
        for i, wrap in enumerate(self._toolbar_buttons):
            delay = 55 * i
            card = self._action_card(wrap)

            def _entrance(c: ctk.CTkFrame = card, w: ctk.CTkFrame = wrap) -> None:
                primary = bool(getattr(c, "_action_primary", False))
                end_fg = str(getattr(c, "_action_fg", _UI_SURFACE))
                end_border = str(getattr(c, "_action_border", "#D1D5DB"))
                start_fg = "#4FA3E8" if primary else "#F0F9FF"
                try:
                    c.configure(fg_color=start_fg)
                    if not primary:
                        c.configure(border_color=_UI_ACCENT)
                except tk.TclError:
                    return
                try:
                    w.pack_configure(pady=(6, 0))
                except tk.TclError:
                    pass

                def _finish_lift() -> None:
                    try:
                        w.pack_configure(pady=(0, 0))
                    except tk.TclError:
                        pass

                self._animate_color_prop(c, "fg_color", end_fg, steps=6, ms=36)
                if not primary:
                    self._animate_color_prop(
                        c, "border_color", end_border, steps=6, ms=36, on_done=_finish_lift
                    )
                else:
                    self.after(220, _finish_lift)

            self.after(delay, _entrance)

    def _pull_from_grid(self) -> None:
        self._building_grid.pull_edits()

    def _run_async(self, label: str, work, on_done) -> None:
        if self._busy:
            messagebox.showwarning("Busy", "Please wait for the current task to finish.")
            return
        self._busy = True
        self._set_status(f"{label}…")
        self._show_busy_progress()

        def runner():
            try:
                result = work()
                self.after(0, lambda r=result: self._async_done(label, on_done, r, None))
            except Exception as exc:
                self.after(0, lambda err=exc: self._async_done(label, on_done, None, err))

        threading.Thread(target=runner, daemon=True).start()

    def _async_done(self, label, on_done, result, error) -> None:
        self._busy = False
        self._hide_busy_progress()
        if error:
            self._set_status(f"{label} failed")
            messagebox.showerror(label, str(error))
        else:
            on_done(result)
            self._set_status(f"{label} complete")

    def _refresh_tree(self, *, pull_first: bool = True) -> None:
        if pull_first:
            self._building_grid.pull_edits()
        display = self._ordered_rows_for_display()
        self._building_grid.set_sort_state(self._sort_column, self._sort_reverse)
        self._building_grid.refresh_values(display)
        self._update_building_empty_state()

    def _sync_rows_from_filter_before_populate(self) -> list[str]:
        """Re-map filter / RD codes from edited county, town, or HUD fields."""
        issues: list[str] = []
        try:
            self._filter.ensure_loaded()
        except (PermissionError, FileNotFoundError) as exc:
            return [str(exc)]

        for i, row in enumerate(self.rows, start=1):
            if not row.has_address():
                continue
            if not (row.voyager_hud or "").strip() or row.voyager_hud == "NOT FOUND":
                town_hit = self._filter.resolve_from_city(row.state, row.city)
                if not town_hit and (row.county_town or "").strip():
                    town_hit = self._filter.resolve_from_county_town(
                        row.state, row.county_town
                    )
                if town_hit:
                    row.county_town = town_hit.county_town
                    if town_hit.county_name:
                        row.county = town_hit.county_name
                    row.hud_area = town_hit.hud_area_name
                    row.voyager_hud = town_hit.voyager_hud

            res = self._filter.map_row(
                row.state, row.county, row.county_town, row.hud_area
            )
            if res.ok:
                row.voyager_hud = res.voyager_hud
                if res.hud_area_name:
                    row.hud_area = res.hud_area_name
            elif not (row.voyager_hud or "").strip() or row.voyager_hud == "NOT FOUND":
                if (row.county or "").strip() or (row.county_town or "").strip():
                    issues.append(
                        f"Row {i}: no filter match for county/town (check County Name or County Town)"
                    )

        assign_home_codes(self.rows)
        return issues

    def _on_import(self) -> None:
        folder = filedialog.askdirectory(title="Select folder with compliance workbooks")
        if not folder:
            return

        def work():
            return import_building_folder(Path(folder))

        def done(summary):
            self.rows = summary.rows
            self.rent_by_code = {}
            self._refresh_tree(pull_first=False)
            if not summary.rows:
                messagebox.showwarning(
                    "Import",
                    "No building rows were found.\n\n"
                    "Expected compliance workbook(s) with a \"Building Info\" sheet "
                    "(Building Address, City, State, ZIP).",
                )
            else:
                msg = (
                    f"Files processed: {summary.files_processed}\n"
                    f"Imported {len(summary.rows)} building row(s)."
                )
                if summary.file_row_counts:
                    msg += "\n\nPer file:"
                    for name, n in summary.file_row_counts.items():
                        msg += f"\n  • {name}: {n}"
                if summary.skipped_dupes:
                    msg += (
                        f"\n\nSkipped {summary.skipped_dupes} duplicate address(es) "
                        "across files (same as Excel macro)."
                    )
                if summary.errors:
                    msg += "\n\nCould not read:\n" + "\n".join(summary.errors[:8])
                messagebox.showinfo("Import", msg)

        self._run_async("Import buildings", work, done)

    def _on_fetch_county(self) -> None:
        if not self.rows:
            messagebox.showinfo("Fetch", "Import or add buildings first.")
            return
        self._pull_from_grid()

        def work():
            updated = 0
            town_filter_hits = 0
            self._filter.ensure_loaded()
            for row in self.rows:
                if not row.has_address():
                    continue
                county, hud = self._lookup.lookup_row(row.address, row.city, row.state, row.zip)
                if county:
                    row.county = county
                if hud:
                    row.hud_area = hud
                town_hit = self._filter.resolve_from_city(row.state, row.city)
                if not town_hit and (row.county_town or "").strip():
                    town_hit = self._filter.resolve_from_county_town(
                        row.state, row.county_town
                    )
                if town_hit:
                    row.county_town = town_hit.county_town
                    if town_hit.county_name and not (row.county or "").strip():
                        row.county = town_hit.county_name
                    town_filter_hits += 1
                updated += 1
            return updated, self._lookup.unique_lookup_count, town_filter_hits

        def done(result: tuple[int, int, int]):
            count, unique_lookups, town_filter_hits = result
            if not self._apply_voyager_and_codes():
                return
            self._refresh_tree(pull_first=False)
            missing_hud = sum(1 for r in self.rows if r.has_address() and not (r.hud_area or "").strip())
            msg = f"Updated {count} row(s) from Census / HUD."
            if unique_lookups < count:
                msg += f"\n\nUsed {unique_lookups} web lookup(s); identical buildings reused cached results."
            if town_filter_hits:
                msg += (
                    f"\n\n{town_filter_hits} row(s) matched Filter by city -> County Town."
                )
            if missing_hud:
                msg += f"\n\n{missing_hud} row(s) still missing HUD Area Name (check network or address)."
            if self._filter.source_label:
                msg += f"\n\nFilter source: {self._filter.source_label}"
            messagebox.showinfo("Fetch County / HUD", msg)

        self._run_async("County / HUD lookup", work, done)

    def _apply_voyager_and_codes(self) -> bool:
        try:
            for row in self.rows:
                if not row.county and not row.county_town:
                    continue
                prior_voy = (row.voyager_hud or "").strip()
                res = self._filter.map_row(
                    row.state, row.county, row.county_town, row.hud_area
                )
                if res.ok:
                    row.voyager_hud = res.voyager_hud
                    if res.hud_area_name:
                        row.hud_area = res.hud_area_name
                    canon = self._filter.canonical_filter_labels(
                        row.state, row.county, row.county_town, row.hud_area
                    )
                    if canon:
                        row.county, row.county_town = canon[0], canon[1] or row.county_town
                elif not prior_voy or prior_voy == "NOT FOUND":
                    row.voyager_hud = res.voyager_hud
                    if res.hud_area_name and not (row.hud_area or "").strip():
                        row.hud_area = res.hud_area_name
            assign_home_codes(self.rows)
            return True
        except (PermissionError, FileNotFoundError) as exc:
            messagebox.showerror("Filter / master workbook", str(exc))
            return False

    def _on_map_voyager(self) -> None:
        if not self.rows:
            messagebox.showinfo("Map", "No rows to map.")
            return
        self._pull_from_grid()
        try:
            self._filter.ensure_loaded()
        except (PermissionError, FileNotFoundError) as exc:
            messagebox.showerror("Filter workbook", str(exc))
            return
        issues: list[str] = []
        for i, row in enumerate(self.rows, start=1):
            if not row.county and not row.county_town:
                continue
            res = self._filter.map_row(
                row.state, row.county, row.county_town, row.hud_area
            )
            row.voyager_hud = res.voyager_hud
            if res.hud_area_name and not (row.hud_area or "").strip():
                row.hud_area = res.hud_area_name
            if res.ok:
                canon = self._filter.canonical_filter_labels(
                    row.state, row.county, row.county_town, row.hud_area
                )
                if canon:
                    row.county, row.county_town = canon[0], canon[1] or row.county_town
            if res.message and not res.ok:
                issues.append(f"Row {i}: {res.message}")
        assign_home_codes(self.rows)
        self._refresh_tree(pull_first=False)
        if issues:
            messagebox.showwarning(
                "Map Voyager",
                "Some rows could not be mapped. Enter County Town where needed.\n\n"
                + "\n".join(issues[:12])
                + ("\n…" if len(issues) > 12 else ""),
            )
        else:
            messagebox.showinfo("Map Voyager", "Voyager HUD names and RD codes updated.")

    def _on_populate(self) -> None:
        if not self.rows:
            messagebox.showinfo("Populate", "No building rows.")
            return
        self._pull_from_grid()

        def work():
            map_issues = self._sync_rows_from_filter_before_populate()
            refresh = sharepoint_force_refresh()
            self._master.ensure_loaded(refresh=refresh)
            data, skipped = self._master.populate_for_rows(self.rows)
            return data, skipped, map_issues

        def done(result):
            data, skipped, map_issues = result
            self.rent_by_code = data
            self._refresh_tree(pull_first=False)
            codes = sorted(data.keys())
            self.code_combo.configure(values=codes)
            if codes:
                self.code_var.set(codes[0])
                self._show_rent_table(codes[0])
                self.after(100, lambda: self._select_page(1, animate=True))
            else:
                self._clear_rent_table()
            msg = (
                f"Loaded income data for {len(codes)} RD code(s) "
                f"({INCOME_YEAR_FIRST}–{INCOME_YEAR_LAST} from master)."
            )
            if self._master.source_label:
                msg += f"\n\nIncome master: {self._master.source_label}"
            if codes:
                sample = self.rent_by_code.get(codes[0])
                if sample is not None and "Year" in sample.columns:
                    yrs = sorted(
                        int(y)
                        for y in pd.to_numeric(sample["Year"], errors="coerce").dropna().unique()
                    )
                    msg += f"\nYears in preview ({codes[0]}): {', '.join(str(y) for y in yrs)}"
            if map_issues:
                msg += "\n\nMapping notes:\n" + "\n".join(map_issues[:10])
            if skipped:
                msg += "\n\nSkipped:\n" + "\n".join(skipped[:15])
            messagebox.showinfo("Populate Template", msg)

        self._run_async("Populate from master", work, done)

    def _on_code_selected(self, _value=None) -> None:
        code = self.code_var.get()
        if code:
            self._show_rent_table(code)

    @staticmethod
    def _format_rent_cell(value) -> str:
        if value is None or (isinstance(value, float) and pd.isna(value)):
            return ""
        if isinstance(value, pd.Timestamp):
            return value.strftime("%m/%d/%Y")
        if isinstance(value, float):
            if value == int(value):
                return str(int(value))
            return f"{value:.2f}".rstrip("0").rstrip(".")
        return str(value)

    def _clear_rent_table(self) -> None:
        for item in self.rent_tree.get_children():
            self.rent_tree.delete(item)
        self._rent_tree_columns = ()
        self._update_rent_stats(0)
        self._update_voyager_codes_display("")

    def _rent_tree_measure_fonts(self) -> tuple[tkfont.Font, tkfont.Font]:
        style = ttk.Style(self)
        try:
            hspec = style.lookup(f"{_RENT_TREE_STYLE}.Heading", "font")
            heading_font = (
                tkfont.nametofont(hspec)
                if hspec
                else tkfont.Font(family="Arial", size=12, weight="bold")
            )
        except tk.TclError:
            heading_font = tkfont.Font(family="Arial", size=12, weight="bold")
        try:
            cspec = style.lookup(_RENT_TREE_STYLE, "font")
            cell_font = (
                tkfont.nametofont(cspec)
                if cspec
                else tkfont.Font(family="Arial", size=11)
            )
        except tk.TclError:
            cell_font = tkfont.Font(family="Arial", size=11)
        return heading_font, cell_font

    def _autofit_rent_tree_columns(
        self,
        cols: list[str],
        row_values: list[tuple[str, ...]],
    ) -> None:
        heading_font, cell_font = self._rent_tree_measure_fonts()
        widths = content_column_widths(
            cols,
            row_values,
            header_font=heading_font,
            body_font=cell_font,
        )
        for col, width in zip(cols, widths):
            self.rent_tree.column(
                col,
                width=width,
                minwidth=width,
                anchor="w",
                stretch=False,
            )

    def _show_rent_table(self, code: str) -> None:
        df = self.rent_by_code.get(code)
        self._clear_rent_table()
        if df is None or df.empty:
            self._update_rent_stats(0)
            self._update_voyager_codes_display(code)
            return

        self._rent_empty.place_forget()
        cols = [str(c) for c in df.columns if str(c) not in RENT_TABLE_HIDE_COLUMNS]
        self._rent_tree_columns = tuple(cols)
        self.rent_tree["columns"] = cols
        for col in cols:
            self.rent_tree.heading(col, text=col, anchor="w")
            self.rent_tree.column(
                col,
                width=44,
                minwidth=44,
                anchor="w",
                stretch=False,
            )

        row_values: list[tuple[str, ...]] = []
        for idx, (_, row) in enumerate(df.iterrows()):
            values = tuple(self._format_rent_cell(row[c]) for c in cols)
            row_values.append(values)
            tag = "even" if idx % 2 else "odd"
            self.rent_tree.insert("", "end", values=values, tags=(tag,))

        self._autofit_rent_tree_columns(cols, row_values)
        self.rent_tree.update_idletasks()
        self._update_rent_stats(len(row_values))
        self._update_voyager_codes_display(code)
        self._animate_rent_table_flash()

    def _on_generate(self) -> None:
        if not self.rent_by_code:
            messagebox.showwarning("Generate", "Run Populate Template first.")
            return
        self._pull_from_grid()
        path = filedialog.asksaveasfilename(
            title="Save SQL package",
            defaultextension=".pkg",
            initialfile=DEFAULT_PKG_NAME,
            filetypes=[("SQL Package", "*.pkg"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            _, skip = generate_package(self.rows, self.rent_by_code, Path(path))
        except Exception as e:
            messagebox.showerror("Generate Package", str(e))
            return
        msg = f"Package saved:\n{path}"
        msg += (
            "\n\nVoyager SCODEs use {root}50 and {root}80 (first 6 chars of each RD code)."
        )
        if self.rent_by_code:
            sample = next(iter(self.rent_by_code.keys()), "")
            if sample:
                msg += (
                    f"\nExample: {sample} → "
                    f"{voyager_scode_for_band(sample, 50)} / {voyager_scode_for_band(sample, 80)}"
                )
        if skip:
            msg += "\n\nSkipped sections:\n" + "\n".join(skip[:20])
        messagebox.showinfo("Generate Package", msg)

    def _on_clear(self) -> None:
        if self.rows and not messagebox.askyesno("Clear", "Clear all building rows and income data?"):
            return
        self.rows = []
        self.rent_by_code = {}
        self._refresh_tree(pull_first=False)
        self._clear_rent_table()
        self.code_combo.configure(values=[])
        self.code_var.set("")
        self._update_rent_stats(0)
        self._update_voyager_codes_display("")


def run_app() -> None:
    app = MainApp()
    app.mainloop()
