"""平台知识库能力目录：给 Builder Agent 做选择用的“可选菜单”。"""

from __future__ import annotations

from typing import Any

CATALOG_VERSION = "1"

KB_TYPES: list[dict[str, Any]] = [
    {
        "id": "faq_qa",
        "name": "FAQ / QA",
        "description": "一问一答、标准问答、客服话术。",
        "when": ["数据里主要是 question/answer", "用户问“怎么回答”", "答案短、边界清晰"],
        "chunking": "qa_pair",
        "engines": ["pg_bm25", "pg_vector"],
        "metadata": ["category", "source", "language"],
        "eval": ["hit@k", "mrr", "answer_relevancy"],
        "risks": ["答案过期", "多轮上下文丢失"],
    },
    {
        "id": "task_playbook",
        "name": "任务 Playbook",
        "description": "客服/运营任务的操作规则：触发条件、必填字段、步骤、系统动作、回复模板。",
        "when": ["数据里有 action/intent/steps", "用户问“这单该做什么/缺什么”", "需要指导执行"],
        "chunking": "task_section",
        "engines": ["pg_bm25", "pg_vector"],
        "metadata": ["intentCode", "action", "patternCode", "requiredSlots", "wmsEntities", "confidence"],
        "eval": ["task/action accuracy", "slot recall", "playbook hit@k"],
        "risks": ["pattern 覆盖不足", "规则需要人工确认"],
    },
    {
        "id": "case_memory",
        "name": "历史案例库",
        "description": "历史工单、对话、任务执行记录，用于相似案例检索。",
        "when": ["有 ticket/message/timeline", "用户问“上次类似情况怎么处理”"],
        "chunking": "ticket_message",
        "engines": ["pg_bm25", "pg_vector"],
        "metadata": ["ticketId", "department", "finalStatus", "customer", "org", "createdAt"],
        "eval": ["case hit@k", "useful-case rate"],
        "risks": ["噪音大", "PII", "重复/截断数据"],
    },
    {
        "id": "document_manual",
        "name": "长文档 / 手册",
        "description": "手册、合同、SOP、长 PDF，强调章节结构与上下文。",
        "when": ["PDF/DOCX/长 Markdown 为主", "用户问“文档里怎么说”"],
        "chunking": "heading",
        "engines": ["pageindex", "sag2", "pg_bm25", "pg_vector"],
        "metadata": ["docType", "section", "page", "version"],
        "eval": ["hit@k", "citation accuracy"],
        "risks": ["扫描件 OCR", "表格跨页", "章节切分"],
    },
    {
        "id": "policy_rules",
        "name": "政策 / 规则",
        "description": "政策、条款、审批规则、合规要求。",
        "when": ["规则条款为主", "用户问“允许不允许/满足什么条件”"],
        "chunking": "clause",
        "engines": ["pg_bm25", "pg_vector"],
        "metadata": ["policyId", "section", "effectiveDate", "version"],
        "eval": ["clause retrieval", "citation accuracy"],
        "risks": ["版本过期", "例外条款"],
    },
    {
        "id": "table_records",
        "name": "表格 / 单据",
        "description": "XLSX/CSV/订单/发票/BOL/Packing List，强调字段与行级检索（当前平台入库格式为 md/txt/pdf/docx，表格需先转成 Markdown/文本）。",
        "when": ["表格/单据占比高", "用户问“这张单里的字段/数量/单号”"],
        "chunking": "row_or_table",
        "engines": ["pg_bm25", "es_bm25", "pg_vector"],
        "metadata": ["docType", "ticketId", "orderId", "columns", "sheet"],
        "eval": ["field accuracy", "row hit@k"],
        "risks": ["合并单元格", "多 sheet", "扫描表格", "xlsx/csv 需先转换为 Markdown/文本"],
    },
    {
        "id": "graph_entities",
        "name": "实体关系图谱",
        "description": "客户、组织、订单、DN、LOAD、PLAN、RN 等多跳关系。",
        "when": ["实体关系是核心", "用户问“这个客户/订单关联了什么”", "已有稳定实体抽取"],
        "chunking": "entity_relation",
        "engines": ["graphrag", "pg_bm25"],
        "metadata": ["entityType", "entityId", "relation", "source"],
        "eval": ["multi-hop accuracy", "entity recall"],
        "risks": ["抽取成本高", "实体消歧", "关系过期"],
    },
    {
        "id": "hybrid_task",
        "name": "任务混合库",
        "description": "Playbook + 历史案例 + 单据/附件 + 可选图谱的组合，适合客服任务执行。",
        "when": ["数据同时包含任务规则、对话、附件", "目标是指导客服完成任务"],
        "chunking": "multi_type",
        "engines": ["pg_bm25", "pg_vector"],
        "optional_engines": ["graphrag"],
        "metadata": ["intentCode", "action", "patternCode", "ticketId", "docType", "finalStatus"],
        "eval": ["playbook hit@k", "action accuracy", "slot recall", "case hit@k"],
        "risks": ["附件噪音", "任务边界不清", "规则/案例冲突"],
    },
]

ENGINES: list[dict[str, Any]] = [
    {
        "name": "pg_bm25",
        "kind": "keyword",
        "capabilities": ["keyword"],
        "best_for": ["单号/订单号", "专有名词", "精确匹配", "英文关键词"],
        "notes": "默认必开；对 DN/LOAD/PLAN/RN、SO#、PO# 很重要。",
    },
    {
        "name": "pg_vector",
        "kind": "vector",
        "capabilities": ["vector"],
        "best_for": ["语义相似", "同义改写", "自然语言问题"],
        "notes": "默认必开；英文数据建议评估 embedding 模型。",
    },
    {
        "name": "es_bm25",
        "kind": "keyword",
        "capabilities": ["keyword", "hybrid"],
        "best_for": ["大规模关键词", "英文分词", "高并发"],
        "notes": "数据量大或需要更强英文 BM25 时启用。",
    },
    {
        "name": "sag2",
        "kind": "tree",
        "capabilities": ["tree", "keyword"],
        "best_for": ["长文档结构", "章节摘要"],
        "notes": "适合手册/报告，不适合短对话。",
    },
    {
        "name": "pageindex",
        "kind": "tree",
        "capabilities": ["tree"],
        "best_for": ["长 PDF", "章节/页码引用"],
        "notes": "需要文档有清晰章节结构。",
    },
    {
        "name": "graphrag",
        "kind": "graph",
        "capabilities": ["graph"],
        "best_for": ["实体多跳", "客户/订单/单据关系"],
        "notes": "第二阶段再评估；需要实体抽取与消歧。",
    },
]

LIMITS: dict[str, Any] = {
    "ingest_formats": [".md", ".markdown", ".txt", ".pdf", ".docx", ".zip"],
    "single_file_mb": 1024,
    "archive_extract_mb": 4096,
    "archive_entries": 2000,
    "batch_files": 200,
    "recommended_first_pass_documents": 12000,
    "recommended_first_pass_chunks": 80000,
}

MODES = {
    "local": {
        "storage": "SQLite + FTS5 + optional fastembed",
        "engines": ["fts5", "local_vector"],
        "best_for": ["离线", "项目文档", "先验证再上服务器"],
    },
    "server": {
        "storage": "Postgres/pgvector + optional ES",
        "engines": [item["name"] for item in ENGINES],
        "best_for": ["团队共享", "正式 Agent", "多引擎/评测/发布"],
    },
}


def catalog() -> dict[str, Any]:
    return {
        "version": CATALOG_VERSION,
        "kb_types": KB_TYPES,
        "engines": ENGINES,
        "limits": LIMITS,
        "modes": MODES,
    }
