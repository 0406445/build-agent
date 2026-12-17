"""catalog / plan 回归。"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from local_kb import catalog, plan  # noqa: E402


def test_catalog_contains_supported_types():
    data = catalog.catalog()
    ids = {item["id"] for item in data["kb_types"]}
    assert {"faq_qa", "task_playbook", "case_memory", "hybrid_task"} <= ids
    engines = {item["name"] for item in data["engines"]}
    assert {"pg_bm25", "pg_vector", "graphrag", "pageindex"} <= engines


def test_plan_detects_task_case():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        derived = root / "derived"
        derived.mkdir()
        (derived / "tickets.jsonl").write_text(
            json.dumps(
                {
                    "ticketId": "T1",
                    "subject": "SO order",
                    "inferredBusinessAction": "CREATE_OUTBOUND",
                    "wmsEntitiesFound": {"DN": ["DN-1"], "LOAD": ["LOAD-1"]},
                    "finalStatus": "Solved",
                }
            )
            + "\n",
            encoding="utf-8",
        )
        (derived / "messages.jsonl").write_text(
            json.dumps({"ticketId": "T1", "messageId": "M1", "bodyClean": "please create order"})
            + "\n",
            encoding="utf-8",
        )
        (derived / "qa_pairs.jsonl").write_text(
            json.dumps({"qaPairId": "T1_M1_M2", "questionMessageId": "M1", "answerMessageId": "M2"})
            + "\n",
            encoding="utf-8",
        )
        (derived / "branches").mkdir()
        (derived / "branches" / "SANS_SO.json").write_text(
            json.dumps({"patternCode": "SANS_SO", "intentCode": "CREATE_OUTBOUND"}),
            encoding="utf-8",
        )
        (root / "attachments").mkdir()
        (root / "attachments" / "bol.pdf").write_bytes(b"%PDF-1.4")

        result = plan.build_plan(root, "客服任务执行知识库")
        rec = result["recommendation"]
        assert result["data_profile"]["data_shape"] == "task_case"
        assert rec["kb_type"] == "hybrid_task"
        assert any(item["type"] == "task_playbook" for item in rec["components"])
        assert any(item["type"] == "case_memory" for item in rec["components"])
        assert "pg_bm25" in rec["engines"] and "pg_vector" in rec["engines"]
        text = plan.plan_summary(result)
        assert "hybrid_task" in text and "task_playbook" in text
