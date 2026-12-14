"""Explicit generated-file Save/Move actions, independent of draft saving."""

import copy
import json
import re
import tempfile
from pathlib import Path

import pymupdf
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response

from labelkit import workdrive as wd
from labelkit import workdrive_local
from labelkit.audit_log import _audit_log_append
from labelkit.draft_store import (
    _mpl_drafts_read,
    _mpl_drafts_write,
    _mpl_drafts_datastore_table,
    _datastore_row_to_mpl_draft,
)
from labelkit.runtime import (
    _require_permission,
    _request_actor,
    _init_catalyst_app,
    MPL_DRAFTS_TABLE,
    _datastore_get_raw_rows,
    data_write_lock,
    _now_iso,
)
from labelkit.routes.generation import _refresh_mpl_render_product_master
from pipelines.kehe_pipeline import render_kehe_master_packing_list_pdf

router = APIRouter(prefix="/api/workdrive", tags=["WorkDrive generated files"])


def services(request):
    # Check the connection before rendering or staging a new transfer.
    repo = wd.Repository(request)
    client = workdrive_local.LocalDrive() if workdrive_local.enabled() else wd.WorkDrive(request)
    return repo, client


def owned(request, value, allow_saved=False):
    actor = _request_actor(request)
    if value.get("owner") != (actor.get("user_id") or actor.get("email") or "local") and not (
        allow_saved and value.get("file_id")
    ):
        raise HTTPException(404, "Transfer not found.")


def record(request, draft_id):
    value = next((row for row in _mpl_drafts_read(request, "MPL") if str(row["id"]) == draft_id), None)
    if value is None:
        raise HTTPException(404, "Saved packing list not found.")
    if value.get("storage_error"):
        raise HTTPException(422, "This saved packing list is unreadable. It has been preserved.")
    return value


def fingerprint(value):
    return wd.sha(wd.canonical(value).encode())


def validate_file(stream, extension):
    if extension == ".pdf":
        try:
            with pymupdf.open(stream=stream.read(), filetype="pdf") as doc:
                if doc.needs_pass or doc.page_count < 1:
                    raise HTTPException(400, "Choose an unencrypted generated PDF with printable pages.")
        except (pymupdf.FileDataError, ValueError) as error:
            raise HTTPException(400, "This generated PDF could not be read. No transfer started.") from error
    elif extension == ".zip":
        # Validate directory metadata without extracting or expanding the files.
        import zipfile

        try:
            with zipfile.ZipFile(stream) as archive:
                if not archive.infolist() or any(
                    item.is_dir()
                    or "/" in item.filename
                    or "\\" in item.filename
                    or not item.filename.lower().endswith(".pdf")
                    for item in archive.infolist()
                ):
                    raise ValueError("Expected flat PDF parts")
        except (ValueError, zipfile.BadZipFile) as error:
            raise HTTPException(400, "Choose a generated label ZIP containing PDF parts.") from error
    else:
        raise HTTPException(400, "Only generated PDFs and label ZIPs can be saved.")
    stream.seek(0)


@router.get("/status")
def status(request: Request):
    _require_permission(request, "generate")
    repo, client = services(request)
    if repo.cloud:
        try:
            repo.app.datastore().table(wd.TABLE).get_paged_rows(max_rows=1)
            repo.app.stratus().bucket(wd.BUCKET).get_details()
        except Exception as error:
            raise HTTPException(503, "WorkDrive transfer storage is not ready. Contact an administrator.") from error
    destinations = {}
    for kind, key in wd.FOLDERS.items():
        folder = client.info(key)
        if not folder.get("is_folder") or folder.get("parent_id") != wd.ROOT_FOLDER:
            raise HTTPException(503, "A configured WorkDrive destination is no longer under JDI Label Kit.")
        destinations[kind] = folder.get("name")
    return dict(ready=True, destinations=destinations, local_test=workdrive_local.enabled())


@router.get("/local-files/{key}")
def local_file(request: Request, key: str):
    _require_permission(request, "generate")
    client = workdrive_local.LocalDrive()
    info, path = client.info(key), client.path(key)
    return FileResponse(
        path,
        media_type="application/zip" if info["name"].endswith(".zip") else "application/pdf",
        filename=info["name"],
        content_disposition_type="inline",
        headers={"Cache-Control": "no-store"},
    )


@router.get("/transfers")
def transfers(request: Request):
    _require_permission(request, "generate")
    actor = _request_actor(request)
    owner = actor.get("user_id") or actor.get("email") or "local"
    return dict(
        transfers=sorted(
            [wd.public(value) for value in wd.Repository(request).all() if value["owner"] == owner],
            key=lambda value: value["created_at"],
            reverse=True,
        )
    )


