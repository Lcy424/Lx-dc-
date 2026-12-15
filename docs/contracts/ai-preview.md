# 可选 AI 解析与数据流

此扩展供本机工作台使用，从有文字层的 PDF 补充参数候选。导入、打开文献、预览原文和核验均可离线操作。仅点击 **发送所选页并解析** 时调用模型。默认页为阅读器当前页。

## 文字和密钥的去向

- 浏览器只与本机同源服务通信。发送前可查看目标域名、页码、字数和本机提取的原文。请确认自己有权向所选服务商分享这些内容，注意作者信息等也可能出现在正文中。
- 本机服务从当前文献读取选中范围，逐行去除首尾空白，跳过空行，保留页码和行号。模型收到固定提取指令、这些行及可选的整理后要求。工作台不附加 PDF 文件、页图、其他页面、文件路径、数据库标识、实验记录或聊天历史。
- 密钥通过请求头提交，供本次调用使用。工作台不把它写入 URL、数据库、网页存储、导出或应用日志。点击发送、切换服务商或关闭表单都会清空密钥框。请使用可信浏览器和本机环境，避免分享包含请求头的调试记录。
- 官方服务使用固定 HTTPS 地址。第三方服务须明确确认域名。工作台不跟随重定向，不使用环境代理，不自动重试或转交其他服务商。服务商的留存规则和费用由用户所选服务决定。中止等待关闭的是浏览器请求，已发出的任务仍可能运行和计费。

