"""Save approved order files individually; reuse durable transfer staging and locks."""
import io
from pathlib import Path
import re
import uuid
import zipfile
import pymupdf

from fastapi import HTTPException

from labelkit import workdrive as wd
from labelkit.routes.order_archive import MAX_UPLOAD_BYTES, pdf_pages, validate_manifest


def named(client, parent, name):
    matches = [item for item in client.files(parent) if item.get("name", "").casefold() == name.casefold()]
    if len(matches) > 1:
        raise HTTPException(409, f"Multiple WorkDrive entries named {name}. Review them before saving.")
    return matches[0] if matches else None


def folder_name(number, storage):
    if not isinstance(storage, dict) or storage.get("brand") not in {"BA", "BG"}:
        raise HTTPException(400, f"{number}: choose BA for Bakell or BG for Brew Glitter.")
    storefront = str(storage.get("storefront") or "").strip()
    storefront = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', '_', storefront)
    storefront = re.sub(r'\s+', '_', storefront).strip(' ._')
    if not storefront:
        raise HTTPException(400, f"{number}: a storefront name is required before saving.")
    name = f"{storage['brand']}_{number}_{storefront}"
    if len(name) > 200:
        raise HTTPException(400, f"{number}: shorten the storefront name; WorkDrive folder names support at most 200 characters.")
    return name


def order_folder(repo, client, name):
    parent = client.info(wd.ORDER_FOLDER)
    if not parent.get("is_folder") or parent.get("parent_id") != wd.ROOT_FOLDER:
        raise HTTPException(409, "Order Documents is no longer under JDI Label Kit.")
    folder = named(client, wd.ORDER_FOLDER, name)
    if folder is None:
        key = wd.sha(("order-folder:" + wd.ORDER_FOLDER + name.casefold()).encode())
        repo.insert(dict(id=key, lock=True, state="prepared"))
        revision, dispatch = repo.get(key)
        if dispatch["state"] != "prepared":
            raise HTTPException(409, "Order folder creation is awaiting verification. Check WorkDrive before retrying; no second folder was created.")
        revision = repo.put(key, revision, {**dispatch, "state":"creating"})
        try:
            client.create_folder(wd.ORDER_FOLDER, name)
        except wd.UploadRejected:
            repo.put(key, revision, dispatch)
            raise
        except HTTPException:
            if named(client, wd.ORDER_FOLDER, name) is None:
                raise
        folder = named(client, wd.ORDER_FOLDER, name)
    if not folder or not folder.get("is_folder"):
        raise HTTPException(409, f"{name} has not been verified as a WorkDrive folder. Check its creation before retrying.")
    return folder["id"]


def filename(name):
    return re.sub(r"[^A-Za-z0-9 ._()-]", "_", name).strip(" .")


def approved_files(manifest, uploads):
    """Validate every selected PDF before making remote folders or staging transfers."""
    validate_manifest(manifest, len(uploads))
    result, total, pages = [], 0, 0
    for order in manifest["orders"]:
        names = set()
        for item in order["files"]:
            stream = uploads[item["index"]].file
            stream.seek(0)
            if item["name"].lower().endswith(".zip"):
                try:
                    with zipfile.ZipFile(stream) as archive:
                        parts = archive.infolist()
                        if not 1 <= len(parts) <= 1000:
                            raise ValueError("A label ZIP must contain PDF parts.")
                        pending = []
                        for part in parts:
                            if part.is_dir() or "/" in part.filename or "\\" in part.filename or not part.filename.lower().endswith(".pdf"):
                                raise ValueError("A label ZIP may contain only flat PDF parts.")
                            total += part.file_size
                            if total > MAX_UPLOAD_BYTES:
                                raise ValueError("Expanded documents exceed the existing 150 MB archive limit.")
                            pending.append((part.filename, archive.read(part)))
                except zipfile.BadZipFile as error:
                    raise ValueError("The approved label ZIP cannot be read.") from error
            else:
                data = stream.read(MAX_UPLOAD_BYTES + 1)
                total += len(data)
                pending = [(item["name"], data)]
            if total > MAX_UPLOAD_BYTES:
                raise ValueError("Approved documents exceed the existing 150 MB archive limit.")
            for name, data in pending:
                try:
                    pages += pdf_pages(data)
                except (pymupdf.FileDataError, RuntimeError) as error:
                    raise ValueError(f"The approved PDF {name} cannot be read.") from error
                if pages > 20000:
                    raise ValueError("Approved documents exceed the existing 20,000 page archive limit.")
                name = filename(name)
                stem, suffix, index = Path(name).stem, Path(name).suffix, 0
                while name.casefold() in names:
                    index += 1
                    name = f"{stem}_{index}{suffix}"
                names.add(name.casefold())
                result.append((order["order_number"], name, data))
    return result


