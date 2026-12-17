# 二期 03：高级 RAG 与数据清洗

> 一期用户代码自己接 RAG；平台最多提供 Key/KB 配置。  
> 二期再做平台化知识库/数据清洗管线。

---

## 1. 管线

```text
上传/URL/S3
 → 病毒/大小/类型校验
 → 解析（Docling/OCR/表格）
 → 清洗（页眉页脚/去重/PII/编码）
 → 结构化（标题/章节/表格/元数据）
 → 切分（Chonkie）
 → Embedding
 → 索引（pgvector + FTS）
 → 质量检查
 → 发布
```

---

## 2. 接口

```python
class DocumentParser(Protocol): ...
class Cleaner(Protocol): ...
class Chunker(Protocol): ...
class Embedder(Protocol): ...
class VectorIndex(Protocol): ...
class Retriever(Protocol): ...
class Reranker(Protocol): ...
```

默认：Docling + BasicCleaner + Chonkie + Ollama Embedding + pgvector；RAGFlow 作为外部 Provider。

---

## 3. 检索

- 混合：pgvector + Postgres FTS；
- 元数据/ACL 过滤；
- 引用：chunk id/文档/页码/URL；
- 重排/上下文压缩；
- 评测：命中率/引用准确率/Groundedness。

---

## 4. 数据模型

- knowledge_base / document / document_version / chunk / ingestion_job；
- retrieval_log；
- ACL/租户/项目。

---

## 5. 里程碑

1. 最小 KB（上传/解析/切分/Embedding/检索/引用）；
2. 清洗/去重/PII/表格；
3. 混合检索/重排；
4. RAGFlow 适配器；
5. 评测/质量看板。

---

## 6. 风险

| 风险 | 缓解 |
|---|---|
| 解析质量 | Docling/RAGFlow；OCR |
| 权限/泄露 | ACL/项目过滤/签名 URL |
| 成本 | 缓存/批量/本地 Embedding |
| 评测缺失 | 建数据集/指标 |
