from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont
from collections.abc import Callable

import customtkinter as ctk

from .grid_autofit import auto_fit_columns
from .home_codes import DUPLICATE_RENT_LIMIT, BuildingRow
from .utils import state_to_code

_UI_ACCENT = "#0078D4"
_UI_ACCENT_DARK = "#006CBE"
_UI_BORDER = "#DDE3EA"
_UI_INPUT_BORDER = "#D1D5DB"
_UI_SURFACE = "#FFFFFF"
_UI_HEADER_TEXT = "#0078D4"
_UI_HEADER_BG = "#E8F4FC"
_UI_HEADER_HOVER = "#D6EBFA"
_UI_DUP_ROW = "#FFF8E1"
_UI_DUP_BORDER = "#FCD34D"
_UI_FOCUS = "#0078D4"
_UI_TEXT = "#1E293B"
_SCROLL_TRACK = "#EFF2F5"
_SCROLL_THUMB = "#C5CED8"
_SCROLL_THUMB_HOVER = "#9FB0C0"
_SCROLL_WIDTH = 11
_CELL_PADX = 8
_CELL_PADY = 7
_HEADER_PADY = (4, 10)
_TABLE_RIGHT_MARGIN = 16
_ENTRY_CHROME_PAD = 14
_HOME_CODE_PAD = 30
_DEFAULT_COL_PAD = 28


