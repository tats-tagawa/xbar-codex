"""Pure-Python PNG chart helpers for xbar `image=` payloads."""

from __future__ import annotations

import base64
import struct
import zlib
from typing import Iterable, Sequence

Color = tuple[int, int, int, int]

BG = (18, 22, 28, 255)
GRID = (42, 48, 58, 255)
FIVE_HOUR_COLOR = (16, 163, 127, 255)
WEEKLY_COLOR = (88, 166, 255, 255)
CACHED_COLOR = (140, 150, 165, 255)
OUTPUT_COLOR = (255, 179, 71, 255)
MUTED = (140, 150, 165, 255)
WHITE = (230, 235, 242, 255)
ACCENT = (255, 179, 71, 255)
# Glyphs are 5px tall. Chart labels are drawn 2px larger than that baseline.
CHART_FONT_PX = 7
GLYPH_HEIGHT = 5


def _png(width: int, height: int, rgba: bytes) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    raw = bytearray()
    stride = width * 4
    for y in range(height):
        raw.append(0)
        start = y * stride
        raw.extend(rgba[start : start + stride])

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        + chunk(b"IEND", b"")
    )


def _new_canvas(width: int, height: int, fill: Color = BG) -> bytearray:
    pixel = bytes(fill)
    return bytearray(pixel * (width * height))


def _set(px: bytearray, width: int, x: int, y: int, color: Color) -> None:
    if x < 0 or y < 0 or x >= width:
        return
    height = len(px) // (width * 4)
    if y >= height:
        return
    i = (y * width + x) * 4
    px[i : i + 4] = bytes(color)


def _fill_rect(
    px: bytearray,
    width: int,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    color: Color,
) -> None:
    for y in range(max(0, y0), y1):
        for x in range(max(0, x0), x1):
            _set(px, width, x, y, color)


def _hline(px: bytearray, width: int, y: int, x0: int, x1: int, color: Color) -> None:
    for x in range(x0, x1 + 1):
        _set(px, width, x, y, color)


_GLYPHS: dict[str, tuple[str, ...]] = {
    " ": ("000", "000", "000", "000", "000"),
    "-": ("000", "000", "111", "000", "000"),
    "%": ("101", "001", "010", "100", "101"),
    ".": ("000", "000", "000", "000", "010"),
    "/": ("001", "001", "010", "100", "100"),
    ":": ("000", "010", "000", "010", "000"),
    "0": ("111", "101", "101", "101", "111"),
    "1": ("010", "110", "010", "010", "111"),
    "2": ("111", "001", "111", "100", "111"),
    "3": ("111", "001", "111", "001", "111"),
    "4": ("101", "101", "111", "001", "001"),
    "5": ("111", "100", "111", "001", "111"),
    "6": ("111", "100", "111", "101", "111"),
    "7": ("111", "001", "010", "010", "010"),
    "8": ("111", "101", "111", "101", "111"),
    "9": ("111", "101", "111", "001", "111"),
    "A": ("010", "101", "111", "101", "101"),
    "B": ("110", "101", "110", "101", "110"),
    "C": ("011", "100", "100", "100", "011"),
    "D": ("110", "101", "101", "101", "110"),
    "E": ("111", "100", "110", "100", "111"),
    "F": ("111", "100", "110", "100", "100"),
    "G": ("011", "100", "101", "101", "011"),
    "H": ("101", "101", "111", "101", "101"),
    "I": ("111", "010", "010", "010", "111"),
    "K": ("101", "101", "110", "101", "101"),
    "L": ("100", "100", "100", "100", "111"),
    "M": ("101", "111", "111", "101", "101"),
    "N": ("101", "111", "111", "111", "101"),
    "O": ("010", "101", "101", "101", "010"),
    "P": ("110", "101", "110", "100", "100"),
    "R": ("110", "101", "110", "101", "101"),
    "S": ("011", "100", "010", "001", "110"),
    "T": ("111", "010", "010", "010", "010"),
    "U": ("101", "101", "101", "101", "111"),
    "V": ("101", "101", "101", "101", "010"),
    "W": ("101", "101", "111", "111", "101"),
    "Y": ("101", "101", "010", "010", "010"),
}


def _font_scale(scale: float | None = None) -> float:
    if scale is None:
        return CHART_FONT_PX / GLYPH_HEIGHT
    return float(scale)


