"""bundle 推送到服务器的集成测试（需要 API 运行）。"""

from __future__ import annotations

import os
import sys
import tempfile
import uuid
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from local_kb import bundle, ingest, store  # noqa: E402

BASE_URL = os.environ.get("RAG_API_URL", "http://localhost:7201/api")
MD = """# 退款政策

退款审核通过后，款项将在 3 个工作日内原路退回。支付宝与微信通常当天到账，银行卡最长 7 个工作日。
"""


def test_bundle_import_to_server():
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        docs = work / "docs"
        docs.mkdir()
        (docs / "refund.md").write_text(MD, encoding="utf-8")
        (docs / "logistics.txt").write_text("# 物流\n\n付款后 48 小时内发货。\n", encoding="utf-8")
        root = store.init_root(work / store.ROOT_NAME, "local-push")
        ingest.add_paths(root, [str(docs)])
        ingest.build(root, embed=False)
        out = work / "kb.bundle.zip"
        bundle.export_bundle(root, out)

        with httpx.Client(base_url=BASE_URL, timeout=120) as client:
            kb = client.post("/kbs", json={"name": f"pytest-local-{uuid.uuid4().hex[:8]}"})
            assert kb.status_code == 201, kb.text
            kb_id = kb.json()["id"]
            try:
                payload = out.read_bytes()
                dry = client.post(
                    f"/kbs/{kb_id}/imports",
                    params={"mode": "bundle", "dry_run": "true"},
                    files={"file": ("kb.bundle.zip", payload, "application/zip")},
                )
                assert dry.status_code == 200, dry.text
                preview = dry.json()
                assert preview["dry_run"] is True
                assert preview["documents"] == 2 and preview["created"] == 0

                imported = client.post(
                    f"/kbs/{kb_id}/imports",
                    params={"mode": "bundle", "dry_run": "false"},
                    files={"file": ("kb.bundle.zip", payload, "application/zip")},
                )
                assert imported.status_code == 200, imported.text
                result = imported.json()
                assert result["created"] == 2 and result["failed"] == 0, result
                assert result["chunks"] >= 2, result

                documents = client.get(f"/kbs/{kb_id}/documents")
                assert documents.status_code == 200
                names = {item["filename"] for item in documents.json()}
                assert {"refund.md", "logistics.txt"} <= names

                retrieval = client.post(
                    f"/kbs/{kb_id}/retrieval/test",
                    json={"query": "退款多久到账", "top_k": 5},
                )
                assert retrieval.status_code == 200, retrieval.text
                fused = (retrieval.json().get("stages") or {}).get("fused") or []
                assert fused, retrieval.text
            finally:
                client.delete(f"/kbs/{kb_id}")
