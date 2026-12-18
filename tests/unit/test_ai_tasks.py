"""Unit tests for in-memory background parse task lifecycle, expiry, and eviction."""

import time
from threading import Event

import pytest
from fastapi import HTTPException

from backend import ai_tasks


def _meta(paper_id: str) -> dict:
    return {
        "paper_id": paper_id,
        "start_page": 2,
        "end_page": 2,
        "purpose": "extract",
        "discipline": "",
        "provider": "gemini",
        "host": "generativelanguage.googleapis.com",
        "model": "chosen-model",
        "has_instruction": False,
    }


def _wait_terminal(tasks: ai_tasks.ParseTasks, paper_id: str, timeout: float = 3.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        snap = tasks.status(paper_id, include_result=True)
        if snap is not None and snap["state"] != "running":
            return snap
        time.sleep(0.01)
    pytest.fail(f"Task for {paper_id} did not finish within {timeout}s")


def test_running_task_rejects_clear_and_old_id_cannot_clear_replacement():
    tasks = ai_tasks.ParseTasks()
    paper_id = "PAPER-" + "a" * 24
    entered = Event()
    release = Event()

    def first_work(review):
        entered.set()
        assert release.wait(timeout=3.0)
        review()
        return {"items": [{"value_text": "1"}]}

    first = tasks.start(_meta(paper_id), "", first_work)
    assert entered.wait(timeout=3.0)
    assert tasks.clear(paper_id, first["task_id"]) is False
    with pytest.raises(HTTPException) as exc:
        tasks.start(_meta(paper_id), first["task_id"], lambda _r: {"items": []})
    assert exc.value.status_code == 409

    release.set()
    done_first = _wait_terminal(tasks, paper_id)
    assert done_first["state"] == "completed" and done_first["stage"] == "done"

    second = tasks.start(
        _meta(paper_id), first["task_id"], lambda _r: {"items": [{"value_text": "2"}]}
    )
    done_second = _wait_terminal(tasks, paper_id)
    assert second["task_id"] != first["task_id"]
    assert done_second["result"] == {"items": [{"value_text": "2"}]}
    assert tasks.clear(paper_id, first["task_id"]) is False
    assert tasks.status(paper_id, include_result=False)["task_id"] == second["task_id"]
    assert tasks.clear(paper_id, second["task_id"]) is True
    assert tasks.status(paper_id, include_result=True) is None


def test_expiry_removes_finished_preview_without_waiting(monkeypatch):
    tasks = ai_tasks.ParseTasks()
    paper_id = "PAPER-" + "b" * 24
    monkeypatch.setattr(ai_tasks, "PREVIEW_SECONDS", 60)

    snap = tasks.start(_meta(paper_id), "", lambda _r: {"items": []})
    done = _wait_terminal(tasks, paper_id)
    assert done["state"] == "completed"

    real_monotonic = time.monotonic
    monkeypatch.setattr(ai_tasks.time, "monotonic", lambda: real_monotonic() + 61)
    assert tasks.status(paper_id, include_result=True) is None
    assert tasks.clear(paper_id, snap["task_id"]) is False


def test_cache_evicts_oldest_paper_beyond_max_previews(monkeypatch):
    tasks = ai_tasks.ParseTasks()
    monkeypatch.setattr(ai_tasks, "MAX_PREVIEWS", 3)
    paper_ids = [f"PAPER-{i:024x}" for i in range(4)]

    for pid in paper_ids:
        tasks.start(_meta(pid), "", lambda _r, p=pid: {"paper_id": p})
        _wait_terminal(tasks, pid)

    assert tasks.status(paper_ids[0], include_result=False) is None
    for pid in paper_ids[1:]:
        snap = tasks.status(pid, include_result=True)
        assert snap is not None and snap["result"] == {"paper_id": pid}
        assert tasks.clear(pid, snap["task_id"]) is True


def test_unexpected_worker_exception_is_sanitized():
    tasks = ai_tasks.ParseTasks()
    paper_id = "PAPER-" + "c" * 24
    secret = "sk-should-never-appear-in-error"

    def broken(_review):
        raise RuntimeError(f"boom {secret}")

    snap = tasks.start(_meta(paper_id), "", broken)
    done = _wait_terminal(tasks, paper_id)
    assert done["state"] == "failed" and done["stage"] == "done"
    assert "result" not in done
    assert secret not in done["error"] and "解析未能完成" in done["error"]
    assert tasks.clear(paper_id, snap["task_id"]) is True
