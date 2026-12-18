"""Private reading drafts. Persist anchors and interpretations, never copied PDF text."""

import hashlib
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from typing import Literal

from pydantic import Field, TypeAdapter, ValidationError

from . import methods, reading, store

_lock = Lock()
MAX_TEXT = 600


class _Draft(reading.Note):
    # The quantity guard can keep an anchor without a usable AI interpretation.
    point: str = Field(max_length=120)
    purpose: Literal["humanities", "science"]
    source: str = Field(pattern=r"^[0-9a-f]{64}$")
    manual: str | None = Field(default=None, min_length=1, max_length=MAX_TEXT)
    status: Literal["pending_review", "verified", "rejected"] = "pending_review"

    def identity(self, paper_id):
        return _hash(f"{paper_id}:{self.purpose}:{self.kind}:{self.page}:{self.first}:{self.last}")


_drafts = TypeAdapter(list[_Draft])


def _hash(text):
    return hashlib.sha256(text.encode()).hexdigest()


def highlights(note):
    return {
        part: marks
        for part in ("quote", "before", "after")
        if part in note and len(marks := methods.highlights(note[part])) > 1
    }


def _source(paper_id, row):
    return _hash("\0".join([paper_id, row.get("before", ""), row["quote"], row.get("after", "")]))


def _rows(paper_id, pages, drafts):
    rows = []
    by_page = {}
    for key, draft in drafts.items():
        if draft.page > len(pages):
            raise ValueError("研读页码与本篇不符，请检查文库备份。")
        if draft.page not in by_page:
            page = pages[draft.page - 1].splitlines()
            lines = {(draft.page, i): s.strip() for i, s in enumerate(page, 1) if s.strip()}
            by_page[draft.page] = page, lines
        row = reading.passage(draft, *by_page[draft.page], draft.purpose)
        if not row or _source(paper_id, row) != draft.source:
            raise ValueError("研读引文与本篇不符，已保留原稿。请检查文库备份。")
        rows.append(
            {
                **row,
                "id": key,
                "purpose": draft.purpose,
                "text": draft.manual or row["point"],
                "edited": draft.manual is not None,
                "status": draft.status,
                "highlights": highlights(row),
            }
        )
    return sorted(rows, key=lambda row: (row["page"], row["first"]))


def _replace(path, data):
    path.parent.mkdir(exist_ok=True)
    temp = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as f:
            temp = Path(f.name)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)
    finally:
        if temp:
            temp.unlink(missing_ok=True)


def _snapshot(database, paper_id, pages, change=None, revision=None):
    """Serialize merges and edits. A failed validation/write leaves the last file intact."""
    path = database.with_name(database.name + ".readings") / (_hash(paper_id) + ".json")
    with _lock:
        try:
            try:
                data = path.read_bytes()
            except FileNotFoundError:
                data = None
            previous = _drafts.validate_json(data) if data is not None else []
            current = hashlib.sha256(data).hexdigest() if data is not None else ""
            if revision is not None and current != revision:
                raise store.Conflict("另一窗口已更新研读，请保留手稿，刷新后再修改。")
            index = {d.identity(paper_id): d for d in previous}
            if len(index) != len(previous):
                raise ValueError("本机研读稿条目重复，请检查文库备份。")
            if change is not None:
                change(index)
            rows = _rows(paper_id, pages, index)
            if change is not None and list(index.values()) != previous:
                updated = _drafts.dump_json(list(index.values()))
                _replace(path, updated)
                current = hashlib.sha256(updated).hexdigest()
            return {"paper_id": paper_id, "revision": current, "notes": rows}
        except ValidationError:
            raise ValueError("本机研读稿已损坏，请保留原文件并检查文库备份。") from None
        except OSError:
            raise ValueError("无法读写本机研读稿，请检查文件权限和可用空间。") from None


def read(database, paper_id, pages):
    return _snapshot(database, paper_id, pages)


def record(database, paper_id, pages, purpose, passages):
    """Only accept server-reviewed passages. A reparse never replaces a human decision."""
    ids = []

    def merge(index):
        for note in passages:
            draft = _Draft(
                purpose=purpose,
                page=note["page"],
                first=note["first"],
                last=note["last"],
                kind=note["kind"],
                point=note.get("context_point") or note["point"],
                source=_source(paper_id, note),
            )
            key = draft.identity(paper_id)
            ids.append(key)
            old = index.get(key)
            if old is None or (
                old.status == "pending_review" and old.manual is None and old.source == draft.source
            ):
                index[key] = draft

    return _snapshot(database, paper_id, pages, merge), ids


def update(database, pages, request):
    def apply(index):
        draft = index.get(request.id)
        if not draft:
            raise store.Conflict("本篇没有这条研读，请刷新。")
        action = request.action
        if draft.status == "rejected" and action != "reopen":
            raise store.Conflict("请先恢复这条研读。")
        if action in ("edit", "verify", "reset"):
            row = _rows(request.paper_id, pages, {request.id: draft})[0]
            if action == "verify":
                if not row["text"]:
                    raise ValueError("请先对照原文补写解读，再核验。")
                draft = draft.model_copy(update={"status": "verified"})
            elif action == "reset" or request.text != row["text"]:
                manual = request.text if action == "edit" else None
                draft = draft.model_copy(update={"manual": manual, "status": "pending_review"})
        else:
            status = "rejected" if action == "reject" else "pending_review"
            draft = draft.model_copy(update={"status": status})
        index[request.id] = draft

    return _snapshot(database, request.paper_id, pages, apply, request.revision)