class BuildingGrid(ctk.CTkFrame):
    """
    One grid for header (row 0) and body (row 1+), like a single HTML table + colgroup.
    """

    def __init__(
        self,
        master,
        columns: tuple[str, ...],
        column_labels: dict[str, str],
        on_row_edited: Callable[[int, str, str], None] | None = None,
        on_header_click: Callable[[str], None] | None = None,
        **kwargs,
    ) -> None:
        super().__init__(master, fg_color="transparent", **kwargs)
        if len(columns) != 9:
            raise ValueError("Building grid requires exactly 9 columns")

        self._font_header = ctk.CTkFont(family="Segoe UI", size=13, weight="bold")
        self._font_body = ctk.CTkFont(family="Segoe UI", size=13, weight="normal")

        self._columns = columns
        self._labels = column_labels
        self._on_row_edited = on_row_edited
        self._on_header_click = on_header_click
        self._sort_column: str | None = None
        self._sort_reverse = False
        self._rows: list[BuildingRow] = []
        self._cell_vars: list[dict[str, tk.StringVar]] = []
        self._entries: list[list[ctk.CTkEntry]] = []
        self._col_widths: list[int] = []
        self._reset_hscroll = True
        self._layout_pending = False

        shell = ctk.CTkFrame(
            self,
            fg_color=_UI_SURFACE,
            corner_radius=0,
            border_width=0,
        )
        shell.pack(fill="both", expand=True, padx=0, pady=0)
        shell.grid_rowconfigure(0, weight=1)
        shell.grid_columnconfigure(0, weight=1)

        self._canvas = tk.Canvas(shell, highlightthickness=0, bg=_UI_SURFACE)
        scroll_kw = dict(
            fg_color=_SCROLL_TRACK,
            button_color=_SCROLL_THUMB,
            button_hover_color=_SCROLL_THUMB_HOVER,
            corner_radius=6,
        )
        self._vsb = ctk.CTkScrollbar(
            shell,
            orientation="vertical",
            command=self._canvas.yview,
            width=_SCROLL_WIDTH,
            **scroll_kw,
        )
        self._hbar = ctk.CTkScrollbar(
            shell,
            orientation="horizontal",
            command=self._canvas.xview,
            height=_SCROLL_WIDTH,
            **scroll_kw,
        )
        self._canvas.grid(row=0, column=0, sticky="nsew")
        self._vsb.grid(row=0, column=1, sticky="ns")
        self._hbar.grid(row=1, column=0, sticky="ew")

        self._canvas.configure(yscrollcommand=self._vsb.set, xscrollcommand=self._hbar.set)

        self._table = ctk.CTkFrame(self._canvas, fg_color=_UI_SURFACE, corner_radius=0)
        self._canvas_window = self._canvas.create_window(0, 0, window=self._table, anchor="nw")

        self._header_buttons: list[ctk.CTkButton] = []
        for col_index, col in enumerate(self._columns):
            title = self._labels.get(col, col)
            btn = ctk.CTkButton(
                self._table,
                text=f"{title}  ⇅",
                font=self._font_header,
                text_color=_UI_HEADER_TEXT,
                fg_color=_UI_HEADER_BG,
                hover_color=_UI_HEADER_HOVER,
                anchor="w",
                height=36,
                corner_radius=8,
                border_width=0,
                command=lambda c=col: self._on_header_clicked(c),
            )
            btn.grid(
                row=0,
                column=col_index,
                sticky="ew",
                padx=_CELL_PADX,
                pady=_HEADER_PADY,
            )
            self._header_buttons.append(btn)

        self._table.bind("<Configure>", self._on_table_configure, add="+")
        self._canvas.bind("<Configure>", self._on_canvas_configure, add="+")
        self._canvas.bind("<Enter>", self._bind_wheel, add="+")
        self._canvas.bind("<Leave>", self._unbind_wheel, add="+")
        self.after(100, self._schedule_layout)

    def _column_span(self, content_width: int) -> int:
        return content_width + 2 * _CELL_PADX

    def _header_label_text(self, col: str) -> str:
        title = self._labels.get(col, col)
        if col == self._sort_column:
            arrow = " ▼" if self._sort_reverse else " ▲"
            return f"{title}{arrow}"
        return f"{title}  ⇅"

    def set_sort_state(self, column: str | None, reverse: bool) -> None:
        self._sort_column = column
        self._sort_reverse = reverse
        for col_index, col in enumerate(self._columns):
            self._header_buttons[col_index].configure(text=self._header_label_text(col))

    def _on_header_clicked(self, col: str) -> None:
        if self._on_header_click:
            self._on_header_click(col)

    def pull_edits(self) -> None:
        if self._rows:
            self.pull_into_rows(self._rows)

    def _measure_fonts_from_widgets(self) -> tuple[tkfont.Font, tkfont.Font]:
        try:
            lbl = self._header_buttons[0]._text_label
            header_font = tkfont.Font(font=lbl.cget("font"))
        except (AttributeError, IndexError, tk.TclError):
            header_font = tkfont.Font(family="Arial", size=14, weight="bold")
        try:
            entry = self._entries[0][0]._entry
            body_font = tkfont.Font(font=entry.cget("font"))
        except (AttributeError, IndexError, tk.TclError):
            body_font = tkfont.Font(family="Arial", size=11, weight="normal")
        return header_font, body_font

    def _column_horizontal_pads(self) -> list[int]:
        pads = [_DEFAULT_COL_PAD + _ENTRY_CHROME_PAD] * len(self._columns)
        if "home_code" in self._columns:
            pads[self._columns.index("home_code")] = _HOME_CODE_PAD + _ENTRY_CHROME_PAD
        return pads

    def _apply_colgroup(self, widths: list[int]) -> None:
        self._col_widths = widths
        for col_index, w in enumerate(widths):
            span = self._column_span(w)
            self._table.grid_columnconfigure(col_index, minsize=span, weight=0)
        self._apply_widget_column_widths()

    def _apply_widget_column_widths(self) -> None:
        """CTkEntry defaults to ~140px and clips long values unless width is set."""
        for col_index, hdr in enumerate(self._header_buttons):
            if col_index < len(self._col_widths):
                span = self._column_span(self._col_widths[col_index])
                hdr.configure(width=max(span, 44))
        for row_entries in self._entries:
            for col_index, entry in enumerate(row_entries):
                if col_index < len(self._col_widths):
                    span = self._column_span(self._col_widths[col_index])
                    entry.configure(width=max(span, 44))
                    try:
                        entry._entry.xview_moveto(0)
                    except AttributeError:
                        pass

    def _autofit_from_content(self) -> None:
        headers = [self._labels.get(col, col) for col in self._columns]
        rows: list[tuple[str, ...]] = [
            tuple(getattr(row, col) or "" for col in self._columns)
            for row in self._rows
        ]
        header_font, body_font = self._measure_fonts_from_widgets()
        # Fonts read from CTk widgets already include DPI scaling; only scale fallbacks.
        measure_scale = (
            1.0
            if self._entries
            else float(ctk.ScalingTracker.get_widget_scaling(self))
        )
        widths = auto_fit_columns(
            headers,
            rows,
            header_font=header_font,
            body_font=body_font,
            horizontal_pad=self._column_horizontal_pads(),
            measure_scale=measure_scale,
        )
        self._apply_colgroup(widths)
        self._request_canvas_geometry_refresh()

    def _schedule_layout(self) -> None:
        self._autofit_from_content()

    def _request_canvas_geometry_refresh(self) -> None:
        if self._layout_pending:
            return
        self._layout_pending = True
        self.after_idle(self._refresh_canvas_geometry)

    def _on_canvas_configure(self, _event=None) -> None:
        self._request_canvas_geometry_refresh()

    def _on_table_configure(self, _event=None) -> None:
        self._request_canvas_geometry_refresh()

    def _refresh_canvas_geometry(self) -> None:
        self._layout_pending = False
        view_w = max(self._canvas.winfo_width(), 1)
        view_h = max(self._canvas.winfo_height(), 1)

        self._canvas.coords(self._canvas_window, 0, 0)
        self._table.update_idletasks()

        table_w = max(self._table.winfo_reqwidth(), 1)
        table_h = max(self._table.winfo_reqheight(), 1)
        # Never shrink the inner table below its natural width (fixes clipped columns).
        inner_w = max(table_w, view_w)

        self._canvas.itemconfigure(self._canvas_window, width=inner_w, height=view_h)
        self._table.update_idletasks()
        self._canvas.update_idletasks()

        bbox = self._canvas.bbox("all")
        if bbox:
            _x1, y1, x2, y2 = bbox
            scroll_w = max(x2, table_w) + _TABLE_RIGHT_MARGIN
            scroll_h = max(y2, table_h)
        else:
            scroll_w = table_w + _TABLE_RIGHT_MARGIN
            scroll_h = max(table_h, view_h)

        self._canvas.configure(scrollregion=(0, 0, scroll_w, scroll_h))

        need_h = scroll_w > view_w
        if need_h:
            self._hbar.grid(row=1, column=0, sticky="ew")
        else:
            self._hbar.grid_remove()

        if self._reset_hscroll:
            self._canvas.xview_moveto(0)
            self._reset_hscroll = False

    def _bind_wheel(self, _event=None) -> None:
        self._canvas.bind("<MouseWheel>", self._on_mousewheel, add="+")

    def _unbind_wheel(self, _event=None) -> None:
        self._canvas.unbind("<MouseWheel>")

    def _on_mousewheel(self, event) -> None:
        if event.state & 0x0001:
            self._canvas.xview_scroll(int(-event.delta / 120), "units")
        else:
            self._canvas.yview_scroll(int(-event.delta / 120), "units")

    def _clear_body(self) -> None:
        for row_entries in self._entries:
            for entry in row_entries:
                entry.destroy()
        self._cell_vars.clear()
        self._entries.clear()

    def set_data(self, rows: list[BuildingRow]) -> None:
        self._rows = rows
        self._reset_hscroll = True
        self._clear_body()
        for row_index, row in enumerate(rows):
            self._add_row(row_index, row)
        self.after_idle(self._schedule_layout)

    def refresh_values(self, rows: list[BuildingRow]) -> None:
        self._rows = rows
        self._reset_hscroll = True
        if len(self._entries) != len(rows):
            self.set_data(rows)
            return
        for i, row in enumerate(rows):
            for col in self._columns:
                self._cell_vars[i][col].set(getattr(row, col) or "")
            self._style_row(i, row)
        self.after_idle(self._schedule_layout)

    def pull_into_rows(self, rows: list[BuildingRow]) -> None:
        for i, row in enumerate(rows):
            if i >= len(self._cell_vars):
                break
            for col in self._columns:
                self._apply_value(row, col, self._cell_vars[i][col].get())

    def _apply_value(self, row: BuildingRow, col: str, value: str) -> None:
        v = (value or "").strip()
        if col == "state":
            row.state = state_to_code(v) if v else ""
        else:
            setattr(row, col, v)
        if col in ("county", "county_town", "hud_area", "voyager_hud", "state", "city"):
            row.home_code = ""

    def _entry_colors(self, row: BuildingRow) -> tuple[str, str]:
        if (row.home_code or "").upper() == DUPLICATE_RENT_LIMIT:
            return _UI_DUP_ROW, _UI_DUP_BORDER
        return _UI_SURFACE, _UI_INPUT_BORDER

    def _add_row(self, row_index: int, row: BuildingRow) -> None:
        fill, border = self._entry_colors(row)
        grid_row = row_index + 1

        vars_map: dict[str, tk.StringVar] = {}
        row_entries: list[ctk.CTkEntry] = []

        for col_index, col in enumerate(self._columns):
            var = tk.StringVar(value=getattr(row, col) or "")
            entry = ctk.CTkEntry(
                self._table,
                textvariable=var,
                height=36,
                corner_radius=8,
                border_width=1,
                border_color=border,
                fg_color=fill,
                text_color=_UI_TEXT,
                font=self._font_body,
                justify="left",
            )
            entry.grid(
                row=grid_row,
                column=col_index,
                sticky="ew",
                padx=_CELL_PADX,
                pady=_CELL_PADY,
            )
            try:
                entry._entry.configure(justify="left", font=("Segoe UI", 13))
            except AttributeError:
                pass

            def _focus_in(_e, ent=entry) -> None:
                ent.configure(border_color=_UI_FOCUS, border_width=2, fg_color=_UI_SURFACE)

            def _focus_out(
                _e,
                ent=entry,
                ri=row_index,
                c=col,
                v=var,
            ) -> None:
                if ri < len(self._rows):
                    self._apply_value(self._rows[ri], c, v.get())
                    if self._on_row_edited:
                        self._on_row_edited(ri, c, v.get())
                    fill_c, border_c = self._entry_colors(self._rows[ri])
                else:
                    fill_c, border_c = _UI_SURFACE, _UI_INPUT_BORDER
                ent.configure(border_color=border_c, border_width=1, fg_color=fill_c)

            entry.bind("<FocusIn>", _focus_in)
            entry.bind("<FocusOut>", _focus_out)
            entry.bind("<Return>", lambda _e, w=entry: w.tk_focusNext().focus())
            vars_map[col] = var
            row_entries.append(entry)

        self._cell_vars.append(vars_map)
        self._entries.append(row_entries)

    def _style_row(self, row_index: int, row: BuildingRow) -> None:
        if row_index >= len(self._entries):
            return
        fill, border = self._entry_colors(row)
        for entry in self._entries[row_index]:
            entry.configure(fg_color=fill, border_color=border, border_width=1)
