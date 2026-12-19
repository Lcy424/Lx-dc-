# 研迹 Paper2Lab · H、I、K 开发交接

2026 年 12 月 17 日，[PR #21](https://github.com/Lcy424/Lx-dc-/pull/21) 已合入 `main`。见 [Windows 源码版验收记录](../validation/reproduction.md)。

**H、I、K 均已通过模拟论文验收。** 使用 [Windows 0.4.0](https://github.com/Lcy424/Lx-dc-/releases/tag/v0.4.0) 或按下方步骤从主线启动。旧版 0.3.0 没有这三个入口。

| 顺序 | 从哪里进入 | 已交付 | 组员重点复查 |
|---|---|---|---|
| H | 实验核验 → 条件分析 | 条件缺项、自定义词、语义差异、证据回查、处理说明与可选 AI 复核 | 同量异值能否分别定位，单位换算是否恰当，AI 问题是否有依据 |
| I | 建档 → 复现方案 | 目标、选参、计划值、对照与重复、判据、原文步骤、AI 问题和预填建档 | 只使用已核验参数。复制设计后，计划值与实际值仍分开 |
| K | 记录回查 → 复现报告 | 单次实验报告、数据来源、图表及统计、配对误差、局限与人工结论、PDF 与可编辑 Word | 两次实验不串数据。导出内容与预览一致，备注开关有效 |

## 取代码并启动

首次取代码可在空目录打开 PowerShell，安装 Git 和 [uv](https://github.com/astral-sh/uv) 后运行下面四行。新目录可避免影响已有开发分支和私人资料库。

```powershell
git clone --branch main --single-branch https://github.com/Lcy424/Lx-dc-.git Paper2Lab-HIK
Set-Location Paper2Lab-HIK
uv sync --locked --python 3.12
uv run --locked uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

打开 [本机工作台](http://127.0.0.1:8000)。若已经设置 `PAPER2LAB_DB`，启动前请确认它指向测试库。已有仓库也可先执行 `git fetch origin`，再用 `git worktree add --detach ../Paper2Lab-HIK origin/main` 建立独立目录。用 `git rev-parse --short HEAD` 记录版本。

## 建议先走一遍模拟论文

1. 打开 *Light response of a model sensor*。在「实验核验」下方点「条件分析」。比较第 1 页设定值 23 °C 与第 2 页图注 25 °C。先试两个定位按钮，返回后填写处理说明并保存。保持不同出处，避免直接合并读数。
2. 对照原句，核验 23 °C，暂留 25 °C 待核验。进入「复现方案」，选中 23 °C，目标选 Figure 1、第 2 页。计划值写 `296.15 K`。更新预览，检查换算提示。补充对照组、重复方式和判据，点「保存并带入建档」。
3. 在建档页核对参数与模拟来源，填一条改动和一条测试备注，再点「创建记录」。载入示例 CSV，选择 `illuminance_lx` 和 `voltage_mV` 绘图。
4. 进入「记录回查 → 复现报告」，确认顶部实验编号。点「从已保存的方案复制设计」，再到「复现方案」填实际记录。确认 `296.15 K` 没有被自动当成实测。回到报告，核对模拟标识、11 行数据、原文件摘要与数据点图。
5. 写一条明确标注为模拟的结论，保存并重开。先不勾选实验备注导出 Word 和 PDF，再勾选更新预览。检查文件内容、页码、中文字形及图片。另建一条同名记录，确认它不继承上次的实测值、图表和结论。
6. 同时打开两个窗口编辑同一草稿。先保存甲窗口，再尝试保存乙窗口。乙应收到冲突提示。先保留乙的文字，再重新打开核对。不要把研究者的备注或个人资料提交到 GitHub。

### 补查配对误差

新建一条模拟记录。将下面的内容存为 UTF-8 CSV，选择「组合绘图」。两条序列共用 `x`，第一条用 `reference_mV`，第二条用 `observed_mV`。

```csv
x,reference_mV,observed_mV,data_origin
1,10,11,simulated
2,20,19,simulated
```

在复现报告中选择参照、观测序列，确认含义与单位后更新预览。预期配对 2 组，平均偏差 0 mV，MAE 和 RMSE 均为 1 mV。更换序列后应重新确认。遇到重复 X 或完全没有共同 X 时，应提示更换序列或取消配对。

### 可选的真实模型复查

仅在有测试账号和选段分享权限时进行。可在「AI 配置」中选择通义千问（北京）或 DeepSeek，再回到条件分析，展开「AI 复核条件与方案」。检查接收方和页码，改变页码后应重新确认。逐项定位模型引用，再选择是否采纳。**模拟服务自测不能说明真实模型的判断质量或账号权限。** 模型不可用时仍可离线完成主流程。

## 开发自测与集成验收

| 项目 | 结果 |
|---|---|
| Python 3.12 全量测试 | 858 通过，2 项 Windows DPAPI 测试在 Linux 跳过。含本次新增 25 项 |
| 静态检查 | Ruff 检查与格式校验通过，修改的 JavaScript 通过语法检查 |
| Chromium 自测 | 新流程在 1440 × 900、390 × 844、320 × 760 通过。另跑过基础流程、文献核验、AI 解析、组合图和跨学科研读脚本 |
| Windows 集成验收 | 860 项通过，无跳过。复现和跨学科两组 Edge 流程各通过 3 种窗口尺寸 |
| 尚待组员验证 | WebView2 与 Office 显示、真实授权模型的证据质量、真实论文的分组与单位、实际实验判据 |

按需复跑开发检查。浏览器脚本使用临时数据库和模拟服务，以下示例使用本机已安装的 Edge。

```powershell
uv sync --locked --group browser --python 3.12
uv run --locked --group browser python -m pytest -q -rs
uv run --locked --group browser python -m scripts.check_reproduction_browser --channel msedge
uv run --locked --group browser python -m scripts.check_workflow_browser --channel msedge
```

## 合并和数据边界

- 合并提交 `ed9a9ca` 的文件树与验收提交 `23ea2ca` 一致。后续任务和桌面版范围见[项目状态](../../PROJECT_STATUS.md)。
- 复现草稿保存在数据库旁的 `.reproduction` 目录，随本机资料库一起备份。原复现功能验收时使用 v1/v2。现在支持在「课题组 → 实验成果」逐项预览和选择[随 v3 包交出的内容](../contracts/group-results.md)。接收人可导出报告和原始坐标点，接收操作不会创建个人实验。原有 v1/v2 包仍可导入。
- 反馈请注明提交号、系统、浏览器或 WebView2 版本、模拟或真实来源、操作步骤、预期与实际现象。只附脱敏材料。接口、算法和故障排查见[复现功能说明](../contracts/reproduction.md)。
