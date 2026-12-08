"""Result polling, Michaels/KeHE generation, and KeHE render routes."""

from __future__ import annotations

import copy
import shutil
import tempfile
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from starlette.background import BackgroundTask

from labelkit.document_rules import pallet_plan
from labelkit.directory_store import _sync_kehe_dc_directory_for_pipeline
from labelkit.file_operations import (
    normalize_kit,
    save_upload_file,
    unique_upload_destination,
)
from labelkit.jobs import (
    RESULT_JOBS,
    RESULT_REPORTS,
    RESULT_JOBS_LOCK,
    create_result_job,
    release_result_download,
    run_kehe_generation_job,
    run_kehe_master_packing_list_render_job,
    run_kehe_pack_label_render_job,
    run_kehe_pallet_label_render_job,
    run_michaels_generation_job,
)
from labelkit.product_store import _datastore_load_product_master, _shared_product_master_file_read
from labelkit.reference_data import (
    _dedupe_product_master_rows,
    _kehe_product_master_rows,
    parse_product_master_json,
)
from labelkit.runtime import KIT_CONFIG, LOGGER, _require_permission, _request_actor
from pipelines.kehe_pipeline import (
    apply_product_master_to_mpl_draft,
    build_kehe_master_packing_list_draft,
    build_kehe_pack_label_draft,
    build_kehe_pallet_label_draft,
)


router = APIRouter()


def _get_job(result_id, request=None):
    local = RESULT_JOBS.get(result_id)
    if local is not None and not local.get('cloud_batch'):
        return local
    if request is not None:
        from labelkit.routes.michaels_temporary import cloud_enabled, temporary_result
        if cloud_enabled():
            remote = temporary_result(result_id, request)
            if remote is not None or (RESULT_JOBS.get(result_id) or {}).get('cloud_batch'):
                return remote
    job = local
    if job is None:
        from labelkit.routes.michaels_temporary import temporary_result
        job = temporary_result(result_id, request)
    if job and job.get('visit_active') and not job['visit_active']():
        return None
    return job


def _require_result_owner(request, job):
    if job and job.get('owner'):
        actor = _request_actor(request)
        identity = actor.get('user_id') or actor.get('email') or actor.get('name') or 'local'
        if job.get('owner') != identity:
            raise HTTPException(404, 'Generation result not found.')


def _result_pdf_response(result_id, path, saved=None, **kwargs):
    saved = saved or _get_job(result_id)
    if saved and saved.get('prepare_file'):
        try:
            saved['prepare_file'](path)
        except BaseException:
            saved['file_cleanup']()
            raise
        return FileResponse(path=path, background=BackgroundTask(saved['file_cleanup']), **kwargs)
    if saved and saved.get('download_acquire'):
        saved['download_acquire']()
        return FileResponse(path=path, background=BackgroundTask(saved['download_release']), **kwargs)
    if saved and saved.get("durable"):
        if not Path(path).is_file():
            raise HTTPException(404, "Saved output is missing. Review the saved files before starting another run.")
        return FileResponse(path=path, **kwargs)
    with RESULT_JOBS_LOCK:
        if result_id not in RESULT_JOBS or not Path(path).is_file():
            raise HTTPException(status_code=404, detail="This temporary result expired. Generate it again.")
        job = RESULT_JOBS[result_id]
        job["downloads"] = job.get("downloads", 0) + 1
    return FileResponse(path=path, background=BackgroundTask(release_result_download, result_id), **kwargs)


@router.get("/results/{result_id}/status")
def get_result_status(request: Request, result_id: str) -> JSONResponse:
    _require_permission(request, "view")
    job = _get_job(result_id, request)
    _require_result_owner(request, job)
    if job is None:
        raise HTTPException(status_code=404, detail="Generation result not found.")

    return JSONResponse(
        content={
            "result_id": result_id,
            "kit": job.get("kit"),
            "status": job.get("status", "processing"),
            "detail": job.get("detail", "Processing…"),
            "report": job.get("report"),
            "file_ready": bool(job.get("output_path")),
            "output_filename": job.get("output_filename"),
            "media_type": job.get("media_type", "application/pdf"),
            "preview_ready": bool(job.get("preview_path") or job.get("output_path")),
            "separate_output_names": job.get("separate_output_names", []),
        }
    )


@router.get("/results/{result_id}/report")
def get_result_report(request: Request, result_id: str) -> JSONResponse:
    _require_permission(request, "view")
    job = _get_job(result_id, request)
    _require_result_owner(request, job)
    if job is None:
        raise HTTPException(404, 'Match report not found.')
    report = RESULT_REPORTS.get(result_id)
    if report is None:
        job = _get_job(result_id, request)
        if job is not None:
            report = job.get("report")
    if report is None:
        raise HTTPException(status_code=404, detail="Match report not found.")
    return JSONResponse(content=report)


