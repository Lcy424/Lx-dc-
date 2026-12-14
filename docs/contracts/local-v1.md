# 研迹 Paper2Lab 本地联调 v1

本分支采用同源 HTTP，在本机单人环境验证 Agent.md §7。前端由服务端在 / 提供，入口 frontend/index.html，使用相对资源和 /api 地址。无外部模型或云存储。JSON 默认为 UTF-8。错误统一返回 {"detail":"可展示的中文提示"}，404 资源不存在、409 状态冲突、413 文件超限、422 格式或语义无效。ID 和引用为不透明字符串。以下四种对象均带 schema_version "1.0"。

## 文献与参数

- GET /api/papers → PaperDocument[]。首次启动有一篇自建模拟 PDF，第二页有 Figure 1。
- POST /api/papers 用 multipart 字段 file 上传 PDF，返回 PaperDocument，同文件按字节去重。上限 12 MiB、100 页，不支持加密或纯扫描 PDF。
- PaperDocument 为 {paper_id,title,authors:string[],year:number|null,storage_ref,status:"parsed",is_demo:boolean,page_count:number}。storage_ref 是 PDF 下载 URL。
- GET /api/papers/{paper_id} → {paper:PaperDocument,pages:[{page:number,text:string,image_url:string}],parameters:ParameterEvidence[],runs:ExperimentRun[],plots:PlotArtifact[]}。页码从 1 开始。image_url 为当页 PNG，可直接用于 img。每次写入后可重新取得详情。
- ParameterEvidence 为 {parameter_id,name,display_name,value_text,unit,condition_context,evidence:[{paper_id,page,location,quote}],verification_status,notes}。本版采用本地规则提取候选，空单位和未识别项不能推测。差异只作待核验提示。quote 为逐字原文。人工补录 POST /api/papers/{paper_id}/parameters 发送 JSON {display_name,value_text,unit,page,quote}，引文必须在对应页且包含该值，返回待核验的 ParameterEvidence。
- PATCH /api/parameters/{parameter_id} JSON {"verification_status":"verified"}，也支持 rejected、pending_review。返回 ParameterEvidence。已用于正式记录的证据不允许改为其他状态。

## 记录与绘图

- POST /api/runs JSON {paper_id,target_figure,source_page,parameters:string[],changes_from_paper:string[],notes,data_origin}。target_figure 为非空图名，source_page 为所选页码。parameters 必须至少有一个同文献的已核验 ID。data_origin 必填 simulated、public 或 real，演示文献只允许 simulated。返回 ExperimentRun，包含上述字段及 experiment_id、status:"confirmed"、data_ref:string|null、created_at（UTC ISO 8601）。实际改动单独保存。
- GET /api/demo.csv 下载模拟样例，内含 data_origin 列。POST /api/csv/preview multipart 字段 file 返回 {columns:string[],row_count:number,rows:string[][]}，rows 最多五行，不含表头。UTF-8 CSV，最多 2 MiB、10000 行。
- POST /api/runs/{experiment_id}/plots multipart 字段 file、x、y（两个不同的数字列名），来源沿用记录，CSV 自带 data_origin 必须与记录一致。一个记录只绑定一个数据文件，可以对同一文件多次作图。返回 PlotArtifact，含 {plot_id,experiment_id,data_ref,source_figure_ref,plot_config:{x,y},points:[[number,number]],created_at,data_origin,csv_url}。points 按行顺序。data_ref 为原始 CSV 下载 URL。csv_url 导出所选两列及 data_origin。根据 experiment_id 关联记录，再用 source_page 并排显示原页图像。
- 前端明确标出模拟文献和模拟数据，展示数据来源，提供回查和导出。不要预置虚构的核验结果。所有来自文献、文件和用户的内容按纯文本渲染。
