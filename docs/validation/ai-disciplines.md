# 跨学科论文读数实测

2026 年 12 月 15 日，通过第三方兼容接口请求通义千问，模型 ID 为 `qwen3.6-flash`。20 篇通用提取选段中，**65/84（77.4%）** 直接满足页、行、数值字符串、单位四项一致。用本次提交的本地校验器回放相同回复后，**80/84（95.2%）** 可进入待核验预览。工作台按 80% 目标通过。直接使用模型原始字段仍有风险。

事先标注的检查点只覆盖选定读数。每篇取一个短片段，19 篇有目标读数，另 1 篇仅引述前人的数据。不能据此推算整篇论文的召回率、精确率或其他服务商的表现。共收到 102 条模型提议，最终保留 85 个候选。其中 5 个在检查点之外，例如唐诗论文中的人数。未把额外候选算作命中，也未将它们全部判为错误。没有以本机小模型结果补分。

## 同样本对照

10 篇同时用旧版和新版系统指令请求过。两组都用最终程序复核。旧版直接命中 24/38，复核后保留 27/38。新版直接命中 29/38，复核后保留 35/38。新旧差别主要来自中文折射率范围与唐诗统计。每段每版只请求一次，部分样本用于改进提示词及校验，未做独立盲测。

通用提取、预实验报告、论文绘图的系统指令由 [AI 客户端](../../backend/ai_client.py) 生成。首轮三个版本的 SHA-256 前 12 位依次为 `ec584c0f3353`、`f4e456e1f249`、`41697a10ff21`。旧版来自 `cf0efee`，摘要为 `8553eedd30de`。首轮 33 次请求全部成功，含 1 次整页摸底、10 次旧版、20 次新版及两种用途各 1 次。服务端返回输入 23,828、输出 121,028，合计 144,856 个 token。整页摸底、用途专项均未并入通用提取分数。

## 逐篇结果

页码按 PDF 文件顺序，行号按工作台提取后保留空行计数。水彩对照一行列的是误收数量，排除在命中统计外。其余行仅列命中数。

