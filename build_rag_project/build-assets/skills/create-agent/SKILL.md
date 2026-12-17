---
name: create-agent
description: 发布知识库问答 Agent：设置提示词/模型/top_k/配额/记忆，生成对外 API Key。
---

# create-agent

## 何时用

- Build 状态卡在 `agent`
- 用户说“发布 / 生成 Key / 对外提供问答”

## 命令

```bash
ragctl agent get --json
ragctl agent patch --name "客服助手" --prompt "只根据资料回答..." --top-k 5 --monthly-quota-tokens 100000
ragctl agent publish --confirm --json
ragctl agent key --confirm          # 只轮换 Key
```

## 规则

- **必须用户明确确认**才能 `publish` / `key`；没有确认会被平台拒绝（退出码 2）。
- 明文 Key **只返回一次**；不要写入文件/日志，**也不要在回复里复述**，提示用户立即保存（平台审计记录会自动脱敏）。
- 每个 KB 创建时已有一个默认 Agent；`publish` 是设置参数 + 生成 Key，不会重复建 Agent；`--name` 可直接在 publish 时设置。
- 配额 `monthly_quota_tokens=0` 表示不限；生产建议设置上限。
- 记忆窗口 `memory_window` 默认 8，最大 50。
- 平台内验收用 `ragctl agent chat`（走 KB 内部端点，不需要 Agent Key）；外部调用才需要 `X-API-Key`。

## 验收

- `agent get` 显示 `api_key_hint`（不是明文）；
- `ragctl status --json` 中 `agent=done`；
- 用 `ragctl agent chat --question "..."` 验证一次（见 `acceptance`）。