@router.get("/results/{result_id}/file")
def get_result_file(request: Request, result_id: str) -> FileResponse:
    _require_permission(request, "view")
    job = _get_job(result_id, request)
    _require_result_owner(request, job)
    if job is None:
        raise HTTPException(status_code=404, detail="Generated file not found.")
    if job.get("status") not in {"complete", "partial", "discarded"} or not job.get("output_path"):
        raise HTTPException(status_code=409, detail="PDF is not ready yet.")

    kit = str(job.get("kit") or "michaels")
    filename = (
        job.get("output_filename")
        or KIT_CONFIG.get(kit, KIT_CONFIG["michaels"])["output_filename"]
    )
    return _result_pdf_response(
        result_id, job["output_path"], saved=job,
        media_type=str(job.get("media_type") or "application/pdf"),
        filename=filename,
        headers={"Access-Control-Expose-Headers": "X-Result-Id"},
    )


@router.get("/results/{result_id}/preview")
def get_result_preview(request: Request, result_id: str) -> FileResponse:
    _require_permission(request, "view")
    job = _get_job(result_id, request)
    _require_result_owner(request, job)
    if job is None:
        raise HTTPException(status_code=404, detail="Generated preview not found.")
    preview_path = job.get("preview_path") or job.get("output_path")
    if job.get("status") not in {"complete", "partial", "discarded"} or not preview_path:
        raise HTTPException(status_code=409, detail="PDF preview is not ready yet.")
    return _result_pdf_response(
        result_id, preview_path, saved=job,
        media_type="application/pdf",
        filename="michaels_combined_preview.pdf",
        headers={"Access-Control-Expose-Headers": "X-Result-Id"},
    )


@router.post("/generate/{kit}")
async def generate_for_kit(
    kit: str,
    request: Request,
    xml_files: List[UploadFile] = File(...),
    pdf_files: Optional[List[UploadFile]] = File(default=None),
    mode: Optional[str] = Form(default="xml"),
    group_by_pdf: bool = Form(default=True),
) -> JSONResponse:
    _require_permission(request, "generate")
    kit = normalize_kit(kit)
    if kit not in KIT_CONFIG:
        raise HTTPException(status_code=404, detail="Unknown label kit. Use 'michaels' or 'kehe'.")
    if not xml_files:
        raise HTTPException(status_code=400, detail="At least one XML file is required.")
    if kit == "michaels" and not pdf_files:
        raise HTTPException(status_code=400, detail="Michaels requires at least one shipping-label PDF file.")

    # mode is accepted for compatibility with older frontend bundles.
    _ = mode

    temp_dir = Path(tempfile.mkdtemp(prefix=KIT_CONFIG[kit]["temp_prefix"]))
    try:
        xml_paths: List[str] = []
        pdf_paths: List[str] = []
        pdf_display_names: List[str] = []
        reserved_upload_names: set[str] = set()

        for upload in xml_files:
            if not (upload.filename or "").lower().endswith(".xml"):
                raise HTTPException(status_code=400, detail=f"Invalid XML file: {upload.filename}")
            out_path = unique_upload_destination(
                temp_dir,
                upload.filename or "input.xml",
                reserved_upload_names,
            )
            await save_upload_file(upload, out_path)
            xml_paths.append(str(out_path))

        if pdf_files:
            for upload in pdf_files:
                if not (upload.filename or "").lower().endswith(".pdf"):
                    raise HTTPException(status_code=400, detail=f"Invalid PDF file: {upload.filename}")
                display_name = (upload.filename or "label.pdf").replace("\\", "/").rsplit("/", 1)[-1]
                pdf_display_names.append(display_name.strip() or "label.pdf")
                out_path = unique_upload_destination(
                    temp_dir,
                    upload.filename or "label.pdf",
                    reserved_upload_names,
                )
                await save_upload_file(upload, out_path)
                pdf_paths.append(str(out_path))

        result_id = create_result_job(temp_dir, kit)
        if kit == "michaels":
            worker = threading.Thread(
                target=run_michaels_generation_job,
                args=(result_id, xml_paths, pdf_paths, group_by_pdf, pdf_display_names),
                daemon=True,
            )
        else:
            worker = threading.Thread(
                target=run_kehe_generation_job,
                args=(result_id, xml_paths),
                daemon=True,
            )
        worker.start()

        return JSONResponse(
            content={
                "result_id": result_id,
                "kit": kit,
                "status": "processing",
                "detail": f"{KIT_CONFIG[kit]['label']} generation started…",
            },
            headers={
                "X-Result-Id": result_id,
                "Access-Control-Expose-Headers": "X-Result-Id",
            },
        )
    except HTTPException:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise
    except Exception as exc:
        shutil.rmtree(temp_dir, ignore_errors=True)
        return JSONResponse(status_code=500, content={"detail": str(exc)})


