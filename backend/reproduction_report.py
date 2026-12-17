"""Compose one local, inspectable source for preview, PDF and editable Word reports."""

import base64
import io
import math
from decimal import Decimal
from statistics import mean

from PIL import Image, ImageDraw, ImageFont

from . import review_docx, review_pdf
from .review_report import INK, MUTED, STATES, TEAL, Line, Text

ORIGINS = {"real": "实测数据", "public": "公开数据", "simulated": "模拟数据"}


def _scatter(points, xlog, ylog):
    """Keep every observation. Each panel has its own scale and labelled endpoints."""
    canvas = Image.new("RGB", (1200, 360), "#F5F9FA")
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default(size=22)

    def axis(values, log, start, end):
        scaled = [math.log10(v) for v in values] if log else values
        lo, hi = min(scaled), max(scaled)
        if lo == hi:
            return [(start + end) / 2] * len(values)
        # Avoid overflow when the range spans both signs near the float limit.
        factor = 2 if not math.isfinite(hi - lo) else 1
        span = hi / factor - lo / factor
        return [start + (end - start) * ((v / factor - lo / factor) / span) for v in scaled]

    def label(x, y, value, anchor):
        draw.text((x, y), format(value, ".6g"), anchor=anchor, fill="#284D5A", font=font)

    xs, ys = zip(*points, strict=True)
    for i in range(5):
        x, y = 200 + 238 * i, 24 + 70 * i
        draw.line((x, 24, x, 304), "#D0E0E5", 2)
        draw.line((200, y, 1152, y), "#D0E0E5", 2)
    for x, y in zip(axis(xs, xlog, 200, 1152), axis(ys, ylog, 304, 24), strict=True):
        draw.ellipse((x - 5, y - 5, x + 5, y + 5), "#007870")
    if min(xs) == max(xs):
        label(676, 330, xs[0], "mm")
    else:
        label(200, 330, min(xs), "lm")
        label(1152, 330, max(xs), "rm")
    if min(ys) == max(ys):
        label(184, 164, ys[0], "rm")
    else:
        label(184, 24, max(ys), "rm")
        label(184, 304, min(ys), "rm")
    image = io.BytesIO()
    canvas.save(image, "PNG")
    return base64.b64encode(image.getvalue()).decode("ascii")


def series_index(plots):
    """Limit the pair picker to data actually visible in this report."""
    series = {}
    for n, plot in enumerate(plots, 1):
        config = plot["plot_config"]
        for i, item in enumerate(config.get("chart", {}).get("series", [config]), 1):
            key = f"{plot['plot_id']}/{i}"
            source = item.get("experiment_id", plot["experiment_id"])
            series[key] = {
                "label": f"图 {n} · 序列 {i}　{item.get('label', item['y'])}　{item['x']} / {item['y']}",
                "identity": (source, item["x"], item["y"]),
                "points": item.get("points", plot["points"]),
            }
    return series


def _comparison(plots, pair):
    series = series_index(plots)
    if not all(key in series for key in pair):
        raise ValueError("请选择本次记录中的曲线。")
    baseline, observation = (series[key] for key in pair)
    if baseline["identity"] == observation["identity"]:
        raise ValueError("两个序列引用同一份数据和坐标列，请换用不同的对照。")

    def unique(item):
        points = item["points"]
        result = dict(points)
        if len(result) != len(points):
            raise ValueError("存在重复 X，不能确定一一对应关系。请取消自动配对或更换序列。")
        return result

    left, right = unique(baseline), unique(observation)
    common = sorted(left.keys() & right.keys())
    if not common:
        raise ValueError("两个序列没有相同的 X。请取消自动配对或更换序列。")
    # Work on stored numeric values, before display rounding and log transforms.
    errors = [Decimal(str(right[x])) - Decimal(str(left[x])) for x in common]
    mae = mean(abs(v) for v in errors)
    rmse = mean(v * v for v in errors).sqrt()
    return [
        "参照　" + baseline["label"],
        "观测　" + observation["label"],
        (
            f"按原始 X 精确配对 {len(common)} 组。参照未匹配 {len(left) - len(common)} 点，"
            f"观测未匹配 {len(right) - len(common)} 点。未插值，未换算单位。"
        ),
        f"观测减参照的平均偏差 {mean(errors):.8g}　平均绝对误差 MAE {mae:.8g}　均方根误差 RMSE {rmse:.8g}。单位同 Y。",
    ]


def _panels(plot, add):
    config = plot["plot_config"]
    chart = config.get("chart", {})
    axes = chart.get("axes", {})
    for index, series in enumerate(chart.get("series", [config]), 1):
        points = series.get("points", plot["points"])
        ys = [point[1] for point in points]
        side = series.get("side", "left")
        xaxis, yaxis = axes.get("x", {}), axes.get(side, {})
        xlog, ylog = xaxis.get("scale") == "log", yaxis.get("scale") == "log"
        source = series.get("experiment_id", plot["experiment_id"])
        label = series.get("label", series["y"])
        add("reading", f"{index} · {label}　{source}　{series.get('plot_id', plot['plot_id'])}")
        if "source_figure_ref" in series:
            add("quote", "叠加来源　" + series["source_figure_ref"])
        for axis, name, col, log in (
            (xaxis, "X", series["x"], xlog),
            (yaxis, "左 Y" if side == "left" else "右 Y", series["y"], ylog),
        ):
            title = axis.get("title")
            scale = "对数" if log else "线性"
            add("quote", f"{name}　{col}　{scale}" + (f"　轴名 {title}" if title else ""))
        add(
            "quote",
            f"{len(ys)} 个数据点　Y 范围 {min(ys):.8g} 至 {max(ys):.8g}　算术均值 {mean(ys):.8g}",
            png=_scatter(points, xlog, ylog),
        )


