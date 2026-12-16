"""Build a question from a specific piece of evidence. Only reviewed notes travel with a project."""

import hashlib
from datetime import date
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import AfterValidator, Field

from . import group_library as lab
from . import inquiry_mail as mail
from . import store
from .group_local import Version


def single_line(value):
    if not value.replace("　", " ").isprintable():
        raise ValueError("请使用单行文字。")
    return value


Name = Annotated[str, Field(min_length=1, max_length=64), AfterValidator(single_line)]
Address = Annotated[str, Field(min_length=3, max_length=254), AfterValidator(mail.mailbox)]
OptionalId = Annotated[str, Field(pattern=r"^(?:[a-f0-9]{32})?$")]


class Contact(Version):
    name: Name
    address: Address


class Draft(Version):
    entry: OptionalId = ""
    record: OptionalId = ""
    source: str = Field(min_length=1, max_length=25)
    selection: str = Field(default="", max_length=1000)
    contact: OptionalId = ""
    person: Name
    recipient: Address
    sender: Address
    author: Name
    host: Annotated[str, AfterValidator(mail.server)]
    port: Literal[465, 587]
    subject: Annotated[str, Field(min_length=1, max_length=110), AfterValidator(single_line)]
    question: str = Field(min_length=1, max_length=600)


class Archive(Version):
    ticket: lab.Id
    observation: str = Field(min_length=1, max_length=1000)
    note: str = Field(min_length=1, max_length=600)
    resolved: bool = False


def selected(doc, draft):
    project = doc.project
    entry = next((e for e in project.entries if e.id == draft.entry), None)
    record = next((r for r in project.records if r.id == draft.record), None)
    if bool(draft.entry) != bool(entry) or bool(draft.record) != bool(record):
        raise store.Conflict("询问来源已变动，请重新选择。")
    if record:
        if (record.entry_ids and draft.entry not in record.entry_ids) or (
            not record.entry_ids and entry
        ):
            raise ValueError("请从原记录关联的依据中选择一项。")
        parts = {
            "observation": ("观察", record.observation),
            "cause": ("可能原因", record.cause),
            "action": ("处理", record.action),
        }
        for i, update in enumerate(record.updates):
            parts[f"update-{i}"] = (f"跟进 · {update.date}", update.note)
        lines = [line.split("\t") for line in record.observation.splitlines()]
        if (
            len(lines) > 1
            and len(lines[0]) > 1
            and all(k.strip() for k in lines[0])
            and all(len(row) == len(lines[0]) for row in lines)
        ):
            del parts["observation"]
            # One row with its headers. Keep a missing observation distinct from zero.
            for i, row in enumerate(lines[1:], 1):
                text = "\n".join(
                    f"{key}　{value if value.strip() else '〔空白〕'}"
                    for key, value in zip(lines[0], row, strict=True)
                )
                parts[f"row-{i}"] = (f"表格 · 第 {i} 行", text)
    elif entry:
        parts = {
            "why": ("阅读理由", entry.why),
            "excerpt": ("原文摘录", entry.excerpt),
            "next": ("下一步", entry.next),
            "caution": ("注意事项", entry.caution),
        }
    else:
        raise ValueError("请选择任务或研究记录。")
    label, raw = parts.get(draft.source, ("", ""))
    if not raw:
        raise store.Conflict("该段内容已变动，请重新选择。")
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    if draft.selection:
        if draft.source.startswith("row-") or draft.selection not in text:
            raise ValueError("请在同一段文字中划选，或直接引用表格的一行。")
        label += " · 节选"
        text = draft.selection
    refs = []
    if record:
        refs.append(f"组内记录《{record.title}》")
    if entry:
        source = doc.sources[entry.paper_id]
        title = ("【模拟文献】" if source.demo else "") + source.title
        refs.append(f"《{title}》 · PDF 第 {entry.page} 页")
    return label, text, refs


def compose(doc, draft):
    label, text, refs = selected(doc, draft)
    lines = [
        draft.person + "，您好！",
        "",
        f"我是{draft.author}，正在接手「{doc.project.name}」。",
        *refs,
        "",
        f"想请您帮忙核对以下内容（{label}）",
    ]
    lines.extend("> " + line for line in text.splitlines())
    lines.extend(["", draft.question, "", "谢谢！", draft.author])
    body = "\n".join(lines)
    if any(not c.isprintable() and c not in "\t\n\r　" for c in body):
        raise ValueError("邮件中含有不可见控制字符，请重新选取内容。")
    return {
        "subject": draft.subject,
        "recipient": draft.recipient,
        "person": draft.person,
        "sender": draft.sender,
        "host": draft.host,
        "port": draft.port,
        "body": body,
        "question": draft.question,
        "label": label,
        "quote": text,
        "author": draft.author,
        "entry": draft.entry,
        "record": draft.record,
        "reference": "\n".join(refs),
    }


def anchor(doc, view):
    # A later change of evidence must not silently move an earlier response to a new page.
    entry = next((e for e in doc.project.entries if e.id == view["entry"]), None)
    record = next((r for r in doc.project.records if r.id == view["record"]), None)
    data = []
    if entry:
        data.extend((entry.paper_id, entry.page, entry.excerpt))
    if record:
        data.extend(
            (
                record.id,
                record.title,
                record.observation,
                record.cause,
                record.action,
                record.entry_ids,
            )
        )
    return hashlib.sha256(store.encode(data).encode()).hexdigest()


def archive(db, doc, body, view):
    if anchor(doc, view) != view["anchor"]:
        raise store.Conflict("原依据已更改。请对照原信，在研究历程手动记录答复。")
    today = date.today().isoformat()
    item = lab.Record(
        id=uuid4().hex,
        kind="question",
        title="邮件询问 · " + view["subject"],
        author=view["author"],
        date=today,
        observation=body.observation,
        action=view["question"],
        pending=True,
        entry_ids=[view["entry"]] if view["entry"] else [],
        updates=[
            lab.FollowUp(date=today, author=view["author"], note=body.note, resolved=body.resolved)
        ],
    )
    doc.project.records.append(item)
    # Apply the existing group limits, citation protection and optimistic version check.
    verified = lab.Project.model_validate(doc.project.model_dump())
    lab.save(db, verified, body.revision)
    return item.id
