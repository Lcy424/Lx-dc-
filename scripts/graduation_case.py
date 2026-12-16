"""Offline test case for two pinned, openly licensed wind studies. No example data in production."""

import csv
import hashlib
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from backend import group_library as lab
from backend import group_package, store

# Titles, authors, years and unit conventions were checked against the publisher and the PDFs.
STUDIES = (
    {
        "file": "wind.pdf",
        "sha": "b26d89bb6bd63594ef923c4deec63aefcb3779fdab81b03deb229836bc89221e",
        "title": "Fabrication and Performance Analysis of the Aero-Leaf Savonius Wind Turbine Tree",
        "authors": [
            "Mukesh Kumar Rathore",
            "Meena Agrawal",
            "Prashant Baredar",
            "Anoop Kumar Shukla",
            "Gaurav Dwivedi",
            "Puneet Verma",
        ],
        "doi": "10.3390/en16073015",
        "year": 2023,
        "page": 12,
        "table": 3,
    },
    {
        "file": "turbine.pdf",
        "sha": "c91ae94c235ecc85113b150e4eeb5345095f4dd7cc524a51cc4dadcda99e4919",
        "title": "Structural Design and Development of a Small-Scale Vertical Axis Wind Turbine "
        "for Urban Household Power Generation",
        "authors": [
            "Huzafa Bin Rasheed",
            "Haris Sheh Zad",
            "Muhammad Sohail Malik",
            "Muhammad Arif",
            "Shahzaib Khan Hashmi",
            "Muhammad Irfan",
        ],
        "doi": "10.3390/engproc2025111021",
        "year": 2025,
        "page": 9,
        "table": 4,
    },
)

MEETING = "首周组会交 12 行复算表，标出缺值、末位差异和仍需索取的材料。"
GOAL = "两篇风机论文中，哪些电功率能从同一行的电压、电流复算？"


def checked_rows(lines, table, count):
    """Only for these two editions. Refuse a shifted table or a collapsed blank cell."""
    start = next(i for i, line in enumerate(lines) if line.startswith(f"Table {table}."))
    header = next(i for i in range(start + 1, len(lines)) if "Current (" in lines[i])
    first = next(i for i in range(header + 1, len(lines)) if "\t" in lines[i])
    width = 6 if table == 3 else 11
    rows = [line.split("\t") for line in lines[first : first + count]]
    assert len(rows) == count and all(len(row) == width for row in rows)
    if table == 3:
        assert "Voltage (v)\tCurrent (mA)\tPower (w)" in lines[header]
    else:
        assert (
            "Current (A)\tVoltage (V)\tMechanical Power (W)\tElectrical Power (W)" in lines[header]
        )
    return rows, header, first


def audit(lines_a, lines_b, output):
    a, ha, ia = checked_rows(lines_a, 3, 5)
    b, hb, ib = checked_rows(lines_b, 4, 7)
    assert [row[0] for row in a] == ["1", "2", "3", "4", "5"]
    assert [r[0] for r in b] == ["2.80", "3.50", "4.50", "5.50", "6.50", "7.50", "8.50"]
    assert all(all(r) for r in a + b[:4])
    assert all([i for i, cell in enumerate(r) if not cell] == [2, 5, 7] for r in b[4:])
    statement = next(line for line in lines_b[:ib] if "8.5 m/s" in line and "14.28 W" in line)
    matches, residuals, blanks = [], [], []
    with output.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "DOI",
                "PDF页",
                "表",
                "行序",
                "风速(m/s)",
                "电压(V)",
                "原电流",
                "原电流单位",
                "电流(A)",
                "表列电功率(W)",
                "电压×电流(W)",
                "复算减原表(W)",
                "按表列小数位四舍五入(W)",
                "核对",
                "正文另述输出(W)",
                "表列机械功率(W)",
            ]
        )
        for study, rows in zip(STUDIES, [a, b], strict=True):
            for n, row in enumerate(rows, 1):
                if study["table"] == 3:
                    _, _, speed, voltage, current, reported = row
                    unit, divisor, mechanical = "mA", 1000, ""
                else:
                    speed, _, current, voltage, mechanical, reported = row[:6]
                    unit, divisor = "A", 1
                amps = calc = delta = rounded = ""
                if current and reported:
                    amps = Decimal(current) / divisor
                    calc = Decimal(voltage) * amps
                    delta = calc - Decimal(reported)
                    rounded = calc.quantize(Decimal(reported), rounding=ROUND_HALF_UP)
                    same = rounded == Decimal(reported)
                    (matches if same else residuals).append(speed)
                    label = "显示位数一致" if same else "末位有差异，待查原始精度"
                else:
                    blanks.append(speed)
                    label = "表内缺电流和电功率，不推算"
                writer.writerow(
                    [
                        study["doi"],
                        study["page"],
                        study["table"],
                        n,
                        speed,
                        voltage,
                        current,
                        unit,
                        amps,
                        reported,
                        calc,
                        delta,
                        rounded,
                        label,
                        "14.28" if speed == "8.50" else "",
                        mechanical,
                    ]
                )
    assert (
        len(matches) == 7 and residuals == ["3.06", "5.68"] and blanks == ["6.50", "7.50", "8.50"]
    )
    assert all(Decimal(r[4]) < Decimal(r[5]) for r in b[:4])
    return [
        "\n".join(lines_a[ha : ia + 5]),
        "\n".join(lines_b[hb - 1 : ib + 4]),
        "\n".join(lines_b[ib + 4 : ib + 7]),
        statement.split(", showing")[0],
    ]