| 论文原件 | 页 / 行 | 预设值数 | API 原样 | 工作台复核 |
| --- | ---: | ---: | ---: | ---: |
| [大气激光雷达](https://amt.copernicus.org/articles/12/147/2019/amt-12-147-2019.pdf#page=3) | 3 / 38–42 | 5 | 5 | 5 |
| [历史丝织品与染料](https://www.mdpi.com/2673-7248/6/2/64/pdf#page=6) | 6 / 11–14 | 3 | 3 | 3 |
| [土壤科学](https://soil.copernicus.org/articles/9/365/2023/soil-9-365-2023.pdf#page=3) | 3 / 58–60 | 4 | 4 | 4 |
| [高山冰川测量](https://tc.copernicus.org/articles/11/469/2017/tc-11-469-2017.pdf#page=3) | 3 / 50–54 | 3 | 1 | 2 |
| [中世纪手稿光谱](https://www.mdpi.com/2075-163X/11/7/771/pdf#page=3) | 3 / 47–50 | 6 | 4 | 6 |
| [水彩颜料文献回顾](https://www.mdpi.com/2571-9408/8/8/304/pdf#page=3) | 3 / 10–13 | — | 2 | 0 |
| [恒星视差](https://arxiv.org/pdf/astro-ph/0409582#page=7) | 7 / 20–22 | 5 | 4 | 4 |
| [冷原子重力测量](https://arxiv.org/pdf/1803.11492#page=2) | 2 / 57–60 | 2 | 2 | 2 |
| [教堂声学](https://www.mdpi.com/2624-599x/6/4/51/pdf#page=20) | 20 / 8–13 | 3 | 3 | 3 |
| [冰壶运动力学](https://arxiv.org/pdf/2203.00347#page=2) | 2 / 6–10 | 7 | 5 | 6 |
| [制琴木材](https://arxiv.org/pdf/1902.10977#page=6) | 6 / 11–13 | 8 | 6 | 8 |
| [机器人展开织物](https://arxiv.org/pdf/2508.16749#page=12) | 12 / 3–7 | 4 | 4 | 4 |
| [乌克兰语韵律](https://www.isca-archive.org/speechprosody_2024/lukaszewicz24_speechprosody.pdf#page=3) | 3 / 20–24 | 6 | 5 | 6 |
| [歌唱声学](https://www.isca-archive.org/interspeech_2025/vurma25_interspeech.pdf#page=3) | 3 / 36–40 | 4 | 3 | 4 |
| [德语语速](https://www.isca-archive.org/isaph_2024/greisbach24_isaph.pdf#page=3) | 3 / 22–26 | 3 | 3 | 3 |
| [海洋化学](https://essd.copernicus.org/articles/16/743/2024/essd-16-743-2024.pdf#page=6) | 6 / 13–18 | 5 | 5 | 5 |
| [雪粒成像仪器](https://amt.copernicus.org/articles/18/2261/2025/amt-18-2261-2025.pdf#page=5) | 5 / 10–13 | 3 | 3 | 3 |
| [唐诗计算分析](https://aclanthology.org/2026.aacl-long.64.pdf#page=7) | 7 / 21–24 | 3 | 0 | 3 |
| [隐私行为经济学](https://www.mdpi.com/2073-4336/10/3/28/pdf#page=8) | 8 / 51–54 | 4 | 0 | 4 |
| [中文颜料太赫兹光谱](https://www.researching.cn/ArticlePdf/m00002/2025/62/7/0730003.pdf#page=5) | 5 / 3–9 | 6 | 5 | 5 |
| 合计（不含负对照） | | 84 | 65 | 80 |

### 仍有 4 项需要人工回查

- [高山冰川测量](https://tc.copernicus.org/articles/11/469/2017/tc-11-469-2017.pdf#page=3)第 3 页第 53 行的 `3.5 m` 被模型与带省略号的列表拼成一项。程序拒绝把省略部分当连续测量。
- [恒星视差](https://arxiv.org/pdf/astro-ph/0409582#page=7)第 7 页第 22 行的 `2 hours` 未返回。
- [冰壶运动力学](https://arxiv.org/pdf/2203.00347#page=2)第 2 页第 9 行的 `2–5 rad/s` 被指向第 10 行，未自动改行。
- [中文颜料太赫兹光谱](https://www.researching.cn/ArticlePdf/m00002/2025/62/7/0730003.pdf#page=5)第 5 页第 4 行开头的 `1.5~1.7` 未返回。选段首句缺少完整上文，漏读原因仍不确定。

### 数字正确也可能归属错误

[水彩颜料文献回顾](https://www.mdpi.com/2571-9408/8/8/304/pdf#page=3)的两个区间来自他人工作。新版模型返回两个，本地依据显式引用和报告动词拦截两个。另用[双面光伏](https://www.mdpi.com/1996-1073/17/21/5456/pdf#page=2)与[织物蒸发](https://www.mdpi.com/2073-4360/16/16/2335/pdf#page=22)各一个他人结果做本地反例，均被排除。这两项没有请求模型。该规则不能识别所有引用方式，需继续人工核验。

## 两种用途

- **早期读数草稿，已由操作表替代**。使用[历史丝织品与染料](https://www.mdpi.com/2673-7248/6/2/64/pdf#page=6)第 6 页第 11–14 行，3/3 命中。将真实响应在隔离工作台回放，Word 草稿保留原文及页码，计划、实测和结论为空。已剔除项不会重新加入。
- **论文绘图**使用[风能与电气测量](https://www.mdpi.com/1996-1073/16/7/3015/pdf#page=12)第 12 页表 3 第 2–8 行，人工要求为“只提取风速和电流”。10/10 命中，同组同行得到 5 对坐标。用完整 PDF 回放，Chrome、Edge 均可对照行号、交换轴和导出带待核验标记的 SVG。预览不回写实验记录。
- 以上 API 请求选用原页中的指定行段，浏览器下载与展示验证重用这些响应，并未对整页重新收费。没有确认用户实验条件，也没有从曲线估点。

## 预实验报告改为操作表

新指令摘要为 `420cbdb418da`。另取一篇中文材料论文第 2 页制备段 20 行、635 字符做一次真实请求。模型返回 7 步，全部在原文找到唯一范围，能逐步定位到 PDF。此处只说明返回的步骤有出处，未评估全篇操作的召回率。用户批注为空，未生成实验结果。Chrome 和 Edge 用同一份真实响应检查定位、分类、核对、批注、刷新后重开、重复加入和 Word 双列导出。

该请求 HTTP 200，用时 58.94 秒，输入 1,100、输出 8,554，共 9,654 个 token。连同首轮共 34 次有效响应，合计输入 24,928、输出 129,582，共 154,510 个 token。前述 84 项评分不变。未重复请求模型。

另从原清单中手工标出 6 个方法段，检查大气激光雷达、历史丝织品、土壤、冰川、手稿光谱和制琴木材。6 段均可跨行定位并保留到双列 Word。手稿光谱的小标题与正文开头相同，单用术语无法唯一定位，扩展至正文动词后才通过。这 6 段只测本地原文校验和展示，不计入 AI 成绩。

## 在本机复核

[清单](../../tests/fixtures/ai_disciplines.json)只含公开来源、版本哈希、位置及检查值。按公开链接自行取得相同版本 PDF，按清单中的 `id` 命名为 `<id>.pdf`。以下命令在仓库根目录执行。[脚本](../../scripts/check_ai_disciplines.py)不会联网、读取密钥、调用模型或写入文献库。

```powershell
python -m scripts.check_ai_disciplines --pdf-dir tmp/papers --report tmp/reference.json
python -m scripts.check_ai_disciplines --pdf-dir tmp/papers --purpose prelab --report tmp/methods-reference.json
python -m scripts.check_ai_disciplines --pdf-dir tmp/papers --case textile --purpose prelab --requests tmp/private-input
python -m scripts.check_ai_disciplines --pdf-dir tmp/papers --case wind --purpose plot --instruction "只提取风速和电流" --requests tmp/private-plot
python -m scripts.check_ai_disciplines --pdf-dir tmp/papers --case tang speech --responses tmp/answers --report tmp/replay.json
```

第一条只检查标准答案能否通过本地校验，含绘图专项共 94/94。第二条只验证 6 个手工指定的原文位置。操作表模式的 `matched` 表示整段起止位置与参考完全一致，不计算读数分数。生成的请求含原文，请仅保存在本地。回放需提供形如 `{"items":[...]}` 的模型消息内容文件，每篇命名为 `<id>.json`。缺少回复时会报错。回放结果中的 `missing`、`recovered`、`filtered` 使用检查点的 1 起始序号。论文版本不符会停止，避免错行。真实回复、原文和密钥未提交，无法仅凭清单复现一次非确定性的模型生成。
