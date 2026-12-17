# Build Skills 索引

按需加载 `skills/<name>/SKILL.md`，不要一次全读。

| Skill | 何时用 |
|---|---|
| `kb-builder` | 需求分析、数据画像、KB 类型选择、Build Plan（来自 `offline/skills`） |
| `local-kb` | 本地 `.ragstudio` 建库/检索/问答/推送到服务器（来自 `offline/skills`） |
| `build-status` | 任何构建对话开始；判断卡点与下一步 |
| `upload-docs` | 上传/批量/去重/版本 |
| `process-docs` | 解析、清洗、切片、作业失败重试 |
| `clean-chunks` | 检查切片粒度与内容 |
| `label-kb` | 自动标注、QA、人工审核、一致性 |
| `configure-engines` | 六引擎开关、健康检查、建索引 |
| `debug-retrieval` | 召回 0 命中 / 答非所问 / 拒答定位 |
| `evaluate-kb` | 评测集、用例、hit@k/MRR/nDCG |
| `create-agent` | 发布 Agent、Key、配额、记忆 |
| `acceptance` | 对外问答验收、引用/拒答检查 |

## 通用约定

- 所有命令加 `--json`，便于读取结构化结果。
- 破坏性动作必须 `--confirm`，且先得到用户明确同意。
- 每次动作后重新 `ragctl status --json` 验证，不要凭记忆。
