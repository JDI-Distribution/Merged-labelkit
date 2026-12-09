"""
label_pipeline.py
-----------------
Full pipeline: XML ASN + UPS shipping label PDF → output PDF
(GS1 label + packing list per pack, with shipping label page prepended).

Works with image-based shipping PDFs (ShipStation / UPS) by using
Tesseract OCR to extract tracking numbers when no text layer is present.

Iteration order: shipping label pages drive the output.
  For each shipping label page (in order):
    1. OCR → extract tracking / PO / store
    2. Find matching XML pack  (tracking → PO → store)
    3. Emit: shipping page  →  GS1 label  →  packing list

Requirements:
    pip install pymupdf reportlab pdf2image pytesseract pillow

    Tesseract OCR (Windows):
        https://github.com/UB-Mannheim/tesseract/wiki

    Poppler (Windows, required by pdf2image):
        https://github.com/oschwartz10612/poppler-windows/releases

Usage:
    python label_pipeline.py \
        --xml "my_asn.xml" \
        --shipping "Label (1).pdf" \
        --out "output.pdf"

    # Multiple XMLs combined:
    python label_pipeline.py \
        --xml "asn1.xml" "asn2.xml" \
        --shipping "Label .pdf" \
        --out "output.pdf"
"""

from __future__ import annotations

import argparse
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional, Tuple

import pymupdf as fitz
from pdf2image import convert_from_path


from .common import (
    Address,
    Item,
    MatchAuditRow,
    MatchFailureError,
    Order,
    PO_RE,
    PageOcrData,
    Pack,
    STORE_RE,
    UPS_RE,
    _first_existing_path,
    _normalise_tracking,
    _pdf2image_kwargs,
    _resolve_poppler_bin_dir,
    _resolve_tesseract_cmd,
    _status_log,
)

from .asn_parser import _parse_shipment_group, parse_asn

from .matcher import (
    _build_match_failure_message,
    _build_match_report,
    _match_pack,
    _pack_debug_label,
    _row_for_report,
    build_pack_indexes,
)
from .ocr import _extract_page_identifiers, _ocr_image, _shipping_page_to_bytes

from .renderers import (
    _bytes_to_fitz,
    format_michaels_item_number,
    format_sscc_groups,
    hard_wrap,
    normalize_sscc,
    render_gs1_label_page,
    render_no_xml_match_page,
    render_packing_list_pages,
    wrap_text,
)

OCR_PAGE_BATCH_SIZE = 16

def _render_shipping_label_first(
    fitz_doc: fitz.Document,
    shipping_pdf_path: str,
    all_packs: List[Pack],
    by_tracking: Dict[str, Pack],
    by_po: Dict[str, List[Pack]],
    by_store: Dict[str, List[Pack]],
    by_po_store: Dict[Tuple[str, str], List[Pack]],
    out_pdf: str,
    ocr_dpi: int,
    group_by_shipping_pdf: bool = True,
    progress_callback: Optional[Any] = None,
    execution_state: Optional[Any] = None,
) -> Dict[str, Any]:
    owned_documents: List[fitz.Document] = [fitz.open()]
    try:
        return _render_shipping_label_first_with_output(
            fitz_doc=fitz_doc,
            shipping_pdf_path=shipping_pdf_path,
            all_packs=all_packs,
            by_tracking=by_tracking,
            by_po=by_po,
            by_store=by_store,
            by_po_store=by_po_store,
            out_pdf=out_pdf,
            ocr_dpi=ocr_dpi,
            group_by_shipping_pdf=group_by_shipping_pdf,
            progress_callback=progress_callback,
            out_doc=owned_documents[0],
            owned_documents=owned_documents,
            execution_state=execution_state,
        )
    finally:
        for document in owned_documents:
            if not document.is_closed:
                document.close()


