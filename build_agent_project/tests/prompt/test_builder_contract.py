"""Builder 提示词契约测试：关键规则不能悄悄丢。"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "builder-assets"
AGENTS = (ASSETS / "AGENTS.md").read_text(encoding="utf-8")
SKILLS = ASSETS / "skills"


def _skill(name: str) -> str:
    return (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")


def test_intent_routing_exists() -> None:
    assert "Intent Routing" in AGENTS
    for skill in (
        "agent-build",
        "design-agent",
        "realize-agent",
        "review-graph",
        "add-tool",
        "add-hitl",
        "add-rag",
        "add-mcp",
        "create-subgraph",
        "split-graph",
        "debug-build",
        "test",
        "self-test",
        "publish",
    ):
        assert f"`{skill}`" in AGENTS, f"route missing for {skill}"
        assert (SKILLS / skill / "SKILL.md").is_file()


def test_requirement_gate_removed_from_prompt() -> None:
    """需求摘要只作上下文参考：不再要求用户点确认按钮，也没有平台门禁。"""
    assert "需求摘要" in AGENTS
    assert "不需要用户点任何确认按钮" in AGENTS
    assert "platform_requirement.mjs" in AGENTS
    assert "confirmed_at" not in AGENTS
    assert "/requirement/confirm" not in AGENTS
    assert "平台门禁" not in AGENTS


def test_requirement_summary_is_injected_by_sidecar() -> None:
    sidecar = (ROOT / "services" / "builder" / "src" / "index.ts").read_text(encoding="utf-8")
    assert "[平台上下文]" in sidecar
    assert "需求摘要" in sidecar
    assert "平台门禁" not in sidecar
    assert "confirmed_at" not in sidecar


def test_self_review_contract() -> None:
    assert "该拆没拆" in AGENTS
    assert "review-graph" in AGENTS
    review = _skill("review-graph")
    for key in ("自审结论", "拆分点", "本轮已处理"):
        assert key in review


def test_turn_summary_contract() -> None:
    assert "本轮总结" in AGENTS
    for field in ("改了什么：", "改动文件：", "验证：", "下一步：", "自审："):
        assert field in AGENTS
    # 平台解析器必须同时认「本轮总结」「交付摘要」与旧「施工日志」
    builder = (ROOT / "apps" / "api" / "app" / "api" / "routes" / "builder.py").read_text(
        encoding="utf-8"
    )
    assert '"本轮总结"' in builder
    assert '"交付摘要"' in builder
    assert '"施工日志"' in builder


def test_task_board_contract() -> None:
    assert "任务表" in AGENTS
    assert "platform_tasks.mjs" in AGENTS
    assert (ASSETS / "tools" / "platform_tasks.mjs").is_file()


def test_single_feature_test_stays_local() -> None:
    """单独测试功能不走平台自测/调试页，只有完整 Agent 端到端测试才用 self-test。"""
    assert "单独测试某个功能" in AGENTS
    assert "不要走平台自测" in AGENTS
    self_test = _skill("self-test")
    assert "完整 Agent" in self_test
    assert "不要用本 skill" in self_test
    test_skill = _skill("test")
    assert "单独测试某个功能" in test_skill


def test_context_recovery_contract() -> None:
    assert "上下文恢复" in AGENTS
    assert "design.json" in AGENTS


def test_evidence_invariants() -> None:
    assert "验证与证据" in AGENTS
    assert "未验证" in AGENTS
    assert "evidence" in _skill("realize-agent")


def test_two_manuals_and_design_artifact() -> None:
    assert "两份说明书" in AGENTS
    assert "这个 Agent 自己的产品说明" in AGENTS

    template_agents = (ROOT / "agent-template-min" / "AGENTS.md").read_text(encoding="utf-8")
    assert "这个 Agent 做什么" in template_agents
    assert "如何扩展" in template_agents


def test_builder_rules_are_not_copied_into_workspace() -> None:
    sidecar = (ROOT / "services" / "builder" / "src" / "index.ts").read_text(encoding="utf-8")
    # 工作区 AGENTS.md 归 Agent；Builder 规则通过 instructions 注入
    assert "opencode.json" in sidecar
    assert '"AGENTS.md"' not in sidecar.split("ASSET_NAMES")[1].split(";")[0]


def test_design_contract_shape_documented() -> None:
    design_skill = _skill("design-agent")
    for key in ('"contract"', '"scenarios"', '"flows"', '"implementation_map"'):
        assert key in design_skill
    assert "implementation_map" in _skill("realize-agent")


def test_no_stale_template_baseline() -> None:
    """新建 Agent 基于 agent-template-min（4 节点 / TOOLS=[]），提示词不能再写旧模板基线。"""
    for text in (AGENTS, _skill("test"), _skill("debug-build"), _skill("add-tool")):
        assert "7 节点" not in text
        assert "7 7" not in text
        assert "cd agent-template" not in text
    for text in (
        _skill("test"),
        _skill("debug-build"),
        _skill("add-tool"),
        _skill("create-subgraph"),
    ):
        assert "research:planner" not in text
    assert "TOOLS = []" in AGENTS


def test_legacy_skills_are_not_misleading() -> None:
    # create-agent 是后来新增的合法 skill（子 Agent 协作）
    assert (SKILLS / "create-agent").exists()
    assert "`create-agent`" in AGENTS

    publish = _skill("publish")
    assert "curl -X" not in publish
    assert "POST" not in publish
    assert "由用户" in publish

    add_mcp = _skill("add-mcp")
    assert "暂不支持" in add_mcp
    assert "order_lookup" not in add_mcp
    assert "order_lookup" not in _skill("add-rag")


def test_hitl_does_not_bind_saver_in_platform_entry() -> None:
    assert "Aegra" in AGENTS
    assert "InMemorySaver" in AGENTS
    hitl = _skill("add-hitl")
    assert "不要" in hitl
    assert "Aegra" in hitl
