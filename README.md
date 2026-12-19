# 研迹 Paper2Lab

**参赛材料**　[阅读索引](docs/submission/competition.md) · [AI 辅助设计](docs/submission/ai-design.md) · [视频制作说明](docs/submission/video-production.md) · [提示词与复核示例](docs/submission/prompts.md) · [下载文档包](https://github.com/Lcy424/Lx-dc-/raw/refs/heads/Competition-Submission-Materials/Competition%20Submission%20Materials.zip)

将论文页码、原文引句、人工核验、实验记录和结果图保存在同一个本地工作台。可以从一张图回查数据文件、实验改动和论文证据。

**先读什么、前人遇到什么问题、下一位该做什么**，可以整理成一条带原文依据的阅读路径。通过[课题组文献库](#课题组文献库)在电脑之间交接，断网也可使用。每台电脑独立保存数据。需要额外研读或提取时，可自选 [AI 服务](#用自己的模型解析)。

**产品演示**　[《第几次？》｜3 分 44 秒](docs/submission/研迹Paper2Lab-第几次-产品演示.mp4)。同一篇论文，为什么会有两个答案？看研迹如何定位原句、核验解读，再把待跟进的问题连同证据交给下一位成员。视频采用 Git LFS 存储，可在文件页下载原片。

**组员接手**　从 [Windows 0.4.0 下载页](https://github.com/Lcy424/Lx-dc-/releases/tag/v0.4.0) 选安装版或免安装版，再下载交接演示包和校验清单。按[接手指南](docs/submission/team-handoff.md)打开课题，核对[两张图的原始读数](docs/validation/offline-results.md)。另见[当前分工与进度](PROJECT_STATUS.md)。

## 启动

**Windows 桌面版**　运行 `Paper2Lab-版本-win-x64-setup.exe`，或完整解压免安装包并打开 `Paper2Lab.exe`。两者共用当前用户的本机文献库，无需安装 Python。首次使用可从 **课题组 → 导入交接包** 接收已有课题。桌面版独立存储，卸载保留资料。参见[安装、备份和构建](desktop/windows/README.md)。

### 从源码启动

在仓库根目录运行，需要 Git、[uv](https://github.com/astral-sh/uv) 和现代浏览器。本分支使用 Python 3.12 验证，项目依赖锁定在 `uv.lock`。首次安装需要联网，本地流程无需 Node、外部模型或 API 密钥。

```powershell
uv sync --locked --python 3.12
uv run --locked uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

打开 [http://127.0.0.1:8000](http://127.0.0.1:8000)。在终端按 Ctrl+C 停止服务。

默认数据库为 `storage/paper2lab.sqlite3`，首次启动自动建表。PDF、原始 CSV 和核验记录都保存在该文件中。可在启动前设置环境变量 `PAPER2LAB_DB` 指向另一个数据库，参考 [.env.example](.env.example)。备份前先停止服务，整体复制资料目录，包括同名的 `.catalog.sqlite3`、`.methods`、`.reproduction`、`.groups.sqlite3` 等附属文件。请勿提交数据库或未经授权的文件。

## 整理个人文库

在桌面版点 **我的文库**，或在阅读器侧栏点 **管理文库**。右键列表空白处或使用 **＋ 新建**。单击一行查看详情，双击有 PDF 的条目打开阅读，双击无附件的条目继续编辑。

桌面阅读时默认收起文献列表。点左上角的侧栏图标可切换文献，点 PDF 工具栏最右侧的侧栏图标可收起或展开核验区。**阅读** 下可切换 AI 研读、操作报告、实验核验和文献信息。桌面版的导入与检索在 **文件** 菜单，课题组与 AI 配置在 **工具** 菜单。

- **分类** 可以交叉使用。一篇文献加入多个分类仍共用同一份 PDF。在分类名上右键可改名或删除分类，文献仍在全部文献中。
- **文献条目** 用于先记录题名、作者、出版物、卷期和 DOI 等信息。以后选中该条目点 **添加 PDF**。已有独立题录的 PDF 不会被覆盖。
- **笔记** 可单独保存、导出文本或生成独立 PDF。选 **新建 PDF** 可直接输入题名、作者和正文。已有文件用 **从电脑导入 PDF**。
- 在右侧点 **编辑条目**，可填写标签、摘要、笔记及更多标识。首页识别结果只供核对，点 **填入首页识别结果** 只补空白项。题录改动不会重写论文原件。

分类、手工题录和私人笔记留在本机。需要下一届接手的内容请整理到课题记录，导出前核对分享范围。详见[文库与条目约定](docs/contracts/local-catalog.md)。

## 课题组文献库

1. 在顶部打开 **课题组**。初次体验可以选 **体验示例**，核对模拟资料后确认导入。也可以新建课题，写明研究问题、交接人和接手人。
2. **添加文献** 可选本机论文、页码和原句，也可引用操作表或已核验的证据。写下为什么读、前人的注意事项和下一步。同一篇文章可按不同页码设置多个任务。
3. 在 **阅读清单** 调整顺序，点页码回到证据。展开阅读理由，可从原句建立研究记录。接手只表示认领阅读任务。
4. 进入 **研究历程** 记下进展、决定和待解问题。**经验与失败** 汇集实验经验和失败案例，展开可看观察结果、可能原因和处置。复查后点 **跟进** 留下新结果。已解决的问题可再次标为待跟进。
5. 通过左侧的 **全组经验**、**失败记录** 和 **待跟进** 跨课题查找记录。归档的课题也能查阅。
6. 在 **实验成果 → 添加成果** 选择本机已保存的方案或已建档实验。勾选要分享的方案、单次报告和图，按需填写失败经验与下一步。预览每项内容，确认后保存到课题。后续修改个人记录不会改写这份副本。成员可从 **全组检索** 直接打开已分享的成果。
7. **导出交接包** 包含课题成员、阅读清单、摘录、研究记录和跟进。实验成果默认不选，逐份预览后勾选并确认。附带 PDF 需另行确认分享权限。ZIP 未加密，请检查文本、图例和列名。
8. 在接收端选择 **导入交接包**，预览后确认。缺原文时可先读成果，导出 Word、PDF 和每张图的 CSV。补入同版 PDF 后可定位原文。重复导入同一版本保留本机修改，同编号的不同版本另存副本。

**版本提示**　含实验成果的 v3 包需要双方使用 0.4.0 或更新版本。向 0.3.0 用户交接时，取消勾选所有成果，按内容继续生成 v1 或 v2 包。详见[分享范围与格式](docs/contracts/group-results.md)。

**毕业换届**　打开 **接手单 → 交给下一届**，填写首次组会要交的成果、牵头人和分工。在「调整下一步」里引用待办，再改成新任务。新课题保留研究记录，接手状态从零开始。新生按姓名筛选，点「查看原页」核对后写复核，也能从电子表格粘贴带表头的小表。回传时原交接人可在导入前查看与本机同编号课题的差异。

[两篇风机论文的毕业交接演练](docs/validation/graduation-handover.md)记录了资料来源和未解问题。[离线交接与曲线复算](docs/validation/offline-results.md)说明如何在一台电脑上用两套隔离文库复演。

参见[离线演示脚本](docs/submission/group-handover.md)、[包格式和恢复边界](docs/contracts/group-library.md)。本机版没有账号、联网同步或权限系统，组内交接无需 API 密钥。

## 向毕业的交接人询问

课题内打开 **询问与邮箱**，留存联系人并配置自己的发件邮箱。换届时可单独交接名片。展开接手任务或研究记录，划选一段话，也可以在复算表行首点 **询问**。选原页，写明疑点，核对收件人、服务器和正文后填本次 SMTP 授权码并确认发送。

答复可从邮箱下载为 `.eml` 导入，或直接手动摘录。确认归档后，下一届可以沿研究记录回到原页。工作台不会读取收件箱。联系人和原信仅保存在本机，整库备份含有这些信息，请妥善保管。详见[配置、交接与隐私](docs/contracts/group-inquiries.md)和[演练结果](docs/validation/inquiry-workflow.md)。

## 用模拟样例验证

1. 打开 *Light response of a model sensor*，在第 2 页查看 Figure 1。第 1 页正文写有 23 °C，第 2 页图注写有 25 °C。差异是样例特意设置的，请分开核对。
2. 点右栏的 23 °C，查看第 1 页的原句。再点 25 °C，核对第 2 页的图注。确认后点勾号通过，另一项保留待核验。也可以切换到「文本」划选引文补录参数，无法确定的单位留空。
3. 新建记录，选择 Figure 1、第 2 页和已核验参数，填写模拟改动。样例只允许模拟来源。
4. 载入模拟 CSV，检查 11 行数据，选择 `illuminance_lx` 与 `voltage_mV` 绘图。左右对照参考页和本次曲线，导出 CSV 查看 `data_origin`。
5. 刷新后从记录回查图表、数据和原文。已用于记录的参数不能撤销核验，换用另一份 CSV 需要新建记录。

## 实验核验报告

右栏按页列出读数。点一行，PDF 会滚到原句并短暂高亮，深色框标出所选数值。点行尾箭头可以展开全部引文，同页重复的图签可用「下一处」切换。遇到「核对小数」时，请确认小数点两侧的数字是否属于同一个读数。

黄色表示待核验。点勾号通过，保存成功后该项标绿。点叉号剔除，读数显示灰色删除线。建档前可撤销。同一原句中的多个数值可以分别核验。

切到「文献信息」查看题名、作者、年份和页数。可识别时还会展示 PDF 首页的期刊、DOI、关键词和摘要。切换侧栏会保留当前页和核验筛选。

点「导出报告」下载 PDF 或可编辑的 Word。导出包含整篇论文的全部核验状态，页面筛选不影响文件。报告只反映文献核验结果，详见[核验与导出说明](docs/contracts/review-report.md)。

## 从条件分析到复现报告

1. 在 **实验核验 → 条件分析** 查看不同出处的读数，点页码定位原句，写下处理说明。自定义必查条件每行一个词。离线分析无需密钥。需要模型协助时展开 **AI 复核条件与方案**，核对接收地址和选页文字后再发送，逐条选择要保留的问题。
2. 在 **建档 → 复现方案** 选择已核验参数，填写计划值、仪器、对照、重复方式和判据。可引用操作表原句。点 **保存并带入建档** 后核对表单，确认数据来源再创建记录。
3. 绘图后打开 **记录回查 → 复现报告**，在顶部核对实验编号。点 **从已保存的方案复制设计**，确认目标后核对计划值，到「复现方案」补填实际值。各实验的实际记录和结论独立保存。
4. 在报告中填写结果对照、局限与结论。若有两条可比曲线，可选择参照与观测序列，确认单位和含义后计算误差。更新预览，再导出 PDF 或 Word。实验备注默认不随报告导出。

详见[组员交接与复查步骤](docs/submission/reproduction-handoff.md)及[复现草稿、数据与计算说明](docs/contracts/reproduction.md)。

## 组合绘图

在「绘图」中预览 CSV，点「组合绘图」。第一条曲线使用左轴。添加曲线后，可以换用其他列或同篇论文、同一来源类别的已存单曲线。填写图例和带单位的轴名，按需指定右轴。X、左 Y 和右 Y 都可选对数刻度，数据必须严格为正。保存会生成一张新图。

可放大图表，或聚焦绘图区域后用方向键逐点读数。「全部曲线 CSV」按曲线编号逐行导出，「各曲线与原始数据」可回查每个文件。详见[组合绘图说明](docs/contracts/chart-preview.md)。

## 拍照录表与 Origin

1. 在「绘图」选择尚未绑定数据的实验，点击「拍照录表」。允许相机拍表，或选择 JPEG、PNG。也可手动录入。
2. 对照原图检查表头、单位、行列、正负号和小数点，留意标记的格子。需要时点「首行作列名」。勾选「已核对数值与单位」，再点「使用表格」。
3. 查看坐标设置并保存图表。可下载 CSV、SVG、PNG。安装了可用的 Origin 和导出组件时，点「Origin 工程」另存可编辑的 `.opju`。

首次使用按需安装可选组件。两个命令分别安装在本机独立环境中。第二项需要 Windows 和已授权的 Origin。

```powershell
uv run --locked python -m scripts.setup_experiment_tools ocr
uv run --locked python -m scripts.setup_experiment_tools origin
```

照片在本机识别。请尽量正拍一张清晰的印刷表格。手写或复杂跨列内容请逐格核对。详见[实验照片与 Origin 导出](docs/contracts/photo-preview.md)。

## 联网找论文

1. 在文献库点击 **联网找论文**。可选「中文开放」搜索“钙钛矿 发光”，或用「综合」查 DOI `10.37188/cjl.20250144`。还可单选 OpenAlex、DOAJ、arXiv、PMC 或 Crossref。
2. 核对题名、作者和年份，点击 **下载并入库**。工作台会核对开放文件，保存原 PDF 并提取待核验参数。下载时可以关掉弹窗继续阅读，请保持本机服务运行。
3. 仅有 **打开原文** 时，请在期刊或题录页查询获取方式。有权使用的 PDF 也可从本地导入。访问受限、没有文本层或校验不通过的文件不会自动入库。

顶部搜索框只查本地。提交联网搜索才会向界面注明的来源发送检索词，不上传本地文献，也不会自动调用 AI。各来源的覆盖范围和匿名查询额度有限，详见[检索来源与下载规则](docs/contracts/library-preview.md)。

## 用自己的模型解析

1. 在顶部打开 **AI 配置**。在窄屏上点击滑杆图标，也可以从解析页进入。
2. 本版以 **通义千问（北京）** 和 **DeepSeek** 为国产模型配置示例。若通过硅基流动接入，请在服务商列表中选择第三方兼容服务，输入该平台提供的模型 ID 和 HTTPS 接口地址 `https://api.siliconflow.cn/v1`。服务须支持非流式 Chat Completions 和 JSON 回复。
3. 填入该服务商签发的密钥。官方服务在粘贴或离开输入框后查询模型，第三方还需勾选 **允许向此域名查询模型**。查询不带论文内容。选默认模型后点 **应用配置**。列表不可用时可手填模型 ID。
4. 打开文献，点击 **AI 解析**，选择本次服务、**本次模型**、页码和 **解析目的**。只有一个服务时直接显示名称。本次选择不改默认配置。展开 **系统提示词** 可查看指令。可在 **提取要求** 输入“只看退火温度和时间，略过参考文献”。工作台按规则拆分，先展示 **整理后发送** 的内容。意思有偏差时可改写或清空。
5. 核对接收域名、选页原文和整理后的要求，确认有权分享。使用第三方时还要勾选接收确认。点击 **发送所选页并解析** 后，本机服务会发送选中文字、页码、行号和整理后的要求，每次最多选取 48,000 个字符。PDF 文件、其他页和实验记录留在本机。
6. 在 **提取数据** 模式下，新增候选排在前面，已有项可展开查看。点击 **定位原句** 对照原页，勾选后点击 **加入待核验**。每次最多预览 60 条，人工核验后才能用于记录。想保留此次调用的时间、模型、用量和候选数，可在预览时点击 **导出使用记录**。

**文献研读** 可在 18 个学科中改选视角。只想看原文时，打开 **AI 解析 → 文献研读 → 本机查线索**，无需配置密钥。点线索可定位 PDF，含数值表的页还能预览原表散点图。发送给自选模型后，展开 **引文之外** 可查找尚未引用的内容。参见[实测与局限](docs/validation/discipline-workflow.md)、[36 个工作流与工具的取舍](docs/validation/workflow-sources.md)。

研读完成后，右侧 **AI 研读** 会列出本篇的待核验草稿。点页码对照左侧 PDF，展开原文，按需编辑解读并保存。点 **核验通过** 后条目标绿。再次修改会回到待核验。草稿重启后仍在本机。点 **更多** 可以恢复原始 AI 解读或剔除条目，只有点 **更多 → 加入课题** 并确认保存，选中的内容才进入课题。详见[本机研读稿](docs/contracts/ai-preview.md#本机研读稿)。

**预实验报告** 可以从论文的方法页生成操作表。

1. 在 PDF 旁打开 **操作报告 → AI 提取步骤**，选择方法所在页，核对接收方后发送。展开步骤查看原文，点击 **加入操作表**。
2. 左列按论文顺序显示动作、对象和条件，点击可回到原页短暂高亮。右列写逐步批注，可选操作偏差、方法调整、收率偏高或偏低。勾选 **已核对原文** 后本行变绿，只表示核对过出处。
3. 批注自动保存在本机。**AI 补充步骤** 会跳过与已有引文重叠的步骤。点击 **导出 Word** 获得可编辑的双列表。备份时请把同目录下的 `<数据库文件名>.methods` 和数据库一起保留。

**论文绘图** 可从同表同组的完整数据行生成散点图，核对原行、交换坐标轴或导出 SVG。操作表和图表预览都不会创建实验记录。参见[跨学科实测](docs/validation/ai-disciplines.md)。

**解析时可以继续阅读。** 收起解析窗口、刷新或关闭论文标签后，重新打开同一篇论文的 **AI 解析** 即可查看进度或结果，无需再次发送。弹窗预览在本机内存中暂存最近 8 篇，每篇从完成起保留最多 30 分钟。退出研迹会清空预览，已保存的研读稿仍在。遇到回复截断，可先选一页，或在提取要求里只指定所需字段。

**密钥在本机保存，重启后仍可使用。** 桌面版使用当前 Windows 账户加密。网页版按浏览器和站点独立保存，换端口、清除网站数据或退出隐私模式后可能需要重新填写。共用设备请先清除配置，多个服务可单独清除或全部清除。删除本机副本不会吊销平台密钥。模型目录可能含无法用于对话的型号，费用和可用权限由服务商决定。详见 [AI 解析与数据流](docs/contracts/ai-preview.md)。

## 适用范围

- 仅处理有可提取文字的未加密 PDF，本地导入单篇最多 256 MiB，联网下载单篇最多 12 MiB。两者均限 100 页和 100 万个文字字符。页码按 PDF 顺序从 1 起算。元数据缺失时作者保持为空，年份不从文件创建日期推断。扫描件需自行 OCR。
- 正文按行识别数值和单位，区分 `mM` 与 `mm`、`nM` 与 `nm`。有编号的表格可从明确的列头或行名读取单位。点击表格证据可回到该页核对数据行和表头。
- 文字层可能有错码。系统根据字形和位置尝试恢复部分符号，原 PDF 保持不变。复杂表格、跨行图注和图中数值仍需对照原页核验。重复导入相同 PDF 会打开已有记录，保留之前的提取与核验结果。
- CSV 使用 UTF-8，含唯一表头，最多 2 MiB、10,000 行数据。数据来源必须明确选择。用户上传的文件按原样保存，分享前请自行检查。当前不支持 Excel 或多人并发编辑。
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
uv run --locked --group browser python -m scripts.check_models_browser --channel chrome
uv run --locked --group browser python -m scripts.check_catalog_browser --channel chrome
uv run --locked --group browser python -m scripts.check_library_browser --channel chrome
uv run --locked --group browser python -m scripts.check_charts_browser --channel chrome
uv run --locked --group browser python -m scripts.check_photo_browser --channel chrome
uv run --locked --group browser python -m scripts.check_review_browser --channel chrome
uv run --locked --group browser python -m scripts.check_reader_browser --channel chrome
uv run --locked --group browser python -m scripts.check_tabs_browser --channel chrome
uv run --locked --group browser python -m scripts.check_group_browser --channel chrome
uv run --locked --group browser python -m scripts.check_inquiry_browser --channel chrome
```

使用 Edge 时改为 `--channel msedge`。需要保存本地测试截图时追加 `--screenshots tmp/browser`。AI 和联网检索脚本使用自建 PDF 与模拟服务，无需真实密钥，也不访问外部文献库。

## 协作与来源

先同步远端，再依次阅读 [Agent.md](Agent.md)、[AI_COLLABORATION.md](AI_COLLABORATION.md)、[PROJECT_STATUS.md](PROJECT_STATUS.md)、本文件和相关接口文档。仅在任务分支开发，提交 PR 评审。项目进度仅由合并人维护在 `PROJECT_STATUS.md`。原协作规范已完整保存在 [Agent.md](Agent.md)，[原始附件](https://github.com/user-attachments/files/36327088/Agent.md) 可供核对。

模拟文献由 [demo.py](backend/demo.py) 生成，[模拟数据](samples/csv/response-simulated.csv) 为自建测试样例，不含外部论文或实测结果。运行依赖来自 PyPI，主要为 FastAPI 与 Pydantic（MIT）、Uvicorn（BSD-3-Clause）、python-multipart（Apache-2.0）、pypdfium2（Apache-2.0 或 BSD-3-Clause，PDFium 另附第三方许可）、Pillow（MIT-CMU）与 ReportLab（BSD）。具体版本、分发地址与校验值见 [uv.lock](uv.lock)。
