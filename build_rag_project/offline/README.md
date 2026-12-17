# Offline — 本地知识库

这个目录放 **本地优先** 的全部资产，不依赖 Docker / Postgres / FastAPI：

```text
offline/
  cli/ragctl              # 独立本地 CLI（也可以继续用 `ragctl local`）
  local_kb/               # 本地存储/解析/切片/检索/bundle
  skills/local-kb/        # 本地知识库 Skill
  skills/kb-builder/      # Builder Agent Skill（选型/规划/分步搭建）
  docs/LOCAL_KB.md        # 本地知识库完整说明
  docs/KB_BUILDER.md      # Builder Agent：方案、选型、Build Plan
  tests/test_local_kb.py  # 本地 + 服务器导入测试
```

## 安装（PyPI）

包名：`ragstudio-offline`；命令：`ragctl-local`（也提供 `ragstudio-local`）。

```bash
# 推荐：uv tool
uv tool install ragstudio-offline

# 或 pipx
pipx install ragstudio-offline

# 需要向量
uv tool install "ragstudio-offline[embed]"
```

安装后：

```bash
ragctl-local init --name project-kb
ragctl-local add ./docs
ragctl-local build
ragctl-local search "退款多久到账" --json
```

## 先做方案，再建库

```bash
ragctl-local catalog --json
ragctl-local plan ./data --goal "客服任务执行知识库" --save build-plan.json
```

`catalog` 返回平台支持的 KB 类型/引擎；`plan` 扫描数据并给出推荐。
详见 [`docs/KB_BUILDER.md`](docs/KB_BUILDER.md)。

## 快速开始

```bash
cd offline
./cli/ragctl --path .. init --name project-kb
./cli/ragctl --path .. add ../docs
./cli/ragctl --path .. build
./cli/ragctl --path .. search "退款多久到账" --json
./cli/ragctl --path .. ask "退款多久到账？" --json
```

或者安装后直接：

```bash
ragctl-local init --name project-kb
ragctl-local add ./docs
ragctl-local build
```

仓库内也可以：

```bash
ragctl local init --name project-kb
```

两者行为一致：`ragctl local` 会委托到 `offline/local_kb`。

## 推送到服务器

```bash
./cli/ragctl push \
  --server http://localhost:7201/api \
  --target-kb <server_kb_id> \
  --dry-run

./cli/ragctl push \
  --server http://localhost:7201/api \
  --target-kb <server_kb_id> \
  --confirm
```

- `--mode bundle`（默认）：推本地构建产物，服务器直接索引；
- `--mode source`：推原始文件，服务器重新构建；
- `--prune`：删除服务器上本地已不存在的文档；
- `--with-embeddings`：携带本地向量（模型/维度一致时）。

详见 [`docs/LOCAL_KB.md`](docs/LOCAL_KB.md)。

## 发布到 PyPI

```bash
cd offline
cp .env.publish.example .env.publish
# 编辑 .env.publish，填入 UV_PUBLISH_TOKEN
./scripts/publish.sh --dry-run          # 只构建 + 检查
./scripts/publish.sh                    # 正式 PyPI
./scripts/publish.sh --test             # TestPyPI
```

`.env.publish` 已被 gitignore；脚本会自动读取，不会打印 token。

发布前会跑本地测试、`uv build`、`twine check`。
也可以推送 tag `ragstudio-offline-v0.1.0`，由 `.github/workflows/publish-ragstudio-offline.yml` 发布（支持 PyPI trusted publishing 或 `PYPI_API_TOKEN`）。

## 依赖

- Markdown / TXT：无额外依赖；
- PDF：`pypdf`；
- DOCX：`python-docx`；XLSX：`openpyxl`；PPTX：`python-pptx`；HTML：标准库；
- 向量：`fastembed`（没有时用 `build --no-embed`）；
- `ask` 的 LLM：任意 OpenAI 兼容接口，配 `RAG_LLM_BASE_URL / RAG_LLM_API_KEY / RAG_LLM_MODEL`。

## Skill

`skills/local-kb/SKILL.md`：

- 发现 `.ragstudio/`；
- 没有就 init；
- add/build/search/ask；
- 构建完询问是否 push；
- 推送先 dry-run，再 confirm；
- 回答必须带文件/标题引用。

Build Agent sidecar 会把 `offline/skills` 合并进 workspace 的 `skills/`，所以 Build Chat 也能用。
