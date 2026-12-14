# 可选 AI 解析与数据流

此扩展供本机工作台使用，从有文字层的 PDF 补充参数候选。导入、打开文献、预览原文和核验均可离线操作。仅点击 **发送所选页并解析** 时调用模型。默认页为阅读器当前页。

## 文字和密钥的去向

- 浏览器只与本机同源服务通信。发送前可查看目标域名、页码、字数和本机提取的原文。请确认自己有权向所选服务商分享这些内容，注意作者信息等也可能出现在正文中。
- 本机服务从当前文献读取选中范围，逐行去除首尾空白，跳过空行，保留页码和行号。模型收到固定提取指令及这些行。工作台不附加 PDF 文件、页图、其他页面、文件路径、数据库标识、实验记录或聊天历史。
- 密钥通过请求头提交，供本次调用使用。工作台不把它写入 URL、数据库、网页存储、导出或应用日志。点击发送、切换服务商或关闭表单都会清空密钥框。请使用可信浏览器和本机环境，避免分享包含请求头的调试记录。
- 固定 HTTPS 地址，不跟随重定向，不使用环境代理，不自动重试或转交其他服务商。服务商的留存规则和费用由用户所选服务决定。中止等待关闭的是浏览器请求，已发出的任务仍可能运行和计费。

| 服务商与文档 | HTTPS 接收地址 | 预填模型 |
| --- | --- | --- |
| [DeepSeek](https://api-docs.deepseek.com/) | `api.deepseek.com/chat/completions` | `deepseek-flash` |
| [通义千问（北京）](https://help.aliyun.com/zh/model-studio/qwen-api-via-openai-chat-completions/) | `dashscope.aliyuncs.com/compatible-mode/v1/chat/completions` | `qwen-plus` |
| [OpenAI](https://developers.openai.com/api/docs/models/gpt-5-mini) | `api.openai.com/v1/chat/completions` | `gpt-5-mini` |
| [Gemini](https://ai.google.dev/gemini-api/docs/openai) | `generativelanguage.googleapis.com/v1beta/openai/chat/completions` | `gemini-4-hydrogen` |

用户可以修改模型 ID。需要同一服务商、匹配地域和权限、支持非流式 Chat Completions 与 JSON 输出的模型。服务商型号和参数支持可能变化。代码以 [ai_client.py](../../backend/ai_client.py) 为准。

## 本机工作台内部接口

[原有接口](local-v1.md)、四类公共对象及数据库结构保持不变。以下路由仅供同源工作台使用，未加入公共 OpenAPI。写请求须有与工作台一致的 `Origin` 和 `application/json` 内容类型。仅在环回地址启动服务。

| 路由 | 输入 | 结果 |
| --- | --- | --- |
| `GET /_ai/config` | 无 | 服务商 ID、显示名、主机名、预填模型和数量限制 |
| `POST /_ai/parse` | 请求头 `Authorization` 使用 Bearer 方案。正文含 `paper_id, provider, model, start_page, end_page, consent`。仅接受明确为真的 `consent` | 文献与页码、候选 `items`、过滤数量 `discarded` 和截断提示 `limited`。仅预览 |
| `POST /_ai/save` | 不带密钥。正文含 `paper_id` 以及用户勾选的 `items`。每项传 `page, display_name, value_text, unit, quote` | `paper_id, added, skipped`。任一项证据无效时整批回滚 |

所选页码从 1 起算，含起止页，合计最多 48,000 个 Unicode 字符。每次最多预览和保存 60 项。每个服务进程同时只执行一次模型调用，忙时返回 409。模型请求超时设置为 90 秒，回复上限为 512 KiB。上游鉴权、额度、连接、截断或结构错误返回 502 与固定提示，不转发原始错误正文。

## 证据与人工核验

1. 模型仅返回页码、行号、名称、读数与单位。程序从本机找回原句，核对唯一完整行、完整数值及单位大小写。表格继承单位时须唯一定位数据行和对应单元格。名称须来自原句或对应的表头，否则使用本地类别名或“文献参数”。
2. 预览默认不勾选。保存时重新核对原文，按文献、页、引文、数值、单位去重，跳过已有记录。新增项沿用 `ParameterEvidence`，标记 `name=ai` 和 `pending_review`。重复提交不会覆盖已核验项。
3. 对照 PDF 原页，确认条件、单位、列名与数值含义后再核验。提取层可能错码，模型也可能漏读、误读或忽略上下文。程序只能检查片段是否得到文字支持。表头不清、跨页、同页重行、无文字层等情况需要人工复查。
4. 记录引用了已核验的 AI 参数时，导出的 JSON 使用 `ai_assisted_extraction_with_human_verification`，Markdown 标出对应参数。预览结果本身不会进入记录或导出。

[测试命令](../../README.md#验证代码)使用模拟响应检查四个服务商的请求与错误处理，并用本机浏览器验证选页、密钥清除、预览、核验、绘图和导出。真实服务可用性与账户计费需要用户自己的账号验证。