async def _with_kehe_prepare_xml_files(
    xml_files: List[UploadFile],
    *,
    temp_prefix: str,
    error_message: str,
    operation: Callable[[List[str]], Dict[str, Any]],
) -> JSONResponse:
    if not xml_files:
        raise HTTPException(status_code=400, detail="At least one XML file is required.")
    temp_dir = Path(tempfile.mkdtemp(prefix=temp_prefix))
    try:
        xml_paths: List[str] = []
        reserved_names: set[str] = set()
        for upload in xml_files:
            if not (upload.filename or "").lower().endswith(".xml"):
                raise HTTPException(status_code=400, detail=f"Invalid XML file: {upload.filename}")
            out_path = unique_upload_destination(temp_dir, upload.filename or "input.xml", reserved_names)
            await save_upload_file(upload, out_path)
            xml_paths.append(str(out_path))
        return JSONResponse(content=operation(xml_paths))
    except HTTPException:
        raise
    except Exception as exc:
        LOGGER.exception("%s", error_message)
        raise HTTPException(status_code=500, detail=f"{error_message}: {str(exc)}") from exc
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


@router.post("/prepare/kehe/pallet-label")
async def prepare_kehe_pallet_label(
    request: Request,
    xml_files: List[UploadFile] = File(...),
) -> JSONResponse:
    _require_permission(request, "generate")
    def build_draft(xml_paths: List[str]) -> Dict[str, Any]:
        _sync_kehe_dc_directory_for_pipeline(request)
        draft = build_kehe_pallet_label_draft(xml_paths)
        draft["extracted_headers"] = [
            {
                "source_file": pallet.get("id", ""),
                "customer_po_numbers": pallet.get("customer_po_numbers", ""),
                "pro_number": pallet.get("pro_number", ""),
                "bol_number": pallet.get("bol_number", ""),
                "ship_date": pallet.get("date", ""),
                "expected_delivery_date": pallet.get("expected_delivery_date", ""),
                "carrier": pallet.get("carrier", ""),
                "total_weight": "",
                "carton_count": pallet.get("carton_count", ""),
                "total_pallets": pallet.get("total_pallets", ""),
                "ship_via": pallet.get("carrier", ""),
                "dc": pallet.get("dc", ""),
                "ship_to_name": (pallet.get("ship_to") or "").split("\n")[0],
            }
            for pallet in (draft.get("pallets") or [])
        ]
        return draft

    return await _with_kehe_prepare_xml_files(
        xml_files,
        temp_prefix="kehe_pallet_prepare_",
        error_message="Error preparing pallet label draft",
        operation=build_draft,
    )


def _prepare_product_rows(request, product_master_json):
    rows = parse_product_master_json(product_master_json)
    if not rows:
        rows = _datastore_load_product_master(request)
        if rows is None:
            rows = _shared_product_master_file_read()
    return _kehe_product_master_rows(rows)


@router.post("/prepare/kehe/master-packing-list")
async def prepare_kehe_master_packing_list(
    request: Request,
    xml_files: List[UploadFile] = File(...),
    product_master_json: Optional[str] = Form(default="[]"),
) -> JSONResponse:
    _require_permission(request, "generate")

    def build_draft(xml_paths: List[str]) -> Dict[str, Any]:
        product_master_rows = _prepare_product_rows(request, product_master_json)
        _sync_kehe_dc_directory_for_pipeline(request)
        draft = build_kehe_master_packing_list_draft(xml_paths, product_master_rows=product_master_rows)
        # Attach extracted_headers for the frontend Extracted Data table
        draft["extracted_headers"] = [
            {
                "source_file":             (m.get("source_files") or [""])[0],
                "customer_po_numbers":     m.get("customer_po_number", ""),
                "pro_number":              m.get("pro_number", ""),
                "bol_number":              "",
                "ship_date":               m.get("est_ship_date", ""),
                "expected_delivery_date":  m.get("expected_delivery_date", ""),
                "carrier":                 m.get("ship_via", ""),
                "total_weight":            m.get("total_weight", ""),
                "carton_count":            str(len(m.get("items") or [])),
                "total_pallets":           m.get("total_pallets", ""),
                "ship_via":                m.get("ship_via", ""),
                "dc":                      m.get("dc", ""),
                "ship_to_name":            (m.get("ship_to") or "").split("\n")[0],
            }
            for m in (draft.get("packing_lists") or [])
        ]
        return draft

    return await _with_kehe_prepare_xml_files(
        xml_files,
        temp_prefix="kehe_mpl_prepare_",
        error_message="Error preparing master packing list draft",
        operation=build_draft,
    )


