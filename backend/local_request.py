"""Require an explicit same-origin JSON request before contacting any external service."""

from fastapi import HTTPException, Request


def require_local_json(request: Request):
    expected = str(request.base_url).rstrip("/")
    if request.headers.getlist("origin") != [expected]:
        raise HTTPException(403, "请从本机工作台发起操作。")
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "请使用 JSON 请求。")
