"""Local file-backed test service. Never used inside Catalyst."""

import hashlib
import json
from pathlib import Path
import re
import shutil
import uuid

from fastapi import HTTPException

from labelkit.app_config import is_catalyst_runtime
from labelkit.runtime import BASE_DIR, _config_value, _write_json_atomic
from labelkit.workdrive import FOLDERS, ROOT_FOLDER, ORDER_FOLDER


def enabled():
    mode = str(_config_value("WORKDRIVE_MODE", "workdrive_mode", "live"))
    return mode == "local_test" and not is_catalyst_runtime()


class LocalDrive:
    def __init__(self, root=None):
        if not enabled():
            raise HTTPException(404, "Local WorkDrive testing is disabled.")
        self.root = Path(
            root
            or _config_value(
                "WORKDRIVE_LOCAL_ROOT", "workdrive_local_root", BASE_DIR / ".local" / "workdrive-test"
            )
        )
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, key):
        if not re.fullmatch("[a-f0-9]{64}", str(key)):
            raise HTTPException(404, "Local test file not found.")
        return self.root / key

    def info(self, key):
        if key == ORDER_FOLDER:
            return dict(id=key, is_folder=True, parent_id=ROOT_FOLDER, name="Order Documents")
        names = dict(zip(FOLDERS, ["Master packing List", "Labels", "Michaels Orders", "KeHE orders"]))
        if key in FOLDERS.values():
            kind = next(kind for kind, folder in FOLDERS.items() if folder == key)
            return dict(id=key, is_folder=True, parent_id=ROOT_FOLDER, name=names[kind])
        path = self.path(key).with_suffix(".json")
        if not path.is_file():
            raise HTTPException(404, "Local test file not found.")
        return json.loads(path.read_text(encoding="utf-8"))

    def find(self, value):
        for path in self.root.glob("*.json"):
            item = json.loads(path.read_text(encoding="utf-8"))
            if item["name"] == value["filename"] and item["parent_id"] == value["folder"]:
                return item
        return None

    def files(self, folder):
        for path in self.root.glob("*.json"):
            item = json.loads(path.read_text(encoding="utf-8"))
            if item["parent_id"] == folder:
                yield item

    def create_folder(self, parent, name):
        key = hashlib.sha256(uuid.uuid4().bytes).hexdigest()
        _write_json_atomic(self.path(key).with_suffix(".json"),
                           dict(id=key, name=name, parent_id=parent, is_folder=True))

    def upload(self, value, stream):
        prior = self.find(value) if value.get("overwrite") else None
        key = prior["id"] if prior else value["id"]
        path = self.path(key)
        temporary = path.with_suffix("." + uuid.uuid4().hex + ".tmp")
        try:
            with temporary.open("wb") as target:
                shutil.copyfileobj(stream, target)
            temporary.replace(path)
            _write_json_atomic(
                path.with_suffix(".json"),
                dict(id=key, name=value["filename"], parent_id=value["folder"]),
            )
        finally:
            temporary.unlink(missing_ok=True)

    def verify(self, value, remote):
        item, path = self.info(remote["id"]), self.path(remote["id"])
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if (
            item["parent_id"] != value["folder"]
            or digest != value["sha256"]
            or path.stat().st_size != value["size"]
        ):
            raise HTTPException(409, "Local test verification failed; app entry retained.")
        return dict(
            file_id=item["id"],
            url="/api/workdrive/local-files/" + item["id"],
            remote_name=item["name"],
            simulated=True,
        )