@router.post("/prepare/kehe/pack-labels")
async def prepare_kehe_pack_labels(
    request: Request,
    xml_files: List[UploadFile] = File(...),
    product_master_json: Optional[str] = Form(default="[]"),
) -> JSONResponse:
    _require_permission(request, "generate")

    def build_draft(xml_paths: List[str]) -> Dict[str, Any]:
        product_master_rows = _prepare_product_rows(request, product_master_json)
        _sync_kehe_dc_directory_for_pipeline(request)
        return build_kehe_pack_label_draft(xml_paths, product_master_rows=product_master_rows)

    return await _with_kehe_prepare_xml_files(
        xml_files,
        temp_prefix="kehe_pack_labels_prepare_",
        error_message="Error preparing pack label draft",
        operation=build_draft,
    )


def _refresh_mpl_render_product_master(
    request: Request,
    draft: Dict[str, Any],
) -> Dict[str, Any]:
    """Attach authoritative Product Master rows before starting an MPL render.

    Saved and open drafts can contain an older Product Master snapshot. The
    render worker must use the same current Datastore rows shown in the Product
    Master editor so a valid Each GTIN is not cleared by stale draft data.
    """
    refreshed_draft = copy.deepcopy(draft)
    reviewed = refreshed_draft.get("reviewed_product_master")
    if isinstance(reviewed, list):
        product_master_rows = reviewed
    else:
        product_master_rows = _datastore_load_product_master(request)
        if product_master_rows is None:
            product_master_rows = _shared_product_master_file_read()
    refreshed_draft["product_master"] = _dedupe_product_master_rows(product_master_rows)
    apply_product_master_to_mpl_draft(refreshed_draft, force=False)
    for mpl in refreshed_draft.get("packing_lists") or []:
        plan = pallet_plan(mpl, refreshed_draft["product_master"])
        previous = mpl.get("_tihi_snapshot") or {}
        images = {entry.get("pallet_label"): entry.get("image_data_url", "") for entry in previous.get("entries") or []} if previous.get("source_signature") == plan["signature"] else {}
        for entry in plan["entries"]:
            entry["image_data_url"] = images.get(entry["pallet_label"], "")
        mpl["_tihi_snapshot"] = {"constraints": plan["constraints"], "entries": plan["entries"], "warnings": plan["warnings"]}
        mpl["_pallet_dimensions"] = plan["mpl"]["_pallet_dimensions"]
        mpl["_pallet_tihi"] = plan["mpl"]["_pallet_tihi"]
    return refreshed_draft


def _start_document_render(kit, draft, worker):
    config = KIT_CONFIG[kit]
    temp_dir = Path(tempfile.mkdtemp(prefix=config["temp_prefix"]))
    result_id = create_result_job(temp_dir, kit, output_filename=config["output_filename"])
    try:
        threading.Thread(target=worker, args=(result_id, draft), daemon=True).start()
    except Exception:
        with RESULT_JOBS_LOCK:
            RESULT_JOBS.pop(result_id, None)
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise
    return JSONResponse(
        content={"result_id": result_id, "kit": kit, "status": "processing",
                 "detail": f"{config['label']} generation started…"},
        headers={"X-Result-Id": result_id, "Access-Control-Expose-Headers": "X-Result-Id"},
    )


@router.post("/render/kehe/pallet-label")
async def render_kehe_pallet_label_endpoint(request: Request, draft: Dict[str, Any]) -> JSONResponse:
    _require_permission(request, "generate")
    return _start_document_render("kehe_pallet_label", draft, run_kehe_pallet_label_render_job)


@router.post("/render/kehe/master-packing-list")
async def render_kehe_master_packing_list_endpoint(request: Request, draft: Dict[str, Any]) -> JSONResponse:
    _require_permission(request, "generate")
    return _start_document_render("kehe_master_packing_list", _refresh_mpl_render_product_master(request, draft),
                                  run_kehe_master_packing_list_render_job)


@router.post("/render/kehe/pack-labels")
async def render_kehe_pack_labels_endpoint(request: Request, draft: Dict[str, Any]) -> JSONResponse:
    _require_permission(request, "generate")
    return _start_document_render("kehe_pack_labels", draft, run_kehe_pack_label_render_job)
