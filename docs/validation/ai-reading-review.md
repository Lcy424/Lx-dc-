# Windows 0.4.2 研读稿核验记录

**使用范围**　工作台的理工科和人文社科研读。此功能沿用后台任务，依赖 [PR #25](https://github.com/Lcy424/Lx-dc-/pull/25)。本机查线索、数据提取、预实验和绘图仍走各自的确认流程。

## 在工作台复核

1. 打开有文字层的论文，选择 **AI 解析 → 文献研读**。核对服务商和页码后再发送。若配置的模型会收费，可用下面的模拟测试代替。
2. 解析完成后看右侧 **AI 研读**，点条目页码对照左侧高亮的 PDF 原句。展开 **原文** 可查看行号和上下文。必要时打开顶部 **AI 结果** 查看原预览并导出使用记录。
3. 点击 **编辑**，改写解读并保存。点 **核验通过** 后应显示绿色和文字状态。再次改写时条目回到待核验。原文与页码应保持不变。
4. 选择 **加入课题**，核对带入的解读和原文。取消表单时不应生成课题摘录。若选择保存，后续在本机修改研读稿也不会自动更新已有摘录。

## 验收依据

本轮使用临时文库、合成 PDF 和模拟服务返回的研读结果，未提交个人论文或使用个人密钥。检查重点是软件如何处理研读结果，不能据此估计真实模型的解读准确率。

| 操作 | 核对结果 | 复核入口 |
| --- | --- | --- |
| 关闭弹窗或离开论文 | 后台任务完成后写入原论文。切换论文互不串稿，重建服务后仍可读回 | [本机接口用例](../../tests/integration/test_reading_review.py) |
| 单位有误、引文需要邻行佐证 | 不自动采纳有疑问的摘要。研究者先对照原文补写，再核验 | [原文与量值保护](../../backend/reading.py) |
| 同篇重复研读、旧窗口提交 | 保留人工改稿和核验决定。旧版本写入返回 409，刷新可保留手稿并对照最新文字 | [草稿与版本检查](../../backend/reading_drafts.py) |
| 模拟写入失败 | 旧稿完整，短期预览仍可读。仅重试本地保存，模拟模型调用次数不增加 | [故障用例](../../tests/integration/test_reading_review.py) |
| 两页共 10 条研读 | 第 9 条修改后可核验，列表未滚回首条。点击页码跳到第 2 页对应原句。新建课题后带入修改稿和引文，仍需手动确认 | [浏览器用例](../../scripts/check_ai_reading_browser.py) |
| 退出并重开桌面程序 | 在独立 Windows 桌面导入合成 PDF，给该临时文库预置一条研读稿。真实 WebView2 保存改稿、核验、撤销、再次核验后修改。正常关闭并重启后，原论文自动打开，右栏保留最后改稿和待核验状态 | [阅读位置](../../desktop/windows/LocalService.cs) |

后端完整回归 881 项通过。Edge 通过 6 个研读场景、11 个进度恢复场景。课题库与学科研读流程各覆盖 1440、390 和 320 像素三种窗口宽度。首次桌面重启检查跳过了浏览器返回的首个页面，超时后改为按论文编号和阅读器内容识别窗口。第二次检查无需手动选择论文或切换标签。

**第三方模型确认**。旧脚本把配置窗口已隐藏当作关闭完成，偶尔会在清理旧授权前就勾选域名。一次窄屏记录显示，勾选后 1.5 毫秒才触发关闭事件，随即清空确认并禁用发送。脚本现等待实际的 `close` 事件，再模拟用户确认。工作台仍会在关闭配置时清理旧授权。

**桌面交付**。核对了本轮 Windows x64 安装程序与免安装压缩包的版本和 SHA-256。免安装版与构建清单的 3,034 个文件均匹配。安装后的文件清单仅多出两个卸载文件。首次启动前核对了文库备份与原件，未发现变化。上述结果针对本轮候选包，不代表 GitHub 已发布该版本。

### 复现命令

在 Windows 仓库根目录使用已安装的 Edge。下面的浏览器用例会启动临时服务，并自行准备合成论文及模拟模型。

```powershell
uv sync --frozen --group browser --python 3.12
uv run --frozen --group browser python -m pytest -q tests
uv run --frozen --group browser python -m scripts.check_ai_reading_browser --channel msedge
uv run --frozen --group browser python -m scripts.check_ai_resume_browser --channel msedge
uv run --frozen --group browser python -m scripts.check_ai_browser --channel msedge
uv run --frozen --group browser python -m scripts.check_group_browser --channel msedge
uv run --frozen --group browser python -m scripts.check_workflow_browser --channel msedge
```

## 数据与版本边界

- 研读稿保存在本机文库旁的 `.readings` 目录。它与解析窗口的短期预览分开管理。旧版内存预览无法自动迁移。手稿正在输入时，关闭整个标签前需点保存。
- 同页不同起止行会生成不同条目。核验结论由研究者给出，软件只检查出处与部分量值。相同电脑账户下能访问文库目录的人也能看到这些文件。
- 旧版程序无法显示新侧栏。回退前先完整备份文库，保留 `.readings` 文件夹。无需变更 SQLite 架构。详细字段见[本机研读稿](../contracts/ai-preview.md#本机研读稿)。
