from __future__ import annotations

from tkinter import font as tkfont


def measure_fonts(
    *,
    header_family: str = "Arial",
    header_size: int = 12,
    body_family: str = "Arial",
    body_size: int = 11,
) -> tuple[tkfont.Font, tkfont.Font]:
    header_font = tkfont.Font(family=header_family, size=header_size, weight="bold")
    body_font = tkfont.Font(family=body_family, size=body_size, weight="normal")
    return header_font, body_font


def auto_fit_columns(
    headers: list[str],
    rows: list[tuple[str, ...]] | list[list[str]],
    *,
    horizontal_pad: int | list[int] = 28,
    min_width: int = 44,
    header_font: tkfont.Font | None = None,
    body_font: tkfont.Font | None = None,
    measure_scale: float = 1.0,
) -> list[int]:
    """
    column_width = max(header text, longest cell in column) + padding.
    measure_scale applies CustomTkinter DPI/widget scaling to pixel measures.
    """
    if header_font is None or body_font is None:
        header_font, body_font = measure_fonts()

    if isinstance(horizontal_pad, int):
        pads = [horizontal_pad] * len(headers)
    else:
        pads = list(horizontal_pad)
        if len(pads) < len(headers):
            pads.extend([pads[-1] if pads else 28] * (len(headers) - len(pads)))

    scale = max(measure_scale, 1.0)
    widths: list[int] = []
    for col_index, header in enumerate(headers):
        pad = pads[col_index]
        width = int(header_font.measure(header) * scale) + pad
        for row in rows:
            if col_index >= len(row):
                continue
            text = row[col_index] or ""
            width = max(width, int(body_font.measure(text) * scale) + pad)
        widths.append(max(min_width, width))
    return widths


def content_column_widths(
    headers: list[str],
    rows: list[tuple[str, ...]] | list[list[str]],
    *,
    horizontal_pad: int = 28,
    min_width: int = 44,
    header_font: tkfont.Font | None = None,
    body_font: tkfont.Font | None = None,
    measure_scale: float = 1.0,
) -> list[int]:
    return auto_fit_columns(
        headers,
        rows,
        horizontal_pad=horizontal_pad,
        min_width=min_width,
        header_font=header_font,
        body_font=body_font,
        measure_scale=measure_scale,
    )
