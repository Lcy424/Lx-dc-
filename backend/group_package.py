"""Offline, allowlisted Paper2Lab handover bundles. Archive members are never extracted to disk."""

import hashlib
import struct
from contextlib import closing, contextmanager
from tempfile import SpooledTemporaryFile
from typing import Literal
from uuid import uuid4
from zipfile import ZIP_STORED, BadZipFile, LargeZipFile, ZipFile

from pydantic import Field, ValidationError

from . import group_handover, group_results, store
from . import group_library as library
from .literature import MAX_PDF_BYTES, extract_candidates, parse_pdf

MIB = 1024**2
MAX_PACKAGE = 512 * MIB
MAX_INDEX = 4 * MIB
MANIFEST = "manifest.json"
REPORT = "交接清单.txt"
CHECKSUMS = "SHA256SUMS"
BASE_NAMES = {MANIFEST, REPORT, CHECKSUMS}
MAX_MEMBERS = library.MAX_SOURCES + library.MAX_RESULTS + len(BASE_NAMES)


class Manifest(library.Fields):
    format: Literal["Paper2Lab/group-v1", "Paper2Lab/group-v2", "Paper2Lab/group-v3"]
    document: library.Document
    attached: list[library.PaperId] = Field(max_length=library.MAX_SOURCES)


def pdf_name(key):
    return f"papers/{key}.pdf"


def result_name(ref):
    return f"results/{ref.id}.json"


def checksums(raw, text, manifest):
    entries = [
        (hashlib.sha256(raw).hexdigest(), MANIFEST),
        (hashlib.sha256(text).hexdigest(), REPORT),
    ]
    for key in manifest.attached:
        entries.append((manifest.document.sources[key].sha256, pdf_name(key)))
    for ref in manifest.document.results:
        entries.append((ref.id, result_name(ref)))
    return "".join(f"{sha}  {name}\n" for sha, name in entries).encode()


def package_format(doc):
    if doc.results:
        return "Paper2Lab/group-v3"
    return "Paper2Lab/group-v2" if doc.project.records else "Paper2Lab/group-v1"


def history_lines(project):
    """Print events in calendar order. Evidence numbers refer to the reading list above."""
    if not project.records:
        return []
    order = {entry.id: i for i, entry in enumerate(project.entries, 1)}
    open_count = sum(row.status == "open" for row in project.records)
    lines = ["", f"研究历程  {len(project.records)} 条记录 · {open_count} 项待跟进"]
    events = []
    for index, row in enumerate(project.records, 1):
        label = f"R{index:02d}"
        entry = [
            "",
            f"{row.date}  {label}  {library.RECORD_KIND[row.kind]}  {row.title}",
            f"记录人  {row.author or '未署名'}    当前状态  {library.STATES[row.status]}",
            f"观察与结果  {row.observation}",
        ]
        if row.cause:
            entry.append(f"可能原因  {row.cause}")
        if row.action:
            entry.append(f"处理与计划  {row.action}")
        if row.entry_ids:
            entry.append("阅读依据  " + "、".join(f"{order[key]:02d}" for key in row.entry_ids))
        events.append((row.date, entry))
        for update in row.updates:
            state = "已解决" if update.resolved else "待跟进"
            events.append(
                (
                    update.date,
                    [
                        "",
                        f"{update.date}  {label}  跟进  {row.title}",
                        f"{update.author or '未署名'} · {state}  {update.note}",
                    ],
                )
            )
    for _, event in sorted(events, key=lambda pair: pair[0]):
        lines.extend(event)
    return lines


