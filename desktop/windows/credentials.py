"""Current-user DPAPI vault. Only the authenticated desktop service installs it."""

import ctypes
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from uuid import uuid4

from backend.store import Conflict

_MAX_BYTES = 12 * 1024**2
_NO_UI = 1


class _Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]


def _crypt(data: bytes, *, decrypt=False) -> bytes:
    buf = ctypes.create_string_buffer(data)
    source = _Blob(len(data), ctypes.addressof(buf))
    result = _Blob()
    crypt = ctypes.windll.crypt32
    call = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    if not call(ctypes.byref(source), None, None, None, None, _NO_UI, ctypes.byref(result)):
        raise OSError("DPAPI")
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(result.data))
        ctypes.memset(buf, 0, len(buf))


class UserVault:
    def __init__(self, path: Path):
        self.path = path
        self.lock = Lock()

    def _load(self):
        try:
            with self.path.open("rb") as file:
                data = file.read(_MAX_BYTES + 1)
            if len(data) <= _MAX_BYTES:
                profiles = json.loads(_crypt(data, decrypt=True))
                if isinstance(profiles, list) and all(isinstance(p, dict) for p in profiles):
                    return profiles
        except FileNotFoundError:
            return []
        except (OSError, ValueError, RecursionError):
            pass
        raise ValueError("无法解密本机配置，请使用原 Windows 账户，或清除密钥后重新设置。")

    @staticmethod
    def _public(profiles):
        keys = ("profile_id", "provider", "base_url", "model", "models")
        return [{key: row[key] for key in keys} for row in profiles]

    def profiles(self):
        with self.lock:
            return self._public(self._load())

    def resolve(self, profile_id, provider, base_url):
        with self.lock:
            for profile in self._load():
                if (
                    profile["profile_id"] == profile_id
                    and profile["provider"] == provider
                    and profile["base_url"] == base_url
                ):
                    return profile["key"]
        raise Conflict("密钥已清除或接收方已更改，请重新配置。")

    def save(self, *, provider, base_url, model, models, key, previous_id):
        with self.lock:
            existing = self._load()
            if previous_id and not any(p["profile_id"] == previous_id for p in existing):
                raise Conflict("配置已更改，请重新打开 AI 配置。")
            profiles = [
                {
                    "profile_id": uuid4().hex,
                    "provider": provider,
                    "base_url": base_url,
                    "model": model,
                    "models": models,
                    "key": key,
                }
            ] + [p for p in existing if (p["provider"], p["base_url"]) != (provider, base_url)]
            if len(profiles) > 24:
                raise ValueError("已保存 24 个接收方，请先清除不再使用的密钥。")
            self._write(profiles)
            return self._public(profiles)

    def _write(self, profiles):
        temp = None
        try:
            encrypted = _crypt(json.dumps(profiles, ensure_ascii=False).encode())
            if len(encrypted) > _MAX_BYTES:
                raise ValueError("本机配置过大，请先清理不再使用的配置。")
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=self.path.parent, delete=False) as file:
                temp = Path(file.name)
                file.write(encrypted)
            os.replace(temp, self.path)
        except OSError:
            raise ValueError("未能保存密钥，请检查 Windows 账户或存储目录。") from None
        finally:
            if temp:
                temp.unlink(missing_ok=True)

    def clear(self, profile_id=""):
        with self.lock:
            if profile_id:
                profiles = self._load()
                kept = [p for p in profiles if p["profile_id"] != profile_id]
                if len(kept) == len(profiles):
                    raise Conflict("服务已更改，请重新打开 AI 配置。")
                if kept:
                    self._write(kept)
                    return self._public(kept)
            try:
                self.path.unlink(missing_ok=True)
            except OSError:
                raise ValueError("清除密钥失败，请检查本机权限。") from None
            return []
