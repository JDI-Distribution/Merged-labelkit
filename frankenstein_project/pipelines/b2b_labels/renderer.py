"""Render the customer-specific B2B case-pack labels captured in the source workbook.

The workbook contains several genuinely different physical labels.  This module
keeps the renderers separate while sharing pagination, text wrapping, and barcode
helpers.  Product values are supplied by Product Master; job values remain
run-specific and are never written back by the renderer.
"""

from __future__ import annotations

import io
import json
import math
import re
from functools import partial
from pathlib import Path
from typing import Any, Callable, Dict, List, Tuple

from reportlab.graphics import renderPDF
from reportlab.graphics.barcode import createBarcodeDrawing
from reportlab.lib.units import inch
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

SUPPORTED_RENDERERS = {
    "generic_1_4x6",
    "generic_2barcode_4x6",
    "bulk_further_processing_4x6",
    "compact_case_3x3",
    "decopac_case_4x6",
    "disney_case_3x3",
    "fancy_pallet_3x3",
    "mixed_case_3x1_5",
    "standard_case_4x6",
    "standard_case_vertical_4x6",
}
MAX_B2B_RENDER_PAGES = 1000


def _text(value: Any) -> str:
    return str(value or "").strip()


def _digits(value: Any) -> str:
    return re.sub(r"\D", "", _text(value))


def _with_unit(value: Any, unit: str) -> str:
    text = _text(value)
    if not text or re.search(r"[A-Za-z]", text):
        return text
    return f"{text} {unit}"


def _positive_int(value: Any, default: int = 1) -> int:
    try:
        parsed = int(float(_text(value)))
        return parsed if parsed > 0 else default
    except (OverflowError, TypeError, ValueError):
        return default


