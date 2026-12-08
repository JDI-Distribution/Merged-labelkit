"""Michaels checkpoint storage inside a temporary visit directory.

SQLite transactions allocate stable numbers; an OS file lock coordinates workers
across local processes and is released by the OS when a process dies.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import uuid
import threading
from weakref import WeakValueDictionary
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastapi import HTTPException
import pymupdf as fitz

from pipelines.michaels.renderers import normalize_sscc, render_packing_list_pages

NUMBERING_STYLE = "plain-counter-v1"


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_digest(path: Path) -> str:
    checksum = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            checksum.update(chunk)
    return checksum.hexdigest()


def canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


_FILE_LOCKS = WeakValueDictionary()
_FILE_LOCK_GUARD = threading.Lock()


def checkpoint_lock(path: Path):
    # Windows cannot replace a JSON file while a normal reader holds it open.
    # Weak references avoid retaining a lock for every past temporary visit.
    # Do not resolve here: Windows realpath opens the target before its lock.
    key = os.path.normcase(os.path.abspath(path))
    with _FILE_LOCK_GUARD:
        lock = _FILE_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _FILE_LOCKS[key] = lock
        return lock


def read_checkpoint(path: Path):
    with checkpoint_lock(path):
        return json.loads(path.read_text(encoding='utf-8')) if path.exists() else None


def atomic_bytes(path: Path, data: bytes) -> None:
    with checkpoint_lock(path):
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
        try:
            with temporary.open('wb') as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


class SessionLock:
    def __init__(self, path: Path):
        self.stream = path.open("a+b")
        # Byte-range locks may extend beyond EOF. Do not read a byte another
        # process already locked (Windows denies that read before lock acquisition).
        self.stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self.stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.stream.close()
            raise HTTPException(409, "This saved session is already processing. View its progress instead of starting another run.")

    def close(self):
        self.stream.close()


class SessionStore:
    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.database = self.root / "sessions.sqlite3"
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY, owner TEXT NOT NULL, name TEXT NOT NULL,
                    expected INTEGER, ordering TEXT NOT NULL, active_run TEXT,
                    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS packing_lists (
                    session_id TEXT NOT NULL REFERENCES sessions(id), identity TEXT NOT NULL,
                    ordinal INTEGER NOT NULL, fingerprint TEXT NOT NULL, status TEXT NOT NULL,
                    bundle_hash TEXT, first_run TEXT NOT NULL, sscc TEXT, po TEXT, store TEXT,
                    PRIMARY KEY(session_id, identity), UNIQUE(session_id, ordinal)
                );
            """)
            columns = {row[1] for row in db.execute("PRAGMA table_info(packing_lists)")}
            for name, kind in (("sscc", "TEXT"), ("po", "TEXT"), ("store", "TEXT"), ("printed_total", "INTEGER"), ("numbering_style", "TEXT")):
                if name not in columns:
                    db.execute(f"ALTER TABLE packing_lists ADD COLUMN {name} {kind}")
            session_columns = {row[1] for row in db.execute("PRAGMA table_info(sessions)")}
            for name, kind in (("week_start", "TEXT"), ("weekly_total", "INTEGER"), ("is_current", "INTEGER NOT NULL DEFAULT 0")):
                if name not in session_columns:
                    db.execute(f"ALTER TABLE sessions ADD COLUMN {name} {kind}")
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS session_owner_week ON sessions(owner,week_start)")
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS session_owner_current ON sessions(owner) WHERE is_current=1")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.database)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def directory(self, session_id: str) -> Path:
        if not re.fullmatch(r"[a-f0-9]{32}", session_id):
            raise HTTPException(404, "Saved session not found.")
        path = self.root / session_id
        path.mkdir(exist_ok=True)
        return path

    def acquire(self, session_id: str) -> SessionLock:
        return SessionLock(self.directory(session_id) / "worker.lock")

    def has_worker(self, session_id: str) -> bool:
        try:
            lock = self.acquire(session_id)
        except HTTPException:
            return True
        lock.close()
        return False

    def get(self, session_id: str, owner: str | None = None) -> dict:
        with self.connect() as db:
            row = db.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
            if not row or (owner is not None and row["owner"] != owner):
                raise HTTPException(404, "Saved session not found.")
            result = dict(row)
            counts = db.execute("SELECT COUNT(*) AS assigned, SUM(status='ready') AS completed FROM packing_lists WHERE session_id=?", (session_id,)).fetchone()
        result.update(assigned=counts["assigned"], completed=counts["completed"] or 0)
        result["remaining"] = None if result["expected"] is None else result["expected"] - result["completed"]
        result["run"] = self.load_run(result["active_run"]) if result["active_run"] else None
        if result["run"] and result["run"]["status"] == "processing" and not self.has_worker(session_id):
            result["run"] = {**result["run"], "status": "interrupted", "detail": "Execution was interrupted. Continue on this page to reuse available checkpoints."}
        return result

    def list(self, owner: str) -> list[dict]:
        with self.connect() as db:
            ids = [row[0] for row in db.execute("SELECT id FROM sessions WHERE owner=? ORDER BY created DESC, rowid DESC", (owner,))]
        return [self.get(session_id, owner) for session_id in ids]

    def create(self, owner: str, name: str, expected: int | None, ordering: str) -> dict:
        if not name.strip() or len(name.strip()) > 160:
            raise HTTPException(400, "Enter a session name of 1 to 160 characters.")
        if expected is not None and (type(expected) is not int or not 1 <= expected <= 9007199254740991):
            raise HTTPException(400, "Expected total must be a positive whole number, or unknown.")
        if ordering not in {"pdf", "xml"}:
            raise HTTPException(400, "Choose PDF or XML ordering.")
        session_id = uuid.uuid4().hex
        with self.connect() as db:
            db.execute("INSERT INTO sessions(id,owner,name,expected,ordering) VALUES(?,?,?,?,?)", (session_id, owner, name.strip(), expected, ordering))
        return self.get(session_id, owner)

    def create_run(self, session: dict, inputs: dict, continuation: bool = False, run_id: str | None = None) -> dict:
        # Caller holds the session's OS lock through upload and worker completion.
        if session["active_run"] and not continuation:
            previous = self.load_run(session["active_run"])
            if previous and previous["status"] != "complete":
                raise HTTPException(409, "Resume the unfinished batch before adding another batch. Its assigned numbers are reserved.")
        run_id = run_id or uuid.uuid4().hex
        path = self.root / "runs" / run_id
        path.mkdir(parents=True)
        value = dict(result_id=run_id, session_id=session["id"], owner=session["owner"], kit="michaels",
                     status="processing", detail="Files uploaded. Starting document generation...", durable=True,
                     temp_dir="", work_dir=str(path), report=None, output_path=None, **inputs)
        self.save_run(value)
        with self.connect() as db:
            db.execute("UPDATE sessions SET active_run=? WHERE id=?", (run_id, session["id"]))
        return value

    def save_run(self, value: dict) -> None:
        safe = {key: val for key, val in value.items() if not callable(val) and key not in {"downloads"}}
        atomic_bytes(self.root / "runs" / value["result_id"] / "run.json", canonical(safe))
        if value.get("weekly") and value.get("status") in {"complete", "partial", "needs_matching"}:
            fields = ("xml_paths", "pdf_paths", "pdf_display_names", "input_hashes", "xml_inventory", "pdf_pages")
            atomic_bytes(self.directory(value["session_id"]) / "weekly-sources.json", canonical(dict(result_id=value['result_id'],**{key: value[key] for key in fields})))

    def load_run(self, run_id: str | None) -> dict | None:
        if not run_id or not re.fullmatch(r"[a-f0-9]{32}", run_id):
            return None
        path = self.root / "runs" / run_id / "run.json"
        return read_checkpoint(path)