@router.post("/prepare")
def prepare_file(
    request: Request,
    file: UploadFile = File(...),
    kind: str = Form(...),
    reference: str = Form(...),
    variant: str = Form(""),
    customer: str = Form(""),
):
    _require_permission(request, "generate")
    try:
        wd.identity(kind, reference, variant, customer)
        extension = Path(file.filename or "").suffix.lower()
        validate_file(file.file, extension)
        repo, _ = services(request)
        return wd.prepare(
            repo, file.file, kind, reference.strip(), variant, customer, _request_actor(request), extension
        )
    finally:
        file.file.close()


@router.post("/orders/prepare")
def prepare_orders(request: Request, manifest: str = Form(...), batch: str = Form(...), files: list[UploadFile] = File(...)):
    _require_permission(request, "generate")
    from labelkit import order_storage
    try:
        if len(manifest.encode()) > 10 * 1024 * 1024 or len(files) > 300:
            raise HTTPException(400, "The approved order archive is too large.")
        try:
            value = json.loads(manifest)
        except ValueError as error:
            raise HTTPException(400, "The approved-order manifest cannot be read.") from error
        if not isinstance(value, dict):
            raise HTTPException(400, "Provide approved order details.")
        repo, client = services(request)
        return order_storage.prepare(repo, client, value, files, _request_actor(request), batch)
    finally:
        for file in files:
            file.file.close()


@router.post("/saved/{draft_id}/prepare")
def prepare_saved(request: Request, draft_id: str, payload: dict):
    _require_permission(request, "generate")
    repo, _ = services(request)
    with data_write_lock():
        saved = copy.deepcopy(record(request, draft_id))
    if payload.get("expected_revision") != int(saved.get("revision") or 0):
        raise HTTPException(409, "This packing list changed. Refresh the saved list before transferring it.")
    draft = _refresh_mpl_render_product_master(request, saved["draft"])
    lists = draft.get("packing_lists") or []
    reference = str(payload.get("reference") or (lists[0].get("order_no") if lists else "") or "").strip()
    wd.identity("packinglist", reference, "Packing list and Ti-Hi", saved.get("customer_code", ""))
    source = dict(id=draft_id, revision=int(saved.get("revision") or 0), fingerprint=fingerprint(saved))
    owner = _request_actor(request).get("user_id") or _request_actor(request).get("email") or "local"
    existing = next(
        (value for value in repo.all() if value.get("source") == source and value["owner"] == owner), None
    )
    if existing:
        return wd.public(existing)
    # The existing renderer creates the file; this is explicitly reviewed as newly
    # generated output before transfer, never labelled the old original PDF.
    with tempfile.TemporaryDirectory(prefix="labelkit_workdrive_render_") as folder:
        path = Path(folder) / "packinglist.pdf"
        render_kehe_master_packing_list_pdf(draft=draft, out_pdf=str(path))
        with path.open("rb") as stream:
            return wd.prepare(
                repo,
                stream,
                "packinglist",
                reference,
                "Packing list and Ti-Hi",
                saved.get("customer_code", ""),
                _request_actor(request),
                ".pdf",
                source,
            )


@router.get("/transfers/{key}/preview")
def preview(request: Request, key: str):
    _require_permission(request, "generate")
    repo = wd.Repository(request)
    value = repo.get(key)
    if value is None:
        raise HTTPException(404, "Transfer not found.")
    value = value[1]
    owned(request, value)
    with repo.file(value) as stream:
        return Response(
            stream.read(),
            media_type="application/pdf" if value["extension"] == ".pdf" else "application/zip",
            headers={
                "Cache-Control": "no-store",
                "Content-Disposition": 'inline; filename="generated-document' + value["extension"] + '"',
            },
        )


@router.post("/transfers/{key}/save")
def save(request: Request, key: str, payload: dict):
    _require_permission(request, "generate")
    repo, client = services(request)
    current = repo.get(key)
    if current is None:
        raise HTTPException(404, "Transfer not found.")
    owned(request, current[1], allow_saved=True)
    if current[1].get("kind") == "orderfile":
        from labelkit import order_storage
        value = order_storage.transfer(repo, client, key, payload.get("choice", ""), payload.get("existing"))
    else:
        value = wd.transfer(repo, client, key, payload.get("allow_revision") is True)
    if value.get("file_id"):
        wd.clean_staging(repo, key)
    return value


