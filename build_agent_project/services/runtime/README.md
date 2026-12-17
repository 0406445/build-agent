# services/runtime

Aegra 运行时骨架。Day 1 只验证「能加载 `agent-template` 并跑一条消息」。

## 本机启动

```bash
# 一次性安装 CLI（不要装 `aegra` 元包）
uv tool install aegra-cli

# 依赖先起来
make db-up        # 或在仓库根执行 docker compose -f infra/compose/docker-compose.yml up -d

cd services/runtime
cp .env.example .env
aegra dev          # 默认 http://localhost:2026
```

健康检查 / API 文档：

```bash
curl -s localhost:2026/health
open http://localhost:2026/docs
```

## 配置说明

- `aegra.json` 的 `graphs` 指向 `../../agent-template/agent/graph.py:graph`；
- `dependencies` 把 `agent-template` 加进 `sys.path`（不是 pip 依赖）；
- 配置路径相对 `aegra.json` 所在目录解析；
- Aegra 也兼容 `langgraph.json` 作为 fallback，但本项目统一用 `aegra.json`。

## 与契约的关系

- 每次 Build 生成一个不可变镜像；每个 Agent 版本起一个 Aegra 容器（`kind=draft|prod`）。
- 本文件只服务「开发期共享实例」，生产实例由 Control Plane 用版本镜像拉起。
- 详见 `docs/CONTRACTS.md` §8。
