# 研迹 0.4.3 文库与阅读界面验收

2026 年 12 月 18 日，反重力在隔离目录使用示例论文、合成题录和模拟研读响应运行 Edge 浏览器检查。桌面阅读通过 `window.__paperPane` 指定容器。未使用个人文库、外部解析服务或真实密钥。

## 界面变化

- 文库突出搜索、题名和选中行，减轻筛选数字、表格边框和次要按钮的视觉权重。
- 桌面阅读默认收起左栏。题名和导航共用一行。点 PDF 工具栏右端按钮可单独收起或恢复核验区。建档仍保留表单。
- AI 研读列表保留编辑与核验。打开「更多」可恢复 AI 解读、剔除条目或加入课题。加入课题仍需确认。

## 检查记录

| 脚本 | 覆盖范围 | 结果 |
| --- | --- | --- |
| `scripts.check_catalog_browser` | 文库交互，另以 1366 × 820 对照改版前后截图 | 通过 |
| `scripts.check_tabs_browser` | 1440 × 900 与 720 × 820，长题名、侧栏、页码、跨标签入口、建档草稿 | 通过 |
| `scripts.check_ai_reading_browser` | 1440 × 900 的主流程、十条研读稿滚动与入组、编辑冲突保稿、本机重试、后台完成后重开，以及 390 × 844 的主流程 | 6 个场景通过 |

首轮截图显示，收起核验区后 PDF 工具栏与顶栏之间出现空白，窄窗下还会遮挡核验区页签。定位到桌面阅读布局继承了工具栏的顶部偏移。在 `frontend/reading-layout.css` 中复位偏移，保留建档页原有布局。对阅读页定向复核，工具栏距顶栏实测为 0 像素，窄窗下页签可见。复核时首次在沙箱内启动 Edge 失败，切换到本机 Edge 后执行成功。未重复运行研读业务场景。

## 复核命令

在配有 Edge、Playwright 和项目依赖的开发环境运行。

```powershell
python -m scripts.check_catalog_browser --channel msedge
python -m scripts.check_tabs_browser --channel msedge --screenshots tmp/reader-043
python -m scripts.check_ai_reading_browser --channel msedge --screenshots tmp/ai-reading-043
```

反重力还离线核对了安装程序和便携包的 SHA-256，便携包中 3,035 个文件与构建目录清单一致。未进行 Windows 原生窗口全流程回归、后端全量测试或真实模型质量评估。
