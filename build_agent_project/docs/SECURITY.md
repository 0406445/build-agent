# SECURITY

单租户、自用部署的最小安全约定。

## 密钥

- 所有密钥放 `.env`（已 gitignore），仓库只提交 `.env.example`。
- Settings 里保存的密钥用 Fernet 加密后落 `secret.ciphertext`；接口只返回掩码（`****1234`）。
- 加密密钥来自 `SECRET_KEY`；**换值会导致旧密文无法解密**，生产必须设置并备份。
- 不要把 key 写进 `agent/` 代码或 `langgraph.json`。

## 容器

- 构建：临时上下文目录，`docker build` 只跑用户代码的依赖安装；不挂载 Docker socket 给 Builder 侧车。
- 图提取：`--network none --memory 1g --cpus 2 --pids-limit 256`。
- 工具测试：`--memory 512m --pids-limit 128`，30s 超时；需要联网所以保留 bridge。
- Aegra 运行时：每个版本一个容器，`127.0.0.1:<随机端口>` 映射，不暴露到公网；
  限制 `--memory 1g --cpus 2 --pids-limit 256`。
- Builder sidecar：只接受绝对路径 workspace，可配 `BUILDER_ALLOWED_ROOT` 限制在当前
  Agent 工作区目录（默认 `~/.agent-builder/workspaces`，由 Docker volume 映射）下；
  sidecar 本身不挂 Docker socket。
- API 进程**永不 import 用户代码**；所有用户代码执行都在容器里。

## 数据

- Control Plane 与 Aegra 使用不同 database（`builder` / `aegra`）。
- `secret`、`api_key` 不入日志；审计日志只记录动作和资源 ID。
- 删除项目会级联删除 agent/version/build/thread/run；`workspace_snapshot` 由清理脚本处理。

## 已知限制

- 单租户、无 RBAC；`CONTROL_PLANE_TOKEN` 为空时接口不鉴权，只适合本机/内网。
- 运行时容器没有 CPU/内存上限（契约 §10 待定），当前只限制构建与工具容器。
- 构建并发未做队列；同时点多次 Build 会并行跑 Docker。
