# 不同学科如何从论文找回证据

本轮查阅 36 个公开仓库，逐个核对项目说明及以下固定版本的程序、评测或提示词入口。前一组展示多个环节如何配合，后一组专门处理某个问题。它们覆盖的输入和任务不同，不能合并计算准确率。以下第三列是 Paper2Lab 的设计取舍，不代表上游能力或推荐使用其服务。

调研没有运行第三方项目，没有复制源码、权重或整套提示词，也没有向这些项目发送论文。公开可读不代表已获再分发许可。若后续准备引入依赖，需另查当时的授权和数据去向。

核对结果及可复查的论文选段见[跨学科工作流验证](discipline-workflow.md)。

## 采用的顺序

1. 仍由研究者决定要研读、提数、整理方法还是绘图。学科只影响关注点，建议可改。
2. 用选页文字在本机寻找包含对象、来源、方法、观测或限制的原句。保留页和行，缺少文字时停止。
3. 只在用户点发送后请求一次模型。以本地原文核对，数字、单位或引文存疑时保留原文供复查。
4. 研读后再看引文范围外的线索。原句可带进课题，研究者决定是否记录。遗漏提示、模型判断和人工核验各自独立。

## 从论文到可复核记录

| 领域与固定版本 | 上游处理方式 | 本项目的取舍 |
| --- | --- | --- |
| 跨学科研读 · [PaperWorkflow](https://github.com/simcrq/PaperWorkflow/blob/2bf886f379a395af9c7000585e94aeb5b2a0c8d5/utils/literature_workflow.py) | 分段提取后，分别检查数量与证据 | 保留本地复查，不绑定云端 PDF 解析器 |
| 系统综述与统计 · [llm-meta-analysis-extraction](https://github.com/TongyuanBai/llm-meta-analysis-extraction/blob/99b9a7ff7e9b9452e7c53bd6fd22da7467a0210b/metaextract/pipeline.py) | 分开正文、图表，再对照原文检查数值 | 检查引文之外的线索，不自动读图估值 |
| 材料与器件 · [lematerial-llm-synthesis](https://github.com/LeMaterial/lematerial-llm-synthesis/blob/e4bacbcbac084544ca68d48242336c2e36f6ee15/src/llm_synthesis/services/pipelines/synthesis_performance_pipeline.py) | 在同一材料下关联制备和性能 | 区分样品、批次和器件，不拼跨组记录 |
| 材料数据 · [KnowMat2](https://github.com/hasan-sayeed/KnowMat2/blob/48958c15100b877a781c42152dc574988e7d78d8/src/knowmat/orchestrator.py) | 让评估和汇总各有检查目标 | 在本地确定性检查可核对的字段，不重复付费互审 |
| 组分与物性 · [ComProScanner](https://github.com/slimeslab/ComProScanner/blob/4a42f68d5d83b7603b0a624a271c63214f6cc39c/src/comproscanner/comproscanner.py) | 处理文章后抽取、清理组分和物性关系 | 保留配比的基准，避免把组分和结果弄反 |
| 食品物理 · [agentXtract](https://github.com/zhouxu-lab/agentXtract/blob/e733e7cab8e84183207c27f8c2e38589dfacffcc/src/pipeline.py) | 先筛出有关的正文、表和条件，再组装和审查 | 保留频率、温度等测量条件，不自动向多个供应商发材料 |
| 力学性能表 · [tabletrace](https://github.com/tanaymihani/tabletrace/blob/0dc8c4a334e1f6a6b37b5565836c507e8a5200f0/src/tabletrace/pipeline.py) | 区分表格内容识别、单元格复查与评价 | 表头、行列和单位都要有依据，不按外部评分自动通过 |
| 地质报告 · [ageoke_v2](https://github.com/ChuBL/ageoke_v2/blob/57ac1c4bb264ef5fe56332a9039d8e510c66c943/main.py) | 结合版面按不同资料结构提取 | 关联站点、深度和年代，不推断缺失坐标 |
| 质性研究 · [interview-analysis](https://github.com/DennisSchulmeister/interview-analysis/blob/6955de245906e1c7840e68109f3ea956e3c9f713/interview_analysis/actions/analyze.py) | 先切分受访片段，再按编码表汇总 | 区分受访者、作者和分析类别，不把单个引语推广到全体 |
| 气候与政策 · [ncs-evidence-map](https://github.com/lexunit-ai/ncs-evidence-map/blob/c1b8ec85437e459df622eec0159163f956130390/relevance_classifier/app.py) | 筛出相关论文，再按效果主题归类 | 保留影响对象和方向，不把分类当因果 |
| 生态调查地图 · [ecology-georeferencing](https://github.com/google-research/ecology-georeferencing/blob/c57955aa26b7a4159430eb183dedcb7581b9b29d/georeferencing/georeference_files.py) | 从论文地图定位区域，连回图件 | 区分采样点、图示范围与推算，本版不自动配准地图 |
| 古籍引文 · [yindian](https://github.com/anon-research-tools/yindian/blob/51965bbae9d9d3d7526cbd8bd4daa5c49d550ffb/core/pipeline.py) | 分步处理文本和匹配来源 | 史料、版本和解读分开，异文不擅改 |
| 档案转写 · [scans-and-transcriptions](https://github.com/IHPAN/scans-and-transcriptions/blob/6f5b334ba35584011c12d173ef9256482f9b8ae2/src/services/usage_log_service.py) | 手稿原图与转写对看，另记用量 | 点原句复核，本版不转写手稿 |
| 法规检索 · [gitlaw](https://github.com/mikelninh/gitlaw/blob/ae3fb85e7a12832395206272c688e106f16548b7/rag/retrieval.py) | 检索法条并提供可查的段落 | 法规、裁判和评论分开，不输出自动法律结论 |
| 文献问答 · [paper-qa](https://github.com/Future-House/paper-qa/blob/c692d0dfeac4a0296599f7fe21a253a58b7ac12a/src/paperqa/docs.py) | 先检索文献，再用证据答题 | 原句与解读分栏，不默认扩展至其他论文 |
| 问题路由 · [paper-rag-agent](https://github.com/Lyq-QLU/paper-rag-agent/blob/81597ecd0a548636227978ad5f0163e9737c6221/src/agent_workflow.py) | 识别问题侧重再选择处理路径 | 保留人工改选，不让分类改变用户的解析目的 |
| 图文问答 · [RAG-Anything](https://github.com/HKUDS/RAG-Anything/blob/6143e316e76b40b79848b04706e264c3eeb600e9/raganything/processor.py) | 分别处理段落、表格和其他模态 | 保留绘图和研读的分工，不把图片当文本数据 |

## 领域方法和单项工具

| 领域与固定版本 | 上游处理方式 | 本项目的取舍 |
| --- | --- | --- |
| 文本抽取 · [langextract](https://github.com/google/langextract/blob/0c2cd083f42a4ea5a38fdf6b135eca5e405cc271/langextract/resolver.py) | 将抽取结果对齐原字符串 | 使用本地页、行索引，不接受模型自写引文 |
| 文档结构 · [docling](https://github.com/docling-project/docling/blob/bae625a44b343d929b9a1e72c1a9007482c6d1fd/docling/document_converter.py) | 按输入格式转换文档并保留结构 | 区分正文、表和图的依据信号，不引入额外运行环境 |
| 综述筛选 · [asreview](https://github.com/asreview/asreview/blob/45b09da33dfc2bd115e3a79b593a00031d206cf6/asreview/learner.py) | 人工标注后重排待读论文 | 优先呈现需要核对的片段，不自动排除研究 |
| 化学文献 · [chemdataextractor2](https://github.com/CambridgeMolecularEngineering/chemdataextractor2/blob/f7b122f22da0d60a40d2d9400cb7c679c79c2d01/chemdataextractor/doc/document.py) | 从文档元素整理化学实体与相关记录 | 保留物质、观测量与条件，不改原式 |
| 计量物理 · [grobid-quantities](https://github.com/lfoppiano/grobid-quantities/blob/7572950f29793e7f0a875cd7c94b5f1241e7ead6/src/main/java/org/grobid/core/engines/QuantityParser.java) | 把量、单位和被测对象关联 | 核对数值与单位配对，不自动换算补值 |
| 天文文献 · [astronomy-ner](https://github.com/jd-coderepos/astronomy-ner/blob/642ed2ac16bc2072ddd908154750601e51f52ab3/prompts/stage1.txt) | 按天体、观测或方法等类别识别题名实体 | 观测目标和仪器分开，题名只用于推荐 |
| 考古地名 · [geoNamesFromPdf](https://github.com/lad-sapienza/geoNamesFromPdf/blob/c1842cc304eeb234603313017dc0cca561015713/core.py) | 按页提取地名线索 | 把地点带回文献页，不根据词面决定古今地名 |
| 空间地理 · [mordecai3](https://github.com/ahalterman/mordecai3/blob/9602e094ca809f40069f347abec0deb768a21f46/mordecai3/geoparse.py) | 地点提及与地名消歧分两步处理 | 标明区域与案例的边界，不默认同名即同地 |
| 地学表格 · [Table-Extraction-for-Geoscience-Literature](https://github.com/ShaoZhang0115/Table-Extraction-for-Geoscience-Literature/blob/3d891ccc52228003b3d8ad8d94ae1b506f804889/backend/main.py) | 表格版面识别独立于正文读取 | 提示检查表格出处，不把图注当数据表 |
| 文学叙事 · [booknlp](https://github.com/booknlp/booknlp/blob/3d900fc2224e55960c3363826ae28539b77b4204/booknlp/english/english_booknlp.py) | 识别人名、指代和引语说话人 | 辨别作者、叙述者、人物，不跨说话人合并 |
| 法学引证 · [eyecite](https://github.com/freelawproject/eyecite/blob/5785fca804c29f521514c658d4f7295c24fd31ba/eyecite/find.py) | 区分完整引证、简称和回指 | 保留条号、案件和来源，不套用美国引证格式 |
| 手写档案 · [htrflow](https://github.com/AI-Riksarkivet/htrflow/blob/ad686f558be9dbe9bfa619dd3572f6bafc785a06/src/htrflow/pipeline/steps.py) | 分步处理版面与文字识别 | 文字层缺失须说明，不把未读页当作无发现 |
| 音乐学 · [audiveris](https://github.com/Audiveris/audiveris/blob/026b901a366207b258e21aac55496001c65c6464/app/src/main/java/org/audiveris/omr/step/OmrStep.java) | 乐谱识别与人工校订并行 | 区分谱面与录音，不从谱图猜测频率 |
| 数学与公式 · [LaTeX-OCR](https://github.com/lukas-blecher/LaTeX-OCR/blob/5c1ac929bd19a7ecf86d5fb8d94771c8969fcb80/pix2tex/cli.py) | 将公式图片转为标记表达式 | 区分定义、推导和数值，无文字层不假定读到公式 |
| 心理统计 · [statcheck](https://github.com/MicheleNuijten/statcheck/blob/1088bb199331145c4eaa4cbdb14e79ba02bafa92/R/statcheck.R) | 成组核对检验统计量、自由度和显著性 | 要求保留检验方向与界限，本版不重算显著性 |
| 研究统计 · [JATSdecoder](https://github.com/ingmarboeschen/JATSdecoder/blob/5093f85c0f562ffc62929f79479ad05b7333b16b/R/character_allStats.R) | 分离文章元数据、统计表达和表格 | 保留统计单位和样本范围，不把引文年份当读数 |
| 经济影响评估 · [econberta-econie](https://github.com/worldbank/econberta-econie/blob/4c76e1738ea3534ca1d7c3792bb5e55987670257/src/zsl/apply_llm.py) | 识别影响评估文献中的实体 | 按样本、干预和结果找依据，不自动判定因果 |
| 实证经济学评测 · [econcausal-benchmark](https://github.com/econaikaist/econcausal-benchmark/blob/4cb97b20f693966f127ead3dd55846c461cfaed1/prompts/pipeline/step3_select_context.txt) | 在提取关系后保留背景和适用情境 | 强调地区、时期、对照和外推范围，不移植基准分数 |
| 机器学习评测 · [emnlp2024-leaderboard-generation](https://github.com/UKPLab/emnlp2024-leaderboard-generation/blob/8bf74b0a830feb7035c6166dce3394dc344ae532/prompting.py) | 把任务、数据集、指标和成绩对齐 | 保留测试划分和基线，不跨指标排名 |
