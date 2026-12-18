---
name: self-test
description: 仅当用户明确要求测试「完整 Agent 端到端 / 真实运行验收 / 你自己测一下整个 Agent」时使用；会 Build 草稿、起运行时跑一条消息并进入调试页。单独测试某个功能/工具/节点不要用本 skill，直接在本地跑命令即可。
---

# self-test

## 何时用

- **仅限测试完整 Agent 端到端**：用户明确说「你自己测一下整个 Agent」「做一次真实运行验收」「端到端测一下」「测试完整流程」；
- **单独测试某个功能 / 工具 / 节点 / 解析逻辑不要用本 skill**：
  例如「测一下附件解析」「测试 WMS 判定」「验证这个工具」「跑一下这个节点」，
  直接用 `test` skill 在本地运行针对性命令并贴输出，**不 Build、不起运行时、不进入调试页**；
- 用户没有明确要求测试完整 Agent 时，不要因为「刚改完代码」「想拿真实运行时证据」就主动运行本脚本——
  平台会把这次运行记为一次真实测试并展示给用户；改完代码默认用 `test` skill 做本地自检即可。

## 不做

- 不测试单个功能/函数/工具/节点（那是本地 `test` 的职责）；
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

把关键输出写进「本轮总结」的验证行，例如：

```text
验证：node scripts/platform_selftest.mjs --input "我要报销 800 元"
-> thread 5f... / node intake, prepare_approval, approval / interrupt 是否批准这笔报销？
```

失败时先修，再原命令重跑；不要用「应该可以」代替输出。
