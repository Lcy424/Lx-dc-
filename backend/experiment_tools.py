"""Local optional workers for photo recognition and native Origin projects."""

import io
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageOps

from .photo_table import JoinedRows, compare_readings, reconstruct

ROOT = Path(__file__).resolve().parent.parent
MAX_PHOTO_BYTES = 12 * 1024**2
MAX_PIXELS = 32_000_000
MAX_PROJECT_BYTES = 64 * 1024**2


class ToolError(Exception):
    """Only fixed messages are sent to the workbench."""


def interpreter(tool: str) -> Path:
    runtime = ROOT.parent / "runtime"
    if (
        tool in {"ocr", "origin"}
        and Path(sys.executable) == runtime / "python.exe"
        and (runtime / "python312._pth").is_file()
    ):
        # The Windows distribution includes both workers in the isolated runtime.
        return Path(sys.executable)
    folder = ROOT / "storage" / (tool + "-env")
    return folder / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def has_origin() -> bool:
    if os.name != "nt" or not interpreter("origin").is_file():
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"Origin.Application\CLSID"):
            return True
    except OSError:
        return False


def _worker(tool: str, payload: bytes, timeout: int, folder=None) -> bytes:
    # Only the bundled script names and a server-created working directory are used.
    # Do not forward API credentials, photo paths or user-provided commands.
    python = interpreter(tool)
    if not python.is_file():
        raise ToolError("本机未安装相应的可选组件，请查看 README 中的安装步骤。")
    script = ROOT / "scripts" / (tool + "_worker.py")
    keep = {
        "systemroot",
        "windir",
        "temp",
        "tmp",
        "localappdata",
        "appdata",
        "userprofile",
        "path",
        "programdata",
        "programfiles",
        "programfiles(x86)",
        "commonprogramfiles",
        "systemdrive",
        "username",
        "home",
        "lang",
        "ld_library_path",
    }
    env = {k: v for k, v in os.environ.items() if k.lower() in keep}
    try:
        job = subprocess.run(
            [str(python), "-I", "-B", "-X", "utf8", str(script)],
            cwd=folder or ROOT,
            env=env,
            input=payload,
            capture_output=True,
            timeout=timeout,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired:
        raise ToolError("本机处理超时，请缩小表格或检查应用程序状态后重试。") from None
    except OSError:
        raise ToolError("无法启动本机组件，请检查安装。") from None
    if job.returncode:
        if tool == "ocr":
            raise ToolError("本机文字识别未完成，请检查组件或手动录表。")
        raise ToolError("Origin 未能生成工程，请确认授权、启动状态和可用模板，或先导出 CSV。")
    return job.stdout


def image_bytes(data: bytes) -> bytes:
    try:
        with Image.open(io.BytesIO(data), formats=("JPEG", "PNG")) as image:
            if image.width * image.height > MAX_PIXELS or getattr(image, "n_frames", 1) != 1:
                raise ValueError("请使用 3200 万像素以内的单张静态表格照片。")
            if min(image.size) < 80:
                raise ValueError("图片分辨率太低，请重新拍摄。")
            image.draft("RGB", (2200, 2200))
            image.thumbnail((2200, 2200))
            normalized = ImageOps.exif_transpose(image).convert("RGBA")
            clean = Image.new("RGB", normalized.size, "white")
            clean.paste(normalized, mask=normalized.getchannel("A"))
            out = io.BytesIO()
            clean.save(out, format="PNG")
            return out.getvalue()
    except (OSError, Image.DecompressionBombError, SyntaxError, OverflowError):
        raise ValueError("请使用可以打开的 PNG 或 JPEG 照片。") from None


def _boxes(pixels):
    result = _worker("ocr", pixels, 60)
    try:
        boxes = json.loads(result)
        if not isinstance(boxes, list):
            raise TypeError
        return boxes
    except (ValueError, TypeError, RecursionError):
        raise ToolError("无法读取本机识别结果，请检查组件。") from None


def recognize(data: bytes) -> dict:
    # OCR happens on pixels without the file name, EXIF or original metadata.
    pixels = image_bytes(data)
    boxes = _boxes(pixels)
    try:
        first = reconstruct(boxes)
    except JoinedRows as merged:
        # Preserve the pixels. Give the detector room to find independent boxes.
        with Image.open(io.BytesIO(pixels)) as image:
            pad = max(28, round(max(image.size) / 4))
            framed = io.BytesIO()
            ImageOps.expand(image, border=pad, fill="white").save(framed, format="PNG")
        return merged.check(reconstruct(_boxes(framed.getvalue())))
    if not first["uncertain"]:
        return first
    # A tight crop can merge digits across cells. Only retry if a box actually
    # touches an edge. A white border gives the detector room to expand.
    with Image.open(io.BytesIO(pixels)) as image:
        at_edge = any(
            min(x, y, image.width - 1 - x, image.height - 1 - y) <= 1
            for _, _, box in boxes
            for x, y in box
        )
        if not at_edge:
            return first
        framed = io.BytesIO()
        ImageOps.expand(image, border=28, fill="white").save(framed, format="PNG")
    try:
        second = reconstruct(_boxes(framed.getvalue()))
    except (ValueError, ToolError):
        first["warnings"].append("复读未完成，请对照原图检查首轮结果。")
        return first
    return compare_readings(first, second)


def project(plot: dict, mode: str, grid: bool) -> bytes:
    if not has_origin():
        raise ToolError("本机需要 Origin 和导出组件。也可以导出 CSV、SVG 或 PNG。")
    config = plot["plot_config"]
    chart = config.get("chart")
    lines = (
        chart["series"]
        if chart
        else [{"x": config["x"], "y": config["y"], "label": config["y"], "side": "left"}]
    )
    series = []
    for line in lines:
        series.append(
            {
                "label": line["label"],
                "side": line["side"],
                "x": line["x"],
                "y": line["y"],
                "experiment": line.get("experiment_id", plot["experiment_id"]),
                "points": line.get("points", plot["points"]),
            }
        )
    payload = json.dumps(
        {
            "plot_id": plot["plot_id"],
            "origin": plot["data_origin"],
            "series": series,
            "axes": chart["axes"] if chart else {},
            "mode": mode,
            "grid": grid,
        },
        allow_nan=False,
        ensure_ascii=False,
    ).encode()
    try:
        with TemporaryDirectory(prefix="paper2lab-origin-") as folder:
            _worker("origin", payload, 120, folder)
            result = Path(folder) / "chart.opju"
            if not result.is_file() or not 1000 < result.stat().st_size <= MAX_PROJECT_BYTES:
                raise ToolError("Origin 未生成有效工程，请先导出 CSV。")
            return result.read_bytes()
    except OSError:
        raise ToolError("无法读取或清理临时工程，请检查本机磁盘与 Origin 状态。") from None
