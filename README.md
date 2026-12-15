# 研迹 Paper2Lab

将论文页码、原文引句、人工核验、实验记录和结果图保存在同一个本地工作台。可以从一张图回查数据文件、实验改动和论文证据。

这是单人本地原型。**导入文献默认在本机提取参数。** 需要补充候选时，可以用自己的 API 密钥启动 [AI 解析](#用自己的模型解析)。首次启动会生成两页模拟文献，另附一份模拟 CSV，均供验证操作。

## 启动

在仓库根目录运行，需要 Git、[uv](https://github.com/astral-sh/uv) 和现代浏览器。本分支使用 Python 3.12 验证，项目依赖锁定在 `uv.lock`。首次安装需要联网，本地流程无需 Node、外部模型或 API 密钥。

```powershell
uv sync --locked --python 3.12
uv run --locked uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

打开 [http://127.0.0.1:8000](http://127.0.0.1:8000)。在终端按 Ctrl+C 停止服务。

默认数据库为 `storage/paper2lab.sqlite3`，首次启动自动建表。PDF、原始 CSV 和核验记录都保存在该文件中。可在启动前设置环境变量 `PAPER2LAB_DB` 指向另一个数据库，参考 [.env.example](.env.example)。如需备份，先停止服务，再复制数据库。请勿提交数据库或未经授权的文件。

## 用模拟样例验证

1. 打开 *Light response of a model sensor*，在第 2 页查看 Figure 1。第 1 页正文写有 23 °C，第 2 页图注写有 25 °C。差异是样例特意设置的，请分开核对。
2. 点击证据定位，确认第 2 页的引文与原图一致后，核验 25 °C。也可以用原页文本补录参数，无法确定的单位留空。
3. 新建记录，选择 Figure 1、第 2 页和已核验参数，填写模拟改动。样例只允许模拟来源。
4. 载入模拟 CSV，检查 11 行数据，选择 `illuminance_lx` 与 `voltage_mV` 绘图。左右对照参考页和本次曲线，导出 CSV 查看 `data_origin`。
5. 刷新后从记录回查图表、数据和原文。已用于记录的参数不能撤销核验，换用另一份 CSV 需要新建记录。

## 组合绘图

在「绘图」中预览 CSV，点「组合绘图」。第一条曲线使用左轴。添加曲线后，可以换用其他列或同篇论文、同一来源类别的已存单曲线。填写图例和带单位的轴名，按需指定右轴。X、左 Y 和右 Y 都可选对数刻度，数据必须严格为正。保存会生成一张新图。

可放大图表，或聚焦绘图区域后用方向键逐点读数。「全部曲线 CSV」按曲线编号逐行导出，「各曲线与原始数据」可回查每个文件。详见[组合绘图说明](docs/contracts/chart-preview.md)。

## 联网找论文

1. 在文献库点击 **联网找论文**。输入标题、关键词、DOI 或 PMC 编号，按回车搜索。可用 `10.1038/s41467-020-15016-2` 试查[这篇公开论文](https://pmc.ncbi.nlm.nih.gov/articles/PMC7055291/)。
2. 核对标题、作者和年份，点击 **下载并入库**。工作台会核对 PMC 开放文件，将原 PDF 存入本地库并提取待核验参数。下载时可以关掉弹窗继续阅读，请保持本机服务运行。
3. 若只有 **打开原文**，说明本次未匹配到可下载的 PMC 开放 PDF。可在原文页面查询获取方式，有权使用的 PDF 仍可从本地导入。

文献库顶部的搜索框只查本地。提交联网搜索才向 PMC 或 Crossref 发送检索词，无需密钥，不上传本地文献，也不会自动调用 AI。中文检索覆盖面有限，可改用 DOI 或英文标题。详见[检索来源与下载规则](docs/contracts/library-preview.md)。

## 用自己的模型解析

1. 打开一篇文献，点击 **AI 解析**。先用内置模拟文献试一页即可。
2. 官方服务可选 DeepSeek、通义千问（北京）、OpenAI 或 Gemini。使用其他服务时选 **第三方（OpenAI 兼容）**，填入服务商提供的模型 ID 和 HTTPS 接口地址，例如 `https://openrouter.ai/api/v1` 或 `https://api.siliconflow.cn/v1`。服务须支持非流式 Chat Completions 和 JSON 回复。
3. 核对接收域名和所选页文字，确认有权分享后填入**该服务商签发的密钥**。使用第三方时还要勾选接收确认。点击 **发送所选页并解析** 后，本机服务会发送选中文字、页码和行号，每次最多 48,000 个字符。PDF 文件、其他页和实验记录留在本机。
4. 新增候选排在前面，已有项可展开查看。点击 **定位原句** 对照原页，勾选后点击 **加入待核验**。每次最多预览 60 条，人工核验后才能用于记录。

密钥仅用于本次请求，工作台不保存。服务商可能收取费用并按其条款处理文字。中止等待无法撤回已发出的请求。服务不可用时可继续在本地核验和补录。详见 [AI 解析与数据流](docs/contracts/ai-preview.md)。

## 适用范围

- 仅处理有可提取文字的未加密 PDF，最多 12 MiB、100 页。页码按 PDF 顺序从 1 起算。元数据缺失时作者保持为空，年份不从文件创建日期推断。扫描件需自行 OCR。
- 正文按行识别数值和单位，区分 `mM` 与 `mm`、`nM` 与 `nm`。有编号的表格可从明确的列头或行名读取单位。点击表格证据可回到该页核对数据行和表头。
- 文字层可能有错码。系统根据字形和位置尝试恢复部分符号，原 PDF 保持不变。复杂表格、跨行图注和图中数值仍需对照原页核验。重复导入相同 PDF 会打开已有记录，保留之前的提取与核验结果。
- CSV 使用 UTF-8，含唯一表头，最多 2 MiB、10,000 行数据。数据来源必须明确选择。用户上传的文件按原样保存，分享前请自行检查。当前不支持 Excel、Origin 工程导出或多人并发编辑。
- 服务只供本机使用，无账号系统。导入前确认材料授权和来源可信。详情见[本地接口契约](docs/contracts/local-v1.md)。

## 验证代码

```powershell
uv run --locked pytest -q
uv run --locked ruff check backend tests scripts
uv run --locked ruff format --check backend tests scripts
```

浏览器检查需要本机安装 Chrome 或 Edge。脚本会启动独立的本机服务和临时数据库，验证桌面和手机视口，不读写日常使用的数据库。

```powershell
uv run --locked --group browser python -m scripts.check_browser --channel chrome
uv run --locked --group browser python -m scripts.check_ai_browser --channel chrome
uv run --locked --group browser python -m scripts.check_library_browser --channel chrome
uv run --locked --group browser python -m scripts.check_charts_browser --channel chrome
```

使用 Edge 时改为 `--channel msedge`。需要保存本地测试截图时追加 `--screenshots tmp/browser`。AI 和联网检索脚本使用自建 PDF 与模拟服务，无需真实密钥，也不访问外部文献库。

## 协作与来源

先同步远端，再依次阅读 [Agent.md](Agent.md)、[AI_COLLABORATION.md](AI_COLLABORATION.md)、[PROJECT_STATUS.md](PROJECT_STATUS.md)、本文件和相关接口文档。仅在任务分支开发，提交 PR 评审。项目进度仅由合并人维护在 `PROJECT_STATUS.md`。原协作规范已完整保存在 [Agent.md](Agent.md)，[原始附件](https://github.com/user-attachments/files/36327088/Agent.md) 可供核对。

模拟文献由 [demo.py](backend/demo.py) 生成，[模拟数据](samples/csv/response-simulated.csv) 为自建测试样例，不含外部论文或实测结果。运行依赖来自 PyPI，主要为 FastAPI 与 Pydantic（MIT）、Uvicorn（BSD-3-Clause）、python-multipart（Apache-2.0）、pypdfium2（Apache-2.0 或 BSD-3-Clause，PDFium 另附第三方许可）、Pillow（MIT-CMU）与 ReportLab（BSD）。具体版本、分发地址与校验值见 [uv.lock](uv.lock)。
