"""Deterministic offline handover exercise using only simulated material."""

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from reportlab.pdfgen.canvas import Canvas

from . import group_library, group_package, store
from .demo import demo_pdf
from .literature import paper_key


def notebook():
    stream = BytesIO()
    pdf = Canvas(stream, pagesize=(540, 604), invariant=1)
    pdf.setTitle("Reading a sensor notebook")
    pdf.setAuthor("Paper2Lab")
    pdf.setFillColorRGB(0, 0.40, 0.42)
    pdf.setFont("Helvetica-Bold", 10)
    pdf.drawString(
        40, 554, "PAPER2LAB     /     DOCUMENT REVIEW                              SIMULATED NOTE"
    )
    pdf.line(40, 540, 500, 540)
    pdf.setFillColorRGB(0.08, 0.18, 0.25)
    pdf.setFont("Times-Bold", 27)
    pdf.drawString(40, 485, "Reading a sensor notebook")
    for i, (heading, lines) in enumerate(
        [
            (
                "Two sources",
                [
                    "The protocol describes a nominal setting.",
                    "The figure caption records a different value for the plotted series.",
                ],
            ),
            (
                "What remains unknown",
                [
                    "The notebook does not identify which setting was actually used.",
                    "Compare the two sources before assigning a condition to a series.",
                ],
            ),
        ]
    ):
        y = 408 - i * 146
        pdf.setFont("Times-Bold", 18)
        pdf.drawString(40, y, heading)
        pdf.setFont("Helvetica", 12)
        for n, line in enumerate(lines, 1):
            pdf.drawString(40, y - n * 24, line)
    pdf.setFont("Helvetica", 10)
    pdf.drawString(
        40, 26, "Synthetic teaching example. No physical measurements or archival records."
    )
    pdf.save()
    return stream.getvalue()


def example():
    """Generate the same package a lab can export, without writing to the user's library."""
    with TemporaryDirectory() as directory:
        path = Path(directory) / "demo.db"
        store.initialize(path)
        sensor = paper_key(demo_pdf())
        notes = store.import_paper(path, notebook(), "exercise.pdf", is_demo=True)["paper_id"]
        doc = group_library.Project(
            id="72b3ff94719f48db99f52d374e9e667e",
            name="示例 · 传感器曲线的条件复核",
            goal="曲线对应 23 °C 还是 25 °C？",
            lead="林同学",
            successor="周同学",
            note="模拟案例。缺少原始日志，暂不判定实际温度。",
            records=[
                group_library.Record(
                    id="a" * 32,
                    date="2026-09-08",
                    kind="progress",
                    title="核对传感器的标称条件",
                    author="林同学",
                    observation="方法部分给出的标称温度为 23 °C。",
                    entry_ids=["1" * 32],
                ),
                group_library.Record(
                    id="b" * 32,
                    date="2026-09-12",
                    kind="failure",
                    title="合并条件时误把图注温度覆盖了",
                    author="林同学",
                    observation="初版记录只剩 23 °C，图 1 标注的 25 °C 丢失。",
                    cause="两个来源共用了一个温度字段。",
                    action="拆开记录标称值和图注值，分别附出处。",
                    pending=True,
                    entry_ids=["1" * 32, "2" * 32],
                    updates=[
                        group_library.FollowUp(
                            date="2026-09-15",
                            author="周同学",
                            note="复查两处原文，记录已拆开。实际温度仍待查。",
                            resolved=True,
                        )
                    ],
                ),
                group_library.Record(
                    id="c" * 32,
                    date="2026-09-18",
                    kind="experience",
                    title="按来源分别记录实验条件",
                    author="周同学",
                    observation="只看方法会漏掉图注中的条件差异。",
                    action="同时核对方法、图注与日志，逐项写明出处。",
                    entry_ids=["1" * 32, "2" * 32],
                ),
                group_library.Record(
                    id="d" * 32,
                    date="2026-12-01",
                    kind="question",
                    title="曲线的实际温度仍待确认",
                    author="陈同学",
                    observation="现有笔记没有记录该次测量的实际设置。",
                    action="索取原始日志，查明曲线对应的测量批次。",
                    pending=True,
                    entry_ids=["2" * 32, "3" * 32],
                ),
            ],
            entries=[
                group_library.Entry(
                    id="1" * 32,
                    paper_id=sensor,
                    page=1,
                    kind="intro",
                    excerpt="The nominal sensor temperature was 23 °C.",
                    why="从方法部分读起，确认标称设置。",
                    caution="标称值不能直接代替曲线的实际条件。",
                    checked=True,
                    accepted_at="2026-12-01T00:00:00+00:00",
                ),
                group_library.Entry(
                    id="2" * 32,
                    paper_id=sensor,
                    page=2,
                    kind="debate",
                    excerpt="Figure 1. Simulated response at a sensor temperature of 25 °C.",
                    why="图注给出不同温度，这是上一届留下的疑点。",
                    next="定位图 1，分别记录方法和图注的来源。",
                    successor="周同学",
                ),
                group_library.Entry(
                    id="3" * 32,
                    paper_id=notes,
                    page=1,
                    kind="evidence",
                    excerpt="The notebook does not identify which setting was actually used.",
                    why="笔记能否解释两处温度不同？",
                    caution="笔记没有说明实际使用的设置。",
                    next="向记录人索取原始日志，无法取得时注明条件未定。",
                    successor="陈同学",
                ),
            ],
        )
        with store.transaction(path) as db:
            package = group_library.Document(
                project=doc,
                sources={key: group_library.local_source(db, key) for key in (sensor, notes)},
            )
            return group_package.export(db, package, True)
