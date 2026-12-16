# Paper2Lab 项目状态

更新于 2026 年 12 月 16 日（北京时间）。当前阶段为 Windows 桌面版与课题交接验收。

## 当前技术基线

`main` 已通过 [PR #17](https://github.com/Lcy424/Lx-dc-/pull/17) 集成全部 17 个功能分支。功能合并提交为 [8ef7542](https://github.com/Lcy424/Lx-dc-/commit/8ef75426f68287c42ae8b5ab8533b68fd90c54b8)，文件内容与验收分支的 `a95c637` 一致。旧状态中“仅包含协作规范”的描述对应 `0e790df`，仅供历史回查。

- 原生 HTML、CSS、JavaScript 和 SVG，后端为 Python、FastAPI、PDFium 和 SQLite。开发环境使用 Python 3.12。见[启动与验证](README.md)。
- Windows 桌面版 0.1.0 使用 Windows Forms 和 WebView2，安装版与解压版共用当前账户的资料库，独立于源码工作台。见[安装、备份与构建](desktop/windows/README.md)。
- 论文阅读、核验、绘图与课题交接可离线使用。联网检索、外部模型和 SMTP 发信按需启用。实验数据和模型建议保留来源，需人工核验。

## 任务状态

| 任务 | 负责人 | 状态 | 分支 | 复核入口 |
|---|---|---|---|---|
| 文献导入、检索、原文定位与读数核验 | 项目集成人 | 已完成 | `feature/reader-evidence` 等 | [阅读验收](docs/validation/reading.md) |
| 跨学科研读、实验记录、图片识表与绘图 | 项目集成人 | 已完成 | `feature/discipline-workflow` 等 | [跨学科验证](docs/validation/discipline-workflow.md) |
| 离线课题库、历届记录和接手单 | 项目集成人 | 已完成 | `feature/graduation-handover` 等 | [毕业交接演练](docs/validation/graduation-handover.md) |
| 选中证据询问与回复归档 | 项目集成人 | 已完成 | `feature/handover-inquiries` | [邮件流程](docs/validation/inquiry-workflow.md) |
| Windows 安装、解压运行与资料保留 | 项目集成人 | 已完成 | `feature/windows-desktop` | [桌面验收](docs/validation/windows-desktop.md) |

## 最近已合并的内容

- 2026 年 12 月 16 日，PR #1 至 #17 经一次普通合并进入主线，保留各阶段提交。GitHub 已将这 17 个 PR 标为已合并。
- 桌面实装核对 3,013 个程序文件。导入演练课题后，接手单可回查两篇论文、4 项阅读和 10 条研究记录，联系人与完整邮件留在原设备。
- pytest 全量 822 项通过，Ruff 和依赖锁文件检查通过。交接包隐私测试现按条目比对名称、内容和附加信息，避免打包时间变化造成误报。

## 当前阻塞与已知问题

- Windows 11 x64 已实测。安装器和程序尚未签名。Windows 10、缺少 WebView2 的新机及 Origin 商业授权仍待独立验收。
- 邮件仅在隔离环境验证加密提交和回信导入。实际学校邮箱的授权与投递取决于服务商。工作台不读取收件箱。见[邮件契约](docs/contracts/group-inquiries.md)。
- 课题库为本机单用户模式。交接包不加密，分享前需核对论文授权和摘录。仓库当前公开，勿提交密钥、联系人、私人邮件、个人库或无权分发的原文。

## 接下来优先处理

1. 在另一台电脑上用空资料库复查安装、断网交接、原页回查与卸载后资料留存。
2. 经收发双方同意后，以专用测试地址验证学校邮箱能否完成发信与回信归档。