def report(doc, attached=None):
    """Readable without Paper2Lab, a model, a network connection or a spreadsheet."""
    project = doc.project
    lines = [
        "研迹 Paper2Lab  /  课题交接清单",
        project.name,
        "",
        "研究问题  " + (project.goal or "待补充"),
        f"交接人  {project.lead or '待指定'}    接手人  {project.successor or '待指定'}",
        "交接留言  " + (project.note or "无"),
        (
            f"共 {len(doc.sources)} 篇文献，{len(project.entries)} 个阅读任务，"
            f"已接手 {sum(r.checked for r in project.entries)} 项。"
        ),
        "接手只表示认领任务。请对照原文核对结论与 AI 解读。",
    ]
    if attached is not None:
        lines.extend(
            [
                f"本包附带 {len(attached)} 份原文。其余文献可在本机另行导入同一版本 PDF。",
                "在工作台打开「课题组」，选择「导入交接包」，直接选择原始 ZIP 文件。",
            ]
        )
    for n, item in enumerate(project.entries, 1):
        ref = doc.sources[item.paper_id]
        title = ("[模拟文献] " if ref.demo else "") + ref.title
        who = item.owner or project.lead or "待指定"
        successor = item.successor or project.successor or "待指定"
        state = "已接手 " + item.accepted_at if item.checked else "待接手"
        lines.extend(
            [
                "",
                f"{n:02d}  {library.KIND[item.kind]}  {title}",
                "     "
                + " · ".join(
                    filter(
                        None, ["、".join(ref.authors), str(ref.year or ""), f"第 {item.page} 页"]
                    )
                ),
                f"     {who} → {successor}    {state}",
                "为什么读  " + item.why,
            ]
        )
        if item.origin == "reading":
            lines.append("来源说明  AI 辅助研读，需核对原文。")
        for label, value in [
            ("原文摘录", item.excerpt),
            ("注意事项", item.caution),
            ("下一步", item.next),
        ]:
            if value:
                lines.append(f"{label}  {value}")
        if attached is not None:
            lines.append(
                "原文文件  "
                + (pdf_name(item.paper_id) if item.paper_id in attached else "未随包提供")
            )
        lines.append("SHA-256   " + ref.sha256)
    lines.extend(history_lines(project))
    if doc.results:
        origins = {"simulated": "模拟", "public": "公开", "real": "实测", "plan": "计划"}
        lines.extend(["", f"已选实验成果  {len(doc.results)} 份（需支持 v3 的工作台）"])
        for index, ref in enumerate(doc.results, 1):
            parts = [
                label
                for label, present in [
                    ("方案", ref.has_plan),
                    ("单次报告", ref.has_report),
                    ("失败经验", ref.has_lesson),
                    ("下一步", ref.has_next),
                ]
                if present
            ]
            if ref.plot_count:
                parts.append(
                    f"{ref.plot_count} 图，共 {ref.series_count} 条曲线、{ref.point_count} 点"
                )
            lines.extend(
                [
                    f"{index:02d}  [{origins[ref.origin]}] {doc.sources[ref.paper_id].title}",
                    f"第 {ref.page} 页　{ref.target}　{ref.run_id}",
                    "交接内容  " + "、".join(parts),
                    "SHA-256   " + ref.id,
                ]
            )
    return ("\ufeff" + "\r\n".join(lines) + "\r\n").encode()


def export(db, doc, include_pdf):
    missing, unmatched = library.verify_entries(db, doc)
    if unmatched:
        raise ValueError("有摘录与本机原文不符，请在课题内重新定位。")
    attached = [key for key in doc.sources if include_pdf and key not in missing]
    manifest = Manifest(format=package_format(doc), document=doc, attached=attached)
    raw = manifest.model_dump_json().encode()
    text = report(doc, attached)
    if max(len(raw), len(text)) > MAX_INDEX:
        raise ValueError("交接文字过多，请拆分课题。")
    # Ownership passes to chunks() and the response's background close callback.
    target = SpooledTemporaryFile(max_size=8 * MIB)  # noqa: SIM115
    try:
        with ZipFile(target, "w", allowZip64=False) as pack:
            pack.writestr(MANIFEST, raw)
            pack.writestr(REPORT, text)
            pack.writestr(CHECKSUMS, checksums(raw, text, manifest))
            total = 0
            for ref in doc.results:
                data = group_results.payload(db, ref)
                total += len(data)
                if total > group_results.MAX_TOTAL:
                    raise ValueError("成果超过 32 MiB，请分批交接。")
                group_results.decode(data, ref, doc.sources[ref.paper_id])
                pack.writestr(result_name(ref), data)
            for key in attached:
                row = store.one(db, "SELECT rowid FROM papers WHERE id=?", key)
                with db.blobopen("papers", "pdf", row, readonly=True) as src:
                    if len(src) > MAX_PDF_BYTES or target.tell() + len(src) > MAX_PACKAGE:
                        raise ValueError("交接包超过 512 MiB。请取消附带 PDF，或拆分课题。")
                    sha = hashlib.sha256()
                    with pack.open(pdf_name(key), "w") as dest:
                        while chunk := src.read(MIB):
                            sha.update(chunk)
                            dest.write(chunk)
                    if sha.hexdigest() != doc.sources[key].sha256:
                        raise ValueError("原文指纹不同，已停止导出。")
        if target.tell() > MAX_PACKAGE:
            raise ValueError("交接包超过 512 MiB。请取消附带 PDF，或拆分课题。")
        target.seek(0)
        return target
    except BaseException:
        target.close()
        raise


