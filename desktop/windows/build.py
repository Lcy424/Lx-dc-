"""Build the user-level Windows app without copying a private site or database."""

import argparse
import base64
import hashlib
import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import tomllib
import zipfile
from importlib import metadata
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SDK = "1.0.4402.50"
SDK_HASH = "ce932a5fc2e49a050839434eec3d31f8ff0b7cb8e2ffcc79cb541b256f4b1f2b"
COMPILER_HASH = "e0f9f1dc32032650c6629f6dee41eb6d20ba140e4e3c07c25d8a24f9ba781644"
WEBVIEW = "MicrosoftEdgeWebView2RuntimeInstallerX64.exe"
TMP = ROOT / "tmp/windows"


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def require(valid, description):
    if not valid:
        raise SystemExit(f"Build stopped: {description}")


def write_text(path, text):
    path.write_text(text, encoding="utf-8-sig", newline="\r\n")


def package_versions():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text("utf8"))["project"]
    locked = tomllib.loads((ROOT / "uv.lock").read_text("utf8"))["package"]
    versions = {canonicalize_name(pkg["name"]): pkg["version"] for pkg in locked}
    pending = [Requirement(spec) for spec in project["dependencies"]]
    runtime = {}
    while pending:
        req = pending.pop()
        key = canonicalize_name(req.name)
        if (req.marker and not req.marker.evaluate()) or key in runtime:
            continue
        dist = metadata.distribution(req.name)
        require(versions[key] == dist.version and dist.version in req.specifier, key)
        runtime[key] = (dist, Path(sysconfig.get_path("purelib")))
        pending.extend(Requirement(dep) for dep in (dist.requires or []))

    # Include only named wheels from the two isolated environments, never their
    # launchers, cache, unrelated tools, downloaded user files or local settings.
    pins = [Requirement(row) for row in (HERE / "workers.txt").read_text("utf8").splitlines()]
    workers = {}
    for tool in ("ocr", "origin"):
        site = ROOT / "storage" / f"{tool}-env" / "Lib/site-packages"
        for dist in metadata.distributions(path=[str(site)]):
            workers[canonicalize_name(dist.name)] = (dist, site)
    for req in pins:
        key = canonicalize_name(req.name)
        require(key in workers and workers[key][0].version in req.specifier, key)
        runtime.setdefault(key, workers[key])
        require(runtime[key][0].version in req.specifier, key)
    return project["version"], runtime


def copy_wheel(key, dist, site, target):
    notices = 0
    for item in dist.files or []:
        if (
            item.is_absolute()
            or ".." in item.parts
            or not item.hash
            or item.suffix.lower() in {".pyc", ".exe"}
            or "tests" in item.parts
            or "test" in item.parts
            or item.name in {"INSTALLER", "REQUESTED", "direct_url.json"}
        ):
            continue
        source = Path(dist.locate_file(item)).resolve(strict=True)
        require(source.is_relative_to(site.resolve()), key)
        data = source.read_bytes()
        digest = hashlib.new(item.hash.mode, data).digest()
        require(base64.urlsafe_b64encode(digest).rstrip(b"=").decode() == item.hash.value, item)
        if any(term in str(item).lower() for term in ("licen", "copying")):
            notices += 1
        out = target / item
        out.parent.mkdir(parents=True, exist_ok=True)
        require(not out.exists() or out.read_bytes() == data, f"conflicting files: {item}")
        out.write_bytes(data)
    require(notices, f"missing license: {key}")


def copy_runtime(folder, packages):
    base = Path(sys.base_prefix).resolve()
    folder.mkdir()
    for name in (
        "LICENSE.txt",
        "python.exe",
        "python312.dll",
        "python3.dll",
        "vcruntime140.dll",
        "vcruntime140_1.dll",
    ):
        shutil.copyfile(base / name, folder / name)
    for directory in ("Lib", "DLLs"):
        for src in (base / directory).rglob("*"):
            if not src.is_file() or src.suffix not in {
                ".py",
                ".pyd",
                ".dll",
                ".txt",
                ".pem",
                ".cfg",
                ".pickle",
            }:
                continue
            rel = src.relative_to(base)
            if set(rel.parts) & {
                "site-packages",
                "__pycache__",
                "ensurepip",
                "idlelib",
                "tkinter",
                "turtledemo",
                "test",
                "tests",
                "venv",
            } or src.name in {"_tkinter.pyd", "tcl86t.dll", "tk86t.dll"}:
                continue
            require(src.resolve().is_relative_to(base), rel)
            (folder / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, folder / rel)
    (folder / "python312._pth").write_text(
        ".\nDLLs\nLib\nLib\\site-packages\n..\\app\n", encoding="ascii"
    )
    for key, (dist, site) in sorted(packages.items()):
        copy_wheel(key, dist, site, folder / "Lib/site-packages")


