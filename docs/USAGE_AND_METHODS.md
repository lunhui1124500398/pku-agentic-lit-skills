# 使用与方法说明 / Usage and methods

本 Skill 面向从实际题录、科研数据库响应快照、PDF 元数据、引用关系和显式导入状态中检索、筛选、排序和追踪学术文献的任务。版本 1.0，Python 3.10+，仅标准库为必需依赖。可选本地 PDF 工具 pdftotext、pypdf 或 fitz。不需要 API Key。

## 调用

按照 [SKILL.md](../SKILL.md) 的五阶段流程，使用实际输入目录、临时工作目录以及输出目录。竞赛环境命令如下。

    cd /skills/weekly-skill
    python scripts/search_pipeline.py init --case /input/case.json --task /input/task.md --input-root /input --work /app/work --output /app/output
    python scripts/search_pipeline.py execute --case /input/case.json --input-root /input --plan /app/work/query_plan.json --work /app/work --output /app/output
    python scripts/search_pipeline.py finalize --case /input/case.json --input-root /input --work /app/work --output /app/output
    python scripts/validate_result.py --case /input/case.json --input-root /input --work /app/work --output /app/output

init 落盘初始 partial 结果并生成文件清单。执行前先根据实际研究问题写 query_plan.json。execute 产生全部候选以及每轮记录并更新 partial 结果。finalize 可融合 agent_decisions.json，缺失该文件时输出带未复核说明的机械排序。所有路径可由 CLI 修改，Windows 以相对路径或用户给定路径调用。

## 四个方向

1. 多轮规划。将科研问题拆成子问题，设定纳入/排除条件。以精准布尔查询确定核心候选，再使用扩展术语补召回，最后沿保留引用图和边界查询查漏。记录每轮实际命中、新增、过滤及无命中数，允许一次针对遗漏的迭代。
2. 关键词扩展。配置中的英美拼写、缩写、中文和英文术语是跨学科模板。Agent 结合具体问题建立同义组，区分词义相等和概念关联。机械执行支持字段限定、括号、AND/OR/NOT、短语和年份范围。宽召回使用 terms 数组。
3. 数据源选择与排序。以实际快照为主，递归读取文件并识别结构，统一标准题录字段。所有文献候选按 BM25、术语覆盖度及字段权重排序，标题和摘要权重较高，保留引用关系补充召回。可选精确授权端点四秒超时，失败记录状态。不存在的全文、文献或被引数不填造。
4. 去重及证据。以 DOI/PMID/PMCID/arXiv 标识为优先，再比较标题指纹、第一作者和年份。版本和冲突保留，用每条原始来源支持字段及相关性依据。增量状态只针对组织方给出的基线。

## 数据与输出

| 文件 | 内容 |
|---|---|
| work/inventory.json | 源文件清单、契约、解析预览和警告 |
| work/source_index.json | 原始归一化记录及源位置 |
| work/query_plan.json | 子问题、查询轮次、条件、术语 |
| work/query_log.json | 查询命中与新增、过滤和参考图回溯记录 |
| work/candidates_ranked.json | 全候选及初步排序 |
| work/agent_decisions.json | Agent 的逐篇语义筛选决定 |
| output/result.json | 动态匹配案例 output_contract 的结果 |
| output/candidates.json | 全部候选，包括边界和排除项 |
| output/ranked_results.json | 纳入及边界记录的分层排序 |
| output/dedup_clusters.json | 归并依据、多版本及冲突 |
| output/reference_graph.json | 原始引用图位置及身份解析 |
| output/incremental_state.json / change_records.json | 已有、候选、重叠、新增、未知的本地状态 |
| output/quality_audit.json | 解析数量、复核覆盖率、缺字段和冲突等 |
| output/contract_check.json / validation.json | 契约及独立溯源校验结果 |
| output/search_report.md | 人可阅读的任务结果和局限 |

## 适用范围、失败和局限

有真实来源时可复核文献题录、相关性依据、迭代增益及导入差异。没有实时公网覆盖时，所有覆盖、空结果及缺失项说明均限于实际输入材料。未明确出版状态、权限、全文与引用数量的条目保留不确定性。PDF 图像页或复杂排版可能无法提取，文本标题启发式需要人工/Agent 核对。通用 XML、BibTeX、RIS、CSV 等解析覆盖常见结构，非标准嵌套或未标记字段需查看原文件。合并及排名依赖输入元数据，比语义判断更保守。契约适配器覆盖常见结构，特殊语义字段需要按案例映射。

程序错误、权限受限、无结果、JSON 格式破损和缺失元数据应在现有 partial 结果基础上继续处理。保留真实快照，切勿将临时网络错误视为无文献。空结果仍保存查询记录以及可复核的来源范围。

## 自查及复用

在项目根目录执行 python scripts/self_test.py。合成测试覆盖跨库重复、预印本、年份冲突、布尔检索、引用图、增量状态、递归契约、无语义精筛兜底、语义决策融合及注入虚假 DOI 的拒绝。所有示例仅用于说明接口。官方案例、白板、评价分数与真实增益以平台试验为准。

新研究领域可调整 config/synonym_rules.json 和 search_defaults.json，修改输入路径与查询计划，并保持证据和契约校验环节。源数据属于各自提供方，使用时遵守原许可证、接口与访问条件。
