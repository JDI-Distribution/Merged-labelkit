"""Generated-file transfers. Receipts are durable; editable drafts never leave LabelKit."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
import hashlib
import io
import json
from pathlib import Path
import re
import sqlite3
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import uuid
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from labelkit.runtime import BASE_DIR, LOGGER, _config_value, _init_catalyst_app
from labelkit.app_config import is_catalyst_runtime

TABLE = "WorkDriveTransfers"
BUCKET = "jdi-labelkit-workdrive-pending"
FOLDERS = {
    "packinglist": "wpar9835ee3ef14b742e3abdb8dfecbd9e562",
    "labels": "wpar92ba625c892514bd7bbb1eef338a5a016",
    "michaels": "wpar97459f993a1064cabb0f6a9bc51bbb17d",
    "kehe": "wpar9d110ffe2e38f45c4a059d070b768ee6d",
}
ROOT_FOLDER = "wpar99859c16ae097482184287ffb439bdfb0"
ORDER_FOLDER = "ujvvh9cb08e009fe5496da36dd80e4552b89d"


class UploadRejected(HTTPException):
    """A definite HTTP rejection is safe to retry after correcting its cause."""

    def __init__(self, code):
        super().__init__(
            502,
            f"WorkDrive rejected the upload (HTTP {code}). The app copy was retained; correct the cause and retry.",
        )


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha(value):
    return hashlib.sha256(value).hexdigest()


def sql(value):
    return "'" + str(value).replace("\\", "\\\\").replace("'", "''") + "'"


def safe(value):
    return re.sub(r"[^\w.-]+", "_", str(value), flags=re.UNICODE).strip("_.")[:70]


def identity(kind, reference, variant, customer):
    if kind not in FOLDERS or not str(reference).strip():
        raise HTTPException(400, "Choose a document type and enter an order number or manual reference.")
    values = [kind, str(reference).strip(), str(variant).strip(), str(customer).strip()]
    if any(len(value) > 200 for value in values):
        raise HTTPException(
            400, "Order/reference, customer and document variant must each be at most 200 characters."
        )
    return sha(canonical(values).encode())


def make_filename(kind, reference, actor, extension, now=None):
    now = now or datetime.now(ZoneInfo("America/Los_Angeles"))
    user = actor.get("name") or actor.get("email", "").split("@")[0] or "User"
    prefix = {"packinglist": "Packinglist", "labels": "Labels", "michaels": "Michaels", "kehe": "KeHE"}[kind]
    return f"{prefix}_{safe(reference) or 'Reference'}_{safe(user) or 'User'}_{now:%Y-%m-%d}{extension}"


class Repository:
    """Local SQLite or a dedicated cloud table, with compare-and-swap publication."""

    def __init__(self, request=None, root=None):
        self.app = _init_catalyst_app(request) if request is not None else None
        self.cloud = is_catalyst_runtime()
        if self.cloud and self.app is None:
            raise HTTPException(503, "WorkDrive transfer storage cannot connect to Catalyst.")
        self.root = Path(
            root
            or _config_value(
                "WORKDRIVE_TRANSFER_ROOT", "workdrive_transfer_root", BASE_DIR / ".local" / "workdrive"
            )
        )
        if not self.cloud:
            self.root.mkdir(parents=True, exist_ok=True)
            with self.db() as db:
                db.execute(
                    "CREATE TABLE IF NOT EXISTS transfers (key TEXT PRIMARY KEY, revision TEXT NOT NULL, payload TEXT NOT NULL)"
                )

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.root / "transfers.sqlite3")
        try:
            with db:
                yield db
        finally:
            db.close()

    def get(self, key):
        if not re.fullmatch("[a-f0-9]{64}", key):
            raise HTTPException(404, "Transfer not found.")
        if self.cloud:
            rows = self.app.zcql().execute_query(f"SELECT * FROM {TABLE} WHERE TransferKey={sql(key)}")
            if not rows:
                return None
            row = rows[0].get(TABLE, rows[0])
            return row["Revision"], json.loads(row["Payload"])
        with self.db() as db:
            row = db.execute("SELECT revision,payload FROM transfers WHERE key=?", (key,)).fetchone()
        return (row[0], json.loads(row[1])) if row else None

    def all(self):
        if self.cloud:
            values, cursor = [], "0"
            while True:
                rows = self.app.zcql().execute_query(
                    f"SELECT * FROM {TABLE} WHERE ROWID>{sql(cursor)} ORDER BY ROWID ASC LIMIT 200"
                )
                if not rows:
                    return [value for value in values if not value.get("lock")]
                for item in rows:
                    row = item.get(TABLE, item)
                    cursor = str(row["ROWID"])
                    values.append(json.loads(row["Payload"]))
        with self.db() as db:
            values = [json.loads(row[0]) for row in db.execute("SELECT payload FROM transfers")]
            return [value for value in values if not value.get("lock")]

    def insert(self, value):
        revision = uuid.uuid4().hex
        try:
            if self.cloud:
                self.app.datastore().table(TABLE).insert_row(
                    dict(TransferKey=value["id"], Revision=revision, Payload=canonical(value))
                )
            else:
                with self.db() as db:
                    db.execute(
                        "INSERT INTO transfers VALUES (?,?,?)", (value["id"], revision, canonical(value))
                    )
        except Exception:
            if self.get(value["id"]) is None:
                raise
            return False
        return True

    def reserve(self, value):
        key = sha(("group-lock:" + value["group"]).encode())
        self.insert(dict(id=key, lock=True, holder=None))
        revision, lock = self.get(key)
        if lock["holder"] and lock["holder"] != value["id"]:
            raise HTTPException(
                409,
                "Another save for this order/document is unfinished. Complete or check that transfer before saving another copy.",
            )
        if lock["holder"] is None:
            self.put(key, revision, {**lock, "holder": value["id"]})

    def release(self, value):
        key = sha(("group-lock:" + value["group"]).encode())
        revision, lock = self.get(key)
        if lock["holder"] == value["id"]:
            self.put(key, revision, {**lock, "holder": None})

    def put(self, key, revision, value):
        next_revision = uuid.uuid4().hex
        if self.cloud:
            rows = self.app.zcql().execute_query(
                f"UPDATE {TABLE} SET Revision={sql(next_revision)}, Payload={sql(canonical(value))} WHERE TransferKey={sql(key)} AND Revision={sql(revision)}"
            )
            ok = any(row.get(TABLE, row).get("Revision") == next_revision for row in rows)
        else:
            with self.db() as db:
                ok = (
                    db.execute(
                        "UPDATE transfers SET revision=?,payload=? WHERE key=? AND revision=?",
                        (next_revision, canonical(value), key, revision),
                    ).rowcount
                    == 1
                )
        if not ok:
            raise HTTPException(
                409, "This transfer changed in another tab. Refresh its status before continuing."
            )
        return next_revision

    def stage(self, stream):
        key = uuid.uuid4().hex
        stream.seek(0)
        if self.cloud:
            # SDK accepts BufferedReader, while multipart uploads are spooled
            # streams. Adapt without loading the whole generated file into RAM.
            reader = stream if isinstance(stream, io.BufferedReader) else io.BufferedReader(stream)
            try:
                uploaded = self.app.stratus().bucket(BUCKET).put_object(key, reader)
            finally:
                if reader is not stream:
                    reader.detach()
            if not uploaded:
                raise HTTPException(
                    503, "Pending file storage did not confirm the upload. No transfer started."
                )
        else:
            with (self.root / key).open("wb") as target:
                while data := stream.read(1024 * 1024):
                    target.write(data)
        return key

    @contextmanager
    def file(self, value):
        if not re.fullmatch("[a-f0-9]{32}", value["staging"]):
            raise HTTPException(500, "Invalid pending file reference.")
        if not self.cloud:
            with (self.root / value["staging"]).open("rb") as stream:
                yield stream
        else:
            source = self.app.stratus().bucket(BUCKET).get_object(value["staging"])
            with tempfile.TemporaryFile() as stream:
                # Catalyst Python SDK returns bytes (despite the stream wording
                # in its docstring), verified against the installed SDK source.
                stream.write(source)
                stream.seek(0)
                yield stream

    def remove_stage(self, value):
        key = value.get("staging")
        if key and re.fullmatch("[a-f0-9]{32}", key):
            if self.cloud:
                self.app.stratus().bucket(BUCKET).delete_object(key)
            else:
                (self.root / key).unlink(missing_ok=True)


class WorkDrive:
    API = "https://www.zohoapis.com/workdrive/api/v1"
    DOWNLOAD = "https://download.zoho.com/v1/workdrive/download/"
    UPLOAD = "https://upload.zoho.com/workdrive-api/v1/stream/upload"

    def __init__(self, request):
        app = _init_catalyst_app(request)
        link = str(
            _config_value(
                "WORKDRIVE_CONNECTION_LINK_NAME", "workdrive_connection_link_name", "labelkitworkdrive"
            )
        )
        try:
            value = app.connections().get_connection_credentials(link)
            value = value.get("connections", value)
            self.headers = value.get("headers", {})
            if not any(key.lower() == "authorization" for key in self.headers):
                raise ValueError("Authorization header missing")
        except Exception as error:
            raise HTTPException(
                503,
                f"WorkDrive connection '{link}' is unavailable. An administrator must authorize it with file create/read access.",
            ) from error

    @contextmanager
    def response(self, url, method="GET", data=None, headers=None):
        # Every URL is constructed from fixed Zoho hosts; never follow a supplied
        # download/permalink with authorization credentials.
        request = urllib.request.Request(
            url, data=data, method=method,
            headers={**self.headers, "Accept": "application/vnd.api+json", **(headers or {})},
        )

        class SafeRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, response_headers, newurl):
                next_request = super().redirect_request(req, fp, code, msg, response_headers, newurl)
                if (
                    next_request
                    and urllib.parse.urlparse(req.full_url).netloc != urllib.parse.urlparse(newurl).netloc
                ):
                    next_request.remove_header("Authorization")
                return next_request

        try:
            response = urllib.request.build_opener(SafeRedirect()).open(request)
        except urllib.error.HTTPError as error:
            if method == "POST" and error.code in {400, 401, 402, 403, 404, 409, 413, 423, 429, 507, 509}:
                raise UploadRejected(error.code) from error
            raise HTTPException(
                502, f"WorkDrive returned HTTP {error.code}. The app copy was retained."
            ) from error
        except (OSError, urllib.error.URLError) as error:
            raise HTTPException(
                502,
                "WorkDrive response was interrupted. Check transfer status before retrying; the app copy was retained.",
            ) from error
        try:
            yield response
        finally:
            response.close()

    def json(self, url, **kwargs):
        try:
            with self.response(url, **kwargs) as response:
                value = json.load(response)
        except (ValueError, UnicodeError) as error:
            raise HTTPException(
                502,
                "WorkDrive returned an unreadable response. Check transfer status; the app copy was retained.",
            ) from error
        if not isinstance(value, dict) or value.get("errors"):
            raise HTTPException(502, "WorkDrive did not confirm this request. The app copy was retained.")
        return value

    def info(self, key):
        if not re.fullmatch("[A-Za-z0-9]+", str(key)):
            raise HTTPException(502, "WorkDrive returned an invalid resource ID.")
        value = self.json(self.API + "/files/" + key).get("data", {})
        return dict(id=value.get("id"), **value.get("attributes", {}))

    def files(self, folder):
        offset = 0
        while True:
            query = urllib.parse.urlencode({"page[limit]": 50, "page[offset]": offset})
            values = self.json(f"{self.API}/files/{folder}/files?{query}").get("data")
            if not isinstance(values, list):
                raise HTTPException(502, "WorkDrive folder listing was incomplete.")
            for value in values:
                yield dict(id=value.get("id"), **value.get("attributes", {}))
            if len(values) < 50:
                break
            offset += len(values)

    def find(self, value):
        matches = [item for item in self.files(value["folder"]) if item.get("name") == value["filename"]]
        if len(matches) > 1:
            raise HTTPException(
                409, "Multiple WorkDrive files have this transfer name. Review them before continuing."
            )
        return matches[0] if matches else None

    def create_folder(self, parent, name):
        self.json(self.API + "/files", method="POST", data=canonical({
            "data": {"type": "files", "attributes": {"parent_id": parent, "name": name}}
        }).encode(), headers={"Content-Type": "application/vnd.api+json"})

    def verify(self, value, remote):
        info = self.info(remote["id"])
        if (
            info.get("parent_id") != value["folder"]
            or info.get("is_folder")
            or info.get("status") not in (1, "1", None)
        ):
            raise HTTPException(409, "WorkDrive destination verification failed. The app copy was retained.")
        size = info.get("storage_info", {}).get("size_in_bytes")
        if size is None or int(size) != value["size"]:
            raise HTTPException(409, "WorkDrive file size verification failed. The app copy was retained.")
        digest, count = hashlib.sha256(), 0
        with self.response(self.DOWNLOAD + info["id"]) as response:
            while data := response.read(1024 * 1024):
                digest.update(data)
                count += len(data)
        if count != value["size"] or digest.hexdigest() != value["sha256"]:
            raise HTTPException(409, "WorkDrive file contents differ. The app copy was retained.")
        # Construct the private link ourselves; no public sharing is requested.
        return dict(
            file_id=info["id"],
            url="https://workdrive.zoho.com/file/" + info["id"],
            remote_name=info.get("name"),
            verified_at=datetime.now().astimezone().isoformat(),
        )

    def upload(self, value, stream):
        if value["size"] > 250 * 1024 * 1024:
            self.json(
                self.UPLOAD,
                method="POST",
                data=stream,
                headers={
                    "Content-Type": "application/octet-stream",
                    "Content-Length": str(value["size"]),
                    "x-filename": urllib.parse.quote(value["filename"], safe=""),
                    "x-parent_id": value["folder"],
                    "x-streammode": "1",
                    "x-override-name-exist": "true" if value.get("overwrite") else "false",
                    "upload-id": value["id"],
                },
            )
            return
        boundary = uuid.uuid4().hex
        prefix = b""
        for name, text in [
            ("filename", urllib.parse.quote(value["filename"], safe="")),
            ("parent_id", value["folder"]),
            ("override-name-exist", "true" if value.get("overwrite") else "false"),
        ]:
            prefix += (
                f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{text}\r\n'.encode()
            )
        prefix += f'--{boundary}\r\nContent-Disposition: form-data; name="content"; filename="document{value["extension"]}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode()
        suffix = f"\r\n--{boundary}--\r\n".encode()

        def chunks():
            yield prefix
            while data := stream.read(1024 * 1024):
                yield data
            yield suffix

        self.json(
            self.API + "/upload",
            method="POST",
            data=chunks(),
            headers={
                "Content-Type": "multipart/form-data; boundary=" + boundary,
                "Content-Length": str(len(prefix) + value["size"] + len(suffix)),
            },
        )


def public(value):
    return {key: item for key, item in value.items() if key not in {"staging"}}


def clean_staging(repo, key):
    revision, value = repo.get(key)
    if value.get("file_id") and not value.get("staging_removed"):
        try:
            repo.remove_stage(value)
            value["staging_removed"] = True
            repo.put(key, revision, value)
        except Exception:
            # The verified WorkDrive receipt is already committed. Cleanup can
            # be retried without changing that outcome or uploading again.
            LOGGER.exception("WorkDrive pending-file cleanup remains pending for transfer %s", key)


def prepare(repo, stream, kind, reference, variant, customer, actor, extension, source=None):
    group = identity(kind, reference, variant, customer)
    digest, size = hashlib.sha256(), 0
    stream.seek(0)
    while data := stream.read(1024 * 1024):
        digest.update(data)
        size += len(data)
    if not size:
        raise HTTPException(400, "The generated file is empty.")
    key = sha((group + digest.hexdigest() + canonical(source or {})).encode())
    current = repo.get(key)
    if current:
        if current[1]["owner"] != (actor.get("user_id") or actor.get("email") or "local") and not current[
            1
        ].get("file_id"):
            raise HTTPException(
                409,
                "Another user is saving this same generated file. Check transfer history before saving again.",
            )
        return public(current[1])
    value = dict(
        id=key,
        group=group,
        sha256=digest.hexdigest(),
        size=size,
        kind=kind,
        reference=reference,
        variant=variant,
        customer=customer,
        actor=actor,
        owner=actor.get("user_id") or actor.get("email") or "local",
        filename=make_filename(kind, reference, actor, extension),
        extension=extension,
        folder=FOLDERS[kind],
        state="prepared",
        created_at=datetime.now().astimezone().isoformat(),
        source=source,
        staging=repo.stage(stream),
    )
    if not repo.insert(value):
        repo.remove_stage(value)
        return public(repo.get(key)[1])
    return public(value)


def transfer(repo, client, key, allow_revision=False):
    revision, value = repo.get(key) or (None, None)
    if value is None:
        raise HTTPException(404, "Transfer not found.")
    if value.get("file_id"):
        receipt = client.verify(value, {"id": value["file_id"]})
        return public({**value, **receipt})
    repo.reserve(value)
    if value["state"] == "prepared":
        previous = [
            item
            for item in repo.all()
            if item["group"] == value["group"] and item["id"] != key and item.get("file_id")
        ]
        identical = next((item for item in previous if item["sha256"] == value["sha256"]), None)
        if identical:
            receipt = client.verify(value, {"id": identical["file_id"]})
            value.update(
                receipt,
                state="saved",
                reused=True,
                previously_saved_by=identical["actor"],
                previously_saved_at=identical["created_at"],
            )
            repo.put(key, revision, value)
            repo.release(value)
            return public(value)
        if previous and not allow_revision:
            repo.release(value)
            return dict(**public(value), conflict=True, previous=[public(item) for item in previous])
        # Include a stable content identity when a changed output or a name collision
        # exists. Never ask WorkDrive to replace an existing version.
        if previous or client.find(value):
            value["filename"] = (
                value["filename"][: -len(value["extension"])] + "_r" + key[:10] + value["extension"]
            )
        folder = client.info(value["folder"])
        if not folder.get("is_folder") or folder.get("parent_id") != ROOT_FOLDER:
            raise HTTPException(409, "The configured WorkDrive destination moved or is not a folder.")
        value["state"] = "uploading"
        revision = repo.put(key, revision, value)
        # A committed uploading state is deliberately never dispatched twice.
        # An uncertain response is reconciled by exact name and byte verification.
        try:
            with repo.file(value) as stream:
                client.upload(value, stream)
        except UploadRejected:
            value["state"] = "prepared"
            repo.put(key, revision, value)
            repo.release(value)
            raise
    remote = client.find(value)
    if remote is None:
        raise HTTPException(
            409,
            "Upload is pending or its response is uncertain. Check status again. No second upload was sent and the app copy remains available.",
        )
    receipt = client.verify(value, remote)
    value.update(receipt, state="saved")
    repo.put(key, revision, value)
    repo.release(value)
    return public(value)
