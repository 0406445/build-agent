"""本地知识库构建/检索/导出回归（不需要服务器）。"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from local_kb import bundle, ingest, search, store  # noqa: E402

MD = """# 退款政策

退款审核通过后，款项将在 3 个工作日内原路退回。支付宝与微信通常当天到账，银行卡最长 7 个工作日。

## 退货

签收后 7 天内可以申请无理由退货。
"""


def test_local_build_search_and_bundle():
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        docs = work / "docs"
        docs.mkdir()
        (docs / "refund.md").write_text(MD, encoding="utf-8")
        (docs / "logistics.txt").write_text("# 物流\n\n付款后 48 小时内发货。\n", encoding="utf-8")

        root = store.init_root(work / store.ROOT_NAME, "local-test")
        added = ingest.add_paths(root, [str(docs)])
        assert added["added"] == 2, added
        built = ingest.build(root, embed=False)
        assert built["documents"] == 2 and built["chunks"] >= 2, built

        result = search.search(root, "退款多久到账")
        assert result["hits"], result
        assert result["hits"][0]["filename"] == "refund.md"

        out = work / "kb.bundle.zip"
        exported = bundle.export_bundle(root, out)
        assert exported["documents"] == 2 and exported["chunks"] >= 2
        assert out.is_file()
