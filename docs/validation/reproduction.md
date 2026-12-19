# 从论文条件到单次实验报告的验收记录

2026 年 12 月 17 日，H、I、K 三项通过 Windows 源码版验收。[PR #21](https://github.com/Lcy424/Lx-dc-/pull/21) 将组员的两笔提交合入主线。合并提交 [ed9a9ca](https://github.com/Lcy424/Lx-dc-/commit/ed9a9ca8ce3d65a223d3058ab5afab48e453d323) 与验收提交 [23ea2ca](https://github.com/Lcy424/Lx-dc-/commit/23ea2cad2e45968cfac829a9e960df467fed43c4) 的文件树相同。已发布的 0.3.0 安装版和免安装版均未更新。

## 模拟论文实跑结果

用内置模拟论文 *Light response of a model sensor*、临时数据库和两组模拟读数，完成核验、建档、绘图和报告导出。

| 步骤 | 在 Edge 中操作 | 接口与计算核对 |
|---|---|---|
| H 条件差异分析 | 显示 23 °C 和 25 °C 两处读数。点击第一条证据回到第 1 页，核验 23 °C | 第 1 页为设定值，第 2 页为图注。两个出处保留各自的页码和语义 |
| I 复现方案 | 计划值填写 296.15 K，提示与 23 °C 等价。带入 Figure 1 和唯一已核验参数后建档 | 复制设计保留计划值。实测值单独填写，记录之间互不继承 |
| K 单次实验报告 | 导入模拟 CSV、绘图、选取参照与观测序列、更新报告、保存结论、下载 Word 和 PDF。刷新重开后结论仍在 | 两个共同 X 的误差绝对值均为 1 mV，平均偏差 0 mV，MAE 与 RMSE 均为 1 mV。重复 X 或没有共同 X 时拒绝计算 |

两份导出文件均实际生成。自动检查解析了 Word 内部 XML、嵌入曲线和结论，并用 PDFium 打开 PDF 核对图像。默认不导出实验备注。旧预览对应的资料发生变化时，导出被拒绝，须重新核对预览。

## 执行与复查

首轮自动测试在独立源码副本中运行，860 项通过。Edge 启动后在加载页面前退出。随后在 Windows 宿主上对同一副本重跑相同脚本。AI 编程助手参与复核完整日志、逐项结果和测试断言，三项功能均通过本轮检查。

如需用 DeepSeek 辅助复查，可按[开发复核提示词](../submission/prompts.md)整理脱敏日志。复查意见应与下表的原始执行结果分开记录。

| 检查 | 结果 |
|---|---|
| Python 3.12 自动测试 | 860 项通过，无失败或跳过。其中 [25 项复现测试](../../tests/integration/test_reproduction.py) 已计入总数 |
| [复现流程](../../scripts/check_reproduction_browser.py) 与 [跨学科流程](../../scripts/check_workflow_browser.py) | Edge 全部通过，每组分别运行 1440 × 900、390 × 844 和 320 × 760 三种尺寸 |
| Ruff | 代码检查通过，107 个文件格式符合要求 |

模型请求由本地模拟服务响应，覆盖发送授权、修改页码后重新确认、证据引用和人工采纳。真实模型提取质量、真实实验判据、桌面 WebView2 和 Office 打印版式仍需单独验证。

按[交接步骤](../submission/reproduction-handoff.md)可以复跑。草稿保存和误差计算规则见[功能说明](../contracts/reproduction.md)。
