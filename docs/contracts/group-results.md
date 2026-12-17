# 实验成果与离线交接 v3

2026 年 12 月 17 日。与[课题库 v1/v2](group-library.md)及[个人复现方案](reproduction.md)配合使用。此处约定仅限本机工作台，不新增公开服务。

## 分享范围

课题成员先从本机保存的方案或已建档实验中选内容。每份成果可以有方案、单次实验结果、一张或多张完整图、失败经验和下一步。各内容默认不选。曲线以整张图为单位，包含组合图引用的其他记录中的序列，预览显示其出处。只分享入选图的完整数值点、列名、轴名、坐标尺度和数据来源。个人文库、未选列、原 CSV 文件、实验备注、操作批注、模型提问、密钥和邮箱设置均不自动进入。自己填入的文字也会被分享，确认前请逐项核对。

保存到课题前，接收人看不到这份预览。提交时从本机重新生成，校验内容指纹和课题版本。确认后保存独立副本，个人记录后续修改不会改写它。可以从本机课题移除，已交出的包和其他课题不受影响。换届保留已确认的成果，交付和回传均须重新勾选要携带的成果。没有 PDF 也可以查阅成果，原文定位仍以对上指纹的 PDF 为准。

## 本机接口

沿用同源 POST、JSON、无凭据。以下普通请求都需要 `id`（课题编号）和 `revision`（当前整数版本）。版本或预览不一致返回 409，内容不符返回 422。归档后仍可查阅、导出，不可添加或移除。

| 路径 | 其他输入 | 返回 |
|---|---|---|
| `/_groups/results/choices` | 无 | `{items}`，仅包含本课题已关联文献对应的本机方案、实验及图表目录 |
| `/_groups/results/preview` | 下表中的选择项 | `{summary, result}`。只读，`summary.id` 为确认用的 SHA-256 |
| `/_groups/results/add` | 原选择项及 `preview_id`、`confirmed: true` | 更新后的课题详情 |
| `/_groups/results/read` | `result_id` | `{summary, result}`。读取课题副本，不依赖发送人的本机数据库 |
| `/_groups/results/remove` | `result_id`、`confirmed: true` | 更新后的课题详情 |
| `/_groups/results/file` | `result_id`、`format` 为 `csv`、`pdf` 或 `docx`。只有 CSV 另传 `plot_id` | 二进制文件，CSV 每图一份，多序列沿用现有工作台的长表格式 |

| 选择项 | 用途 |
|---|---|
| `paper_id` 与 `run_id` | 后者为空字符串代表本机已保存的建档前方案，其他值指定单次实验 |
| `include_plan`、`include_report` | 分别选择方案与报告，默认 false。建档前方案不能带入实测或图表 |
| `plot_ids` | 本次实验的图表编号列表，默认空，不自动选中其他图 |
| `lesson`、`next_step` | 手填失败经验与建议，各最多 600 字，默认空。仅有经验也可交接 |

目录项包含 `paper_id, title, run_id, target, page, origin, has_plan, has_report, plots`。每个图表目录项含 `plot_id, labels, point_count`。建档前的来源为 `plan`，其他为 `simulated/public/real`。有已保存的方案时可选择方案；已建档即可分享执行情况，未填结论保留空白。

课题详情在顶层 `results` 提供摘要数组，旧课题可能省略。每个摘要含 `id, paper_id, run_id, page, target, origin, has_plan, has_report, plot_count, series_count, point_count, has_lesson, has_next`。不把摘要写入 `project`，原保存接口自动原样保留。完整 `result` 有如下字段。

- `paper_id, run_id, target, page, origin, lesson, next_step`。阅读任务提供题录与原文版本。
- `plan` 为 null 或 `{objective, apparatus, control, repeats, criterion, extra}`。仅取明确填写的内容。
- `report` 为 null 或 `{changes, comparison, limitations, conclusion, pairing}`。changes、pairing 为字符串列表。配对结果只在两条对应曲线均随包时生成。
- `conditions` 为 `{name, paper, page, planned, actual}` 列表。计划与实测分别随方案、报告选项进入，未填写的值为空字符串。
- `plots` 包含 `{plot_id, axes, series}`。axes 分 x、left、right，各含 title 和 scale（linear 或 log）。series 每项含 `x, y, label, side, run_id, plot_id, points`。points 是完整的数值对数组，按原顺序存储，不插值、不抽样，不默认共用 X 网格。来源编号仅作追溯，不可据此打开收件人的私人实验。

查看时，若图中任一序列的 X 存在重复值或方向反转，默认只画散点。可用「按原序连线」查看采集顺序。表格展开后按每页 150 个点查看长序列。两种显示方式都不改变数据。单曲线 CSV 保留原 X、Y 列名及 `data_origin`。多曲线 CSV 逐行保留序列、标签、轴侧、尺度、来源和坐标。数值导出不保留原 CSV 的文本格式和末尾零。

在全组检索中可以按已分享的失败经验、下一步、目标、方案目的、结论或文献名找到成果。`experience` 和 `failure` 也包含明确填写了失败经验的成果，归档课题只读。命中项提供 `result`（本课题中的成果编号）、题名、来源、页码和片段。只在当前课题仍然引用的副本中查找，不扫描个人草稿、原始表格或私密备注。

## 交接包兼容

- `/_groups/export` 增加可选的 `result_ids`（默认空）和 `confirm_results`（默认 false）。只有选中成果且明确确认才产生 `Paper2Lab/group-v3`。无成果时沿用 v1 或 v2，清单不含空成果字段，保留旧指纹和文件结构。附原文授权与成果授权分开。
- v3 的 `manifest.json` 在 `document.results` 存摘要，ZIP 新增 `results/<sha256>.json`，由清单与 SHA256SUMS 双重核对。内容固定为排序键、无多余空格的 UTF-8 JSON，禁止额外字段、非有限值及任意文件路径。每课题至多 24 份，每份最多 8 MiB、合计最多 32 MiB，包仍不得超过 512 MiB。过大时分批选择，绝不截断曲线。
- `/_groups/preview` 对带成果的包返回 `results` 摘要，`sources` 各项带 `paper_id`，供核对题名。确认时重新校验整个文件摘要，在同一事务中导入文献、成果、课题和收件记录。相同包重传保留本机修改，变更回传以副本形式对照。原文和成果都不会隐式覆盖个人实验。旧客户端不识别 v3，需从发送端取消勾选所有成果另行导出。
- 接收端可从选定成果重建报告和图表数据。报告为这次选择分享的内容，不等同于原作者的全部个人草稿。交接包不加密，内容校验不能证明成员身份或实验真实性。