def delete_verified_source(request, source):
    """Delete only the exact saved bytes reviewed, with a cloud conditional delete.

    Unlike a whole-table read/write, this cannot replace another instance's newer
    packing-list row. The existing delete behavior also removes version history.
    """
    with data_write_lock():
        try:
            saved = record(request, source["id"])
        except HTTPException as error:
            if error.status_code == 404:
                # A previous base-row delete may have committed before version
                # cleanup failed or its response was interrupted.
                delete_source_versions(request, _mpl_drafts_datastore_table(request), source["id"])
                return
            raise
        if (
            int(saved.get("revision") or 0) != source["revision"]
            or fingerprint(saved) != source["fingerprint"]
        ):
            raise HTTPException(
                409, "Saved to WorkDrive, but the app record changed. Its newer contents were preserved."
            )
        table = _mpl_drafts_datastore_table(request)
        if table is None:
            _mpl_drafts_write(
                [row for row in _mpl_drafts_read(request, "MPL") if row["id"] != source["id"]], request, "MPL"
            )
        else:
            if not re.fullmatch("[A-Za-z_][A-Za-z0-9_]*", MPL_DRAFTS_TABLE):
                raise HTTPException(500, "Invalid draft table configuration.")
            raw = next(
                (row for row in _datastore_get_raw_rows(table) if str(row.get("DRAFT_ID")) == source["id"]),
                None,
            )
            if raw is None or fingerprint(_datastore_row_to_mpl_draft(raw)) != source["fingerprint"]:
                raise HTTPException(
                    409, "Saved to WorkDrive; the app record changed before cleanup and was retained."
                )
            app = _init_catalyst_app(request)
            app.zcql().execute_query(
                f"DELETE FROM {MPL_DRAFTS_TABLE} WHERE ROWID={wd.sql(raw['ROWID'])} AND DRAFT_JSON={wd.sql(raw['DRAFT_JSON'])}"
            )
            remaining = app.zcql().execute_query(
                f"SELECT ROWID FROM {MPL_DRAFTS_TABLE} WHERE ROWID={wd.sql(raw['ROWID'])}"
            )
            if remaining:
                raise HTTPException(
                    409, "Saved to WorkDrive; app cleanup did not complete. The record was retained."
                )
        delete_source_versions(request, table, source["id"])


def delete_source_versions(request, table, draft_id):
    # Remove only this record's versions. Other records are never rewritten.
    if table is not None:
        for raw in _datastore_get_raw_rows(table):
            item = _datastore_row_to_mpl_draft(raw)
            if (
                item.get("document_type") == "MPL_VERSION"
                and (item.get("draft") or {}).get("_version_parent_id") == draft_id
            ):
                table.delete_rows([raw["ROWID"]])
    else:
        versions = _mpl_drafts_read(request, "MPL_VERSION")
        _mpl_drafts_write(
            [row for row in versions if (row.get("draft") or {}).get("_version_parent_id") != draft_id],
            request,
            "MPL_VERSION",
        )


@router.post("/transfers/{key}/move")
def move(request: Request, key: str, payload: dict):
    _require_permission(request, "generate")
    _require_permission(request, "delete_mpl")
    if payload.get("confirm_remove_app_record") is not True:
        raise HTTPException(
            400, "Confirm removal of the saved packing list and its version history after file verification."
        )
    repo, client = services(request)
    pair = repo.get(key)
    if pair is None:
        raise HTTPException(404, "Transfer not found.")
    owned(request, pair[1])
    if pair[1].get("intent") != "move":
        stored = {**pair[1], "intent": "move"}
        repo.put(key, pair[0], stored)
    value = wd.transfer(repo, client, key, payload.get("allow_revision") is True)
    if value.get("conflict"):
        return value
    wd.clean_staging(repo, key)
    source = value.get("source")
    if not source or source.get("id") != payload.get("draft_id"):
        raise HTTPException(
            409, "This transfer does not match the selected saved packing list. Its app record was retained."
        )
    revision, stored = repo.get(key)
    if stored.get("state") == "moved":
        return wd.public(stored)
    stored["state"] = "cleanup_pending"
    revision = repo.put(key, revision, stored)
    delete_verified_source(request, source)
    stored.update(state="moved", moved_at=_now_iso())
    repo.put(key, revision, stored)
    _audit_log_append(
        [
            dict(
                id=key[:32],
                timestamp=_now_iso(),
                actor=_request_actor(request),
                table="kehe_mpl_drafts",
                action="move_to_workdrive",
                record_key=source["id"],
                record_label=stored["filename"],
                field="generated_file",
                old_value="Saved packing list",
                new_value=stored["url"],
                source="workdrive",
                batch_id="",
                filename=stored["filename"],
            )
        ],
        request=request,
    )
    return wd.public(stored)
