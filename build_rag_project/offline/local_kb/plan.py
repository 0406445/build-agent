"""数据画像 + Build Plan 推荐。

目标：让 Builder Agent 先“看懂数据”，再在平台支持的 KB 类型里做选择，
最后产出可确认、可执行、可评测的结构化计划。
"""

from __future__ import annotations

import json
import os
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".ragstudio", ".idea", ".vscode"}

TEXT_EXT = {".md", ".markdown", ".txt", ".rst"}
JSON_EXT = {".json"}
JSONL_EXT = {".jsonl", ".ndjson"}
PDF_EXT = {".pdf"}
OFFICE_EXT = {".docx", ".doc", ".xlsx", ".xls", ".xlsm", ".xlsb", ".csv", ".pptx", ".ods"}
TABLE_EXT = {".xlsx", ".xls", ".xlsm", ".xlsb", ".csv", ".ods"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".heic", ".bmp", ".tif", ".tiff"}
ARCHIVE_EXT = {".zip", ".tar", ".gz", ".7z", ".rar"}

TASK_KEYS = {
    "inferredBusinessAction",
    "inferredBusinessActionDesc",
    "wmsEntitiesFound",
    "intentCode",
    "patternCode",
    "requiredSlots",
    "slotTemplate",
    "answerPlan",
}
QA_KEYS = {"qaPairId", "questionMessageId", "answerMessageId", "question", "answer", "unanswered"}
TICKET_KEYS = {"ticketId", "messageId", "messages", "audit_logs", "subject", "bodyClean"}
ATTACHMENT_KEYS = {"attachmentId", "mimeType", "localPath", "docType", "attachmentCount"}
LABEL_KEYS = {"answerType", "labelSource", "finalStatus", "intentCode", "patternCode", "confidence"}