def copy_code(folder):
    files = (
        subprocess.check_output(["git", "ls-files", "-z", "--", "backend", "frontend"], cwd=ROOT)
        .decode("utf8")
        .split("\0")
    )
    paths = [
        Path(name)
        for name in files
        if (Path(name).parent == Path("backend") and Path(name).suffix == ".py")
        or (Path(name).parent == Path("frontend") and Path(name).suffix in {".html", ".js", ".css"})
    ]
    paths.extend(
        map(
            Path,
            (
                "desktop/windows/server.py",
                "desktop/windows/credentials.py",
                "samples/csv/response-simulated.csv",
                "scripts/ocr_worker.py",
                "scripts/origin_worker.py",
            ),
        )
    )
    for name in paths:
        src = ROOT / name
        require(src.resolve(strict=True) == src, name)
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, folder / name)


def compile_host(stage, app, tools, version):
    sdk = tools / "webview2.nupkg"
    require(sha(sdk) == SDK_HASH, "WebView2 SDK")
    dlls = ("Microsoft.Web.WebView2.Core.dll", "Microsoft.Web.WebView2.WinForms.dll")
    with zipfile.ZipFile(sdk) as source:
        for name in dlls:
            (app / name).write_bytes(source.read("lib/net462/" + name))
        (app / "WebView2Loader.dll").write_bytes(
            source.read("runtimes/win-x64/native/WebView2Loader.dll")
        )
        for name in ("LICENSE.txt", "NOTICE.txt"):
            (app / ("WebView2-" + name)).write_bytes(source.read(name))

    csc = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    command = [csc, "/nologo", "/codepage:65001", "/warnaserror+", "/optimize+", "/platform:x64"]
    subprocess.run([*command, f"/out:{stage / 'Brand.exe'}", HERE / "Brand.cs"], check=True)
    subprocess.run([stage / "Brand.exe", stage], check=True)
    (stage / "Version.cs").write_text(
        f'[assembly: System.Reflection.AssemblyVersion("{version}.0")]\n'
        f'[assembly: System.Reflection.AssemblyInformationalVersion("{version}")]\n',
        encoding="ascii",
    )
    subprocess.run(
        [
            *command,
            "/target:winexe",
            f"/win32manifest:{HERE / 'app.manifest'}",
            f"/out:{app / 'Paper2Lab.exe'}",
            f"/win32icon:{stage / 'Paper2Lab.ico'}",
            *(f"/r:{app / name}" for name in dlls),
            stage / "Version.cs",
            HERE / "Program.cs",
            HERE / "LocalService.cs",
            HERE / "PaperWindow.cs",
            HERE / "PaperMenuRenderer.cs",
            HERE / "PaperTabStrip.cs",
            HERE / "PaperTabs.cs",
            HERE / "Menus.cs",
            HERE / "Workbench.cs",
        ],
        check=True,
    )


def verify_app(app):
    # Run the staged interpreter in isolation. Nothing may resolve to the developer's venv.
    subprocess.run(
        [
            app / "runtime/python.exe",
            "-I",
            "-S",
            "-B",
            "-X",
            "utf8",
            "-c",
            (
                "import sys,pathlib;root=pathlib.Path(sys.executable).parents[1];"
                "assert all(pathlib.Path(p).is_relative_to(root) for p in sys.path);"
                "import desktop.windows.server,backend.main,backend.demo,backend.experiment_tools as w;"
                "assert w.interpreter('ocr')==pathlib.Path(sys.executable);"
                "assert backend.demo.DEMO_CSV.is_file();"
                "import rapidocr,onnxruntime,cv2,OriginExt;"
                "assert len(list((pathlib.Path(rapidocr.__file__).parent/'models').glob('*.onnx')))>=3"
            ),
        ],
        cwd=app,
        check=True,
    )
    blocked = [
        form.encode(encoding).lower()
        for p in (ROOT, Path.home())
        for form in (str(p), p.as_posix(), str(p).replace("\\", "\\\\"))
        for encoding in ("utf8", "utf-16-le")
    ]
    for file in app.rglob("*"):
        if not file.is_file():
            continue
        require(
            not file.name.lower().startswith(".env")
            and file.suffix.lower()
            not in {
                ".sqlite",
                ".sqlite3",
                ".db",
                ".pyc",
                ".env",
                ".eml",
                ".vcf",
                ".pdf",
                ".key",
                ".opju",
            },
            file,
        )
        data = file.read_bytes().lower()
        require(not any(part in data for part in blocked), f"local path in {file.name}")


