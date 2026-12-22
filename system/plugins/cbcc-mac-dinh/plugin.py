"""CBCC OS - mặc định cho bản cài mới: ẩn connector bán hàng, quảng cáo, lập trình.

Bộ màu CBCC OS (`bo-mau.css`, xanh hành chính, nền sáng): chép vào STATE_DIR/branding/theme.css, đường
giao diện riêng mà lõi đã có (main.py `_inject_brand_theme`), nên không sửa tệp nào của dashboard.

Kèm theo: tắt lời mời tự động "tặng sao cho Javis trên GitHub" (`settings.star_nudge.state = never`).
Lời mời đó nói về dự án gốc Javis OS; với cán bộ dùng CBCC OS nó gây nhầm. Nút ủng hộ thủ công vẫn còn.

Áp đúng MỘT lần cho mỗi máy (đánh dấu ở STATE_DIR/cbcc-mac-dinh.json), qua cơ chế "gỡ năng lực mặc
định" có sẵn của Civi (`core_off`), nên người dùng cài lại được từng cái ở trang Ứng dụng và lựa chọn
đó không bị ghi đè ở lần khởi động sau. Đặt ở plugin chứ không sửa `core_off.py`: lõi giữ nguyên
hành vi "chưa có tệp thì không gỡ gì", và bộ test của Civi không bị ảnh hưởng.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

AN_MAC_DINH = ("botcake", "google-ads", "google-analytics", "google-search-console",
               "substack", "cloudflare", "cloudflare-oauth")
TEP_DANH_DAU = "cbcc-mac-dinh.json"


def tat_moi_sao(config=None) -> bool:
    """Tắt lời mời tặng sao tự động nếu người dùng chưa từng chọn gì. Trả True khi vừa tắt."""
    if config is None:
        import config  # noqa: PLC0415
    st = (config.read_settings().get("star_nudge") or {}).get("state")
    if st in ("done", "never"):
        return False
    config.update_settings({"star_nudge": {"state": "never"}})
    return True


def ap_dung(state_dir, core_off=None, catalog_ids=None, config=None) -> list:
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
    try:
        tat_moi_sao(config)
    except Exception as e:  # noqa: BLE001
        print(f"[cbcc-mac-dinh] star_nudge: {type(e).__name__}: {e}", file=sys.stderr)
    dau.parent.mkdir(parents=True, exist_ok=True)
    dau.write_text(json.dumps({"da_ap_dung": True, "an": list(AN_MAC_DINH), "da_go": da_go},
                              ensure_ascii=False), encoding="utf-8")
    return da_go


TEP_BO_MAU = Path(__file__).resolve().parent / "bo-mau.css"
DAU_BO_MAU = "/* cbcc-os-bo-mau"


def dat_bo_mau(branding_dir) -> str:
    """Chép bộ màu CBCC OS vào branding/theme.css (lõi tự nạp tệp này sau mọi stylesheet).

    Chạy MỖI lần nạp plugin để bản mới của bộ màu tới được máy đã cài. Chỉ ghi khi chưa có tệp, hoặc tệp
    đang có là bộ màu CBCC OS (dòng đầu `/* cbcc-os-bo-mau`); theme.css do người quản trị tự viết thì giữ
    nguyên. Trả 'moi' | 'cap-nhat' | 'giu' | 'giu-cua-nguoi-dung'."""
    moi = TEP_BO_MAU.read_text(encoding="utf-8")
    dich = Path(str(branding_dir)) / "theme.css"
    if dich.is_file():
        cu = dich.read_text(encoding="utf-8", errors="replace")
        if cu == moi:
            return "giu"
        if not cu.startswith(DAU_BO_MAU):
            return "giu-cua-nguoi-dung"
        kq = "cap-nhat"
    else:
        kq = "moi"
    dich.parent.mkdir(parents=True, exist_ok=True)
    tam = dich.with_suffix(".css.tmp")
    tam.write_text(moi, encoding="utf-8")
    tam.replace(dich)
    return kq


def _thu_muc_branding(state_dir) -> Path:
    try:
        import config  # noqa: PLC0415
        return Path(config.BRANDING_DIR)
    except Exception:  # noqa: BLE001
        return Path(str(state_dir)) / "branding"


def register(ctx):
    try:
        ap_dung(ctx.state_dir)
    except Exception as e:  # noqa: BLE001  - không bao giờ làm hỏng việc nạp plugin
        print(f"[cbcc-mac-dinh] {type(e).__name__}: {e}", file=sys.stderr)
    try:
        dat_bo_mau(_thu_muc_branding(ctx.state_dir))
    except Exception as e:  # noqa: BLE001
        print(f"[cbcc-mac-dinh] bo-mau: {type(e).__name__}: {e}", file=sys.stderr)
