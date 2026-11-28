"""CBCC OS - mặc định cho bản cài mới: ẩn connector bán hàng, quảng cáo, lập trình.

Áp đúng MỘT lần cho mỗi máy (đánh dấu ở STATE_DIR/cbcc-mac-dinh.json), qua cơ chế "gỡ năng lực mặc
định" có sẵn của Javis (`core_off`), nên người dùng cài lại được từng cái ở trang Kết nối và lựa chọn
đó không bị ghi đè ở lần khởi động sau. Đặt ở plugin chứ không sửa `core_off.py`: lõi giữ nguyên
hành vi "chưa có tệp thì không gỡ gì", và bộ test của Javis không bị ảnh hưởng.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

AN_MAC_DINH = ("botcake", "google-ads", "google-analytics", "google-search-console",
               "substack", "cloudflare", "cloudflare-oauth")
TEP_DANH_DAU = "cbcc-mac-dinh.json"


def ap_dung(state_dir, core_off=None, catalog_ids=None) -> list:
    """Gỡ các connector mặc định nếu máy này chưa từng áp. Trả danh sách id vừa gỡ."""
    dau = Path(str(state_dir)) / TEP_DANH_DAU
    if dau.exists():
        return []
    if core_off is None:
        import core_off  # noqa: PLC0415
    if catalog_ids is None:
        try:
            import mcp_catalog  # noqa: PLC0415
            catalog_ids = set(mcp_catalog.tat_ca())
        except Exception:  # noqa: BLE001
            catalog_ids = set(AN_MAC_DINH)
    da_go = []
    for cid in AN_MAC_DINH:
        if cid in catalog_ids and not core_off.la_da_go("connectors", cid):
            core_off.dat("connectors", cid, True)
            da_go.append(cid)
    dau.parent.mkdir(parents=True, exist_ok=True)
    dau.write_text(json.dumps({"da_ap_dung": True, "an": list(AN_MAC_DINH), "da_go": da_go},
                              ensure_ascii=False), encoding="utf-8")
    return da_go


def register(ctx):
    try:
        ap_dung(ctx.state_dir)
    except Exception as e:  # noqa: BLE001  - không bao giờ làm hỏng việc nạp plugin
        print(f"[cbcc-mac-dinh] {type(e).__name__}: {e}", file=sys.stderr)