def _text_width(text: str, scale: float | None = None) -> int:
    font_scale = _font_scale(scale)
    glyph_w = max(1, round(3 * font_scale))
    gap = max(1, round(font_scale))
    if not text:
        return 0
    return len(text) * (glyph_w + gap) - gap


def _draw_text(
    px: bytearray,
    width: int,
    x: int,
    y: int,
    text: str,
    color: Color = WHITE,
    scale: float | None = None,
) -> None:
    font_scale = _font_scale(scale)
    glyph_w = max(1, round(3 * font_scale))
    glyph_h = max(1, round(GLYPH_HEIGHT * font_scale))
    gap = max(1, round(font_scale))
    cursor = x
    for ch in text.upper():
        glyph = _GLYPHS.get(ch, _GLYPHS[" "])
        for oy in range(glyph_h):
            gy = min(GLYPH_HEIGHT - 1, int(oy / font_scale))
            row = glyph[gy]
            for ox in range(glyph_w):
                gx = min(2, int(ox / font_scale))
                if row[gx] != "1":
                    continue
                _set(px, width, cursor + ox, y + oy, color)
        cursor += glyph_w + gap


def encode_png_base64(png: bytes) -> str:
    return base64.b64encode(png).decode("ascii")


def stacked_daily_chart(
    dates: Sequence[str],
    cached_values: Sequence[int],
    uncached_values: Sequence[int],
    output_values: Sequence[int],
    *,
    width: int = 360,
    height: int = 148,
) -> str:
    """Return base64 PNG of stacked daily cached / uncached / output token bars."""
    px = _new_canvas(width, height)
    left, right, top, bottom = 36, width - 12, 20, height - 26
    chart_w = max(1, right - left)
    chart_h = max(1, bottom - top)

    _fill_rect(px, width, 0, 0, width, height, BG)
    _draw_text(px, width, 8, 4, "DAILY TOKENS", MUTED)

    totals = [c + u + o for c, u, o in zip(cached_values, uncached_values, output_values)]
    peak = max(totals) if totals else 1
    peak = max(peak, 1)

    for frac in (0.0, 0.5, 1.0):
        y = bottom - int(chart_h * frac)
        _hline(px, width, y, left, right, GRID)

    n = max(1, len(dates))
    gap = 2 if n > 20 else 3
    bar_w = max(2, (chart_w - gap * (n + 1)) // n)

    for index, (cached, uncached, output) in enumerate(
        zip(cached_values, uncached_values, output_values)
    ):
        x = left + gap + index * (bar_w + gap)
        cached_h = int(chart_h * (cached / peak))
        uncached_h = int(chart_h * (uncached / peak))
        output_h = int(chart_h * (output / peak))
        y = bottom
        if cached_h:
            _fill_rect(px, width, x, y - cached_h, x + bar_w, y, CACHED_COLOR)
            y -= cached_h
        if uncached_h:
            _fill_rect(px, width, x, y - uncached_h, x + bar_w, y, FIVE_HOUR_COLOR)
            y -= uncached_h
        if output_h:
            _fill_rect(px, width, x, y - output_h, x + bar_w, y, OUTPUT_COLOR)

    legend_y = height - 16
    _fill_rect(px, width, left, legend_y, left + 8, legend_y + 8, CACHED_COLOR)
    _draw_text(px, width, left + 12, legend_y, "CACHE", MUTED)
    input_x = left + 12 + _text_width("CACHE") + 12
    _fill_rect(px, width, input_x, legend_y, input_x + 8, legend_y + 8, FIVE_HOUR_COLOR)
    _draw_text(px, width, input_x + 12, legend_y, "INPUT", MUTED)
    out_x = input_x + 12 + _text_width("INPUT") + 12
    _fill_rect(px, width, out_x, legend_y, out_x + 8, legend_y + 8, OUTPUT_COLOR)
    _draw_text(px, width, out_x + 12, legend_y, "OUT", MUTED)

    if dates:
        start_label = dates[0][5:]
        end_label = dates[-1][5:]
        _draw_text(px, width, left, bottom + 4, start_label, MUTED)
        _draw_text(px, width, right - _text_width(end_label), bottom + 4, end_label, MUTED)

    return encode_png_base64(_png(width, height, bytes(px)))


def token_share_chart(
    cached_tokens: int,
    uncached_tokens: int,
    output_tokens: int,
    *,
    width: int = 360,
    height: int = 78,
) -> str:
    px = _new_canvas(width, height)
    _fill_rect(px, width, 0, 0, width, height, BG)
    _draw_text(px, width, 8, 6, "TOKEN SHARE IN LOCAL LOGS", MUTED)

    total = max(1, cached_tokens + uncached_tokens + output_tokens)
    left, right, top, bottom = 12, width - 12, 30, 50
    bar_w = right - left
    cached_w = int(bar_w * (cached_tokens / total))
    uncached_w = int(bar_w * (uncached_tokens / total))
    _fill_rect(px, width, left, top, left + cached_w, bottom, CACHED_COLOR)
    _fill_rect(px, width, left + cached_w, top, left + cached_w + uncached_w, bottom, FIVE_HOUR_COLOR)
    _fill_rect(px, width, left + cached_w + uncached_w, top, right, bottom, OUTPUT_COLOR)

    cached_pct = 100.0 * cached_tokens / total
    uncached_pct = 100.0 * uncached_tokens / total
    output_pct = 100.0 * output_tokens / total
    _draw_text(
        px,
        width,
        12,
        58,
        f"CACHE {cached_pct:0.0f}%  INPUT {uncached_pct:0.0f}%  OUT {output_pct:0.0f}%",
        WHITE,
    )
    return encode_png_base64(_png(width, height, bytes(px)))


def usage_gauge_chart(
    windows: Sequence[tuple[str, float, Color]],
    *,
    width: int = 360,
    height: int | None = None,
) -> str:
    rows = list(windows) or [("USAGE", 0.0, ACCENT)]
    chart_height = height or max(80, 30 + len(rows) * 24)
    px = _new_canvas(width, chart_height)
    _fill_rect(px, width, 0, 0, width, chart_height, BG)
    _draw_text(px, width, 8, 6, "PLAN USAGE %", MUTED)

    left, right = 12, width - 12
    for index, (label, value, color) in enumerate(rows):
        y = 24 + index * 24
        pct = f"{value:0.0f}%"
        _draw_text(px, width, left, y, label, MUTED)
        track_y = y + 10
        _fill_rect(px, width, left, track_y, right, track_y + 6, GRID)
        fill = int((right - left) * min(1.0, max(0.0, value / 100.0)))
        _fill_rect(px, width, left, track_y, left + fill, track_y + 6, color)
        _draw_text(px, width, right - _text_width(pct), y, pct, WHITE)

    return encode_png_base64(_png(width, chart_height, bytes(px)))


def model_bars_chart(
    labels: Sequence[str],
    values: Sequence[int],
    *,
    width: int = 360,
    height: int | None = None,
) -> str:
    n = len(labels)
    row_h = 18
    chart_height = height or max(76, 30 + n * row_h)
    px = _new_canvas(width, chart_height)
    _fill_rect(px, width, 0, 0, width, chart_height, BG)
    _draw_text(px, width, 8, 6, "TOP MODELS BY TOKENS", MUTED)

    peak = max(values) if values else 1
    peak = max(peak, 1)
    left, right = 12, width - 12
    for index, (label, value) in enumerate(zip(labels, values)):
        y = 24 + index * row_h
        _draw_text(px, width, left, y, label[:18], MUTED)
        bar_left = left + 128
        track_y = y + 2
        _fill_rect(px, width, bar_left, track_y, right, track_y + 8, GRID)
        fill = int((right - bar_left) * (value / peak))
        color = OUTPUT_COLOR if "review" in label.lower() else FIVE_HOUR_COLOR
        _fill_rect(px, width, bar_left, track_y, bar_left + fill, track_y + 8, color)

    return encode_png_base64(_png(width, chart_height, bytes(px)))


def sparkline(values: Iterable[int], width: int = 24) -> str:
    data = list(values)
    if not data:
        return "·" * width
    peak = max(data) or 1
    blocks = "▁▂▃▄▅▆▇█"
    out = []
    for value in data[-width:]:
        idx = int((len(blocks) - 1) * (value / peak))
        out.append(blocks[idx])
    return "".join(out)