class ExecutionState:
    def __init__(self, store: SessionStore, run: dict):
        self.store, self.run = store, run
        self.session = store.get(run["session_id"], run["owner"])
        self.plans: dict[str, dict] = {}
        self.reused = 0
        self.duplicate_pages = set()
        self.numbering_total = self.session['weekly_total'] if run.get('weekly') else self.session['expected']
        self.ocr_keys = []
        for path in run["pdf_paths"]:
            with fitz.open(path) as doc:
                self.ocr_keys.extend(f"{run['input_hashes'][path]}-{index}" for index in range(doc.page_count))

    @staticmethod
    def key(pack) -> str:
        identity = normalize_sscc(pack.sscc)
        if len(identity) != 18:
            raise ValueError("A saved packing list needs an SSCC identity. Review the XML before continuing.")
        return digest(canonical(identity))

    @staticmethod
    def pack_content(pack) -> dict:
        content = asdict(pack)
        content["sscc"] = normalize_sscc(pack.sscc)
        content["items"] = sorted(content["items"], key=lambda item: canonical(item))
        return content

    @classmethod
    def validate_sources(cls, packs) -> None:
        seen = {}
        tracking_keys = {}
        for pack in packs:
            key, content = cls.key(pack), cls.pack_content(pack)
            if key in seen and seen[key] != content:
                raise ValueError("The XML contains conflicting data for the same order/packing list. Review it before continuing.")
            seen[key] = content
            tracking = re.sub(r"[\s-]", "", pack.tracking).upper()
            if tracking and tracking in tracking_keys and tracking_keys[tracking] != key:
                raise ValueError("The XML assigns the same tracking number to different packing lists. Review the ambiguous match before continuing.")
            if tracking:
                tracking_keys[tracking] = key
            pack.sscc = content["sscc"]

    def cached_ocr(self, page_idx: int):
        path = self.store.directory(self.session["id"]) / "ocr" / f"{self.ocr_keys[page_idx]}.json"
        if not path.exists():
            return None
        identifiers = read_checkpoint(path)
        # An empty OCR result is pending evidence, not a completed scan checkpoint.
        return (page_idx, *identifiers) if any(identifiers) else None

    def save_ocr(self, result) -> None:
        atomic_bytes(self.store.directory(self.session["id"]) / "ocr" / f"{self.ocr_keys[result[0]]}.json", canonical(result[1:]))
        self.checkpoint()

    def checkpoint(self):
        if hasattr(self.store, 'checkpoint'):
            self.store.checkpoint()

    def plan(self, matches, document, xml_order) -> None:
        candidates = []
        source_packs = {}
        seen = {}
        for page_idx, pack in matches:
            if pack is None:
                continue
            key = self.key(pack)
            source_packs[key] = pack
            pix = document[page_idx].get_pixmap(alpha=False)
            fingerprint = digest(canonical(self.pack_content(pack)) + canonical([pix.width, pix.height]) + pix.samples)
            if key in seen:
                if self.run.get('weekly') and seen[key] == fingerprint:
                    self.duplicate_pages.add(page_idx)
                    continue
                raise ValueError("This batch repeats the same order/packing list on multiple shipping pages. Remove the duplicate page and review the batch.")
            seen[key] = fingerprint
            candidates.append((key, fingerprint))
        if self.session["ordering"] == "xml":
            candidates.sort(key=lambda pair: xml_order[pair[0]])
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            rows = {row["identity"]: dict(row) for row in db.execute("SELECT * FROM packing_lists WHERE session_id=?", (self.session["id"],))}
            if self.session["ordering"] == "xml":
                new_seen, previous_number = False, 0
                for key, _ in candidates:
                    old = rows.get(key)
                    if not old:
                        new_seen = True
                    elif new_seen or old["ordinal"] <= previous_number:
                        raise ValueError("This XML order would move an existing packing-list number or insert new orders before it. Previous numbers were preserved; review the XML sequence.")
                    else:
                        previous_number = old["ordinal"]
            next_number = max((row["ordinal"] for row in rows.values()), default=0) + 1
            for key, fingerprint in candidates:
                old = rows.get(key)
                if old and old["fingerprint"] != fingerprint:
                    raise ValueError("An existing order/packing list has changed XML or shipping-label content. Its number and previous output were preserved; review the conflicting upload.")
                if old:
                    self.plans[key] = old
                    continue
                if not self.run.get('weekly') and self.numbering_total is not None and next_number > self.numbering_total:
                    raise ValueError("New unique orders exceed this session's expected total. Existing packing lists were preserved. Review the total and upload.")
                row = dict(session_id=self.session["id"], identity=key, ordinal=next_number, fingerprint=fingerprint,
                           status="reserved", bundle_hash=None, first_run=self.run["result_id"],
                           sscc=normalize_sscc(source_packs[key].sscc), po=source_packs[key].po, store=source_packs[key].store)
                db.execute("INSERT INTO packing_lists(session_id,identity,ordinal,fingerprint,status,first_run,sscc,po,store) VALUES(?,?,?,?,?,?,?,?,?)",
                           (row["session_id"], key, next_number, fingerprint, "reserved", row["first_run"], row["sscc"], row["po"], row["store"]))
                self.plans[key] = row
                next_number += 1

        self.checkpoint()

    def number(self, pack) -> int:
        return self.plans[self.key(pack)]["ordinal"]

    def bundle_path(self, pack) -> Path:
        return self.store.directory(self.session["id"]) / "bundles" / f"{self.key(pack)}.pdf"

    def bundle(self, pack) -> bytes | None:
        row, path = self.plans[self.key(pack)], self.bundle_path(pack)
        if not row["bundle_hash"] or not path.exists():
            return None
        data = path.read_bytes()
        if digest(data) != row["bundle_hash"]:
            raise ValueError("A saved packing-list output failed its integrity check. The previous number was preserved; review the saved files.")
        if row.get('printed_total') != self.numbering_total or row.get('numbering_style') != NUMBERING_STYLE:
            # Keep the original shipping and GS1 pages. Only the packing-list
            # pages need refreshing when the user changes the total or style.
            with fitz.open(stream=data, filetype='pdf') as previous, fitz.open() as refreshed:
                refreshed.insert_pdf(previous, from_page=0, to_page=1)
                packing = render_packing_list_pages(pack, order_index=self.number(pack), total_orders=self.numbering_total)
                with fitz.open(stream=packing, filetype='pdf') as packing_pages:
                    refreshed.insert_pdf(packing_pages)
                data = refreshed.tobytes(garbage=4, deflate=True)
            self.save_bundle(pack, data)
        self.reused += 1
        return data

    def save_bundle(self, pack, data: bytes) -> None:
        with fitz.open(stream=data, filetype="pdf") as doc:
            if doc.page_count < 3:
                raise ValueError("A saved output must include shipping label, GS1 label and packing list.")
        atomic_bytes(self.bundle_path(pack), data)
        with self.store.connect() as db:
            db.execute("UPDATE packing_lists SET bundle_hash=?, printed_total=?, numbering_style=?, status=CASE WHEN status='ready' THEN 'ready' ELSE 'staged' END WHERE session_id=? AND identity=?",
                       (digest(data), self.numbering_total, NUMBERING_STYLE, self.session["id"], self.key(pack)))

        self.checkpoint()

    def complete(self, output_path: Path) -> None:
        if not output_path.is_file():
            raise ValueError("The finished download was not saved.")
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            for key in self.plans:
                row = db.execute("SELECT bundle_hash FROM packing_lists WHERE session_id=? AND identity=?", (self.session["id"], key)).fetchone()
                path = self.store.directory(self.session["id"]) / "bundles" / f"{key}.pdf"
                if not row or not row[0] or not path.is_file() or file_digest(path) != row[0]:
                    raise ValueError("A packing list is not safely saved. Resume this batch before continuing.")
            db.executemany("UPDATE packing_lists SET status='ready' WHERE session_id=? AND identity=?", [(self.session["id"], key) for key in self.plans])
        self.checkpoint()