def _decode(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _language(text: str) -> str:
    cjk = sum(1 for char in text if "\u4e00" <= char <= "\u9fff")
    latin = sum(1 for char in text if char.isascii() and char.isalpha())
    total = cjk + latin
    if total == 0:
        return "unknown"
    share = cjk / total
    if share >= 0.6:
        return "zh"
    if share <= 0.1:
        return "en"
    return "mixed"


def _read_head(path: Path, limit: int = 8192) -> str:
    try:
        with path.open("rb") as handle:
            return _decode(handle.read(limit))
    except OSError:
        return ""


def _jsonl_keys(path: Path, limit: int = 3) -> tuple[set[str], list[Any]]:
    keys: set[str] = set()
    values: list[Any] = []
    try:
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            for _ in range(limit):
                line = handle.readline()
                if not line:
                    break
                try:
                    item = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(item, dict):
                    keys.update(item.keys())
                    values.append(item)
    except OSError:
        pass
    return keys, values


def _json_keys(path: Path) -> tuple[set[str], list[Any]]:
    try:
        if path.stat().st_size > 4 * 1024 * 1024:
            # 大 JSON 无法只读片段安全解析，跳过采样（避免拿到半截 JSON 误判）
            return set(), []
        text = path.read_text(encoding="utf-8", errors="replace")
        data = json.loads(text)
    except Exception:
        return set(), []
    if isinstance(data, dict):
        return set(data.keys()), [data]
    if isinstance(data, list) and data and isinstance(data[0], dict):
        return set(data[0].keys()), data[:2]
    return set(), []


def _group(ext: str) -> str:
    if ext in TEXT_EXT:
        return "text"
    if ext in JSONL_EXT:
        return "jsonl"
    if ext in JSON_EXT:
        return "json"
    if ext in PDF_EXT:
        return "pdf"
    if ext in OFFICE_EXT:
        return "office"
    if ext in IMAGE_EXT:
        return "image"
    if ext in ARCHIVE_EXT:
        return "archive"
    return "other"


def profile_path(path: str | Path, *, max_files: int = 80_000) -> dict[str, Any]:
    root = Path(path).expanduser().resolve()
    if not root.exists():
        raise FileNotFoundError(f"路径不存在：{root}")

    files: list[Path] = []
    truncated = False
    if root.is_file():
        files = [root]
    else:
        for current, dirs, names in os.walk(root):
            dirs[:] = [name for name in dirs if name not in SKIP_DIRS and not name.startswith(".")]
            for name in names:
                if name.startswith("."):
                    continue
                files.append(Path(current) / name)
                if len(files) >= max_files:
                    truncated = True
                    break
            if len(files) >= max_files:
                break

    total_bytes = 0
    ext_counts: Counter[str] = Counter()
    group_counts: Counter[str] = Counter()
    group_sizes: Counter[str] = Counter()
    samples: dict[str, list[Path]] = defaultdict(list)
    for file_path in files:
        try:
            size = file_path.stat().st_size
        except OSError:
            continue
        total_bytes += size
        ext = file_path.suffix.lower() or "(none)"
        group = _group(ext)
        ext_counts[ext] += 1
        group_counts[group] += 1
        group_sizes[group] += size
        if len(samples[group]) < 3:
            samples[group].append(file_path)

    keys: set[str] = set()
    sample_values: list[Any] = []
    texts: list[str] = []
    file_names = [item.name.lower() for item in files[:5000]]

    for group in ("jsonl", "json", "text"):
        for sample in samples.get(group, []):
            if group == "jsonl":
                sample_keys, values = _jsonl_keys(sample)
            elif group == "json":
                sample_keys, values = _json_keys(sample)
            else:
                sample_keys, values = set(), []
                texts.append(_read_head(sample, 4000))
            keys.update(sample_keys)
            sample_values.extend(values)

    # 顶层目录名也是信号（branches / answer_spec / attachments）；只取相对路径，避免父目录名误判
    dir_names: set[str] = set()
    for item in files[:5000]:
        try:
            relative = item.relative_to(root)
        except ValueError:
            relative = Path(item.name)
        dir_names.update(part.lower() for part in relative.parts[:-1])
    names_blob = " ".join(file_names) + " " + " ".join(dir_names)

    has_actions = bool(keys & TASK_KEYS) or any(word in names_blob for word in ("branch", "playbook", "answer_spec"))
    has_qa = bool(keys & QA_KEYS) or ("qapair" in names_blob) or ("qa_pairs" in names_blob)
    has_tickets = bool(keys & TICKET_KEYS) or any(word in names_blob for word in ("ticket", "timeline", "message"))
    has_attachments = bool(keys & ATTACHMENT_KEYS) or group_counts["pdf"] + group_counts["image"] + group_counts["office"] > 0
    has_tables = any(ext_counts.get(ext, 0) > 0 for ext in TABLE_EXT) or any(
        word in names_blob for word in ("xlsx", "csv", "packing", "bol", "invoice", "label")
    )
    has_rules = any(word in names_blob for word in ("branch", "answer_spec", "playbook", "pattern", "scorecard", "policy", "rules"))
    has_labels = bool(keys & LABEL_KEYS) or any(word in names_blob for word in ("label", "solved", "quality", "scorecard"))
    has_conversations = has_tickets and ("message" in names_blob or "body" in keys or "messages" in keys)

    language_text = "\n".join(texts)
    if not language_text:
        language_text = " ".join(str(value)[:200] for value in sample_values[:5])
    language = _language(language_text)

    total_files = len(files)
    attachment_groups = group_counts["pdf"] + group_counts["image"] + group_counts["office"]
    attachment_ratio = round(attachment_groups / total_files, 3) if total_files else 0.0

    if has_actions and (has_tickets or has_conversations or has_attachments):
        data_shape = "task_case"
    elif has_qa:
        data_shape = "qa"
    elif group_counts["pdf"] + group_counts["office"] > total_files * 0.3:
        data_shape = "document_or_table"
    elif group_counts["text"]:
        data_shape = "document"
    else:
        data_shape = "mixed"

    signals = {
        "has_actions": has_actions,
        "has_qa": has_qa,
        "has_tickets": has_tickets,
        "has_conversations": has_conversations,
        "has_attachments": has_attachments,
        "has_tables": has_tables,
        "has_rules": has_rules,
        "has_labels": has_labels,
    }

    return {
        "root": str(root),
        "total_files": total_files,
        "truncated": truncated,
        "total_bytes": total_bytes,
        "total_mb": round(total_bytes / 1024 / 1024, 1),
        "group_counts": dict(group_counts),
        "group_sizes_mb": {key: round(value / 1024 / 1024, 1) for key, value in group_sizes.items()},
        "ext_top": dict(ext_counts.most_common(15)),
        "attachment_ratio": attachment_ratio,
        "language": language,
        "data_shape": data_shape,
        "signals": signals,
        "structured_keys": sorted(keys)[:80],
    }


def _goal_has(goal: str, words: tuple[str, ...]) -> bool:
    lower = goal.lower()
    return any(word in lower for word in words)


def recommend(profile: dict[str, Any], goal: str) -> dict[str, Any]:
    signals = profile["signals"]
    shape = profile["data_shape"]
    task_goal = _goal_has(goal, ("客服", "任务", "工单", "建单", "执行", "ticket", "action", "workflow"))
    qa_goal = _goal_has(goal, ("问答", "faq", "客服回答", "知识问答"))
    docs_goal = _goal_has(goal, ("手册", "合同", "文档", "sop", "policy", "制度"))

    components: list[dict[str, Any]] = []
    if signals["has_actions"] or signals["has_rules"] or task_goal:
        components.append(
            {
                "type": "task_playbook",
                "source": "branches / answer_spec / action catalog",
                "priority": 1,
                "note": "先入库触发条件、必填 slots、执行步骤、回复模板",
            }
        )
    if signals["has_tickets"] or signals["has_conversations"]:
        components.append(
            {
                "type": "case_memory",
                "source": "tickets / messages / timelines",
                "priority": 2,
                "note": "按 ticket/message 组织，保留 action/status/metadata",
            }
        )
    if signals["has_qa"]:
        components.append(
            {
                "type": "qa_pairs",
                "source": "qa_pairs",
                "priority": 3,
                "note": "作为任务对话片段，不单独当主库",
            }
        )
    if signals["has_attachments"] or signals["has_tables"]:
        components.append(
            {
                "type": "table_records",
                "source": "attachments: BOL / PO / PACKING_LIST / LABEL",
                "priority": 4,
                "note": "只处理与任务相关的附件；先表格/文本，图片 OCR 后置",
            }
        )

    if signals["has_actions"] and signals["has_tickets"]:
        kb_type = "hybrid_task"
        confidence = 0.86
    elif signals["has_qa"] and not signals["has_actions"]:
        kb_type = "faq_qa"
        confidence = 0.82
    elif docs_goal or profile["group_counts"].get("pdf", 0) + profile["group_counts"].get("office", 0) > profile["total_files"] * 0.4:
        kb_type = "document_manual"
        confidence = 0.72
    elif signals["has_tables"]:
        kb_type = "table_records"
        confidence = 0.68
    else:
        office_like = profile["group_counts"].get("pdf", 0) + profile["group_counts"].get("office", 0)
        if signals["has_tickets"]:
            kb_type, confidence = "case_memory", 0.58
        elif office_like > profile["group_counts"].get("text", 0):
            kb_type, confidence = "document_manual", 0.6
        else:
            kb_type, confidence = "faq_qa", 0.58

    if qa_goal and signals["has_qa"] and not signals["has_actions"]:
        kb_type = "faq_qa"
        confidence = max(confidence, 0.8)

    engines = ["pg_bm25", "pg_vector"]
    optional_engines: list[str] = []
    if profile["group_counts"].get("pdf", 0) > 50 or docs_goal:
        optional_engines.extend(["pageindex", "sag2"])
    if signals["has_actions"] and signals["has_tickets"]:
        optional_engines.append("graphrag")

    metadata = ["source", "language"]
    if signals["has_actions"]:
        metadata += ["intentCode", "inferredBusinessAction", "patternCode", "wmsEntities", "confidence"]
    if signals["has_tickets"]:
        metadata += ["ticketId", "department", "finalStatus", "createdAt"]
    if signals["has_attachments"]:
        metadata += ["docType", "attachmentRole", "ticketId", "messageId"]
    if signals["has_labels"]:
        metadata += ["answerType", "labelSource"]

    risks: list[str] = []
    if profile["attachment_ratio"] >= 0.25:
        risks.append("附件占比高，必须先做选择性解析，避免噪音和构建时间失控")
    if profile["total_files"] > 10000:
        risks.append("文件量大，建议先抽样子集验证，再全量")
    if signals["has_labels"]:
        risks.append("标签可能来自 heuristic，需要抽样人工确认，不能直接当 ground truth")
    if signals["has_actions"] and not signals["has_rules"]:
        risks.append("有任务动作但缺少明确 Playbook/规则，需要先从案例中归纳")
    if profile["language"] == "en":
        risks.append("英文数据建议评估 embedding 模型；默认中文模型可能不是最优")

    if kb_type == "hybrid_task":
        eval_queries = [
            "客户发来订单和附件，这单应该做什么任务？",
            "这个任务还缺哪些必填信息？",
            "上次类似任务是怎么处理的？",
            "这类附件应该建 DN 还是 RN？",
        ]
        next_steps = [
            "先把 branches/answer_spec 转成 Playbook 文档",
            "再导出一批高频任务案例（如 CREATE_OUTBOUND / CREATE_DN）",
            "附件先只处理 BOL/PO/Packing List",
            "建本地 KB，跑 20-50 个真实任务问题评测",
        ]
    elif kb_type == "faq_qa":
        eval_queries = ["退款多久到账？", "怎么申请发票？", "资料不足时是否能拒答？"]
        next_steps = ["抽取 answered QA", "按问答切块", "建 BM25+向量", "跑 hit@k/MRR"]
    elif kb_type == "document_manual":
        eval_queries = ["文档里关于 X 的规定是什么？", "这个流程分几步？"]
        next_steps = ["按标题/页码切分", "评估 PageIndex/SAG2", "检查扫描件 OCR"]
    else:
        eval_queries = ["这类问题以前怎么处理？", "相关字段/单号是什么？"]
        next_steps = ["先抽样建库", "确认检索粒度", "再全量"]

    return {
        "kb_type": kb_type,
        "confidence": confidence,
        "reason": [
            f"data_shape={shape}",
            f"actions={signals['has_actions']}, tickets={signals['has_tickets']}, attachments={signals['has_attachments']}, qa={signals['has_qa']}",
            f"goal={goal}",
        ],
        "components": components,
        "engines": engines,
        "optional_engines": optional_engines,
        "chunking": {
            "task_playbook": "section",
            "case_memory": "ticket_message",
            "qa_pairs": "qa_pair",
            "table_records": "row_or_table",
        },
        "metadata": sorted(set(metadata)),
        "risks": risks,
        "eval_queries": eval_queries,
        "next_steps": next_steps,
    }


def build_plan(path: str | Path, goal: str) -> dict[str, Any]:
    profile = profile_path(path)
    recommendation = recommend(profile, goal)
    return {
        "version": "1",
        "goal": goal,
        "data_profile": profile,
        "recommendation": recommendation,
    }


def plan_summary(plan: dict[str, Any]) -> str:
    profile = plan["data_profile"]
    rec = plan["recommendation"]
    lines = [
        f"数据：{profile['root']}",
        f"规模：{profile['total_files']} 文件 / {profile['total_mb']} MB / 语言 {profile['language']}",
        f"画像：{profile['data_shape']}  信号 " + ", ".join(k for k, v in profile["signals"].items() if v),
        f"推荐：{rec['kb_type']}（置信度 {rec['confidence']}）",
        "理由：" + "；".join(rec["reason"]),
        "组件：",
    ]
    for component in rec["components"]:
        lines.append(f"  - {component['type']}（{component['source']}）")
    lines.append("引擎：" + ", ".join(rec["engines"]) + (f"（可选 {', '.join(rec['optional_engines'])}）" if rec["optional_engines"] else ""))
    if rec["risks"]:
        lines.append("风险：")
        lines += [f"  ! {risk}" for risk in rec["risks"]]
    lines.append("下一步：")
    lines += [f"  {index}. {step}" for index, step in enumerate(rec["next_steps"], start=1)]
    return "\n".join(lines)
