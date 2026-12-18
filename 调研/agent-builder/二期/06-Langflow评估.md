# 二期 06：Langflow 评估（当前不需要）

> 一期已经确认：用户写 LangGraph 代码，平台只读 `get_graph()` 展示图。  
> Langflow 不是当前需求；只有未来“可视化编辑”成为硬需求时，才重新评估。

---

## 1. 结论

- **当前不引入 Langflow**；
- 不做 Flow JSON → GraphSpec；
- 不 fork Langflow；
- 不做 Langflow MCP 工具（除非有明确场景）。

---

## 2. 如果未来要做，5 种方式

| 方式 | 说明 | 风险 |
|---|---|---|
| Langflow 单独用 | 最快可视化，但不是 LangGraph | 运行时分离 |
| Flow 作为 MCP/HTTP 工具 | Aegra/LangGraph 调 Flow | 两套运行时/Trace |
| Flow JSON → GraphSpec → LangGraph | 统一运行时 | 转换器高维护 |
| Langflow 内嵌 LangGraph 组件 | Langflow 当运行时 | 状态/流式分裂 |
| fork Langflow 画布 | 复用 UI | 维护成本最高 |

---

## 3. 重新评估的触发条件

1. 用户明确要求“拖拽编辑流程图”，而不只是查看；
2. 愿意接受两套运行时/转换器维护；
3. 一期 `get_graph()` 只读图无法满足；
4. 有足够前端/平台人力。

---

## 4. 建议

- 先用 React Flow 只读图 + 代码编辑（Monaco）满足“看图 + 改代码”；
- 如果只是“想看/想改代码”，不需要 Langflow；
- 如果真要“非开发者拖拽建图”，再评估 Langflow/自研画布。
