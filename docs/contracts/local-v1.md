# 研迹 Paper2Lab 本地联调 v1

本分支在本机单人环境验证 [Agent.md 第 7 节](../../Agent.md) 的四类对象。以下是待评审的初版契约。同源前端位于 `/`，接口前缀为 `/api`。请求和响应使用 UTF-8 JSON，文件上传使用 multipart/form-data。可在运行时查看 [OpenAPI 路由及输入结构](http://127.0.0.1:8000/openapi.json)。

四类对象均带 `schema_version: "1.0"`。ID 和引用为不透明字符串，时间使用 UTC ISO 8601。所有文献、文件和用户输入均按纯文本显示。写入成功返回对象，随后重新请求文献详情可获得完整关联信息。

## 请求与响应

| 方法与路径 | 请求 | 成功结果 |
|---|---|---|
| `GET /api/papers` | 无 | PaperDocument 数组，最近导入在前 |
| `POST /api/papers` | 文件字段 `file` | PaperDocument，字节相同的 PDF 返回原记录 |
| `GET /api/papers/{paper_id}` | 无 | `{paper, pages, parameters, runs, plots}`，后四项为数组 |
| `GET /api/papers/{paper_id}/pdf` | 无 | 原 PDF 下载 |
| `GET /api/papers/{paper_id}/pages/{number}.png` | PDF 实际页码，从 1 开始 | 原页 PNG |
| `POST /api/papers/{paper_id}/parameters` | `{display_name, value_text, unit, page, quote}` | 待核验的 ParameterEvidence |
| `PATCH /api/parameters/{parameter_id}` | `{verification_status}` | 更新后的 ParameterEvidence |
| `POST /api/runs` | `{paper_id, target_figure, source_page, parameters, changes_from_paper, notes, data_origin}` | ExperimentRun |
| `GET /api/runs/{run_id}` | 无 | ExperimentRun |
| `GET /api/demo.csv` | 无 | 内含 `data_origin` 的模拟 CSV |
| `POST /api/csv/preview` | 文件字段 `file` | `{columns: string[], row_count: number, rows: string[][]}`，不含表头，最多预览五行 |
| `POST /api/runs/{run_id}/plots` | 文件字段 `file`、列名字段 `x` 和 `y` | PlotArtifact |
| `GET /api/runs/{run_id}/data.csv` | 无 | 原始 CSV，字节不变 |
| `GET /api/plots/{plot_id}` | 无 | PlotArtifact |
| `GET /api/plots/{plot_id}/export.csv` | 无 | UTF-8 带 BOM 的所选两列数值与 `data_origin` |

## 数据结构与约束

### PaperDocument

`{paper_id, title, authors: string[], year: number|null, storage_ref, status: "parsed", is_demo: boolean, page_count: number}`

`storage_ref` 是原 PDF 地址。详情中每页为 `{page: number, text, image_url}`。首次启动生成的模拟 PDF 在第 2 页包含 Figure 1。本地单文件最多 256 MiB、100 页、100 万个 PDF 文字字符。加密或完全没有文字层的文件会被拒绝。

### ParameterEvidence

`{parameter_id, name, display_name, value_text, unit, condition_context, evidence: [{paper_id, page, location, quote}], verification_status, notes}`

数值、范围和单位按页面文字保留，单位区分大小写。同类型、数值、单位的匹配归在一起，同组可能对应不同实验条件。每篇最多 200 组，每组至多 10 条证据，超过 600 字符的行不自动提取。不同数值只作核验提示。

- `text` 可包含按字体、字形和坐标恢复的符号、换行及列间制表符。`quote` 必须是相应页 `text` 的连续片段。原 PDF 和页面预览用于核对实际字形。
- 数字恢复在 PDF 解码阶段完成。仅当 PDFium 标记空格为自动生成、字形间距和基线支持相邻数字时，才合拢小数点和三位分组。保留显式空格、宽列间距和图表编号。小数与单位跨行时，要求同栏相邻且单位完整。印刷歧义、扫描图片或丢字仍需复核。
- 提取与高亮共用字符位置映射。`-` 和 `−` 可归为同组，显示首条写法，证据各留原文。不舍入、不去掉末尾零，保留 `±`。同一 PDF 再次导入仍沿用已有记录，升级不会批量覆盖文献库。
- 正文在同一行内匹配。带编号的表格可以从有明确单位的列头或行名取单位。`location` 标明表号、单位来源和行或列，`quote` 保留对应数据行。跨页表格、图片表格、复杂合并单元格可能漏提或错列。
- 人工补录需引用同一页的原文并包含数值。单位有值时须紧随数值，或由完整数据行唯一定位到同表对应的带单位单元格。无法确定的单位留空。
- 初始状态均为 `pending_review`，人工核验后可设为 `verified` 或 `rejected`。已用于正式记录的参数不能撤销核验。相同 PDF 不重复解析，保留已存页面和核验状态。

### ExperimentRun

`{experiment_id, paper_id, target_figure, source_page: number, parameters: string[], changes_from_paper: string[], notes, data_origin, status: "confirmed", data_ref: string|null, created_at}`

目标图名非空，必须指定该文献内的页码，并引用至少一个同文献、已核验的参数 ID。实际改动与原文条件分别保存。`data_origin` 必填，可选 `simulated`、`public` 或 `real`。内置演示文献只接受 `simulated`，界面和导出均应明确标注来源。

### PlotArtifact

`{plot_id, experiment_id, data_ref, source_figure_ref, plot_config: {x, y}, points: [[number, number]], created_at, data_origin, csv_url}`

UTF-8 CSV 最多 2 MiB、10,000 行数据、128 列，列名唯一且非空。两轴必须为不同列，各行必须为有限数值。文件若带 `data_origin` 列，逐行核对实验记录中的来源。预览不写库。首次成功绘图与绑定文件在同一事务内完成，后续只接受原文件。数据点按行顺序保存。

`data_ref` 指向原始 CSV，`csv_url` 指向选列导出。文献详情里的 `runs`、`plots` 均按创建顺序从新到旧返回。展示图表前应按当前 `experiment_id` 筛选，当前记录没有图时显示空状态。再用 `paper_id`、`source_page` 和 `parameters` 查找原页与核验证据。请勿解析展示字段 `source_figure_ref` 获取 ID。

工作台的[组合绘图扩展](chart-preview.md)通过独立入口创建，额外的曲线和轴信息保存在可选的 `plot_config.chart` 中。原有 `x`、`y` 和 `points` 仍对应主曲线。

## 错误处理

业务错误响应为 `{"detail":"可展示的中文提示"}`。403 表示跨来源写入，404 表示找不到资源，409 表示与已保存的核验或文件绑定冲突，413 表示上传超限，422 表示字段、格式或关联不合法。遇到冲突时应刷新文献详情，不应覆盖原始文件或历史证据。
