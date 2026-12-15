"""Private workbench drafts beside each local library. No changes to experiment records."""

import hashlib
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock

from pydantic import TypeAdapter, ValidationError

from . import methods, store
from .ai_client import MAX_ITEMS

_lock = Lock()
_steps = TypeAdapter(list[methods.Step])


def _file(database: Path, paper_id: str):
    name = hashlib.sha256(paper_id.encode()).hexdigest()
    return database.with_name(database.name + ".methods") / (name + ".json")


def _read(path):
    if not path.exists():
        return "", []
    data = path.read_bytes()
    try:
        steps = _steps.validate_json(data)
    except ValidationError:
        raise ValueError("本地操作表已损坏，请保留文件并检查备份。") from None
    if len(steps) > MAX_ITEMS:
        raise ValueError("本地操作表超出步骤上限。")
    return hashlib.sha256(data).hexdigest(), steps


def read(database, paper_id, pages):
    try:
        revision, steps = _read(_file(database, paper_id))
    except OSError:
        raise ValueError("操作表读取失败，请检查本地文件权限。") from None
    return {"paper_id": paper_id, "revision": revision, "steps": methods.rows(pages, steps)}


def save(database, paper_id, pages, steps, revision):
    """Check against the source and last revision before replacing a private draft."""
    rows = methods.rows(pages, steps)
    path = _file(database, paper_id)
    with _lock:
        try:
            current, old = _read(path)
            if current != revision:
                raise store.Conflict("另一窗口已更新操作表。请保留当前批注，刷新后再修改。")
            if not {r["id"] for r in methods.rows(pages, old)}.issubset(r["id"] for r in rows):
                raise store.Conflict("不能覆盖已有步骤，请先重新载入操作表。")
            data = _steps.dump_json(steps)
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
                if temp is not None:
                    temp.unlink(missing_ok=True)
        except OSError:
            raise ValueError("批注保存失败，请检查本地目录权限和空间。") from None
    return {"paper_id": paper_id, "revision": hashlib.sha256(data).hexdigest(), "steps": rows}


def evidence(database, paper_id, pages, page):
    """Build read-only references for the existing PDF overlay."""
    try:
        current = read(database, paper_id, pages)
    except ValueError:
        # A damaged draft must not prevent review of independent saved parameters.
        return []
    result = []
    for row in current["steps"]:
        src = row["sources"][0]
        if src["page"] == page:
            result.append(
                {
                    "parameter_id": row["id"],
                    "value_text": "",
                    "unit": "",
                    "verification_status": "verified" if row["checked"] else "pending_review",
                    "evidence": [{"page": page, "quote": src["quote"], "location": "论文操作"}],
                }
            )
    return result