def compose(paper, run, draft, counts, findings, tasks, data, plots):
    blocks = []

    def add(style, text, **extra):
        blocks.append({"style": style, "text": text, **extra})

    def cite(refs):
        for ref in refs:
            role = ref["role"]
            if ref.get("reading"):
                role += f" · {ref['reading']} · {STATES[ref['status']][0]}"
            add("quote", f"第 {ref['page']} 页 · {role}　{ref['quote']}")

    pending = sum(not f["decision"] for f in findings)
    add("title", "科研复现报告" if run else "复现方案 · 建档前草稿")
    add("reading", paper["title"])
    authors = "、".join(paper["authors"]) or "作者未登记"
    add("source", f"{authors}　{paper['year'] or '年份待核'}　{paper['paper_id']}")
    if paper["is_demo"]:
        add("counts", "模拟文献 · 仅供演练，不能作为真实实验依据。")
    if run:
        add("counts", f"{ORIGINS[run['data_origin']]}　{run['experiment_id']}　{run['created_at']}")
    add("section", "01　复现目标与核验范围")
    add("reading", f"第 {draft.page} 页 · {draft.target or '目标待填'}")
    add(
        "quote",
        f"全文已核验 {counts['verified']} 项，待核验 {counts['pending_review']} 项，已剔除 {counts['rejected']} 项。本次选用 {len(draft.selected)} 项。",
    )
    add("section", "02　条件差异与缺项")
    add(
        "quote",
        f"全文筛查共 {len(findings)} 项，其中 {pending} 项未写处理说明。文字线索和 AI 问句仅供回查，未检出不代表原文缺失。",
    )
    for f in findings:
        add("reading", f["title"])
        add("quote", f["detail"])
        cite(f["refs"])
        add("quote", "处理说明　" + (f["decision"] or "待核对"))
    add("section", "03　复现方案、方法与参数依据")
    add("quote", "操作表核对状态只表示是否核对过原文。下列计划与提问不能证明实验已经执行。")
    for i, task in enumerate(tasks, 1):
        add("reading", f"{i:02}　{task['phase']} · {task['title']}")
        add("quote", task["text"])
        cite(task["refs"])
    if not run:
        add("note", "尚未建档。请确认参数后创建实验记录，在对应记录中补充执行情况、数据和结论。")
        return blocks

    add("section", "04　执行记录与相对论文的改动")
    for change in run["changes_from_paper"] or ["未登记改动，需由执行者核对。"]:
        add("quote", change)
    if draft.include_notes:
        add("quote", "实验备注　" + (run["notes"] or "未填写"))
    else:
        add("quote", "未附实验备注。")
    add("section", "05　原始数据与绘图结果")
    if data:
        add("quote", f"{ORIGINS[run['data_origin']]}　{data['rows']} 行　{len(data['columns'])} 列")
        add("quote", "数据列　" + "、".join(data["columns"]))
        add("quote", "原文件 SHA-256　" + data["sha256"])
    else:
        add("quote", "尚未绑定 CSV。请回到本次记录上传数据并绘图。")
    if plots:
        add(
            "quote", "各序列按原始数据点分图展示，坐标范围独立，无插值或拟合。统计量取自原始 Y 列。"
        )
    for i, plot in enumerate(plots, 1):
        add("reading", f"图 {i}　{plot['plot_id']}　{plot['created_at']}")
        _panels(plot, add)
    add("section", "06　结果对照与局限")
    if draft.pair:
        for text in _comparison(plots, draft.pair):
            add("quote", text)
    add("quote", draft.comparison or "待补充。请写明论文对照值和出处、实测值、单位与偏差计算方式。")
    add("quote", draft.limitations or "待评估仪器精度、重复性、样本量和未确认条件对结果的影响。")
    add("section", "07　研究者结论")
    add("quote", draft.conclusion or "尚未填写结论。请由研究者根据判据和原始记录作出判断。")
    add(
        "note",
        f"导出范围为本次记录与引用的论文、操作表和数据序列。未附原始文件。仍有 {pending} 项条件未说明，报告未作独立验收。",
    )
    return blocks


def export(blocks, paper_id, extension):
    lines = []
    for block in blocks:
        kind = block["style"]
        bold = kind in ("title", "section", "reading")
        color = (
            TEAL if kind in ("title", "section") else MUTED if kind in ("source", "note") else INK
        )
        for paragraph in block["text"].splitlines():
            if paragraph.strip():
                lines.append(Line(kind, (Text(paragraph, color, bold=bold),)))
        if block.get("png"):
            lines.append(base64.b64decode(block["png"]))
    title = blocks[0]["text"]
    if extension == "pdf":
        return review_pdf.structured_pdf(paper_id, title, lines), "application/pdf"
    return review_docx.structured_docx(paper_id, title, lines), review_docx.MIME + ".document"
