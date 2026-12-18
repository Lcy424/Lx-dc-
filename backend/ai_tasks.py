"""Short-lived local previews. Only the worker receives the model call and credentials."""

import time
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, field
from secrets import token_hex
from threading import Lock, Thread, Timer

from fastapi import HTTPException

from .ai_client import InferenceError

PREVIEW_SECONDS = 30 * 60
MAX_PREVIEWS = 8


@dataclass
class _Task:
    metadata: dict
    task_id: str = field(default_factory=lambda: token_hex(16))
    started_at: int = field(default_factory=lambda: int(time.time() * 1000))
    started: float = field(default_factory=time.monotonic)
    finished: float | None = None
    stage: str = "model"
    result: dict | None = None
    error: str = ""
    expiry: Timer | None = None

    def snapshot(self, include_result=False):
        state = "running"
        if self.finished is not None:
            state = "failed" if self.error else "completed"
        data = {
            **self.metadata,
            "task_id": self.task_id,
            "started_at": self.started_at,
            "elapsed_ms": int(((self.finished or time.monotonic()) - self.started) * 1000),
            "state": state,
            "stage": self.stage,
        }
        if self.error:
            data["error"] = self.error
        if self.result and "reading_review" in self.result:
            # A minimized reader can route to the correct view without fetching any excerpts.
            data["reading_saved"] = self.result["reading_review"]["saved"]
        if include_result and self.result is not None:
            data["result"] = self.result
        return data


class ParseTasks:
    """One provider call per workbench, even across synchronous and background routes."""

    def __init__(self):
        self._lock = Lock()
        self._busy = False
        self._tasks: dict[str, _Task] = {}

    def _reserve(self):
        if self._busy:
            raise HTTPException(409, "已有解析任务正在进行，请稍后再试。")
        self._busy = True

    @contextmanager
    def exclusive(self):
        with self._lock:
            self._reserve()
        try:
            yield
        finally:
            with self._lock:
                self._busy = False

    def status(self, paper_id, include_result):
        with self._lock:
            task = self._tasks.get(paper_id)
            if task is None:
                return None
            if task.finished is not None and time.monotonic() - task.finished >= PREVIEW_SECONDS:
                self._remove(paper_id)
                return None
            return task.snapshot(include_result)

    def _remove(self, paper_id):
        task = self._tasks.pop(paper_id)
        if task.expiry:
            task.expiry.cancel()

    def reading_saved(self, paper_id, task_id, ids):
        """A local retry may finish after the user has replaced or cleared this task."""
        with self._lock:
            task = self._tasks.get(paper_id)
            if task and task.task_id == task_id and task.result:
                review = {"saved": True, "ids": ids}
                task.result = {**task.result, "reading_review": review}

    def clear(self, paper_id, task_id):
        with self._lock:
            task = self._tasks.get(paper_id)
            if not task or task.task_id != task_id or task.finished is None:
                return False
            self._remove(paper_id)
            return True

    def start(self, metadata: dict, replace_id: str, work: Callable):
        paper_id = metadata["paper_id"]
        task = _Task(metadata)
        with self._lock:
            previous = self._tasks.get(paper_id)
            if previous and previous.task_id != replace_id:
                raise HTTPException(409, "该文献已有解析任务，请查看现有进度或结果。")
            self._reserve()
            try:
                # Independent of the HTTP connection. Publish under the same lock used
                # by the worker, so an immediate response cannot race registration.
                Thread(target=self._run, args=(task, work), daemon=True).start()
            except RuntimeError:
                self._busy = False
                raise HTTPException(503, "暂时无法启动解析任务。") from None
            if previous:
                self._remove(paper_id)
            self._tasks[paper_id] = task
            return task.snapshot()

    def _run(self, task, work):
        def review():
            with self._lock:
                task.stage = "review"

        result, error = None, ""
        try:
            result = work(review)
        except InferenceError as exc:
            error = str(exc)
        except Exception:  # noqa: BLE001
            # This is the thread boundary. The default threading exception hook would
            # print arbitrary provider text. Publish a safe failure and release the slot.
            error = "解析未能完成，本次未保存。请检查所选页和模型设置。"
        finally:
            paper_id = task.metadata["paper_id"]
            with self._lock:
                self._busy = False
                task.finished = time.monotonic()
                task.stage, task.result, task.error = "done", result, error
                while len(self._tasks) > MAX_PREVIEWS:
                    self._remove(next(iter(self._tasks)))
                # Expire even if the user never opens this paper again.
                task.expiry = Timer(PREVIEW_SECONDS, self.clear, args=(paper_id, task.task_id))
                task.expiry.daemon = True
                task.expiry.start()