def prepare(repo, client, manifest, uploads, actor, batch):
    try:
        batch = str(uuid.UUID(batch))
        files = approved_files(manifest, uploads)
    except (ValueError, TypeError) as error:
        raise HTTPException(400, str(error)) from error
    # Validate all destination names before creating any remote folder.
    names = {order['order_number']:folder_name(order['order_number'], order.get('storage')) for order in manifest['orders']}
    folders, transfers = {}, []
    for number, name, data in files:
        if number not in folders:
            folders[number] = order_folder(repo, client, names[number])
        source = dict(type="orderfile", batch=batch, order_number=number, order_folder=folders[number], order_folder_name=names[number])
        # Existing generated-file identity validation and byte staging remain authoritative.
        item = wd.prepare(repo, io.BytesIO(data), "labels", number, name, "", actor, ".pdf", source)
        revision, value = repo.get(item["id"])
        if value["state"] == "prepared":
            value.update(kind="orderfile", filename=name, folder=folders[number],
                         group=wd.sha((folders[number] + name.casefold()).encode()))
            repo.put(value["id"], revision, value)
        prior = named(client, folders[number], name)
        transfers.append({**wd.public(value), "existing": conflict(prior) if prior else None})
    return dict(transfers=transfers)


def conflict(item):
    return dict(id=item["id"], name=item.get("name"),
                modified=item.get("modified_time_in_millisecond") or item.get("modified_time"))


def transfer(repo, client, key, choice="", expected=None):
    revision, value = repo.get(key)
    folder = client.info(value["folder"])
    if not folder.get("is_folder") or folder.get("parent_id") != wd.ORDER_FOLDER:
        raise HTTPException(409, "The order folder moved. No file was uploaded.")
    root = client.info(wd.ORDER_FOLDER)
    if root.get("parent_id") != wd.ROOT_FOLDER:
        raise HTTPException(409, "Order Documents moved. No file was uploaded.")
    if value.get("file_id"):
        return wd.public({**value, **client.verify(value, {"id": value["file_id"]})})
    repo.reserve(value)
    if value["state"] == "prepared":
        prior = named(client, value["folder"], value["filename"])
        if prior and (choice not in {"overwrite", "keep_both"} or expected != conflict(prior)):
            repo.release(value)
            return dict(**wd.public(value), conflict=True, existing=conflict(prior))
        if prior and prior.get("is_folder"):
            repo.release(value)
            raise HTTPException(409, "A folder has this file name. Rename it before saving.")
        if prior and choice == "keep_both":
            names = {item.get("name", "").casefold() for item in client.files(value["folder"])}
            stem, suffix, index = Path(value["filename"]).stem, value["extension"], 1
            while f"{stem}_{index}{suffix}".casefold() in names:
                index += 1
            value["filename"] = f"{stem}_{index}{suffix}"
        value.update(overwrite=bool(prior and choice == "overwrite"),
                     replaced_file_id=prior["id"] if prior and choice == "overwrite" else None, state="uploading")
        revision = repo.put(key, revision, value)
        try:
            with repo.file(value) as stream:
                client.upload(value, stream)
        except wd.UploadRejected:
            value["state"] = "prepared"
            repo.put(key, revision, value)
            repo.release(value)
            raise
    remote = named(client, value["folder"], value["filename"])
    if not remote or (value.get("replaced_file_id") and remote["id"] != value["replaced_file_id"]):
        raise HTTPException(409, "Upload response uncertain. Check this transfer; no second upload was sent.")
    receipt = client.verify(value, remote)
    value.update(receipt, state="saved")
    repo.put(key, revision, value)
    repo.release(value)
    return wd.public(value)
