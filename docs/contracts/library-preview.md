# 联网检索与开放全文入库

本地文献筛选离线。「联网找论文」会带入筛选词，只有提交搜索才把检索词或编号交给所选来源。外部原文链接由用户主动打开。浏览器不向检索服务转发本地文献、AI 密钥或登录信息。

## 来源选择

| 选项 | 检索内容 | 下载条件 |
| --- | --- | --- |
| 综合 `all` | 英文标题和关键词查 PMC 与 Crossref。中文检索同时查询 OpenAlex 中文开放文献和 Crossref，只用后者返回的 DOI 关联 PMC。DOI 在三个来源精确查询，PMC 编号只查 PMC | 按 DOI 合并，优先可下载记录。可用来源有结果时显示部分失败提示 |
| 中文开放 `zh` | [OpenAlex](https://developers.openalex.org/) 的中文开放记录，关键词检索要求有 PDF 地址。也可输入 DOI | 仅对已支持的期刊地址显示下载按钮。语言由来源标注，明确标为英文的中文题名予以排除 |
| OpenAlex `openalex` | 跨语言检索，接受题名、关键词、DOI 或 W 编号，最多 18 条 | 下载时重新按 W 编号读取记录，检查撤稿、开放状态与文件地址 |
| DOAJ `doaj` | [开放获取期刊目录](https://doaj.org/docs/api/)的题名或 DOI，最多 10 条 | 打开 DOAJ 题录，按期刊提供的入口查阅全文 |
| arXiv `arxiv` | [预印本](https://info.arxiv.org/help/api/user-manual.html)的英文题名或新式编号，如 `1706.03762`，最多 8 条 | 按 Atom 返回的版本重新核对编号和官方 PDF 链接。无版本编号会解析到具体版本 |
| PMC `pmc` | [PMC](https://pmc.ncbi.nlm.nih.gov/about/userguide/) 的英文题名、关键词、DOI 或 PMC 编号，最多 6 条 | [开放数据](https://pmc.ncbi.nlm.nih.gov/tools/pmcaws/)提供可校验的 PDF |
| Crossref `crossref` | [Crossref](https://www.crossref.org/documentation/retrieve-metadata/rest-api/) 的期刊题录或 DOI，最多 6 条 | 打开 DOI 页面，按原文页面说明获取 |

找到题录不保证有可下载的 PDF。请核对原文的许可和版本。工作台不使用学校账号，不绕过订阅、验证码或登录。各来源的匿名访问额度和收录范围有限。用户可自行导入有权使用的本地 PDF。

## 本机请求

这两个路径仅供同源工作台使用。提交 JSON，需匹配的 Origin，不接受 Authorization、未知字段、下载地址或客户端提供的书目信息。响应标记为 `no-store`。沿用[公共接口与数据结构](local-v1.md)。

| 操作 | 请求体 | 返回内容 |
| --- | --- | --- |
| `POST /_library/search` | `{"query":"钙钛矿 发光","source":"zh"}`，去掉首尾空白后为 1 至 240 字符，省略来源默认 `all` | `results` 和 `notice`，检索不写库 |
| `POST /_library/import` | 三选一，例为 `{"pmcid":"PMC7055291"}`、`{"openalex_id":"W4415490136"}` 或 `{"arxiv_id":"1706.03762v7"}` | `paper`、`already_present`、对应编号、`version`、`license` |

结果提供标题、作者摘要、年份、期刊、DOI、来源编号、原文链接和 `can_download`。编号与许可随响应返回，文献表未增加字段。来源未列出许可或版本时保留空值。

## 下载与保存

1. 仅访问固定 HTTPS 主机。PMC 和 Crossref 的题录来自 `eutils.ncbi.nlm.nih.gov`、`api.crossref.org`。PMC 从 `pmc-oa-opendata.s3.amazonaws.com` 读取最新开放版本，按状态、对象名和来源提供的 MD5 验证传输完整性。arXiv 只从 `export.arxiv.org` 和 `arxiv.org` 读取官方记录和文件。
2. OpenAlex 的期刊链接由本机拆分并按允许的主机、路径和参数重新构造。支持《发光学报》《遥感学报》、高教社期刊平台、上海有机所期刊以及部分采用 OJS 的期刊。具体范围见 [publisher_file](../../backend/openalex.py) 和[主机清单](../../backend/online_http.py)。只允许高教社期刊站向指定文件站的一次 PDF 跳转，仅取固定格式的文件名，丢弃查询参数。其他跳转均拒绝。
3. 联网下载单文件最多 12 MiB（本地上传为 256 MiB），最多 100 页，未加密且有可提取文字。新增下载来源还会在写入前比对首页题名或 DOI，无法确认时停止。原文件、原文页和待核验参数一起写入。同一文件重复导入沿用原记录，保留核验、实验和图表。不同字节的文件可能生成不同记录。
4. 编辑检索词或关窗会停止等待，已经发出的服务端请求可能仍在运行。下载中关窗后继续入库，工作台保留当前位置。请保持本机服务运行。

单个服务进程同时最多处理一个搜索和一个下载。按来源串行限速，参考 [NCBI](https://www.ncbi.nlm.nih.gov/sites/books/NBK25499/)、[Crossref](https://www.crossref.org/documentation/retrieve-metadata/rest-api/access-and-authentication/) 和 [arXiv](https://info.arxiv.org/help/api/tou.html) 的访问指引。单次题录请求上限 1 MiB、12 秒。PDF 网络连接和读取停顿超时为 40 秒，文件传输另设 180 秒总时限。在读取数据块前后检查总时长。遇到限流或失败不自动重试。

## 验证

[基础来源](../../tests/unit/test_catalog.py)和[扩展来源](../../tests/unit/test_sources.py)覆盖标识匹配、异常元数据、固定下载路径和传输时限。[集成测试](../../tests/integration/test_online.py)验证同源限制、文件身份、并发和重复入库。[浏览器检查](../../scripts/check_library_browser.py)在临时库模拟来源切换和下载。按 [README](../../README.md#联网找论文) 实测时可指定独立 `PAPER2LAB_DB`，勿提交论文、数据库或日志。