def chunks(stream):
    with closing(stream):
        while chunk := stream.read(MIB):
            yield chunk


def validate(pack):
    entries = pack.infolist()
    names = {part.filename for part in entries}
    if (
        not 3 <= len(entries) <= MAX_MEMBERS
        or len(names) != len(entries)
        or not BASE_NAMES <= names
        or sum(part.file_size for part in entries) > MAX_PACKAGE
    ):
        raise ValueError("交接包文件清单无效。")
    for part in entries:
        limit = MAX_INDEX if part.filename in BASE_NAMES else MAX_PDF_BYTES
        if part.filename.startswith("results/"):
            limit = group_results.MAX_BYTES
        if (
            part.flag_bits & 1
            or part.compress_type != ZIP_STORED
            or not 0 < part.file_size <= limit
            or part.file_size != part.compress_size
            or part.orig_filename != part.filename
        ):
            raise ValueError("请使用工作台原样导出的未加密交接包。")
    raw = pack.read(MANIFEST)
    manifest = Manifest.model_validate_json(raw)
    doc = manifest.document
    if manifest.format != package_format(doc):
        raise ValueError("交接包版本与研究记录不符。")
    attached = set(manifest.attached)
    if (
        len(attached) != len(manifest.attached)
        or not attached <= doc.sources.keys()
        or names
        != BASE_NAMES | {pdf_name(k) for k in attached} | {result_name(r) for r in doc.results}
    ):
        raise ValueError("文件与交接书目不一致。")
    text = report(doc, attached)
    if pack.read(REPORT) != text or pack.read(CHECKSUMS) != checksums(raw, text, manifest):
        raise ValueError("交接清单校验失败，请重新导出。")
    if (
        sum(pack.getinfo(result_name(ref)).file_size for ref in doc.results)
        > group_results.MAX_TOTAL
    ):
        raise ValueError("交接包的实验成果超过 32 MiB。")
    for ref in doc.results:
        group_results.decode(pack.read(result_name(ref)), ref, doc.sources[ref.paper_id])
    for key in attached:
        with pack.open(pdf_name(key)) as src:
            if library.digest(src) != doc.sources[key].sha256:
                raise ValueError("附带的 PDF 指纹不匹配。")
    return manifest


@contextmanager
def checked(stream, expected=""):
    size = stream.seek(0, 2)
    if size > MAX_PACKAGE:
        raise ValueError("交接包超过 512 MiB。")
    # Reject oversized central directories before ZipFile allocates any member objects.
    trailer = struct.Struct("<4s4H2IH")
    if size < trailer.size:
        raise ValueError("文件不是完整的交接包。")
    stream.seek(-trailer.size, 2)
    signature, disk, start, count, total, length, offset, comment = trailer.unpack(stream.read())
    if (
        signature != b"PK\x05\x06"
        or disk
        or start
        or comment
        or count != total
        or not 3 <= total <= MAX_MEMBERS
        or length > 65536
        or offset + length + trailer.size != size
    ):
        raise ValueError("请使用工作台导出的原始交接包。")
    stream.seek(0)
    digest = library.digest(stream)
    if expected and expected != digest:
        raise store.Conflict("文件已变化，请重新预览。")
    stream.seek(0)
    try:
        with ZipFile(stream, "r", allowZip64=False) as pack:
            manifest = validate(pack)
            yield pack, manifest, digest
    except (
        BadZipFile,
        struct.error,
        LargeZipFile,
        ValidationError,
        EOFError,
        NotImplementedError,
        UnicodeError,
        OverflowError,
    ):
        raise ValueError("交接包损坏、内容格式有误或版本不受支持。") from None


