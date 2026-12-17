---
name: add-rag
description: 当需要让 Agent 检索本地/内部文档（知识库、FAQ、手册）并作为工具回答时使用；用纯本地关键词检索实现，不依赖向量库和网络。
---

# add-rag

## 何时用

- 答案在内部文档里，模型自身不知道，且文档会更新。
- 需要「先检索再回答」，而不是把全文塞进 prompt。

## 前置条件

- 文档放 `agent/data/`（`.json` 或 `.md`），随 Agent 一起交付。
- 默认用**本地关键词检索**：不需要向量库、不需要网络、import 阶段不读文件。
- 向量检索 / embedding 需要新增依赖和 key：**先问用户**，不要自行引入。

## 步骤

1. 放文档：`agent/data/kb.json`，例如：

```json
[{"id": "k1", "title": "退款时效", "content": "签收后 7 天内可无理由退款。"}]
```

2. 新增 `agent/rag.py`（惰性加载，`lru_cache`）：

```python
import json
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data" / "kb.json"

@lru_cache(maxsize=1)
def _docs() -> list[dict]:
    return json.loads(DATA.read_text(encoding="utf-8"))

def search_docs(query: str, top_k: int = 3) -> list[dict]:
    q = (query or "").strip()
    if not q:
        return []
    hits = [d for d in _docs() if q in d["title"] or q in d["content"]]
    return hits[:top_k]
```

3. 在 `agent/tools.py` 包成 `@tool` 并加入 `TOOLS`：

```python
@tool
def kb_search(query: str) -> dict:
    """检索内部知识库。

    Args:
        query: 检索问题，例如 "退款多久"。
    """
    from agent.rag import search_docs

    return {"query": query, "hits": search_docs(query)}
```

```python
TOOLS = [*TOOLS, kb_search]
```

4. 结果里带 `id`/`title` 便于核对答案；查不到时返回空列表，让节点走「无命中」分支。

## 验收

```bash
uv run python -c "from agent.tools import TOOLS; print([t.name for t in TOOLS])"
# 期望包含 kb_search

uv run python -c "from agent.tools import TOOLS; t=[x for x in TOOLS if x.name=='kb_search'][0]; print(t.invoke({'query':'退款'}))"
# 期望：{'query': '退款', 'hits': [...]}
```

## 常见错误

- 在 import 阶段读文件/建索引/下载模型：无密钥或构建环境失败。
- 把整篇文档塞进 prompt：token 爆炸，改用 top-k。
- 不记录来源：无法核对答案；结果里带 `id`/`title`。
- 查不到还硬答：无命中应让节点走兜底/转人工分支。
