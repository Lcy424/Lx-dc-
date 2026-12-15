# 课题交接验证与分支整合

2026 年 12 月 15 日。验收目标是上一届能交出有依据的阅读任务，接手人能查到前人的意见、定位论文、修改任务并回传。测试数据使用自建的模拟论文和空白课题库。

## 复测记录

| 场景 | 做法与观察 | 复测入口 |
| --- | --- | --- |
| 课题状态 | 切换、排序、搜索、归档与恢复。任务修改后需要重新接手，另一窗口的旧版本提交被拒绝 | [双库集成测试](../../tests/integration/test_groups.py) |
| 双向交接 | 同一台 Windows 电脑上的独立服务、独立数据库和独立浏览器上下文。先传无附件版，再补原文，回传后保留两个版本 | [浏览器测试](../../scripts/check_group_browser.py) |
| 资料隔离 | 检查清单、ZIP 成员和请求。拒绝跨来源写入、携带凭据的课题请求和未声明字段。接手不改变主库核验数据 | [本机路由](../../backend/group_local.py) |
| 文件可靠性 | 同时导入同一个包只新增一套记录。注入第二篇写入失败后，第一篇和课题均未留下。损坏包、重复项、额外路径、改动后的 PDF 及不支持的版本均被拒绝 | [交接包校验](../../backend/group_package.py) |
| 大文件专项 | 用 16 页自制模拟 PDF，正文含页码和测试读数，图片采用未压缩灰度数据。Chrome 导出，Edge 两个隔离库分别测试带附件与后补原文。两次下载的 SHA-256 与原文件相同，第 16 页可定位 | 单文件 268,435,456 字节，附 PDF 时 ZIP 为 268,437,739 字节，仅清单时为 1,959 字节。三个临时服务共用的测试进程峰值约 1,114 MiB |
| 整包上限 | 使用两份不同的 16 页自制 PDF，大小分别为 268,435,456 和 268,432,085 字节。加上 3,371 字节的清单和 ZIP 结构，合计恰好 512 MiB。Chrome 导出后 Edge 导入，两个 PDF 的 SHA-256 均一致，第二份第 16 页原句可高亮 | 多出 1 字节时，导出返回 422，浏览器和服务端均拒绝预览，接收库未写入。常规回归使用[缩小整包上限的双附件测试](../../tests/integration/test_groups.py) |
| 断网演示 | 两个新目录，启动两端并双向交接，关闭后重新启动两端，进度与版本仍在。Edge 拦截外部网络，演示无外部请求 | [演示脚本](../submission/group-handover.md) |

本轮共通过 694 项 pytest 测试。Ruff 静态检查与格式检查通过。Chrome 和 Edge 各通过 19 个浏览器场景，其中组库各测 1440、390、320 像素宽度。用真实服务额外只读检查原有 7 个工作台，更新前后主库与已有批注文件哈希相同。AI 实测与回放另见[研读记录](reading.md)。

测试没有使用第二台物理电脑。不同系统、浏览器或文件管理器的差异仍需实机检查。整包上限包含清单和 ZIP 结构，两份恰好 256 MiB 的 PDF 不能同时随包提供。可先交接书目与摘录，再补入原文。满包测试两个服务共用的进程峰值约 1,113 MiB，未计浏览器内存。接收时请预留内存和磁盘空间。

## 分支整合依据

从 `feature/ai-analysis-disciplines` 的 `0ca4e57` 继续，新分支为 `feature/lab-library`。同步远端后逐项运行 `git merge-base --is-ancestor <提交> HEAD`，以下 11 个分支头均已包含在起点中。相对当时的 `main`（`0e790df`）已有 31 个提交。保留原分支和草稿变更供团队审查，无需再次逐个合入相同提交。

| 领域 | 功能分支与检查时的提交 |
| --- | --- |
| 文献导入和检索 | `literature-reproduction-demo 5d9ddd6`、`literature-online-search 7c99d5a`、`literature-chinese-sources c256d72` |
| 阅读与核验 | `experiment-review-report 178d630`、`reader-evidence 63d1c05` |
| 记录和绘图 | `experiment-photo-table cb54469`、`plot-multi-axis 031b86b` |
| AI | `ai-parameter-extraction bde1987`、`ai-compatible-providers 538b1fb`、`ai-precision cf0efee`、`ai-analysis-disciplines 0ca4e57` |

交付仍为草稿评审，未合并。审阅时可只比较 `0ca4e57...feature/lab-library`。课题记录位于独立文件，未改变公共数据表或公共 OpenAPI。下一步建议在组内两台真实电脑按[演示脚本](../submission/group-handover.md)验证交接，并选择一份有权共享的课题材料试用。
