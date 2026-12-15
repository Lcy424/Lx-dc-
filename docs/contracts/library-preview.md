# 联网检索与开放全文入库

文献库默认离线。打开“联网找论文”会带入本地搜索框的文字，按回车或点击“搜索”才联网。请先核对检索词，避免包含敏感信息。用户点击外部原文链接时，浏览器会另开来源页面。

## 检索范围

- 英文关键词和标题由本机服务并行查询 [PMC](https://pmc.ncbi.nlm.nih.gov/about/userguide/) 和 [Crossref](https://www.crossref.org/documentation/retrieve-metadata/rest-api/)。PMC 限定开放获取且有 PDF 的记录，Crossref 关键词检索限定期刊文章。每个来源最多取 6 条。按 DOI 合并时优先保留 PMC 结果，标题完全匹配的排在前面。
- 中文及中英混合词先向 Crossref 查题录，再用返回的 DOI 到 PMC 匹配。这样能避免 PMC 忽略中文后返回不相关的结果。检索范围受来源收录和返回条数限制。没有命中时可试英文标题或 DOI。
- DOI 接受裸编号、`doi:` 前缀和 DOI 链接。只保留 DOI 相同的记录。PMC 编号只查询 PMC，可返回仅有原文链接的题录。
- 单个来源不可用时显示可用结果和提示。编辑检索词或关窗会停止等待，已经发出的服务端请求可能仍在运行。若提示忙，请稍后再查。

## 本机请求

两个操作仅供同源工作台使用。请求必须带匹配的 Origin，格式为 JSON，不接受 Authorization、附加字段、任意下载地址或客户端提供的书目信息。响应标记为 `no-store`。不改动[公共接口与数据结构](local-v1.md)。

| 操作 | 请求体 | 返回内容 |
| --- | --- | --- |
| `POST /_library/search` | `{"query":"PMC7055291"}`，去掉首尾空白后为 1 至 240 字符 | `results` 和 `notice`，检索本身不写库 |
| `POST /_library/import` | `{"pmcid":"PMC7055291"}`，仅接受 PMC 编号 | `paper`、`already_present`、`pmcid`、`version`、`license` |

每条检索结果提供标题、作者摘要、年份、期刊、DOI、PMC 编号、来源、原文链接和 `can_download`。只有来源标注可用的 PMC 记录显示下载按钮。实际能否入库还取决于下载时的开放状态、文件校验和解析结果。版本与许可随下载响应返回，未给文献表新增字段。请在原文页面核对许可和版本。

## 下载与保存

1. 本机服务只访问固定的 HTTPS 主机。题录来自 `eutils.ncbi.nlm.nih.gov` 和 `api.crossref.org`。文件只取自 [PMC 开放数据](https://pmc.ncbi.nlm.nih.gov/tools/pmcaws/) 的 `pmc-oa-opendata.s3.amazonaws.com`。不跟随跳转，不转发浏览器凭据、AI 密钥或用户文献。
2. 选取该编号的最新版本，确认版本、开放标记和 PDF 对象名。来源标记已撤稿、缺少可核对的 PDF 或文件不完整时停止入库。核对 PDF 文件头和来源提供的 MD5 以检查传输完整性。未绕过订阅或登录限制。
3. 沿用本地 PDF 解析限制。最多 12 MiB、100 页，须未加密且有可提取文字。书目补充失败时不猜测出版年份。原文件、原文页和待核验参数一起写入。相同 PDF 再次导入会返回原记录，保留核验、实验和图表。不同字节的文件可能生成不同记录。
4. 下载中关窗不取消已经提交的入库任务，工作台保留当前阅读位置。网络失败不影响本地查询、上传与核验。请在下载完成前保持本机服务运行。

单个服务进程同时最多处理一个搜索和一个下载。每个来源串行访问，按 [NCBI](https://www.ncbi.nlm.nih.gov/sites/books/NBK25499/) 和 [Crossref](https://www.crossref.org/documentation/retrieve-metadata/rest-api/access-and-authentication/) 的访问指引控制频率。单次书目请求上限 1 MiB，连接和读取超时设置为 12 秒，PDF 请求为 40 秒。一次入库包含多次请求。遇到限流或失败不自动重试。

## 验证

[单元测试](../../tests/unit/test_catalog.py) 检查来源匹配、异常元数据、下载限制和校验。[集成测试](../../tests/integration/test_online.py) 检查同源限制、并发导入和重复入库。[浏览器检查](../../scripts/check_library_browser.py) 用临时数据库和模拟来源覆盖桌面与手机视口。可按 [README](../../README.md#联网找论文) 手工复测公开来源。请在独立的 `PAPER2LAB_DB` 中操作，勿提交测试论文、数据库或日志。
