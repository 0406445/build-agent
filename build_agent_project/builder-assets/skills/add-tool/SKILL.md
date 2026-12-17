---
name: add-tool
description: 当需要给 Agent 增加一个可被模型调用、可被平台 list_tools/tool_test 发现的 Python 工具时使用；工具必须注册到 agent/tools.py 的 TOOLS。
---

# add-tool

## 何时用

- 需要查订单、查物流、退款、库存、优惠券等业务能力。
- 能力是单个函数调用，不需要独立流程图（否则用 `create-subgraph`）。

## 前置条件

- 当前目录是工作区根目录，已 `uv sync` 成功。
- 工具的输入/输出能用 JSON 表达；不要在 import 阶段发起网络请求或读文件。

## 步骤

1. 在 `agent/tools.py` 追加工具函数（docstring 必写）：

```python
from langchain_core.tools import tool

@tool
def refund_lookup(order_id: str) -> dict:
    """查询订单退款状态。

    Args:
        order_id: 订单号，例如 "A1001"。
    """
    return {"order_id": order_id, "refund_status": "processing", "mock": True}
```

2. 把新工具加入文件末尾的 `TOOLS`（保留已有工具，变量名不能改）：

```python
TOOLS = [refund_lookup]            # 原本为空时
TOOLS = [*TOOLS, refund_lookup]    # 原本已有工具时
```

3. 主图无需改：`agent/nodes.py` 已用 `TOOLS` 做 `bind_tools` 和 `ToolNode`。

## 验收

```bash
uv run python -c "from agent.tools import TOOLS; print([t.name for t in TOOLS])"
# 期望包含 refund_lookup

uv run python -c "from agent.tools import TOOLS; t=[x for x in TOOLS if x.name=='refund_lookup'][0]; print(sorted(t.args_schema.model_json_schema()['properties'])); print(t.invoke({'order_id':'A1'}))"
# 期望：['order_id'] 与 {'order_id': 'A1', 'refund_status': 'processing', 'mock': True}

uv run python -c "from agent.graph import graph; print(len(graph.get_graph(xray=True).to_json()['nodes']))"
# 期望：与改动前一致（加工具不改图结构；新建 Agent 基线是 4）
```

## 常见错误

- 忘了加入 `TOOLS`：平台和模型都看不到该工具。
- docstring 缺少 `Args:`：`args_schema` 没有字段或不可读。
- 返回非 dict / 含不可序列化对象：`tool_test` 序列化失败。
- 两个工具同名：平台只按 `name` 索引，后者覆盖前者。
- 在函数外创建 client 或读 key：无密钥环境下 import 失败。
- 新增第三方依赖却没改 `pyproject.toml` 并 `uv lock`。