def _render_positive_int(value: Any, field: str, default: int = 1) -> int:
    raw = _text(value)
    if not raw:
        return default
    try:
        number = float(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be a finite positive whole number.") from exc
    if not math.isfinite(number) or number <= 0 or not number.is_integer():
        raise ValueError(f"{field} must be a finite positive whole number.")
    return int(number)


def _wrap(text: str, font: str, size: float, max_width: float, max_lines: int = 4) -> List[str]:
    words = _text(text).split()
    if not words:
        return []
    lines: List[str] = []
    current = ""
    for word in words:
        pieces = [word]
        if stringWidth(word, font, size) > max_width:
            pieces = []
            piece = ""
            for char in word:
                candidate = piece + char
                if piece and stringWidth(candidate, font, size) > max_width:
                    pieces.append(piece)
                    piece = char
                else:
                    piece = candidate
            if piece:
                pieces.append(piece)
        for piece in pieces:
            candidate = f"{current} {piece}".strip()
            if not current or stringWidth(candidate, font, size) <= max_width:
                current = candidate
            else:
                lines.append(current)
                current = piece
    if current:
        lines.append(current)
    return lines


def _fit_lines(
    text: Any,
    font: str,
    size: float,
    max_width: float,
    max_lines: int,
    *,
    min_size: float = 3.5,
) -> Tuple[List[str], float]:
    fitted_size = size
    while fitted_size > min_size:
        lines = _wrap(_text(text), font, fitted_size, max_width, max_lines=max_lines)
        if len(lines) <= max_lines:
            return lines, fitted_size
        fitted_size = max(min_size, fitted_size - 0.5)
    return _wrap(_text(text), font, fitted_size, max_width, max_lines=max_lines), fitted_size


def _draw_fitted_line(
    c: canvas.Canvas,
    text: Any,
    x: float,
    y: float,
    max_width: float,
    *,
    font: str = "Helvetica",
    size: float = 10,
    min_size: float = 4.0,
    align: str = "left",
) -> None:
    value = _text(text)
    fitted_size = size
    while fitted_size > min_size and stringWidth(value, font, fitted_size) > max_width:
        fitted_size = max(min_size, fitted_size - 0.5)
    measured_width = stringWidth(value, font, fitted_size)
    if measured_width > max_width:
        fitted_size *= max_width / measured_width
    c.setFont(font, fitted_size)
    if align == "center":
        c.drawCentredString(x, y, value)
    elif align == "right":
        c.drawRightString(x, y, value)
    else:
        c.drawString(x, y, value)


def _draw_wrapped(
    c: canvas.Canvas,
    text: Any,
    x: float,
    y: float,
    max_width: float,
    *,
    font: str = "Helvetica",
    size: float = 10,
    leading: float | None = None,
    max_lines: int = 4,
    centered: bool = False,
) -> float:
    lines, fitted_size = _fit_lines(text, font, size, max_width, max_lines)
    fitted_leading = (leading or size * 1.18) * (fitted_size / size)
    for line in lines:
        c.setFont(font, fitted_size)
        if centered:
            c.drawCentredString(x + (max_width / 2), y, line)
        else:
            c.drawString(x, y, line)
        y -= fitted_leading
    return y


def _draw_wrapped_in_box(
    c: canvas.Canvas,
    text: Any,
    x: float,
    top_y: float,
    max_width: float,
    bottom_y: float,
    *,
    font: str = "Helvetica",
    size: float = 10,
    max_lines: int = 4,
    centered: bool = False,
) -> float:
    """Fit all text inside an explicit vertical box without clipping."""
    fitted_size = size
    # top_y is the first baseline; reserve descent below the last baseline.
    while True:
        lines = _wrap(_text(text), font, fitted_size, max_width, max_lines=9999)
        leading = fitted_size * 1.18
        needed = max(0, len(lines) - 1) * leading + fitted_size * 0.25
        if len(lines) <= max_lines and needed <= max(0, top_y - bottom_y):
            break
        fitted_size *= 0.95
        if fitted_size < 1:
            raise ValueError("Label text is too long for its available space.")
    c.setFont(font, fitted_size)
    y = top_y
    for line in lines:
        if centered:
            c.drawCentredString(x + max_width / 2, y, line)
        else:
            c.drawString(x, y, line)
        y -= leading
    return y


def _draw_value_row(
    c: canvas.Canvas,
    label: str,
    value: Any,
    x: float,
    y: float,
    width: float,
    *,
    size: float = 9,
    label_width: float = 0.88 * inch,
) -> float:
    c.setFont("Helvetica-Bold", size)
    c.drawString(x, y, label)
    c.setFont("Helvetica", size)
    return _draw_wrapped(c, value, x + label_width, y, width - label_width, size=size, max_lines=2)


def _draw_rows_in_box(c, rows, x, top, width, bottom, *, size=10, label_width=64):
    """Lay out variable-length fields together, keeping the footer reserved."""
    fitted = size
    while True:
        wrapped = [_wrap(_text(value), "Helvetica", fitted, width - label_width) or [""]
                   for _, value in rows]
        leading = fitted * 1.2
        gap = fitted * 0.45
        needed = sum(len(lines) * leading + gap for lines in wrapped) - gap
        if needed <= top - bottom:
            break
        fitted *= 0.95
        if fitted < 1:
            raise ValueError("Label fields are too long for their available space.")
    y = top - fitted
    for (label, _), lines in zip(rows, wrapped):
        _draw_fitted_line(c, label, x, y, label_width - 5,
                         font="Helvetica-Bold", size=fitted, min_size=1)
        c.setFont("Helvetica", fitted)
        for line in lines:
            c.drawString(x + label_width, y, line)
            y -= leading
        y -= gap
    return y


def _draw_border(c: canvas.Canvas, width: float, height: float, inset: float = 0.08 * inch) -> None:
    c.setLineWidth(1.2)
    c.rect(inset, inset, width - (2 * inset), height - (2 * inset), stroke=1, fill=0)


def _draw_barcode(
    c: canvas.Canvas,
    value: Any,
    barcode_type: Any,
    x: float,
    y: float,
    max_width: float,
    max_height: float,
    *,
    bar_width: float | None = None,
    fill_area: bool = True,
) -> None:
    digits = _digits(value)
    kind = _text(barcode_type).upper().replace("-", "_")
    if not digits or kind in {"", "NONE"}:
        return

    code_name = "Code128"
    encoded = digits
    drawing_options = {"barWidth": bar_width} if bar_width is not None else {}
    if kind in {"UPC", "UPC_A", "UPCA"} and len(digits) == 12:
        code_name = "UPCA"
    elif kind in {"EAN", "EAN_13", "EAN13"} and len(digits) == 13:
        code_name = "EAN13"

    if fill_area and code_name == "Code128":
        # Keep ten-module quiet zones as the bars expand to the panel width.
        quiet_width = 10 * (bar_width if bar_width is not None else 0.54)
        drawing_options.update(lquiet=quiet_width, rquiet=quiet_width)

    caption_height = min(12, max_height * 0.24)
    bars_height = max_height - caption_height
    try:
        drawing = createBarcodeDrawing(
            code_name,
            value=encoded,
            humanReadable=False,
            barHeight=bars_height,
            **drawing_options,
        )
    except Exception:
        drawing = createBarcodeDrawing(
            "Code128",
            value=encoded,
            humanReadable=False,
            barHeight=bars_height,
            **drawing_options,
        )

    scale = min(max_width / drawing.width, bars_height / drawing.height, 1.0)
    scale_x = max_width / drawing.width if fill_area else scale
    scale_y = bars_height / drawing.height if fill_area else scale
    draw_width = drawing.width * scale_x
    c.saveState()
    c.translate(x + ((max_width - draw_width) / 2), y + caption_height)
    c.scale(scale_x, scale_y)
    renderPDF.draw(drawing, c, 0, 0)
    c.restoreState()
    _draw_fitted_line(c, digits, x + max_width / 2, y + 2, max_width,
                      size=min(9, caption_height * 0.8), align="center")


def _product(job: Dict[str, Any]) -> Dict[str, Any]:
    value = job.get("product")
    return value if isinstance(value, dict) else {}


def _directory(job: Dict[str, Any]) -> Dict[str, Any]:
    value = job.get("directory")
    return value if isinstance(value, dict) else {}


def _run(job: Dict[str, Any]) -> Dict[str, Any]:
    value = job.get("run")
    return value if isinstance(value, dict) else {}


def _preview_edits(job: Dict[str, Any]) -> Dict[str, str]:
    if "_preview_edits" in job:
        return job["_preview_edits"]
    raw = _run(job).get("preview_edits", "")
    try:
        edits = json.loads(raw) if isinstance(raw, str) and raw else raw
    except (TypeError, ValueError):
        return {}
    return {key: value for key, value in edits.items() if isinstance(value, str)} if isinstance(edits, dict) else {}


def _print_text(job: Dict[str, Any], key: str, default: str) -> str:
    # Membership is intentional: deleting printed text must not restore its default.
    return _preview_edits(job).get(key, default)


def _caption(job: Dict[str, Any], default: str) -> str:
    return _print_text(job, "caption:" + default, default)


def _job_value(job: Dict[str, Any], *keys: str, default: str = "") -> str:
    from pipelines.address_text import ADDRESS_FIELDS, normalize_address_text
    edits = _preview_edits(job)
    for key in keys:
        if key in edits:
            return normalize_address_text(edits[key]) if key.lower() in ADDRESS_FIELDS else edits[key]
    for source in (_run(job), _product(job), _directory(job), job):
        for key in keys:
            value = source.get(key)
            if _text(value):
                return normalize_address_text(value) if key.lower() in ADDRESS_FIELDS else _text(value)
    return default


def _header_text(job: Dict[str, Any], *keys: str, default: str = "") -> str:
    value = _job_value(job, "label_header", *keys, default=default)
    return value if "label_header" in _preview_edits(job) else value.upper()


def _qty_or_pack_text(
    job: Dict[str, Any],
    *,
    qty_prefix: str = "",
    qty_suffix: str = "",
    default: str = "",
) -> str:
    qty_value = _job_value(job, "case_qty", "qty", "quantity", "pack_qty")
    if qty_value:
        return " ".join(filter(None, [_caption(job, qty_prefix.strip()) if qty_prefix else "", qty_value, _caption(job, qty_suffix.strip()) if qty_suffix else ""]))
    return default


def _carton_text(carton_number: int, carton_total: int, job: Dict[str, Any]) -> str:
    return f"{_caption(job, 'Box')} {carton_number} {_caption(job, 'of')} {carton_total}".strip()


def _boolish(value: Any, default: bool = False) -> bool:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return value
    return _text(value).lower() in {"1", "true", "yes", "y", "on", "checked"}


def _barcode_requested(job: Dict[str, Any]) -> bool:
    for source in (_run(job), job):
        if "print_barcode" in source:
            return _boolish(source.get("print_barcode"), False)
    return False


def _draw_decopac_panel(
    c: canvas.Canvas,
    job: Dict[str, Any],
    carton: int,
    total: int,
    width: float,
    height: float,
    *,
    detail_panel: bool,
) -> None:
    """Draw one half of the supplied DecoPac A/B combined 4x6 label."""
    margin = 0.10 * inch
    c.setLineWidth(0.8)
    c.rect(0.02 * inch, 0.02 * inch, width - 0.04 * inch, height - 0.04 * inch)
    barcode = _barcode_requested(job)
    header_width = width * 0.48 if barcode else width - 2 * margin
    _draw_fitted_line(c, _header_text(job, "manufacturer_name", "name", default="DECOPAC, INC"),
                     margin, height - 0.25 * inch, header_width, font="Helvetica-Bold", size=12)
    _draw_wrapped_in_box(c, _job_value(job, "delivery_address", default="ANOKA, MN USA").replace("\n", " "),
                         margin, height - 0.43 * inch, header_width, height - 0.66 * inch,
                         size=7.5, max_lines=2)
    if barcode:
        _draw_barcode(c, _job_value(job, "gtin"), _job_value(job, "barcode_type"),
                      width * 0.53, height - 0.65 * inch, width * 0.44, 0.53 * inch)
    c.line(margin, height - 0.71 * inch, width - margin, height - 0.71 * inch)
    rows = [
        (_caption(job, "ITEM #:"), _job_value(job, "customer_item_number", "sku")),
        (_caption(job, "DESCRIPTION:"), _job_value(job, "description")),
        (_caption(job, "QTY:"), _qty_or_pack_text(job, qty_prefix="Master Carton of ", default="Master Carton")),
    ]
    if detail_panel:
        dimensions = " x ".join(filter(None, [_job_value(job, "length_in"), _job_value(job, "width_in"), _job_value(job, "height_in")]))
        rows += [(_caption(job, "NET ITEM:"), _job_value(job, "item_weight_text", default=_with_unit(_job_value(job, "each_net_weight_g"), "g"))),
                 (_caption(job, "NET CASE:"), _job_value(job, "case_weight_text", default=_with_unit(_job_value(job, "package_net_weight_g"), "g"))),
                 (_caption(job, "DIMENSIONS:"), _job_value(job, "dimensions_text", default=f"{dimensions} in" if dimensions else ""))]
    else:
        rows += [(_caption(job, "PO #:"), _job_value(job, "po_number")), (_caption(job, "LOT #:"), _job_value(job, "lot_number"))]
    _draw_rows_in_box(c, rows, margin, height - 0.78 * inch, width - 2 * margin,
                      0.30 * inch, size=10, label_width=0.92 * inch)
    if not detail_panel:
        _draw_fitted_line(c, _job_value(job, "country_of_origin", default="Made in the USA"),
                         margin, 0.12 * inch, width * 0.48, font="Helvetica-Bold", size=7.5)
    _draw_fitted_line(c, f"{_caption(job, 'Carton No.')} {carton} {_caption(job, 'of')} {total}", width - margin, 0.12 * inch,
                     width * 0.45, font="Helvetica-Bold", size=9, align="right")


def _draw_decopac(c: canvas.Canvas, job: Dict[str, Any], carton: int, total: int, width: float, height: float) -> None:
    """Render the required A and B DecoPac panels together on one 4x6 page."""
    panel_h = height / 2
    c.saveState()
    c.translate(0, panel_h)
    _draw_decopac_panel(c, job, carton, total, width, panel_h, detail_panel=False)
    c.restoreState()
    _draw_decopac_panel(c, job, carton, total, width, panel_h, detail_panel=True)


def _draw_compact_case_panel(
    c: canvas.Canvas,
    job: Dict[str, Any],
    carton: int,
    total: int,
    width: float,
    height: float,
    *,
    customer_default: str,
    show_invoice: bool = False,
    show_barcode: bool = False,
) -> None:
    _draw_border(c, width, height, inset=0.06 * inch)
    margin = 0.14 * inch
    customer = _header_text(job, "name", "storefront", default=customer_default)
    _draw_fitted_line(c, customer, width / 2, height - 0.28 * inch, width - 2 * margin, font="Helvetica-Bold", size=13, align="center")
    c.line(margin, height - 0.38 * inch, width - margin, height - 0.38 * inch)

    show_barcode = show_barcode or _barcode_requested(job)
    large_barcode = show_barcode and customer_default.upper() == "DUTCH BROS"
    barcode_height = (1.05 if large_barcode else 0.70) * inch
    carton_y = barcode_height + 0.28 * inch if show_barcode else 0.34 * inch
    rows = [(_caption(job, "ITEM:"), _job_value(job, "description")),
            (_caption(job, "SKU:"), _job_value(job, "sku", "customer_item_number")),
            (_caption(job, "PO:"), _job_value(job, "po_number"))]
    if show_invoice:
        rows.append((_caption(job, "INV:"), _job_value(job, "invoice_number")))
    rows.append((_caption(job, "PACK:"), _qty_or_pack_text(job)))
    _draw_rows_in_box(c, rows, margin, height - 0.48 * inch, width - 2 * margin,
                      carton_y + 0.20 * inch, size=10, label_width=0.48 * inch)
    _draw_fitted_line(c, _carton_text(carton, total, job), width / 2, carton_y, width - 2 * margin, font="Helvetica-Bold", size=14, align="center")
    if show_barcode:
        _draw_barcode(c, _job_value(job, "gtin"), _job_value(job, "barcode_type"), margin, 0.10 * inch, width - 2 * margin, barcode_height)


def _draw_compact_case(
    c: canvas.Canvas,
    job: Dict[str, Any],
    carton: int,
    total: int,
    width: float,
    height: float,
    *,
    customer_default: str,
    show_invoice: bool = False,
    show_barcode: bool = False,
) -> None:
    """Render two intentionally repeated case-label panels on one 4x6 page."""
    panel_w = width / 2
    for panel_index in range(2):
        c.saveState()
        c.translate(panel_index * panel_w, 0)
        _draw_compact_case_panel(
            c,
            job,
            carton,
            total,
            panel_w,
            height,
            customer_default=customer_default,
            show_invoice=show_invoice,
            show_barcode=show_barcode,
        )
        c.restoreState()


def _draw_disney(c: canvas.Canvas, job: Dict[str, Any], carton: int, total: int, width: float, height: float) -> None:
    _draw_border(c, width, height, inset=0.06 * inch)
    margin = 0.14 * inch
    _draw_fitted_line(c, _header_text(job, "name", "storefront", default="DISNEY"), width / 2, height - 0.30 * inch, width - 2 * margin, font="Helvetica-Bold", size=14, align="center")
    c.line(margin, height - 0.41 * inch, width - margin, height - 0.41 * inch)
    item_description = f"{_job_value(job, 'customer_item_number')} {_caption(job, '-')} {_job_value(job, 'description')}".strip()
    _draw_wrapped_in_box(c, item_description, margin, height - 0.68 * inch, width - 2 * margin, height - 1.20 * inch, font="Helvetica-Bold", size=11, centered=True, max_lines=4)
    _draw_fitted_line(c, f"{_caption(job, 'PO #')} {_job_value(job, 'po_number')}", width / 2, height - 1.38 * inch, width - 2 * margin, font="Helvetica-Bold", size=10, align="center")
    _draw_fitted_line(c, _carton_text(carton, total, job), width / 2, height - 1.80 * inch, width - 2 * margin, font="Helvetica-Bold", size=15, align="center")
    barcode = _barcode_requested(job)
    _draw_fitted_line(c, _caption(job, "EXPECTED DELIVERY BY"), width / 2, 0.88 * inch if barcode else height - 2.20 * inch, width - 2 * margin, font="Helvetica-Bold", size=9, align="center")
    _draw_fitted_line(c, _job_value(job, "expected_delivery_date"), width / 2, 0.66 * inch if barcode else height - 2.48 * inch, width - 2 * margin, font="Helvetica-Bold", size=12, align="center")
    if barcode:
        _draw_barcode(c, _job_value(job, "gtin"), _job_value(job, "barcode_type"), margin, 0.08 * inch, width - 2 * margin, 0.40 * inch)


def _draw_fancy_pallet(c: canvas.Canvas, job: Dict[str, Any], carton: int, total: int, width: float, height: float) -> None:
    """Render the supplied editable Fancy Sprinkles 3x3 pallet label."""
    _draw_border(c, width, height, inset=0.05 * inch)
    margin = 0.13 * inch
    _draw_fitted_line(c, _header_text(job, default="FANCY SPRINKLES"), width / 2, height - 0.28 * inch, width - 2 * margin, font="Helvetica-Bold", size=12, align="center")
    rows = [
        (_caption(job, "DATE:"), _job_value(job, "ship_date", "expected_delivery_date")),
        (_caption(job, "SKU:"), _job_value(job, "sku", "customer_item_number")),
        (_caption(job, "NAME:"), _job_value(job, "description")),
        (_caption(job, "QTY:"), _job_value(job, "quantity_label", "qty", default=_qty_or_pack_text(job))),
        (_caption(job, "LOT CODE:"), _job_value(job, "lot_number")),
        (_caption(job, "BB DATE:"), _job_value(job, "best_before")),
    ]
    _draw_rows_in_box(c, rows, margin, height - 0.45 * inch, width - 2 * margin,
                      0.32 * inch, size=12.5, label_width=0.95 * inch)
    if total >= 1:
        _draw_fitted_line(c, f"{_caption(job, 'Pallet')} {carton} {_caption(job, 'of')} {total}", width - margin, 0.12 * inch, width * 0.48, font="Helvetica-Bold", size=7.5, align="right")


def _draw_mixed(c: canvas.Canvas, job: Dict[str, Any], carton: int, total: int, width: float, height: float) -> None:
    _draw_border(c, width, height, inset=0.04 * inch)
    margin = 0.10 * inch
    _draw_fitted_line(c, _header_text(job, "storefront", default="BAKELL MIXED CASE"), margin, height - 0.18 * inch, width * 0.55, font="Helvetica-Bold", size=8)
    _draw_fitted_line(c, _carton_text(carton, total, job), width - margin, height - 0.18 * inch, width * 0.35, font="Helvetica-Bold", size=8, align="right")
    _draw_wrapped_in_box(c, _job_value(job, "description"), margin, height - 0.40 * inch, width - 2 * margin, 0.53 * inch, font="Helvetica-Bold", size=11, centered=True, max_lines=4)
    barcode = _barcode_requested(job)
    footer_width = (width * 0.45) if barcode else (width - 2 * margin)
    _draw_fitted_line(c, f"{_caption(job, 'SKU:')} {_job_value(job, 'sku', 'customer_item_number')}", margin, 0.27 * inch, footer_width, size=7.5)
    if not barcode:
        _draw_fitted_line(c, _qty_or_pack_text(job, qty_suffix=" units"), width - margin, 0.27 * inch, width * 0.30, size=7.5, align="right")
    _draw_fitted_line(c, f"{_caption(job, 'PO:')} {_job_value(job, 'po_number')}", margin, 0.10 * inch, footer_width, size=7)
    if barcode:
        _draw_barcode(c, _job_value(job, "gtin"), _job_value(job, "barcode_type"), width * 0.50, 0.06 * inch, width * 0.46, 0.36 * inch)


def _draw_standard_case_panel(c: canvas.Canvas, job: Dict[str, Any], carton: int, total: int, width: float, height: float) -> None:
    margin = min(0.18 * inch, width * 0.06)
    _draw_border(c, width, height, inset=0.04 * inch)
    barcode = _barcode_requested(job)
    pack = _qty_or_pack_text(job, qty_suffix=" units per case", default="Units per case")
    if height <= 2.25 * inch:
        _draw_fitted_line(c, _carton_text(carton, total, job), width / 2, height - 0.27 * inch, width - 2 * margin, font="Helvetica-Bold", size=13, align="center")
        po_number = _job_value(job, "po_number", "order_number")
        _draw_fitted_line(c, f"{_caption(job, 'PO #')} {po_number}", width / 2, height - 0.55 * inch, width - 2 * margin, font="Helvetica-Bold", size=9, align="center")
        _draw_wrapped_in_box(
            c,
            _job_value(job, "description"),
            margin,
            height - 0.82 * inch,
            width - 2 * margin,
            0.98 * inch,
            font="Helvetica-Bold",
            size=8.5,
            max_lines=4,
            centered=True,
        )
        _draw_fitted_line(c, pack, width / 2, 0.80 * inch if barcode else 0.46 * inch, width - 2 * margin, font="Helvetica-Bold", size=8.5, align="center")
        _draw_fitted_line(c, f"{_caption(job, 'SKU:')} {_job_value(job, 'sku', 'customer_item_number')}", margin, 0.62 * inch if barcode else 0.25 * inch, width - 2 * margin, size=7)
        if barcode:
            _draw_barcode(c, _job_value(job, "gtin"), _job_value(job, "barcode_type"), width * 0.20, 0.07 * inch, width * 0.60, 0.45 * inch)
        return
    _draw_fitted_line(c, _carton_text(carton, total, job), width / 2, height - 0.38 * inch, width - 2 * margin, font="Helvetica-Bold", size=20, align="center")
    po_number = _job_value(job, "po_number", "order_number")
    _draw_fitted_line(c, f"{_caption(job, 'PO #')} {po_number}", width / 2, height - 0.78 * inch, width - 2 * margin, font="Helvetica-Bold", size=13, align="center")
    _draw_wrapped_in_box(c, _job_value(job, "description"), margin, height - 1.18 * inch, width - 2 * margin, 1.24 * inch if barcode else 0.94 * inch, font="Helvetica-Bold", size=13, centered=True, max_lines=6)
    _draw_fitted_line(c, pack, width / 2, 1.0 * inch if barcode else 0.58 * inch, width - 2 * margin, font="Helvetica-Bold", size=11, align="center")
    _draw_fitted_line(c, f"{_caption(job, 'SKU:')} {_job_value(job, 'sku', 'customer_item_number')}", margin, 0.80 * inch if barcode else 0.35 * inch, width - 2 * margin, size=8)
    if barcode:
        _draw_barcode(c, _job_value(job, "gtin"), _job_value(job, "barcode_type"), margin, 0.08 * inch, width - 2 * margin, 0.52 * inch)


def _draw_standard_case(c: canvas.Canvas, job: Dict[str, Any], carton: int, total: int, width: float, height: float) -> None:
    """Render the repeated horizontal Standard Case Pack panels on one 4x6 page."""
    panel_w = width / 2
    for panel_index in range(2):
        c.saveState()
        c.translate(panel_index * panel_w, 0)
        _draw_standard_case_panel(c, job, carton, total, panel_w, height)
        c.restoreState()


def _draw_standard_case_vertical(c: canvas.Canvas, job: Dict[str, Any], carton: int, total: int, width: float, height: float) -> None:
    """Render the repeated vertical Standard Case Pack panels on one 4x6 page."""
    panel_h = height / 2
    for panel_index in range(2):
        c.saveState()
        c.translate(0, panel_index * panel_h)
        _draw_standard_case_panel(c, job, carton, total, width, panel_h)
        c.restoreState()


def _reference_case_pack(job: Dict[str, Any], *, pounds: bool = False) -> str:
    if "pack_text" in _preview_edits(job):
        return _preview_edits(job)["pack_text"]
    override = _text(_job_value(job, "pack_text"))
    if override:
        return override
    if pounds:
        grams = _text(_job_value(job, "package_net_weight_g"))
        try:
            lbs = float(grams) / 453.59237
            if math.isfinite(lbs) and lbs > 0:
                return f"x{lbs:g} lbs per Case"
        except (TypeError, ValueError):
            pass
        qty = _text(_job_value(job, "case_qty"))
        return f"{qty} units per Case" if qty else ""
    qty = _text(_job_value(job, "case_qty"))
    each_weight = _text(_job_value(job, "each_net_weight_g"))
    return f"({qty} x {each_weight}g)" if each_weight else f"{qty} units per Case"


def _draw_reference_case(c: canvas.Canvas, job: Dict[str, Any], carton: int, total: int,
                         width: float, height: float, *, barcode: bool = False) -> None:
    """Two 3 x 4 inch panels on a landscape 6 x 4 thermal sheet."""
    panel_width = width / 2
    margin = 0.12 * inch
    for index in range(2):
        c.saveState()
        c.translate(index * panel_width, 0)
        center = panel_width / 2
        text_width = panel_width - 2 * margin
        if barcode:
            description = _job_value(job, "description")
            _draw_wrapped_in_box(c, description, margin + text_width * 0.1, height - 0.35 * inch,
                                 text_width * 0.8, height - 1.02 * inch, font="Times-Bold", size=17,
                                 max_lines=5, centered=True)
            _draw_fitted_line(c, _reference_case_pack(job), center, height - 1.28 * inch,
                             text_width, font="Times-Bold", size=16, align="center")
            _draw_fitted_line(c, f"{_caption(job, 'SKU:')} {_job_value(job, 'sku')}", center, height - 1.70 * inch,
                             text_width, font="Times-Bold", size=10, align="center")
            if _barcode_requested(job):
                _draw_barcode(c, _job_value(job, "gtin"), _job_value(job, "barcode_type"),
                              margin, height - 2.83 * inch, text_width, 0.91 * inch,
                              bar_width=0.8)
            _draw_fitted_line(c, f"{carton} {_caption(job, 'of')} {total}", center, 0.79 * inch,
                             text_width, font="Times-Bold", size=31, align="center")
            _draw_fitted_line(c, f"{_caption(job, 'PO #')}{_job_value(job, 'po_number')}", center, 0.39 * inch,
                             text_width, font="Times-Bold", size=17, align="center")
        else:
            _draw_fitted_line(c, _caption(job, "Box"), center, height - 0.95 * inch,
                             text_width, font="Times-Bold", size=28, align="center")
            _draw_fitted_line(c, f"{carton} {_caption(job, 'of')} {total}", center, height - 1.53 * inch,
                             text_width, font="Times-Bold", size=29, align="center")
            _draw_fitted_line(c, f"{_caption(job, 'PO #')}{_job_value(job, 'po_number')}", center, height - 2.10 * inch,
                             text_width, font="Times-Bold", size=24, align="center")
            _draw_wrapped_in_box(c, _job_value(job, "description"), margin, height - 2.52 * inch,
                                 text_width, 0.85 * inch, font="Times-Bold", size=11,
                                 max_lines=2, centered=True)
            _draw_fitted_line(c, _reference_case_pack(job, pounds=True), center, 0.36 * inch,
                             text_width, font="Times-Bold", size=14, align="center")
        c.restoreState()


def _draw_bulk(c: canvas.Canvas, job: Dict[str, Any], carton: int, total: int, width: float, height: float) -> None:
    _draw_border(c, width, height)
    margin = 0.20 * inch
    _draw_fitted_line(c, _header_text(job, "project_name", "name", default="BULK PACKAGED ITEM"), width / 2, height - 0.35 * inch, width - 2 * margin, font="Helvetica-Bold", size=15, align="center")
    barcode = _barcode_requested(job)
    statement_y = 0.92 * inch if barcode else 0.55 * inch
    net_weight = _job_value(job, "net_weight") or _with_unit(_job_value(job, "gross_weight_lbs"), "lb") or _job_value(job, "case_weight_text", default=_with_unit(_job_value(job, "package_net_weight_g"), "g"))
    manufacturer = " ".join(filter(None, [_job_value(job, "ship_from_name"), _job_value(job, "ship_from")]))
    rows = [(_caption(job, "ORDER #:"), _job_value(job, "order_number")),
            (_caption(job, "PO #:"), _job_value(job, "po_number")),
            (_caption(job, "LOT #:"), _job_value(job, "lot_number")),
            (_caption(job, "DESCRIPTION:"), _job_value(job, "description")),
            (_caption(job, "ALLERGENS:"), _job_value(job, "allergens", default="NONE")),
            (_caption(job, "NET WT:"), _job_value(job, "weight_text", default=net_weight)), (_caption(job, "MANUFACTURED BY:"), _job_value(job, "manufacturer_text", default=manufacturer))]
    _draw_rows_in_box(c, rows, margin, height - 0.55 * inch, width - 2 * margin,
                      statement_y + 0.85 * inch, size=10, label_width=1.05 * inch)

    statement = _job_value(
        job,
        "required_statement",
        default="Bulk Packaged Item - Further Processing and / or Labeling Needed for Retail Sale",
    )
    c.setLineWidth(1)
    c.rect(margin, statement_y, width - 2 * margin, 0.76 * inch)
    _draw_wrapped_in_box(c, statement, margin + 0.08 * inch, statement_y + 0.55 * inch, width - 2 * margin - 0.16 * inch, statement_y + 0.10 * inch, font="Helvetica-Bold", size=10, centered=True, max_lines=4)
    _draw_fitted_line(c, _carton_text(carton, total, job), width / 2, 0.66 * inch if barcode else 0.26 * inch, width - 2 * margin, font="Helvetica-Bold", size=16, align="center")
    if barcode:
        _draw_barcode(c, _job_value(job, "gtin"), _job_value(job, "barcode_type"), margin, 0.08 * inch, width - 2 * margin, 0.42 * inch)


def _page_size(template: Dict[str, Any]) -> Tuple[float, float]:
    width = float(template.get("physical_width_in") or template.get("pdf_width_in") or 4)
    height = float(template.get("physical_height_in") or template.get("pdf_height_in") or 6)
    return width * inch, height * inch


def _renderer_for(template: Dict[str, Any]) -> Callable[[canvas.Canvas, Dict[str, Any], int, int, float, float], None]:
    key = _text(template.get("renderer_key"))
    if key == "generic_1_4x6":
        return _draw_reference_case
    if key == "generic_2barcode_4x6":
        return partial(_draw_reference_case, barcode=True)
    if key == "decopac_case_4x6":
        return _draw_decopac
    if key == "disney_case_3x3":
        return _draw_disney
    if key == "fancy_pallet_3x3":
        return _draw_fancy_pallet
    if key == "compact_case_3x3":
        options = template.get("renderer_options") if isinstance(template.get("renderer_options"), dict) else {}
        return partial(
            _draw_compact_case,
            customer_default=_text(options.get("customer_default")) or _text(template.get("name")) or "CASE PACK",
            show_invoice=bool(options.get("show_invoice")),
            show_barcode=bool(options.get("show_barcode")),
        )
    if key == "mixed_case_3x1_5":
        return _draw_mixed
    if key == "standard_case_4x6":
        return _draw_standard_case
    if key == "standard_case_vertical_4x6":
        return _draw_standard_case_vertical
    if key == "bulk_further_processing_4x6":
        return _draw_bulk
    raise ValueError(f"Unsupported B2B label renderer: {key}")


def validate_b2b_job(job: Dict[str, Any], template: Dict[str, Any]) -> List[str]:
    warnings: List[str] = []
    renderer_key = _text(template.get("renderer_key"))
    if renderer_key not in SUPPORTED_RENDERERS:
        warnings.append(f"Renderer {renderer_key or '(blank)'} is not available.")
    for field in template.get("required_product_fields") or []:
        if not _job_value(job, _text(field)):
            warnings.append(f"Product field {_text(field)} is blank.")
    for field in template.get("required_run_fields") or []:
        if not _job_value(job, _text(field)):
            warnings.append(f"Job field {_text(field)} is blank.")
    start = _positive_int(_job_value(job, "carton_start"), 1)
    end = _positive_int(_job_value(job, "carton_end"), start)
    total = _positive_int(_job_value(job, "carton_total"), end)
    if not (1 <= start <= end <= total):
        warnings.append("Carton range must satisfy 1 <= start <= end <= total.")
    if _barcode_requested(job):
        if not _job_value(job, "gtin"):
            warnings.append("Barcode is selected but GTIN / UPC is blank.")
        if _job_value(job, "barcode_type").upper() in {"", "NONE"}:
            warnings.append("Barcode is selected but Barcode Type is not configured.")
    return warnings


def b2b_job_page_plan(job: Dict[str, Any], template: Dict[str, Any]) -> Dict[str, int]:
    start = _render_positive_int(_job_value(job, "carton_start"), "Carton start")
    end = _render_positive_int(_job_value(job, "carton_end"), "Carton end", start)
    total = _render_positive_int(_job_value(job, "carton_total"), "Carton total", end)
    if not (1 <= start <= end <= total):
        raise ValueError("Carton range must satisfy 1 <= start <= end <= total.")
    copies = _render_positive_int(
        _job_value(job, "copies"),
        "Copies",
        _positive_int(template.get("default_copies"), 1),
    )
    return {
        "carton_start": start,
        "carton_end": end,
        "carton_total": total,
        "copies": copies,
        "pages": (end - start + 1) * copies,
    }


def render_b2b_label_pdf(
    job: Dict[str, Any],
    template: Dict[str, Any],
    out_pdf: str | Path | None = None,
    *,
    max_pages: int = MAX_B2B_RENDER_PAGES,
) -> Dict[str, Any]:
    renderer = _renderer_for(template)
    render_job = dict(job)
    render_run = dict(_run(job))
    if _text(template.get("barcode_policy")).upper() == "REQUIRED":
        render_run["print_barcode"] = True
    elif "print_barcode" not in render_run:
        policy = _text(template.get("barcode_policy")).upper()
        options = template.get("renderer_options") if isinstance(template.get("renderer_options"), dict) else {}
        render_run["print_barcode"] = policy in {"OPTIONAL", "REQUIRED"} or bool(options.get("show_barcode"))
    render_job["run"] = render_run
    render_job["_preview_edits"] = _preview_edits(render_job)
    width, height = _page_size(template)
    page_plan = b2b_job_page_plan(render_job, template)
    start = page_plan["carton_start"]
    end = page_plan["carton_end"]
    total = page_plan["carton_total"]
    copies = page_plan["copies"]
    page_count = page_plan["pages"]
    if page_count > max_pages:
        raise ValueError(f"A B2B label render cannot exceed {max_pages} pages.")
    buffer = io.BytesIO()
    target: Any = str(out_pdf) if out_pdf else buffer
    pdf = canvas.Canvas(target, pagesize=(width, height), pageCompression=1)
    pages = 0
    for carton in range(start, end + 1):
        for _copy in range(copies):
            renderer(pdf, render_job, carton, total, width, height)
            pdf.showPage()
            pages += 1
    pdf.save()

    pdf_bytes = b""
    if out_pdf is None:
        pdf_bytes = buffer.getvalue()
    return {
        "pdf_bytes": pdf_bytes,
        "pages": pages,
        "cartons": (end - start) + 1,
        "copies": copies,
        "template_id": _text(template.get("template_id")),
        "template_version": template.get("version"),
        "warnings": validate_b2b_job(render_job, template),
    }
