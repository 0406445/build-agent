---
name: set-env
description: 当用户要求为 Agent 设置、修改、删除运行时环境变量，或在代码里接入需要 API Key/Base URL 的外部服务时使用；通过平台脚本 platform_env.mjs 管理，运行时自动注入。
---

# set-env

## 何时用

- 用户明确说「设置环境变量 / 配置 env / 把 RAG_API_KEY 改成 ... / 删除某个 env」；
- 需要接入外部服务，代码里要用 `os.getenv(...)` 读取密钥或配置；
- 注意：如果用户只是在提问或方案未确认，先回答/列具体修改点，不要改 env 或代码。

## 平台脚本

脚本由 sidecar 注入到 `scripts/platform_env.mjs`，使用当前 Agent 的 `AGENT_ID` 和平台地址：

```bash
node scripts/platform_env.mjs list
node scripts/platform_env.mjs set KEY VALUE
node scripts/platform_env.mjs set --json '{"API_BASE":"https://example.com","KB_ID":"kb_1"}'
node scripts/platform_env.mjs delete KEY
```

- `list` 只返回变量名与 masked 值，不会输出明文；
- 保存后平台会停止旧运行时，下次运行/自测时容器会按新 env 启动；
- 不要打印、复述或写入任何 env 明文到代码、`AGENTS.md`、`design.json`、fixture 或日志；
- 保留变量不能设置：`DATABASE_URL`、`PORT`、`HOST`、`REDIS_BROKER_ENABLED`、`OTEL_TARGETS`、
  `WORKER_COUNT`、`N_JOBS_PER_WORKER`、`BG_JOB_TIMEOUT_SECS`。

## 在 Agent 代码里读取

```python
import os

def call_service(query: str) -> dict:
    base = os.getenv("RAG_API_BASE", "").strip()
    key = os.getenv("RAG_API_KEY", "").strip()
    if not base or not key:
        return {"error": "missing RAG_API_BASE / RAG_API_KEY"}
    ...
```

- import 阶段不要读取 env 或创建连接，放在工具/节点函数内部；
- 缺 env 时返回明确错误或降级，不要静默编造结果；
- 本地自检（无 key 环境）也必须能 import 成功。

## 交付

- 设置好 env 后告诉用户变量名列表（不显示值），并提示下次运行/自测生效；
- 若同时改了代码，附「本轮总结」；本地验证用 `test`，完整 Agent 真实运行才在用户明确要求时用 `self-test`。
