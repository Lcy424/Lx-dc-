"""Create a native, editable project in a new Origin session on Windows."""

import json
import math
import re
import sys
import unicodedata
from pathlib import Path

COLORS = ("#116675", "#c35519", "#6555ab", "#148052", "#b63464", "#315cad", "#906419", "#586774")
STAMPS = {"simulated": "模拟数据", "public": "公开数据", "real": "实测数据"}
PLOTS = {"line": "l", "scatter": "s", "line-scatter": "y"}


def literal(value):
    # Never interpolate arbitrary captions into LabTalk. Even the text object
    # supports escape sequences and substitution expressions.
    value = re.sub(r"[\x00-\x1f\x7f]", " ", value)
    value = value.translate(str.maketrans({"\\": "＼", ";": "；", "$": "＄", "{": "｛", "}": "｝"}))
    value = re.sub(r"%(?=\s*[\[(A-Za-z])", "％", value)
    return value.strip()


def measurement(column):
    match = re.fullmatch(r"(.+?)\s*[（(]([^()（）]+)[)）]", column)
    if not match:
        match = re.fullmatch(r"([^/]+?)\s*/\s*(\S+)", column)
    if match:
        return tuple(literal(s) for s in match.groups())
    return literal(column), ""


def axis_title(config, axis):
    title = config["axes"].get(axis, {}).get("title")
    if not title:
        fields = [
            line["x" if axis == "x" else "y"]
            for line in config["series"]
            if axis == "x" or line["side"] == axis
        ]
        title = " / ".join(dict.fromkeys(fields))
    return literal(title)


def span(text):
    return sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1 for c in text)


def legend_lines(items, stamp):
    rows, row, length = [], [], 0
    for marker, label in items + [("", stamp)]:
        cost = span(label) + (9 if marker else 3)
        if row and length + cost > 62:
            rows.append("    ".join(row))
            row, length = [], 0
        row.append(marker + label)
        length += cost
    return rows + ["    ".join(row)]


def add_title(layer, name, text, font):
    label = layer.label(name)
    if label is None:
        # Axis.title in originpro runs a LabTalk command with its argument.
        # Set only a fixed placeholder, then use the native text property.
        layer.lt_exec({"xb": "label -xb X;", "yl": "label -yl Y;", "yr": "label -yr Y;"}[name])
        label = layer.label(name)
    label.text = text
    label.set_int("font", font)
    label.set_int("fsize", max(9, min(18, 720 // max(1, span(text)))))


def set_legend(layer, rows, font, log_y):
    layer.lt_exec("legend -r;")
    legend = layer.label("legend")
    legend.text = "\r\n".join(rows)
    legend.set_int("font", font)
    legend.set_int("background", 0)
    widest = max(map(span, rows))
    legend.set_int("fsize", max(8, min(15, 900 // max(widest, 1))))
    # Make room above the data for the unambiguous source tag and series keys.
    top = 12 + (len(rows) - 1) * 4.3
    layer.set_float("top", top)
    layer.set_float("height", 84 - top)
    low, high, _ = layer.axis("y").limits
    offset = (top - 4) / (84 - top)
    y = (
        10 ** (math.log10(high) + offset * (math.log10(high) - math.log10(low)))
        if log_y
        else high + offset * (high - low)
    )
    legend.set_float("x1", layer.axis("x").limits[0])
    legend.set_float("y1", y)


def build(op, config):
    lines, axes = config["series"], config["axes"]
    stamp = STAMPS[config["origin"]]
    mode = PLOTS[config["mode"]]
    dual = any(line["side"] == "right" for line in lines)
    sheet = op.find_sheet("w", 0) or op.new_sheet("w")
    sheet.cols = 2 * len(lines)
    for i, line in enumerate(lines):
        x, y = zip(*line["points"], strict=True)
        source = f"{stamp} · {line['experiment']} · {config['plot_id']}"
        sheet.from_list(2 * i, list(x), *measurement(line["x"]), source, axis="X")
        sheet.from_list(2 * i + 1, list(y), *measurement(line["y"]), source, axis="Y")

    graph = op.new_graph(template="DoubleY" if dual else "Line")
    font = int(
        op.lt_float("font(微软雅黑)")
        or op.lt_float("font(Microsoft YaHei)")
        or op.lt_float("font(Arial)")
    )
    items = []
    for i, line in enumerate(lines):
        idx = 1 if line["side"] == "right" else 0
        layer = graph[idx]
        plot = layer.add_plot(sheet, 2 * i + 1, 2 * i, type=mode)
        plot.color = COLORS[i]
        number = plot.index() + 1
        if mode != "s":
            layer.set_float(f"plot{number}.line.width", 2)
        if mode != "l":
            plot.symbol_kind = i % 5 + 1
            plot.symbol_size = 6
        items.append((f"\\l({idx + 1}.{number}) ", literal(line["label"])))

    for j, side in enumerate(("left", "right") if dual else ("left",)):
        layer = graph[j]
        if not j:
            layer.axis("x").scale = "log10" if axes.get("x", {}).get("scale") == "log" else "linear"
        layer.axis("y").scale = "log10" if axes.get(side, {}).get("scale") == "log" else "linear"
        layer.rescale()
        layer.lt_exec(
            "layer.x.label.font=font(Arial);layer.y.label.font=font(Arial);"
            "layer.x.label.pt=15;layer.y.label.pt=15;"
        )
        if config["grid"] and not j:
            layer.lt_exec(
                "layer.x.showGrids=1;layer.y.showGrids=1;"
                "layer.x.grid.majorColor=color(220,226,230);"
                "layer.y.grid.majorColor=color(220,226,230);"
            )
        else:
            layer.lt_exec("layer.x.showGrids=0;layer.y.showGrids=0;")
        add_title(layer, "yr" if j else "yl", axis_title(config, side), font)
    root = graph[0]
    add_title(root, "xb", axis_title(config, "x"), font)
    # DoubleY links its second X axis to the first. Include all independent X
    # ranges even when external comparison curves have different sample times.
    xs = [p[0] for line in lines for p in line["points"]]
    lo, hi, _ = root.axis("x").limits
    if min(xs) < lo or max(xs) > hi:
        root.axis("x").set_limits(min(lo, min(xs)), max(hi, max(xs)))
    set_legend(root, legend_lines(items, stamp), font, axes.get("left", {}).get("scale") == "log")


def main():
    import originpro as op

    config = json.load(sys.stdin.buffer)
    try:
        # originpro's external Application creates a separate instance. Never
        # attach to or clear a project in a running user's Origin window.
        op.set_show(False)
        op.new()
        build(op, config)
        target = Path.cwd() / "chart.opju"
        if target.exists() or not op.save(str(target)):
            raise RuntimeError("Origin did not save a new project")
        # Closing the document synchronously releases the Windows file lock.
        # Application.Exit alone can return while Origin still holds the file.
        op.new()
    finally:
        op.exit()


if __name__ == "__main__":
    main()
