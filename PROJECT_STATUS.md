# Paper2Lab 项目状态

更新于 2026 年 12 月 17 日（北京时间）。**复现功能 H、I、K 已合入主线，已发布的 0.3.0 尚未包含这三项。** 目前优先在两台电脑上完成一次断网换届。按[组员接手指南](docs/submission/team-handoff.md)准备演练资料和验收证据。领取任务前在组内确认分工。

## 当前技术基线

主线功能基线为 [ed9a9ca](https://github.com/Lcy424/Lx-dc-/commit/ed9a9ca8ce3d65a223d3058ab5afab48e453d323)。使用复现功能请按[源码启动说明](docs/submission/reproduction-handoff.md)操作。接新任务时从最新的 `main` 创建短期分支。

- 原生 HTML、CSS、JavaScript 和 SVG，后端为 Python 3.12、FastAPI、PDFium 和 SQLite。见[源码启动和验证](README.md)。
- Windows 桌面版使用 Windows Forms 和 WebView2。安装版与解压版共用当前 Windows 账户的资料库。源码版有独立的资料库与浏览器配置。见[安装、备份与构建](desktop/windows/README.md)。
- 阅读、核验、绘图与课题交接可离线使用。联网检索、外部模型和 SMTP 发信按需启用。个人文库的题录、分类和笔记默认留在本机。

## 任务状态

| 任务 | 负责人 | 当前范围 | 复核入口 |
|---|---|---|---|
| 论文导入、检索、定位和核验 | 项目集成人 | 已合并。开放原文可入库，受限资源保留来源 | [阅读](docs/validation/reading.md) |
| 跨学科研读、实验、图片识表和绘图 | 项目集成人 | 已合并。选段验证和导出能力详见记录，结果仍需人工核验 | [跨学科工作流](docs/validation/discipline-workflow.md) |
| H 条件差异、I 复现方案、K 单次实验报告 | LancyUwU | 已合并。Windows 源码版已完成模拟论文验收，可带入建档并导出 Word 和 PDF | [验收记录](docs/validation/reproduction.md) |
| 课题库、接手单、历届记录 | 项目集成人 | 已合并。已用两篇真实论文在独立资料库演练 | [毕业交接](docs/validation/graduation-handover.md) |
| 证据问询与回信 | 项目集成人 | 已合并。支持发送与手工导入，已做隔离验证 | [邮件流程](docs/validation/inquiry-workflow.md) |
| Windows 桌面、多窗口及滚动阅读 | 项目集成人 | 已合并。新版安装与解压包共用本机资料 | [桌面基线](docs/validation/windows-desktop.md)与[本次交付](docs/validation/catalog-models.md) |
| 文库分类、手工题录、笔记和 PDF | 项目集成人 | 已合并。支持编辑、补充附件和详情核对 | [本机文库](docs/contracts/local-catalog.md) |
| 服务配置、跨窗口凭据与模型选择 | 项目集成人 | 已合并。目录与选模使用模拟服务验收 | [配置与授权](docs/contracts/ai-preview.md) |
| 双机断网交接、资料分享核查 | 待认领 | P0，尚缺两台独立设备记录 | [操作步骤与合格标准](docs/submission/team-handoff.md) |

## 最近已合并的内容

- 2026 年 12 月 16 日，[PR #17](https://github.com/Lcy424/Lx-dc-/pull/17) 集成此前 17 个功能分支。[PR #18](https://github.com/Lcy424/Lx-dc-/pull/18) 记录当时的项目状态。0.1.0 的 822 项检查和 3,013 个程序文件记录仅适用于该阶段。
- 2026 年 12 月 16 日，PR #19 合入桌面交互、模型选择与本机文库。835 项自动检查及 5 组 Edge 浏览器检查通过。Windows 11 实装 3,022 个程序文件与本次构建逐一相符。详见[范围与结果](docs/validation/catalog-models.md)。
- 2026 年 12 月 17 日，[PR #21](https://github.com/Lcy424/Lx-dc-/pull/21) 合入 H、I、K。860 项自动测试全部通过。复现及跨学科两组流程各在 3 种 Edge 窗口尺寸下通过。模型服务使用模拟响应。

## 当前阻塞与已知问题

- 双机演练需要第二台独立电脑。Windows 11 x64 已实装，安装器和程序尚未签名。Windows 10、缺少 WebView2 的新机及 Origin 商业授权环境待验收。
- 模型目录受服务商和账户权限影响，返回型号也可能不支持对话或 JSON。真实服务需用有权使用的账号和可分享的选段验证。历史数据只代表[标注选段](docs/validation/ai-disciplines.md)。
- 学校邮箱实际投递取决于服务商。工作台不读取收件箱，[确认后的回复摘录](docs/contracts/group-inquiries.md)可以进入交接包。
- 本机课题库按单用户设计。交接 ZIP 未加密，发送前检查原文授权和摘录。禁止提交密钥、联系人、私人邮件、个人文库或无权分发的原文。

## 接下来优先处理

1. **P0** 完成两台电脑断网交接与回传。逐项检查带原文和不带原文的包，保留脱敏证据。
2. **P1** 先讨论可选题录分享的预览与兼容方案，双方同意后再改交接格式。模型和邮箱联调分别记录目录、解析、服务接收、实际送达。
3. **P2** 补齐签名、干净机器安装和授权版 Origin 验证。由合并人根据证据更新本页。