def _render_shipping_label_first_with_output(
    fitz_doc: fitz.Document,
    shipping_pdf_path: str,
    all_packs: List[Pack],
    by_tracking: Dict[str, Pack],
    by_po: Dict[str, List[Pack]],
    by_store: Dict[str, List[Pack]],
    by_po_store: Dict[Tuple[str, str], List[Pack]],
    out_pdf: str,
    ocr_dpi: int,
    group_by_shipping_pdf: bool,
    progress_callback: Optional[Any],
    out_doc: fitz.Document,
    owned_documents: List[fitz.Document],
    execution_state: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Iterate shipping label pages one by one.
    For each page:
      1. OCR → tracking / PO / store
      2. Look up matching XML pack  (tracking → PO → store)
      3. Emit: shipping page  →  GS1 label  →  packing list

    Uses fitz (PyMuPDF) for final assembly and avoids cross-document resource
    cross-linking bugs that corrupt page ordering when merging mixed sources.
    """
    n_pages = fitz_doc.page_count
    _status_log(f"  Shipping PDF has {n_pages} page(s). OCR-ing at {ocr_dpi} DPI...")

    pdf2image_kwargs = _pdf2image_kwargs()
    total = n_pages
    if progress_callback:
        progress_callback(f"Preparing {n_pages} shipping-label pages against {len(all_packs)} XML packing lists...")

    # ── Phase 1: Parallel OCR ─────────────────────────────────────────────
    _status_log(f"  Running OCR on {total} page(s) in parallel…")
    ocr_done  = [0]
    ocr_lock  = threading.Lock()

    def _ocr_one_page(args: Tuple[int, Any]) -> Tuple[int, str, str, str]:
        page_idx, img = args
        try:
            raw_text = _ocr_image(img)
            tracking, po, store = _extract_page_identifiers(raw_text)
            if not tracking and not po and not store:
                _status_log(f"  Page {page_idx+1}: nothing at {ocr_dpi} DPI, retrying at 300…")
                hd_imgs = convert_from_path(
                    shipping_pdf_path, dpi=300,
                    first_page=page_idx + 1, last_page=page_idx + 1,
                    grayscale=True,
                    **pdf2image_kwargs,
                )
                try:
                    if hd_imgs:
                        raw_text = _ocr_image(hd_imgs[0])
                        tracking, po, store = _extract_page_identifiers(raw_text)
                finally:
                    for hd_img in hd_imgs:
                        close = getattr(hd_img, "close", None)
                        if callable(close):
                            close()
            with ocr_lock:
                ocr_done[0] += 1
                done = ocr_done[0]
            if progress_callback:
                progress_callback(f"Scanning labels: {done} of {total} pages OCR'd…")
            result = (page_idx, tracking, po, store)
            if execution_state:
                execution_state.save_ocr(result)
            return result
        finally:
            close = getattr(img, "close", None)
            if callable(close):
                close()

    _status_log(f"  Running OCR on {total} page(s) in batches…")
    ocr_results: List[Tuple[int, str, str, str]] = []
    for first_page in range(1, n_pages + 1, OCR_PAGE_BATCH_SIZE):
        last_page = min(first_page + OCR_PAGE_BATCH_SIZE - 1, n_pages)
        if execution_state:
            cached = [execution_state.cached_ocr(index) for index in range(first_page - 1, last_page)]
            if all(result is not None for result in cached):
                ocr_results.extend(cached)
                ocr_done[0] += len(cached)
                if progress_callback:
                    progress_callback(f"Scanning labels: {ocr_done[0]} of {total} pages OCR'd (saved checkpoints)...")
                continue
        # Grayscale reduces OCR buffers only; printable shipping pages use their
        # separate, unchanged 200-DPI renderer in ocr._shipping_page_to_bytes.
        images = convert_from_path(
            shipping_pdf_path,
            dpi=ocr_dpi,
            first_page=first_page,
            last_page=last_page,
            grayscale=True,
            **pdf2image_kwargs,
        )
        try:
            page_args = []
            for offset, image in enumerate(images):
                page_idx = first_page - 1 + offset
                saved = execution_state.cached_ocr(page_idx) if execution_state else None
                if saved is not None:
                    ocr_results.append(saved)
                    ocr_done[0] += 1
                else:
                    page_args.append((page_idx, image))
            with ThreadPoolExecutor(max_workers=min(4, len(images))) as executor:
                ocr_results.extend(executor.map(_ocr_one_page, page_args))
        finally:
            for image in images:
                close = getattr(image, "close", None)
                if callable(close):
                    close()

    ocr_results.sort(key=lambda result: result[0])
    if execution_state:
        planned_matches = [(index, _match_pack(tracking=tracking, po=po, store=store,
                           by_tracking=by_tracking, by_po=by_po, by_store=by_store, by_po_store=by_po_store)[0])
                           for index, tracking, po, store in ocr_results]
        execution_state.plan(planned_matches, fitz_doc, {execution_state.key(pack): index for index, pack in enumerate(all_packs)})

    # ── Phase 2: Sequential match + render ───────────────────────────────
    used_pack_ssccs: set[str] = set()
    matched_page_by_sscc: Dict[str, int] = {}
    unmatched_pages: List[int] = []
    unmatched_details: List[PageOcrData] = []
    duplicate_messages: List[str] = []
    report_rows: List[Dict[str, Any]] = []
    bundle_ranges: List[Dict[str, int]] = []
    xml_order_by_pack = {
        (pack.sscc.strip(), pack.po.strip(), pack.store.strip()): index
        for index, pack in enumerate(all_packs)
    }
    order_index = 0
    reused_orders = 0
    new_orders = 0

    def build_progress(checked, action=''):
        if progress_callback:
            progress_callback(f'Assembling documents: {checked} of {total} shipping pages checked — '
                              f'{reused_orders} saved orders reused; {new_orders} newly generated. {action}'.strip())

    for page_idx, tracking, po, store in ocr_results:
        # ── Match to XML pack ─────────────────────────────────────────────
        pack, match_method = _match_pack(
            tracking=tracking,
            po=po,
            store=store,
            by_tracking=by_tracking,
            by_po=by_po,
            by_store=by_store,
            by_po_store=by_po_store,
        )
        if execution_state and page_idx in execution_state.duplicate_pages:
            report_rows.append(_row_for_report(page_idx+1,'reused',tracking,po,store,pack,match_method,'Already included in this week; no new output or order number.'))
            continue

        # ── Log ───────────────────────────────────────────────────────────
        ocr_tag = tracking or (f"PO={po}" if po else "") or (f"store={store}" if store else "") or "⚠ nothing"
        page_data = PageOcrData(page_idx=page_idx, tracking=tracking, po=po, store=store)

        # ── Progress callback ─────────────────────────────────────────────
        build_progress(page_idx)

        if pack and pack.sscc in matched_page_by_sscc:
            first_page = matched_page_by_sscc[pack.sscc]
            duplicate_note = f"Duplicate of label page {first_page}"
            duplicate_messages.append(
                f"- Label page {page_idx + 1} duplicated XML pack already used by label page {first_page}: "
                f"{_pack_debug_label(pack)}"
            )
            report_rows.append(
                _row_for_report(page_idx + 1, "duplicate", tracking, po, store, pack, match_method, duplicate_note)
            )
            unmatched_pages.append(page_idx + 1)
            unmatched_details.append(page_data)
            _status_log(
                f"  Page {page_idx+1:>3}  OCR={ocr_tag:<22}  →  ⚠ duplicate XML match "
                f"(already used on page {first_page})"
            )
            pack = None
        elif pack:
            matched_page_by_sscc[pack.sscc] = page_idx + 1
            order_index += 1
            report_rows.append(
                _row_for_report(page_idx + 1, "matched", tracking, po, store, pack, match_method, "Matched successfully")
            )
            _status_log(
                f"  Page {page_idx+1:>3}  OCR={ocr_tag:<22}  →  PO={pack.po}  store={pack.store}"
                f"  [{match_method}]"
            )
            used_pack_ssccs.add(pack.sscc)
        else:
            report_rows.append(
                _row_for_report(page_idx + 1, "unmatched", tracking, po, store, None, "", "No XML pack matched this label")
            )
            unmatched_pages.append(page_idx + 1)
            unmatched_details.append(page_data)
            _status_log(f"  Page {page_idx+1:>3}  OCR={ocr_tag:<22}  →  ⚠ no XML match")

        # Missing matches are pending work, not printable placeholder orders.
        # Continue to collect valid matches instead of rejecting their output.
        if pack is None:
            continue

        # ── 1. Shipping page — rasterised, guaranteed exactly one page ────
        bundle_start = out_doc.page_count
        saved_bundle = execution_state.bundle(pack) if execution_state else None
        if saved_bundle:
            _insert_pdf_bytes(out_doc, saved_bundle)
            reused_orders += 1
            bundle_ranges.append({"label_page": page_idx + 1, "rank": execution_state.number(pack),
                                  "from_page": bundle_start, "to_page": out_doc.page_count - 1})
            continue
        build_progress(page_idx, f'Generating new order for shipping page {page_idx + 1}.')
        ship_bytes = _shipping_page_to_bytes(fitz_doc, page_idx)
        _insert_pdf_bytes(out_doc, ship_bytes, from_page=0, to_page=0)

        # ── 2. GS1 label — always exactly one page ────────────────────────
        pack_key = (pack.sscc.strip(), pack.po.strip(), pack.store.strip())
        render_order_index = (
            order_index if group_by_shipping_pdf
            else xml_order_by_pack.get(pack_key, order_index - 1) + 1
        )
        if execution_state:
            render_order_index = execution_state.number(pack)
        numbering_total = execution_state.numbering_total if execution_state else total
        gs1_bytes = render_gs1_label_page(pack, order_index=render_order_index, total_orders=numbering_total)
        _insert_pdf_bytes(out_doc, gs1_bytes, from_page=0, to_page=0)

        # ── 3. Packing list — one or more pages ───────────────────────────
        pl_bytes = render_packing_list_pages(pack, order_index=render_order_index, total_orders=numbering_total)
        _insert_pdf_bytes(out_doc, pl_bytes)
        if execution_state:
            with fitz.open() as bundle_doc:
                bundle_doc.insert_pdf(out_doc, from_page=bundle_start, to_page=out_doc.page_count - 1)
                execution_state.save_bundle(pack, bundle_doc.tobytes(garbage=4, deflate=True))
        new_orders += 1
        bundle_ranges.append({"label_page": page_idx + 1, "rank": render_order_index,
                              "from_page": bundle_start, "to_page": out_doc.page_count - 1})

    build_progress(total)
    unused_packs = []
    seen_unused_ssccs: set[str] = set()
    for pack in all_packs:
        if pack.sscc in used_pack_ssccs or pack.sscc in seen_unused_ssccs:
            continue
        seen_unused_ssccs.add(pack.sscc)
        unused_packs.append(pack)

    if unmatched_pages:
        _status_log(
            f"\n⚠  {len(unmatched_pages)} shipping page(s) had no XML match: "
            f"{unmatched_pages}"
        )
    if unused_packs:
        _status_log(
            f"\n⚠  {len(unused_packs)} XML pack(s) had no shipping label page: "
            f"{[_pack_debug_label(pack) for pack in unused_packs[:10]]}"
        )

    output_order = "Uploaded PDF order" if group_by_shipping_pdf else "ASN XML order"
    report = _build_match_report(
        report_rows,
        all_packs,
        used_pack_ssccs,
        n_pages,
        output_order=output_order,
        require_all_xml_packs=False,
    )

    if duplicate_messages:
        raise MatchFailureError(
            _build_match_failure_message(
                unmatched_details,
                all_packs,
                used_pack_ssccs,
                duplicate_messages=duplicate_messages,
            ),
            report=report,
        )

    report["summary"]["pending_pages"] = len(unmatched_pages)
    report['summary']['reused_packing_lists'] = reused_orders
    report['summary']['new_packing_lists'] = new_orders
    report["summary"]["partial_output"] = bool(unmatched_pages)
    if execution_state and execution_state.run.get('weekly'):
        report['summary']['reused_source_pages'] = len(execution_state.duplicate_pages)
        report['summary']['success'] = not unmatched_pages
    if not bundle_ranges:
        return report

    if not group_by_shipping_pdf:
        xml_order_doc = fitz.open()
        owned_documents.append(xml_order_doc)
        next_output_page = 0
        for bundle in sorted(bundle_ranges, key=lambda item: item["rank"]):
            from_page = bundle["from_page"]
            to_page = bundle["to_page"]
            xml_order_doc.insert_pdf(out_doc, from_page=from_page, to_page=to_page)
            bundle["final_from_page"] = next_output_page
            bundle["final_to_page"] = next_output_page + (to_page - from_page)
            next_output_page = bundle["final_to_page"] + 1
        out_doc = xml_order_doc
    else:
        for bundle in bundle_ranges:
            bundle["final_from_page"] = bundle["from_page"]
            bundle["final_to_page"] = bundle["to_page"]

    output_range_by_label = {bundle["label_page"]: bundle for bundle in bundle_ranges}
    for row in report_rows:
        bundle = output_range_by_label.get(int(row.get("label_page") or 0))
        if bundle:
            row["output_start_page"] = bundle["final_from_page"] + 1
            row["output_end_page"] = bundle["final_to_page"] + 1

    if progress_callback:
        progress_callback(f"Saving {out_doc.page_count} output pages...")
    out_doc.save(out_pdf, garbage=4, deflate=True)
    _status_log(f"\n✓  Saved {len(bundle_ranges)} matched order(s); {len(unmatched_pages)} shipping page(s) pending.")
    return report


def _insert_pdf_bytes(
    target: fitz.Document,
    pdf_bytes: bytes,
    *,
    from_page: Optional[int] = None,
    to_page: Optional[int] = None,
) -> None:
    source = _bytes_to_fitz(pdf_bytes)
    try:
        options: Dict[str, int] = {}
        if from_page is not None:
            options["from_page"] = from_page
        if to_page is not None:
            options["to_page"] = to_page
        target.insert_pdf(source, **options)
    finally:
        source.close()


# ===========================================================================
# Public API
# ===========================================================================

def run_pipeline(
    xml_paths: List[str],
    out_pdf: str,
    shipping_pdf_path: Optional[str] = None,
    ocr_dpi: int = 200,
    group_by_shipping_pdf: bool = True,
    progress_callback: Optional[Any] = None,
    execution_state: Optional[Any] = None,
) -> Dict[str, Any]:
    all_packs: List[Pack] = []
    for index, xp in enumerate(xml_paths, start=1):
        if progress_callback:
            progress_callback(f"Reading XML file {index} of {len(xml_paths)}...")
        _status_log(f"Parsing XML: {xp}")
        _orders, packs = parse_asn(xp, **({"retain_duplicates": True} if execution_state else {}))
        all_packs.extend(packs)

    if execution_state:
        execution_state.validate_sources(all_packs)
    # Deduplicate by (sscc, po, store)
    seen_keys: set = set()
    deduped: List[Pack] = []
    for p in all_packs:
        key = (p.sscc.strip(), p.po.strip(), p.store.strip())
        if key not in seen_keys:
            seen_keys.add(key)
            deduped.append(p)
    if len(deduped) < len(all_packs):
        _status_log(f"  Removed {len(all_packs) - len(deduped)} duplicate pack(s).")
    all_packs = deduped
    _status_log(f"  Total packs in XML: {len(all_packs)}")
    if progress_callback:
        progress_callback(f"Loaded {len(all_packs)} XML packing lists. Preparing the shipping labels...")

    if shipping_pdf_path:
        by_tracking, by_po, by_store, by_po_store = build_pack_indexes(all_packs)
        fitz_doc = fitz.open(shipping_pdf_path)
        _status_log(f"\nRendering output PDF: {out_pdf}")
        try:
            report = _render_shipping_label_first(
                fitz_doc           = fitz_doc,
                shipping_pdf_path  = shipping_pdf_path,
                all_packs          = all_packs,
                by_tracking        = by_tracking,
                by_po              = by_po,
                by_store           = by_store,
                by_po_store        = by_po_store,
                out_pdf            = out_pdf,
                ocr_dpi            = ocr_dpi,
                group_by_shipping_pdf = group_by_shipping_pdf,
                progress_callback  = progress_callback,
                execution_state = execution_state,
            )
        finally:
            fitz_doc.close()
    else:
        # No shipping PDF — just GS1 + packing list, assembled with fitz
        _status_log(f"Rendering output PDF (no shipping labels): {out_pdf}")
        out_doc = fitz.open()
        total   = len(all_packs)
        report_rows: List[Dict[str, Any]] = []
        for i, pack in enumerate(all_packs, start=1):
            gs1_bytes = render_gs1_label_page(pack, order_index=i, total_orders=total)
            gs1_fitz  = _bytes_to_fitz(gs1_bytes)
            out_doc.insert_pdf(gs1_fitz, from_page=0, to_page=0)
            gs1_fitz.close()
            pl_bytes = render_packing_list_pages(pack, order_index=i, total_orders=total)
            pl_fitz  = _bytes_to_fitz(pl_bytes)
            out_doc.insert_pdf(pl_fitz)
            pl_fitz.close()
            report_rows.append(
                _row_for_report(i, "matched", "", pack.po, pack.store, pack, "No shipping PDF", "Generated from XML only")
            )
        out_doc.save(out_pdf, garbage=4, deflate=True)
        out_doc.close()
        report = _build_match_report(report_rows, all_packs, {p.sscc for p in all_packs}, len(report_rows))

    _status_log(f"✓  Done → {out_pdf}")
    return report


# ===========================================================================
# CLI C:\Users\JDID Employee\Downloads\label-app\label-app\src\label_pipeline.py
# ===========================================================================

def main(argv: Optional[List[str]] = None) -> None:
    parser = argparse.ArgumentParser(
        description="Generate label + packing list PDF from ASN XML"
    )
    parser.add_argument("--xml",      nargs="+", required=True, help="ASN XML file(s)")
    parser.add_argument("--shipping", help="UPS shipping label PDF (image-based OK)")
    parser.add_argument("--out",      required=True, help="Output PDF path")
    parser.add_argument("--dpi",      type=int, default=300, help="OCR DPI (default 300)")
    parser.add_argument(
        "--asn-order",
        action="store_true",
        help="Arrange matched document groups in ASN XML order instead of shipping-PDF order",
    )
    args = parser.parse_args(argv)

    run_pipeline(
        xml_paths         = args.xml,
        out_pdf           = args.out,
        shipping_pdf_path = args.shipping,
        ocr_dpi           = args.dpi,
        group_by_shipping_pdf = not args.asn_order,
    )


if __name__ == "__main__":
    main()