def resolve(db, doc):
    """Idempotence even after local edits and after a metadata-only delivery."""
    if db is None:
        return "new", doc.project.id
    row = db.execute(
        "SELECT local_id FROM lab.received WHERE fingerprint=?", (doc.fingerprint(),)
    ).fetchone()
    if row:
        return "existing", row[0]
    local, _ = library.lookup(db, doc.project.id)
    if local and local.fingerprint() != doc.fingerprint():
        return "copy", None
    return ("existing" if local else "new"), doc.project.id


def preview(path, stream):
    with checked(stream) as (_, manifest, digest):
        doc = manifest.document
        with library.session(path) as db:
            mode, _ = resolve(db, doc)
            differences = []
            if mode == "copy":
                original, _ = library.read(db, doc.project.id)
                differences = group_handover.compare(original, doc)
        with store.transaction(path) as db:
            absent, unmatched = library.verify_entries(db, doc, verify_hash=True)
        if unmatched:
            raise ValueError("摘录和本机原文不符，请核对版本。")
        return {
            "digest": digest,
            "mode": mode,
            "differences": differences,
            **({"results": [r.model_dump() for r in doc.results]} if doc.results else {}),
            "name": doc.project.name,
            "goal": doc.project.goal,
            "count": len(doc.project.entries),
            "record_count": len(doc.project.records),
            "unresolved": sum(row.status == "open" for row in doc.project.records),
            "lead": doc.project.lead,
            "successor": doc.project.successor,
            "sources": [
                {
                    **({"paper_id": key} if doc.results else {}),
                    "title": source.title,
                    "demo": source.demo,
                    "state": "local"
                    if key not in absent
                    else "new"
                    if key in manifest.attached
                    else "missing",
                }
                for key, source in doc.sources.items()
            ],
        }


def add_documents(db, pack, manifest):
    inserted = 0
    for key in manifest.attached:
        if db.execute("SELECT 1 FROM papers WHERE id=?", (key,)).fetchone():
            continue
        data = pack.read(pdf_name(key))
        source = manifest.document.sources[key]
        paper, pages = parse_pdf(data, source.title, is_demo=source.demo)
        if paper["paper_id"] != key or paper["page_count"] != source.pages:
            raise ValueError("原文页数或指纹不符。")
        paper.update(title=source.title, authors=source.authors, year=source.year)
        store.insert_document(db, data, paper, pages, extract_candidates(key, pages))
        inserted += 1
        del data
    return inserted


def receive(path, stream, expected):
    """Use a single write transaction for PDFs, the project and the receipt."""
    with checked(stream, expected) as (pack, manifest, _), library.session(path, write=True) as db:
        doc = manifest.document
        mode, local_id = resolve(db, doc)
        inserted = add_documents(db, pack, manifest)
        _, unmatched = library.verify_entries(db, doc, verify_hash=True)
        if unmatched:
            raise ValueError("摘录与对应 PDF 原文不符，已取消导入。")
        fingerprint = doc.fingerprint()
        if mode != "existing":
            for ref in doc.results:
                group_results.remember(db, ref, pack.read(result_name(ref)))
            source_id = doc.project.id
            if mode == "copy":
                doc.project.id = uuid4().hex
            local_id = doc.project.id
            label = "导入副本" if mode == "copy" else "离线导入"
            library.create(db, doc, f"{label} · {source_id[:8]}")
        db.execute("INSERT OR IGNORE INTO lab.received VALUES (?,?)", (fingerprint, local_id))
        return {"id": local_id, "mode": mode, "added": inserted}
