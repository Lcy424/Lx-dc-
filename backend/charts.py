"""Resolve a chart from CSV columns and trusted, immutable single-curve sources."""

import json
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .measurements import Table

Caption = Annotated[str, Field(max_length=64, pattern=r"^[^\x00-\x1f\x7f]*$")]
Column = Annotated[str, Field(min_length=1, max_length=512)]


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)


class Axis(Settings):
    title: Caption = ""
    scale: Literal["linear", "log"] = "linear"


class Axes(Settings):
    x: Axis = Field(default_factory=Axis)
    left: Axis = Field(default_factory=Axis)
    right: Axis = Field(default_factory=Axis)


class Curve(Settings):
    label: Caption = ""
    side: Literal["left", "right"] = "left"


class Columns(Curve):
    x: Column
    y: Column


class Saved(Curve):
    plot_id: str = Field(pattern=r"^PLOT-[a-f0-9]{16}$")


class Chart(Settings):
    axes: Axes
    series: list[Columns | Saved] = Field(min_length=1, max_length=8)

    @classmethod
    def parse(cls, raw: str):
        try:
            config = cls.model_validate_json(raw)
        except ValidationError:
            raise ValueError("请检查图例、坐标轴和曲线配置，最多可绘制 8 条曲线。") from None
        first = config.series[0]
        if not isinstance(first, Columns) or first.side != "left":
            raise ValueError("第一条曲线须使用当前 CSV 和左轴。")
        return config


def _source(db, run, plot_id):
    row = db.execute(
        "SELECT p.detail FROM plots p JOIN runs r ON r.id=p.run_id WHERE p.id=? AND r.paper_id=?",
        (plot_id, run["paper_id"]),
    ).fetchone()
    if not row:
        raise ValueError("请选用同一篇论文中已保存的曲线。")
    plot = json.loads(row[0])
    if plot["data_origin"] != run["data_origin"]:
        raise ValueError("只能叠加来源类别相同的曲线。")
    if len(plot["plot_config"].get("chart", {}).get("series", [])) > 1:
        raise ValueError("请选择原始单曲线，不能嵌套组合图。")
    return plot


def resolve(db, run: dict, table: Table, chart: Chart) -> tuple[dict, list]:
    """Resolve all coordinates and labels before the first write. Never resample."""
    axes = chart.axes.model_dump()
    used, labels = set(), set()
    series = []
    primary = []
    for index, choice in enumerate(chart.series, 1):
        origin = {}
        if isinstance(choice, Columns):
            x, y = choice.x, choice.y
            run_id = run["experiment_id"]
            try:
                points = table.points(x, y, run["data_origin"])
            except ValueError as exc:
                raise ValueError(f"曲线 {index}，{exc}") from exc
        else:
            source = _source(db, run, choice.plot_id)
            x, y = source["plot_config"]["x"], source["plot_config"]["y"]
            run_id = source["experiment_id"]
            points = source["points"]
            origin = {"plot_id": choice.plot_id, "source_figure_ref": source["source_figure_ref"]}
        key = (run_id, x, y)
        if key in used:
            raise ValueError(f"曲线 {index} 重复使用了同一份数据中的相同坐标列。")
        used.add(key)
        if index > 1 and x != series[0]["x"] and not axes["x"]["title"]:
            raise ValueError("X 列名不同，请先核对单位并填写共用的 X 轴名称。")
        for axis, column, pos in [("x", x, 0), (choice.side, y, 1)]:
            if axes[axis]["scale"] == "log":
                for row, pair in enumerate(points, 2):
                    if pair[pos] <= 0:
                        raise ValueError(
                            f"曲线 {index}，CSV 第 {row} 行「{column}」为 {pair[pos]:g}。"
                            "对数轴只接受正数，请核对原值或改用线性轴。"
                        )
        label = choice.label or y
        if label in labels:
            if choice.label:
                raise ValueError(f"曲线 {index} 的图例重复，请换一个名称。")
            label = f"{y} ({index})"
            while label in labels:
                label += "·"
        labels.add(label)
        item = {
            "x": x,
            "y": y,
            "side": choice.side,
            "label": label,
            "experiment_id": run_id,
            "data_ref": f"/api/runs/{run_id}/data.csv",
            **origin,
        }
        if index == 1:
            primary = points
        else:
            item["points"] = points
        series.append(item)
    return {"axes": axes, "series": series}, primary