def installer(stage, tools, version, dest):
    compiler = tools / "Inno/ISCC.exe"
    require(sha(compiler) == COMPILER_HASH, "Inno Setup 7.1.1 x64")
    redist = tools / WEBVIEW
    # The evergreen URL changes. Require the official Authenticode publisher at every build.
    subprocess.run(
        [
            Path(os.environ["WINDIR"]) / "System32/WindowsPowerShell/v1.0/powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            (
                "$env:PSModulePath=$PSHOME+'\\Modules'; $ErrorActionPreference='Stop'; "
                "$s=Get-AuthenticodeSignature -LiteralPath $env:P2L_WEBVIEW; "
                "if ($s.Status -ne 'Valid' -or $s.SignerCertificate.Subject "
                "-notlike 'CN=Microsoft Corporation,*') {exit 1}"
            ),
        ],
        env={**os.environ, "P2L_WEBVIEW": str(redist)},
        check=True,
    )
    print(f"WebView2 offline {sha(redist)}", flush=True)
    subprocess.run(
        [
            compiler,
            "/Qp",
            f"/DStage={stage}",
            f"/DTools={tools}",
            f"/DVersion={version}",
            f"/O{dest.parent}",
            f"/F{dest.stem}",
            HERE / "setup.iss",
        ],
        check=True,
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--tools", type=Path, default=TMP / "tools")
    cli.add_argument("--output", type=Path, default=ROOT / "outputs/研迹桌面版")
    cli.add_argument("--stage-only", action="store_true", help="Keep an isolated QA directory")
    args = cli.parse_args()
    require(
        sys.platform == "win32" and sys.version_info[:2] == (3, 12) and sys.maxsize > 2**32,
        "Use Windows x64 CPython 3.12.",
    )
    version, packages = package_versions()
    tools = args.tools.resolve()
    TMP.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix="package-", dir=TMP))
    print(f"Stage: {stage}", flush=True)
    app = stage / "Paper2Lab"
    copy_code(app / "app")
    copy_runtime(app / "runtime", packages)
    compile_host(stage, app, tools, version)
    write_text(app / "使用说明.txt", (HERE / "guide.txt").read_text("utf8"))
    write_text(
        app / "第三方组件.txt",
        f"CPython {sys.version.split()[0]}  ·  runtime/LICENSE.txt\n"
        f"Microsoft WebView2 SDK {SDK}  ·  WebView2-LICENSE.txt / WebView2-NOTICE.txt\n"
        "安装程序由 Inno Setup 生成  ·  https://jrsoftware.org/\n"
        "以下组件的声明和许可文件位于 runtime/Lib/site-packages 对应目录。\n\n"
        + "\n".join(f"{k} {d.version}" for k, (d, _) in sorted(packages.items()))
        + "\n",
    )
    verify_app(app)
    if args.stage_only:
        return
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    name = f"Paper2Lab-{version}-win-x64"
    archive = stage / f"{name}-portable.zip"
    setup = stage / f"{name}-setup.exe"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as bundle:
        for file in sorted(app.rglob("*")):
            if file.is_file():
                bundle.write(file, file.relative_to(stage))
    with zipfile.ZipFile(archive) as bundle:
        require(bundle.testzip() is None, "portable archive")
    installer(stage, tools, version, setup)
    lines = []
    for file in (setup, archive):
        digest = sha(file)
        shutil.copyfile(file, output / file.name)
        require(sha(output / file.name) == digest, file.name)
        lines.append(f"{digest}  {file.name}")
    (output / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="ascii")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