def senior_project(keys, quotes):
    tasks = [
        (
            "林岚",
            "method",
            "用单机数据建立复算基准。",
            "电流单位为 mA，同页还有多转子数据。",
            "换算电流，复算表 3 的 5 行功率",
        ),
        (
            "何远",
            "evidence",
            "比较电压与电流的乘积和表列电功率。",
            "这张表用 A。机械功率和电功率分列。",
            "复算表 4 前 4 行，核对功率列",
        ),
        (
            "何远",
            "debate",
            "查清哪些数据无法复算。",
            "区分原表空白、数字零与识别遗漏。",
            "对照原页，列出表 4 末 3 行的缺项",
        ),
        (
            "何远",
            "debate",
            "确认 8.5 m/s 时的输出依据。",
            "正文陈述与表内可复算值分开登记。",
            "追溯 14.28 W，列出仍需索取的记录",
        ),
    ]
    entries = []
    for i, (person, kind, why, caution, action) in enumerate(tasks):
        index = 0 if i == 0 else 1
        entries.append(
            lab.Entry(
                id=uuid4().hex,
                paper_id=keys[index],
                page=STUDIES[index]["page"],
                excerpt=quotes[i],
                kind=kind,
                why=why,
                caution=caution,
                next=action,
                successor=person,
            )
        )
    refs = [row.id for row in entries]
    records = [
        lab.Record(
            id=uuid4().hex,
            date="2026-05-22",
            kind="decision",
            title="只核对同一行的电功率",
            author="林岚",
            observation="两项研究的装置与工况不同，不能直接用功率高低排序。",
            action="逐行保留表值和计算值，不计算跨装置效率。",
            entry_ids=refs[:2],
        ),
        lab.Record(
            id=uuid4().hex,
            date="2026-06-01",
            kind="failure",
            title="换单位时把毫安当成了安",
            author="林岚",
            observation="演练初稿把第一行算成了 585 W，与表值差千倍。",
            cause="合表时丢了电流表头。",
            action="保留原单位，另列换算值，再复算两篇论文。",
            pending=True,
            entry_ids=refs[:2],
        ),
        lab.Record(
            id=uuid4().hex,
            date="2026-06-08",
            kind="experience",
            title="先看表头，再抄同一行",
            author="何远",
            observation="第二篇先列电流再列电压，功率还分三栏。",
            action="复算使用电功率栏，保留机械功率原值。",
            entry_ids=refs[1:3],
        ),
        lab.Record(
            id=uuid4().hex,
            date="2026-06-17",
            kind="question",
            title="高风速数据能独立复算吗？",
            author="何远",
            observation="正文有输出数字，表里部分单元格没有读数。",
            action="回看原页和正文，核对缺项，列明需要的记录。",
            entry_ids=refs[2:],
            pending=True,
        ),
    ]
    sources = "\n".join(
        f"© {s['year']} {s['authors'][0]} 等，https://doi.org/{s['doi']}" for s in STUDIES
    )
    return lab.Project(
        id=uuid4().hex,
        name="微风发电 · 毕业生底稿（演练）",
        goal=GOAL,
        lead="模拟导师",
        successor="林岚",
        entries=entries,
        records=records,
        note="两篇论文真实。姓名、分工、组内讨论和日期为模拟，复算不代表本组实测。\n"
        "查单机和螺旋叶片两张表，原表空格保持为空。\n"
        + sources
        + "\nCC BY 4.0 · https://creativecommons.org/licenses/by/4.0/ 。PDF 未修改，摘录转为文字，另加中文批注和核算。",
    )


def initial_package(folder: Path, output: Path):
    """Seed a disposable elder cohort through normal local import, save and export."""
    with TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "seniors.db"
        store.initialize(db_path)
        pages, keys = [], []
        for study in STUDIES:
            data = (folder / study["file"]).read_bytes()
            if hashlib.sha256(data).hexdigest() != study["sha"]:
                raise ValueError(f"请核对版本：{study['file']} · {study['doi']}")
            paper, _ = store.import_document(
                db_path,
                data,
                study["file"],
                title=study["title"],
                authors=study["authors"],
                year=study["year"],
            )
            key = paper["paper_id"]
            keys.append(key)
            with store.transaction(db_path) as db:
                page = store.paper_detail(db, key)["pages"][study["page"] - 1]
            pages.append(page["text"].splitlines())
        project = senior_project(keys, audit(*pages, output / "复算表.csv"))
        with lab.session(db_path, write=True) as db:
            lab.save(db, project, 0)
            for entry in project.entries:
                entry.checked = True
            saved = lab.save(db, project, 1)
            assert all(row["checked"] for row in saved["project"]["entries"])
            doc, _ = lab.read(db, project.id)
            with group_package.export(db, doc, True) as archive:
                return archive.read()
