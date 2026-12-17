---
name: self-test
description: 当用户说「你自己测一下 / 自己跑一下 / 测一下 / 调试一下」，或本轮改动需要在真实 Aegra 运行时里验证时使用；会自动 Build 草稿并跑一条消息。
---

# self-test

## 何时用

- 用户让你「自己测试」「自己跑一下」「测一下」「调试一下」；
- 改完 `agent/`、工具、HITL 后，需要真实运行时证据，而不只是 import/图结构自检。

## 不做

- 不自己编造验收标准；自测输入从当前业务需求里取；
- 不自动批准 HITL 审批；只把审批问题和选项报给用户；
- 不修改 `scripts/`、`skills/`、`tests/`（平台注入的只读资产）。

## 命令

```bash
node scripts/platform_selftest.mjs --input "我要报销 800 元"
```

脚本会：

0. 先把当前工作目录同步到平台草稿工作区（否则构建拿到的是上一轮旧代码）；
1. `POST /agents/:id/builds` 构建当前草稿，轮询到 `succeeded`；
2. 起 draft 运行时，跑一条用户消息；
3. 打印 `thread / node / assistant / interrupt / done`。

其他参数：

```bash
--no-build                 # 已经构建过，直接跑
--version <version-id>     # 指定版本
--thread <id> --resume true  # 恢复人工审批（或 --resume '{"approved":false}'）
--timeout 300              # 秒
```

## 输出怎么读

```text
build: succeeded version=...
thread: <uuid>
node: intake
assistant: 已执行：...
done: status=success
```

- 退出码 0：运行成功；
- 退出码 2：等待人工审批，把 `interrupt:` 的内容原样转告用户；
- 退出码 1：构建或运行失败，保留原始错误。

## 交付

把关键输出写进「交付摘要」的验证行，例如：

```text
验证：node scripts/platform_selftest.mjs --input "我要报销 800 元"
-> thread 5f... / node intake, prepare_approval, approval / interrupt 是否批准这笔报销？
```

失败时先修，再原命令重跑；不要用「应该可以」代替输出。
