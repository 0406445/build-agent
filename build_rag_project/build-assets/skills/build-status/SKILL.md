---
name: build-status
description: 读取 Build 状态、判断当前卡点与下一步。任何构建/调试对话开始时先用它。
---

# build-status

## 何时用

- 用户问“现在到哪一步了 / 为什么不能发布 / 下一步做什么”
- 开始任何构建动作前，先确认状态

## 命令

```bash
ragctl status --json
ragctl status --json --check-health   # 需要引擎健康时
ragctl diag --json                   # 解析/切片/标注/引擎/召回/评测 全链路诊断
```

## 读什么

- `status`：`active / attention / completed`
- `current_step`：当前应处理的一步
- `steps[].status`：`done / running / pending / blocked / failed / skipped`
- `steps[].blockers[]`：阻塞原因（`code` + `message`）
- `steps[].next_action`：建议动作（`tool` + `label`）
- `steps[].details`：真实计数（documents/chunks/labels/runs/cases）

## 判断规则

1. 先看 `current_step`，不要跳步。
2. 若 `status=attention`，先处理 `failed` 步骤。
3. 若 `blocked`，只解释前置条件，不要执行后续步骤。
4. 若某步 `optional=true` 且用户不想做，可 `ragctl step skip --key <key>`。
5. 不要凭感觉说“应该可以了”；以 `status` 返回为准。

## 输出

用一句话汇报：`KB 名 / 进度 / 当前步骤 / 卡点 / 下一步`，再给一个具体命令或按钮建议。
