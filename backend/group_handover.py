"""Graduation creates a snapshot. Returning a ZIP never merges another desk's work."""

from datetime import date
from uuid import uuid4

from pydantic import Field

from . import group_library as lab
from . import store


class Assignment(lab.Fields):
    owner: lab.Person
    successor: lab.Person
    next: lab.Text | None = None


class Handover(lab.Fields):
    id: lab.Id
    revision: int = Field(ge=1)
    name: str = Field(min_length=1, max_length=96)
    lead: str = Field(min_length=1, max_length=64)
    successor: str = Field(min_length=1, max_length=64)
    assignments: dict[lab.Id, Assignment] = Field(max_length=lab.MAX_ENTRIES)
    action: lab.Text = ""


def graduate(db, body: Handover):
    """Use server-side sources, tasks and history from one revision, even without local PDFs."""
    doc, _ = lab.read(db, body.id, body.revision)
    old = doc.project
    if body.name == old.name:
        raise ValueError("请为新一届填写不同的课题名称。")
    if not old.entries and not old.records:
        raise ValueError("请先添加阅读任务或研究记录。")
    if set(body.assignments) != {row.id for row in old.entries}:
        raise store.Conflict("分工与阅读清单不符，请刷新后重新核对。")
    if len(old.records) >= 200:
        raise ValueError("已达 200 条记录上限，无法加入换届记录。请另建阶段课题。")
    _, unmatched = lab.verify_entries(db, doc, verify_hash=True)
    if unmatched:
        raise ValueError("摘录与本机原文不符，请先核对后再交接。")

    entries = []
    for row in old.entries:
        assignment = body.assignments[row.id]
        entries.append(
            row.model_copy(
                update={
                    **assignment.model_dump(exclude_none=True),
                    "checked": False,
                    "accepted_at": "",
                }
            )
        )
    revised = sum(a.next != b.next for a, b in zip(old.entries, entries, strict=True))
    event = lab.Record(
        id=uuid4().hex,
        kind="decision",
        date=date.today().isoformat(),
        title="换届交接",
        author=body.lead,
        observation=(
            f"承接《{old.name}》（{old.id[:8]}，第 {body.revision} 版）。"
            f"原清单已接手 {sum(row.checked for row in old.entries)}/{len(entries)} 项，"
            f"保留 {len(old.records)} 条记录，其中 {sum(r.status == 'open' for r in old.records)} 项待跟进。"
            f"新一届由 {body.successor} 牵头，调整 {revised} 项任务，逐项重新确认。"
        ),
        action=body.action,
    )
    project = lab.Project(
        id=uuid4().hex,
        name=body.name,
        lead=body.lead,
        successor=body.successor,
        goal=old.goal,
        note=old.note,
        entries=entries,
        records=[*old.records, event],
    )
    lab.create(
        db,
        lab.Document(project=project, sources=doc.sources, results=doc.results),
        f"换届承接 · {old.id[:8]}",
    )
    return lab.detail(db, project.id)


def compare(local: lab.Document, incoming: lab.Document):
    """Describe both sides. A differing package can be older or edited independently."""
    before, after = local.project, incoming.project
    lines = []
    if before.model_dump(exclude={"entries", "records"}) != after.model_dump(
        exclude={"entries", "records"}
    ):
        lines.append("课题信息或默认分工不同")
    if local.sources != incoming.sources:
        lines.append("书目或原文版本不同")
    for label, left, right in (
        ("仅包内有成果", incoming, local),
        ("仅本机有成果", local, incoming),
    ):
        known = {item.id for item in right.results}
        for item in left.results:
            if item.id not in known:
                lines.append(
                    f"{label} · {item.target or '复现方案'} · 第 {item.page} 页 · "
                    f"{item.series_count} 条曲线 · {item.id[:8]}"
                )

    tasks = {row.id: row for row in before.entries}
    if list(tasks) != [row.id for row in after.entries]:
        lines.append("阅读清单的条目或顺序不同")
    for index, row in enumerate(after.entries, 1):
        old = tasks.pop(row.id, None)
        previous = (old.owner or before.lead, old.successor or before.successor) if old else None
        assigned = (row.owner or after.lead, row.successor or after.successor)
        if row == old and previous == assigned:
            continue
        who = assigned[1] or "未分工"
        changes = []
        if old is None:
            changes.append("仅包内有此项")
        else:
            ignore = {"checked", "accepted_at", "owner", "successor"}
            if row.model_dump(exclude=ignore) != old.model_dump(exclude=ignore):
                changes.append("内容不同")
            if previous != assigned:
                changes.append("分工不同")
            if old.checked and row.checked and old.accepted_at != row.accepted_at:
                changes.append("接手时间不同")
        changes.append("已接手" if row.checked else "待接手")
        lines.append(f"包内第 {index} 项 · {who} · {'，'.join(changes)}")
    for row in tasks.values():
        lines.append(f"仅本机有此项 · {row.next or row.why}")

    history = {record.id: record for record in before.records}
    for row in after.records:
        old = history.pop(row.id, None)
        if row == old:
            continue
        label = f"{row.title} · {lab.STATES[row.status]}"
        if old is None:
            note = row.observation
            if "\t" in note and "\n" in note:
                note = "含分列数据，导入后可查看原记录。"
            lines.append(f"仅包内有 · {label} · {row.author or '未署名'}　{note}")
            offset = 0
        else:
            if old.model_dump(exclude={"updates"}) != row.model_dump(exclude={"updates"}):
                lines.append(f"记录内容不同 · {label}")
            offset = len(old.updates)
            if row.updates[:offset] != old.updates:
                lines.append(f"跟进历史不一致 · {label}，需对照两份记录")
                continue
        for update in row.updates[offset:]:
            status = "已解决" if update.resolved else "待跟进"
            lines.append(
                f"{row.title} · {update.date} · {update.author or '未署名'} · {status}　{update.note}"
            )
    for row in history.values():
        lines.append(f"仅本机有此记录 · {row.title}")
    return lines or ["记录顺序或分工设置不同，请对照两个版本。"]