| 服务商与文档 | HTTPS 接收地址 | 预填模型 |
| --- | --- | --- |
| [DeepSeek](https://api-docs.deepseek.com/) | `api.deepseek.com/chat/completions` | `deepseek-flash` |
| [通义千问（北京）](https://help.aliyun.com/zh/model-studio/qwen-api-via-openai-chat-completions/) | `dashscope.aliyuncs.com/compatible-mode/v1/chat/completions` | `qwen-plus` |
| [OpenAI](https://developers.openai.com/api/docs/models/gpt-5-mini) | `api.openai.com/v1/chat/completions` | `gpt-5-mini` |
| [Gemini](https://ai.google.dev/gemini-api/docs/openai) | `generativelanguage.googleapis.com/v1beta/openai/chat/completions` | `gemini-4-hydrogen` |

用户可以修改模型 ID。需要同一服务商、匹配地域和权限、支持非流式 Chat Completions 与 JSON 输出的模型。服务商型号和参数支持可能变化。代码以 [ai_client.py](../../backend/ai_client.py) 为准。

## 第三方兼容服务

选择 **第三方（OpenAI 兼容）**，输入服务地址和该服务商的模型 ID。核对显示的域名、请求路径及页码后再勾选确认。密钥和选中文字都会送给该第三方。使用它签发的密钥，避免把其他平台密钥交给中转服务。切换服务商或编辑地址会清空密钥、预览结果和确认状态。每次请求都要重新确认。

| 输入形式 | 实际请求路径 |
| --- | --- |
| 仅 HTTPS 域名 | `/v1/chat/completions` |
| [OpenRouter](https://openrouter.ai/docs/api/reference/overview) 的 `https://openrouter.ai/api/v1` | `/api/v1/chat/completions` |
| [硅基流动](https://docs.siliconflow.cn/cn/api-reference/chat-completions/chat-completions) 的 `https://api.siliconflow.cn/v1` | `/v1/chat/completions` |
| 其他基础路径或完整接口地址 | 已以 `/chat/completions` 结尾时原样使用，否则在路径后追加该后缀 |

仅支持 HTTPS 域名与 443 端口。不能包含账号、IP 字面量、转义符、查询、片段或相对路径。只在提交时解析域名，校验全部地址后固定连接到一次解析得到的地址，并按原域名验证 TLS 证书。自定义接口限公网。部分网络软件使用[虚拟 DNS 地址](https://wiki.metacubex.one/en/config/dns/)，只有上表两组预置域名和完整路径允许解析到 `198.18.0.0/15`。其他路径和内网地址仍会被拒绝。地址规则见 [ai_gateway.py](../../backend/ai_gateway.py)。

第三方请求采用 Bearer 鉴权，发送 `model`、`messages` 和 `max_tokens`，不要求服务商实现 `response_format`。必须返回 `finish_reason=stop` 和可解析为 JSON 对象的消息正文，可带单个 JSON 代码块。原生 Responses、Messages 和流式接口不在此模式内。没有支持的证据时不保存候选。

## 提取要求与用量

固定的[系统提示词](../../backend/ai_client.py)约束取证和输出格式，要求保留正负号、小数精度、范围、误差和原单位。选页文字和人工要求作为数据另行发送。模型可能漏读、错读或未遵循偏好，核验仍以原文为准。

[本地整理](../../backend/ai_guide.py)不消耗模型额度。例如“帮我把制备那段的浓度、转速和时间捋一下，试剂纯度就别算啦”会列出范围“制备”、重点“浓度、转速、时间”和排除项“试剂纯度”。还支持“仅提取”和“对比”。整理按词句规则执行，复杂指代或专业词可能需要用户改写。请求中的页码不会扩大实际选页，提取和排除同一项目会阻止提交。预览与发送共用同一套规则，服务端在发送前重新整理，只将分组结果放入模型输入的 `preferences`。留空时省略该字段。

成功预览后可导出一次调用的 TXT 记录，含本地开始时间、耗时、接收域名、请求模型、文献编号、页码、是否使用人工要求及候选统计。仅采信服务商顶层 `usage` 内可用的非负整数计数，缺项显示“未提供”。工作台不推算费用，记录中不含密钥、原文、人工提示词或模型回复。修改要求或选页、关闭弹窗会清除预览，请提前下载。失败的请求也可能计费，以服务商账单为准。

## 本机工作台内部接口

[原有接口](local-v1.md)、四类公共对象及数据库结构保持不变。以下路由仅供同源工作台使用，未加入公共 OpenAPI。写请求须有与工作台一致的 `Origin` 和 `application/json` 内容类型。仅在环回地址启动服务。

| 路由 | 输入 | 结果 |
| --- | --- | --- |
| `GET /_ai/config` | 无 | 服务商 ID、显示名、主机名、预填模型、第三方地址建议 `gateways` 和数量限制 |
| `POST /_ai/guide` | 只传 `instruction`，最多 600 字符。不接收密钥或论文 | 本地按规则整理的 `sections`（每组含 `label` 和 `items`）、`warnings` 和 `blocked`。不调用模型 |
| `POST /_ai/parse` | 请求头 `Authorization` 使用 Bearer 方案。正文含 `paper_id, provider, model, start_page, end_page, consent`，可选 `instruction`。仅接受明确为真的 `consent`。仅当 `provider=custom` 时，另须提交 `base_url` 及与其域名一致的 `trusted_host`（小写，不带端口） | 文献与页码、候选 `items`、过滤数量 `discarded` 和截断提示 `limited`。可选 `usage` 仅含 `prompt_tokens`、`completion_tokens`、`total_tokens` 中已提供的计数。仅预览 |
| `POST /_ai/save` | 不带密钥。正文含 `paper_id` 以及用户勾选的 `items`。每项传 `page, display_name, value_text, unit, quote` | `paper_id, added, skipped`。任一项证据无效时整批回滚 |

所选页码从 1 起算，含起止页，合计最多 48,000 个 Unicode 字符。每次最多预览和保存 60 项。每个服务进程同时只执行一次模型调用，忙时返回 409。模型请求超时设置为 90 秒，回复上限为 512 KiB。上游鉴权、额度、连接、截断或结构错误返回 502 与固定提示，不转发原始错误正文。

## 证据与人工核验

若模型把“约 3”或“1.6 mg mL-1”整体放入数值栏，本机仅在同一行找到对应原文时尝试分离修饰语或单位。完整引文保留“约”等限定词，数值与单位仍须通过原文检查。不会拼接不同行的数字或自行补全单位。

1. 模型仅返回页码、行号、名称、读数与单位。程序从本机找回原句，核对唯一完整行、完整数值及单位大小写。表格继承单位时须唯一定位数据行和对应单元格。名称须来自原句或对应的表头，否则使用本地类别名或“文献参数”。
2. 预览默认不勾选。保存时重新核对原文，按文献、页、引文、数值、单位去重，跳过已有记录。新增项沿用 `ParameterEvidence`，标记 `name=ai` 和 `pending_review`。重复提交不会覆盖已核验项。
3. 对照 PDF 原页，确认条件、单位、列名与数值含义后再核验。提取层可能错码，模型也可能漏读、误读或忽略上下文。程序只能检查片段是否得到文字支持。表头不清、跨页、同页重行、无文字层等情况需要人工复查。
4. 记录引用了已核验的 AI 参数时，导出的 JSON 使用 `ai_assisted_extraction_with_human_verification`，Markdown 标出对应参数。预览结果本身不会进入记录或导出。

[测试命令](../../README.md#验证代码)使用模拟响应检查四个官方服务和第三方接口的请求与错误处理，并用本机浏览器验证选页、地址确认、密钥清除、预览、核验、绘图和导出。真实服务可用性与账户计费需要用户自己的账号验证。
