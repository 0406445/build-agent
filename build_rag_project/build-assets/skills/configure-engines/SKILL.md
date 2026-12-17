---
name: configure-engines
description: 启用/检查 pg_bm25、pg_vector、es_bm25、sag2、pageindex、graphrag 引擎并建索引。
---

# configure-engines

## 何时用

- Build 状态卡在 `engines`
- 召回 0 命中，怀疑索引没建
- 用户想换/加检索方式

## 命令

```bash
ragctl engines list --json
ragctl engines health --json
ragctl engines set --enable pg_bm25,pg_vector
ragctl step run --key engines
```

## 引擎选择

| 场景 | 建议 |
|---|---|
| 默认/最快 | `pg_bm25` + `pg_vector` |
| 需要更强关键词 | 加 `es_bm25`（需 ES 7212） |
| 结构化长文档 | `sag2` / `pageindex` |
| 实体关系问题 | `graphrag` |

## 规则

- 先用默认两个引擎跑通，再按问题加引擎；不要一次全开。
- `engines set --enable a,b` 是**整表替换**：要保留已有引擎，就把它们一起写进 `--enable`（例如 `--enable pg_bm25,pg_vector,es_bm25`）。
- 新增/修改切片后必须 `step run --key engines` 重建索引；否则该引擎搜不到或还是旧内容。
- `engines health` 有失败时，先修基础设施（ES/模型），不要继续召回测试。
- 索引是幂等的；重复执行不会重复写。

## 验收

- `engines health` 全部 `ok=true`；
- `step run --key engines` 返回 `indexed` 计数；
- `ragctl status --json` 中 `engines=done`。
