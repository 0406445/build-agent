---
name: design-agent
description: 在写代码前梳理业务场景与流程，写入工作区 design.json。用于新 Agent、需求变化、或用户说「先想清楚再动手」。
---

# design-agent

## 产物

工作区根目录 `design.json`（`implementation_map` 先留空数组，由 `realize-agent` 回写）：

```json
{
  "contract": {
    "outcome": "一句话业务结果",
    "sources_of_truth": ["数据来源"],
    "authority": "只读 / 可写 / 需要审批",
    "side_effects": ["会改变什么"],
    "global_completion": "整体怎样算完成",
    "out_of_scope": ["明确不做"]
  },
  "scenarios": [
    {
      "name": "查实时天气",
      "disposition": "active",
      "trigger": "用户问某城市现在天气",
      "input": "城市名",
      "result": "天气 + 温度",
      "boundary": "城市不存在时给改写建议",
      "authority": "只读",
      "acceptance": "问北京天气能返回天气和温度"
    }
  ],
  "flows": [
    {
      "scenario": "查实时天气",
      "stages": [
        {
          "stage": "识别城市",
          "input_state": "用户问题",
          "action": "解析城市名",
          "accepted_output": "城市",
          "failure_wait": "缺城市名时追问",
          "next": "查询天气"
        }
      ]
    }
  ],
  "implementation_map": []
}
```

## 步骤

1. 从需求摘要和对话里列出候选场景；
2. 每个场景给一个归属：`active` / `merged` / `out_of_scope`；
3. active/merged 场景必须写 trigger、input、result、boundary、acceptance；
4. 每个 active 场景画 Stage 状态迁移，必须包含失败/等待和下一步；
5. 合并共享同一执行序列的场景；只是数据源相同不算共享流程；
6. 只写业务，不写节点名、工具、文件、SQL。

## 完成标准

- 每个 active 场景都有完整 flow；
- 每个 Stage 有输入、动作、输出、失败/等待、下一步；
- 没有场景被遗漏或重复。

## 验收

```bash
uv run python -c "import json; d=json.load(open('design.json')); print(len(d['scenarios']), len(d['flows']))"
```

平台校验会检查：`contract.outcome` 非空；每个 active 场景有 flow，且每个 Stage 在
`implementation_map` 有映射；`status="done"` 必须带 `evidence`。
