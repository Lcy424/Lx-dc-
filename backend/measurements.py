"""Read a CSV once on upload. Never infer its origin or silently drop bad rows."""

import csv
from dataclasses import dataclass
from io import StringIO
from math import isfinite

MAX_CSV_BYTES = 2 * 1024**2
MAX_ROWS = 10_000
MAX_COLUMNS = 128
ORIGINS = {"real", "simulated", "public"}


@dataclass
class Table:
    columns: list[str]
    rows: list[list[str]]

    def preview(self) -> dict:
        return {"columns": self.columns, "row_count": len(self.rows), "rows": self.rows[:5]}

    def points(self, x: str, y: str, origin: str) -> list[tuple[float, float]]:
        if origin not in ORIGINS:
            raise ValueError("请明确指定数据来源。")
        if x == y or "data_origin" in (x, y) or not {x, y}.issubset(self.columns):
            raise ValueError("请为横轴和纵轴选择两个不同的数值列。")
        ix, iy = self.columns.index(x), self.columns.index(y)
        source = self.columns.index("data_origin") if "data_origin" in self.columns else None
        points = []
        for number, row in enumerate(self.rows, 2):
            if source is not None and row[source].strip() != origin:
                raise ValueError(f"CSV 第 {number} 行的数据来源与实验记录不一致。")
            coords = []
            for index in (ix, iy):
                try:
                    value = float(row[index])
                    if not isfinite(value):
                        raise ValueError
                except ValueError as exc:
                    raise ValueError(
                        f"CSV 第 {number} 行的「{self.columns[index]}」必须是有限数值。"
                    ) from exc
                coords.append(value)
            points.append((coords[0], coords[1]))
        return points


def parse_csv(data: bytes) -> Table:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("请将 CSV 另存为 UTF-8 编码。") from exc
    if "\0" in text:
        raise ValueError("CSV 含有无效字符，请检查文件编码。")
    reader = csv.reader(StringIO(text, newline=""), strict=True)
    try:
        columns = [cell.strip() for cell in next(reader, [])]
        if not 2 <= len(columns) <= MAX_COLUMNS:
            raise ValueError(f"CSV 必须包含表头和 2 至 {MAX_COLUMNS} 列。")
        if not all(columns) or len(set(columns)) != len(columns):
            raise ValueError("CSV 列名不能重复或留空。")
        if any(c.startswith(("=", "+", "-", "@")) or "\n" in c or "\r" in c for c in columns):
            raise ValueError("请使用不含公式或换行的 CSV 列名。")
        if any(c.lower() == "data_origin" and c != "data_origin" for c in columns):
            raise ValueError("来源列请统一使用小写 data_origin。")
        rows = []
        for number, row in enumerate(reader, 2):
            if len(rows) >= MAX_ROWS:
                raise ValueError(f"CSV 超过 {MAX_ROWS} 行数据。")
            if len(row) != len(columns):
                raise ValueError(f"CSV 第 {number} 行的列数与表头不一致。")
            rows.append(row)
    except csv.Error as exc:
        raise ValueError(f"CSV 第 {reader.line_num} 行附近格式无效。") from exc
    if not rows:
        raise ValueError("CSV 只有表头，请至少提供一行数据。")
    return Table(columns, rows)


def export_csv(plot: dict) -> bytes:
    output = StringIO(newline="")
    writer = csv.writer(output)
    config = plot["plot_config"]
    if chart := config.get("chart"):
        _write_curves(writer, plot, chart)
        return output.getvalue().encode("utf-8-sig")
    writer.writerow([config["x"], config["y"], "data_origin"])
    writer.writerows((x, y, plot["data_origin"]) for x, y in plot["points"])
    return output.getvalue().encode("utf-8-sig")


def _write_curves(writer, plot, chart):
    # Long form keeps independent sample grids and unequal lengths intact.
    writer.writerow(
        [
            "series",
            "label",
            "y_axis",
            "x_column",
            "y_column",
            "x",
            "y",
            "x_scale",
            "y_scale",
            "experiment_id",
            "source_plot_id",
            "data_origin",
        ]
    )
    axes = chart["axes"]
    for index, line in enumerate(chart["series"], 1):
        label = line["label"]
        if label.lstrip().startswith(("=", "+", "-", "@")):
            label = "'" + label
        before = (index, label, line["side"], line["x"], line["y"])
        after = (
            axes["x"]["scale"],
            axes[line["side"]]["scale"],
            line["experiment_id"],
            line.get("plot_id", plot["plot_id"]),
            plot["data_origin"],
        )
        for x, y in line.get("points", plot["points"]):
            writer.writerow((*before, x, y, *after))
