"""CBCC OS - Hồ sơ công vụ: khai báo đơn vị, chức vụ, vị trí việc làm, lĩnh vực; đề xuất bộ công cụ.

Vì sao là plugin
----------------
Civi tìm hiểu người dùng dần qua trò chuyện. CBCC OS đảo lại: người dùng khai báo hồ sơ có cấu
trúc ngay từ đầu, và hệ thống dựa vào đó chọn skill, quyền trong quy trình. Toàn bộ nằm ở đây để
không phải sửa lõi:
- Tool `cbcc_ho_so` (op=xem | luu | danh_muc) cho mọi engine.
- Trang `/ext/cbcc-ho-so/`: màn hình khai báo 6 bước, trình hướng dẫn cài đặt chuyển thẳng tới đây.

Hồ sơ đi vào ngữ cảnh mọi lượt chat qua bộ nhớ có sẵn của Civi: plugin ghi
`memory/facts/ho-so-cong-vu.md` và một dòng trỏ tới nó trong `memory/MEMORY.md` (được nạp sẵn vào
mọi câu hỏi). Bản có cấu trúc nằm ở `<brain>/Javis/cbcc/ho-so.json`, kèm lịch sử thay đổi.

Bậc chức vụ tra theo Quy định 368-QĐ/TW (danh-muc.json), Hà Nội và TP.HCM cao hơn nơi khác 1 bậc.
Người kiêm nhiệm: bậc và quyền theo chức vụ cao nhất, bộ công cụ hợp nhất từ mọi chức vụ.
Không lưu số CCCD, điện thoại cá nhân, sức khỏe, gia đình.
"""
from __future__ import annotations

import json
import re
import time
import unicodedata
from pathlib import Path

GOC = Path(__file__).resolve().parent
DANH_MUC = json.loads((GOC / "danh-muc.json").read_text(encoding="utf-8"))
TEP_JSON = ("Javis", "cbcc", "ho-so.json")
TEP_MD = ("memory", "facts", "ho-so-cong-vu.md")
DONG_MEMORY = "- [Hồ sơ công vụ](facts/ho-so-cong-vu.md) - đơn vị, chức vụ, vị trí việc làm, lĩnh vực, quyền trong quy trình"
THU_TU_QUYEN = {"soan-thao": 0, "duyet-phong": 1, "chu-tri": 2}
TRUONG_CHU = ("don_vi", "tinh", "khoi", "co_quan", "vi_tri_viec_lam", "zalo_chinh", "ho_ten", "chuc_vu_khac")
TOI_DA_CHU = 200


def _khong_dau(s: str) -> str:
    s = unicodedata.normalize("NFD", str(s or "").lower()).replace("đ", "d")
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def la_hn_hcm(tinh: str) -> bool:
    t = re.sub(r"[^a-z0-9]", "", _khong_dau(tinh))
    return any(k in t for k in ("hanoi", "hochiminh", "tphcm", "hcm", "saigon"))


def _chuc_vu(ma: str) -> dict | None:
    return next((c for c in DANH_MUC["chuc_vu"] if c["ma"] == ma), None)


def _vai_tro(ma: str) -> dict | None:
    return next((v for v in DANH_MUC.get("vai_tro") or [] if v["ma"] == ma), None)


def goi_y_vai_tro(hs: dict) -> str:
    """Mã vai trò gợi ý theo chức vụ cao nhất có trong bảng gợi ý; "" nếu không có (công chức tự chọn)."""
    bang = DANH_MUC.get("vai_tro_theo_chuc_vu") or {}
    cac = [c for c in (_chuc_vu(m) for m in hs.get("chuc_vu") or []) if c and c["ma"] in bang]
    if not cac:
        return ""
    vung = "hn_hcm" if la_hn_hcm(hs.get("tinh", "")) else "khac"
    cao = min(cac, key=lambda c: (c["bac"].get(vung) or 99, -THU_TU_QUYEN[c["quyen"]]))
    return bang[cao["ma"]]


def chuan_hoa(dau_vao: dict) -> tuple[dict, list]:
    """Kiểm và làm sạch dữ liệu khai báo. Trả (hồ sơ, danh sách lỗi)."""
    d = dau_vao if isinstance(dau_vao, dict) else {}
    hs, loi = {}, []
    for k in TRUONG_CHU:
        hs[k] = re.sub(r"\s+", " ", str(d.get(k) or "")).strip()[:TOI_DA_CHU]
    ma_khoi = {k["ma"] for k in DANH_MUC["khoi"]}
    if hs["khoi"] and hs["khoi"] not in ma_khoi:
        loi.append("Khối không hợp lệ")
    cv = d.get("chuc_vu") or []
    cv = [cv] if isinstance(cv, str) else list(cv)
    hs["chuc_vu"] = [str(m) for m in dict.fromkeys(str(m).strip() for m in cv) if _chuc_vu(str(m))]
    if len(hs["chuc_vu"]) != len([m for m in cv if str(m).strip()]):
        loi.append("Có chức vụ không có trong danh mục")
    lv = d.get("linh_vuc") or []
    lv = [lv] if isinstance(lv, str) else list(lv)
    hs["linh_vuc"] = [re.sub(r"\s+", " ", str(x)).strip()[:80] for x in lv if str(x).strip()][:12]
    hs["vtvl_xac_nhan"] = d.get("vtvl_xac_nhan") is True
    vt = str(d.get("vai_tro") or "").strip()
    hs["vai_tro"] = vt if _vai_tro(vt) else ""
    # Người dùng chủ động chọn "Chưa chọn": không áp vai trò gợi ý theo chức vụ.
    hs["bo_goi_y_vai_tro"] = d.get("bo_goi_y_vai_tro") is True and not hs["vai_tro"]
    if vt and not hs["vai_tro"]:
        loi.append("Vai trò không có trong danh mục")
    for k, ten in (("don_vi", "đơn vị"), ("tinh", "tỉnh/thành phố"), ("khoi", "khối")):
        if not hs[k]:
            loi.append(f"Chưa khai {ten}")
    if not hs["chuc_vu"] and not hs["chuc_vu_khac"]:
        loi.append("Chưa chọn chức vụ")
    return hs, loi


def phan_tich(hs: dict) -> dict:
    """Bậc, quyền, bộ công cụ suy ra từ hồ sơ."""
    vung = "hn_hcm" if la_hn_hcm(hs.get("tinh", "")) else "khac"
    cac = [c for c in (_chuc_vu(m) for m in hs.get("chuc_vu") or []) if c]
    bac_cac = [c["bac"][vung] for c in cac if c["bac"].get(vung)]
    bac = min(bac_cac) if bac_cac else None                # bậc nhỏ hơn = cao hơn
    quyen = max((c["quyen"] for c in cac), key=lambda q: THU_TU_QUYEN[q], default="soan-thao")
    cac_quyen = {c["quyen"] for c in cac} or {"soan-thao"}
    linh_vuc = set(hs.get("linh_vuc") or [])
    cac_cv = {c["ma"] for c in cac}
    bo, agents = {}, {}
    for luat in DANH_MUC["ban_do_nang_luc"]:
        khi = luat["khi"]
        if khi.get("quyen") and not (cac_quyen & set(khi["quyen"])):
            continue
        if khi.get("linh_vuc") and not (linh_vuc & set(khi["linh_vuc"])):
            continue
        if khi.get("chuc_vu") and not (cac_cv & set(khi["chuc_vu"])):
            continue
        for s in luat["skills"]:
            bo.setdefault(s, luat["ly_do"])
        for ag in luat.get("agents") or []:
            agents.setdefault(ag, luat["ly_do"])
    ma_vt = hs.get("vai_tro") or ("" if hs.get("bo_goi_y_vai_tro") else goi_y_vai_tro(hs))
    vt = _vai_tro(ma_vt)
    tro_ly = ({"ma": vt["ma"], "ten": vt["ten"], "agent": vt["agent"],
               "nguon": "chon" if hs.get("vai_tro") else "goi_y"} if vt else None)
    return {"vung": vung, "bac": bac, "quyen": quyen, "mo_ta_quyen": DANH_MUC["quyen"][quyen],
            "bo_cong_cu": [{"skill": s, "ly_do": l} for s, l in bo.items()], "tro_ly": tro_ly,
            "agent_goi_y": [{"agent": ag, "ly_do": l} for ag, l in agents.items()]}


def trang_thai_agent(root, tro_ly: dict | None) -> dict | None:
    if not tro_ly:
        return None
    da = False
    if root:
        for sub in ("agents", "Javis/agents"):
            if (Path(str(root)) / sub / f"{tro_ly['agent']}.md").is_file():
                da = True
                break
    return {**tro_ly, "da_cai": da}


def _agent_da_cai(root, slug: str) -> bool:
    return bool(root) and any((Path(str(root)) / sub / f"{slug}.md").is_file() for sub in ("agents", "Javis/agents"))


def trang_thai_agents(root, ds: list) -> list:
    return [{**m, "da_cai": _agent_da_cai(root, m["agent"])} for m in ds or []]


def _cau_agents(ds: list) -> str:
    if not ds:
        return ""
    return "\nAgent gợi ý theo chức vụ: " + "; ".join(
        f"`{m['agent']}` ({'đã cài' if m.get('da_cai') else 'chưa cài: cập nhật gói CBCC OS cơ bản ở Civi Store'})"
        f" - {m['ly_do']}" for m in ds) + "."


def trang_thai_skill(root, bo: list) -> list:
    goc = Path(str(root)) / "skills" if root else None
    ra = []
    for m in bo:
        da = bool(goc) and ((goc / m["skill"] / "SKILL.md").is_file() or (goc / ".disabled" / m["skill"]).is_dir())
        ra.append({**m, "da_cai": da})
    return ra


def _ten_cv(hs) -> str:
    ten = [_chuc_vu(m)["ten"] for m in hs.get("chuc_vu") or []]
    if hs.get("chuc_vu_khac"):
        ten.append(hs["chuc_vu_khac"] + " (tự khai)")
    return "; ".join(ten) or "chưa khai"


def viet_md(hs: dict, pt: dict, ngay: str, lich_su: list) -> str:
    bac = f"Nhóm IV, Bậc {pt['bac']} theo QĐ 368-QĐ/TW" if pt["bac"] else "không thuộc danh mục QĐ 368, xác định theo vị trí việc làm"
    khoi = next((k["ten"] for k in DANH_MUC["khoi"] if k["ma"] == hs["khoi"]), hs["khoi"])
    vtvl = hs["vi_tri_viec_lam"] or "chưa khai"
    if hs["vi_tri_viec_lam"]:
        vtvl += " (theo danh mục đơn vị)" if hs["vtvl_xac_nhan"] else " (tự khai, chưa xác nhận)"
    dong = [
        "---", "type: user", f"created: {lich_su[0]['ngay'] if lich_su else ngay}", f"updated: {ngay}", "---",
        "Hồ sơ công vụ (CBCC OS, khai qua trang Hồ sơ công vụ hoặc tool cbcc_ho_so):",
        f"- Đơn vị: {hs['don_vi']}, {hs['tinh']}",
        f"- Khối, cơ quan: {khoi}" + (f" - {hs['co_quan']}" if hs["co_quan"] else ""),
        f"- Chức vụ: {_ten_cv(hs)} ({bac})",
        f"- Vị trí việc làm: {vtvl}",
    ]
    tl = pt.get("tro_ly")
    if tl:
        dong.append(f"- Trợ lý theo vị trí: {tl['ten']} ({tl['ma']}, {'người dùng chọn' if tl['nguon'] == 'chon' else 'gợi ý theo chức vụ'}), "
                    f"agent `{tl['agent']}` trong gói Trợ lý theo vị trí công tác (cbcc.vai-tro). Việc thuộc vị trí "
                    "này thì gợi ý người dùng mở trò chuyện với trợ lý đó.")
    dong += [
        f"- Lĩnh vực phụ trách: {', '.join(hs['linh_vuc']) or 'chưa khai'}",
        f"- Quyền trong quy trình: {pt['mo_ta_quyen']}",
    ]
    if hs["zalo_chinh"]:
        dong.append(f"- Zalo tài khoản chính: {hs['zalo_chinh']}")
    if hs["ho_ten"]:
        dong.append(f"- Họ tên (để ghi người ký): {hs['ho_ten']}")
    for m in pt.get("agent_goi_y") or []:
        dong.append(f"- Agent gợi ý theo chức vụ: `{m['agent']}` ({m['ly_do']}). Văn bản trình ký thì gợi ý người dùng dùng agent này.")
    dong += [
        f"- Bộ công cụ: {', '.join(m['skill'] for m in pt['bo_cong_cu'])}",
        "**Áp dụng:** chọn skill dv- theo vị trí việc làm và lĩnh vực; mọi dự thảo kèm Phiếu tự kiểm tra; "
        "không tự gửi, tự ban hành văn bản; tôn trọng quyền trong quy trình ở trên. Thẩm định hồ sơ: gọi "
        "`cbcc_skill` op=goi_y rồi hỏi người dùng chọn skill trước khi thẩm định.",
        "## Lịch sử thay đổi",
    ] + [f"- {x['ngay']}: {x['tom_tat']}" for x in lich_su[-10:]]
    return "\n".join(dong) + "\n"


def _duong(root, phan) -> Path:
    return Path(str(root)).joinpath(*phan)


def doc(root) -> dict:
    p = _duong(root, TEP_JSON)
    if not p.is_file():
        return {}
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (ValueError, OSError):
        return {}


def _ghi(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(p)


def luu(root, dau_vao: dict, ngay: str | None = None) -> dict:
    """Lưu hồ sơ. Trả {ok, loi?, ho_so, phan_tich}."""
    if not root:
        return {"ok": False, "loi": ["Không xác định được brain để lưu"]}
    hs, loi = chuan_hoa(dau_vao)
    if loi:
        return {"ok": False, "loi": loi}
    ngay = ngay or time.strftime("%Y-%m-%d")
    cu = doc(root)
    lich_su = list(cu.get("lich_su") or [])
    tom_tat = "khai báo lần đầu" if not cu else "cập nhật: " + _ten_cv(hs)
    if cu and (cu.get("ho_so") or {}).get("chuc_vu") != hs["chuc_vu"]:
        tom_tat = f"đổi chức vụ từ {_ten_cv(cu['ho_so'])} sang {_ten_cv(hs)}"
    lich_su = (lich_su + [{"ngay": ngay, "tom_tat": tom_tat}])[-20:]
    pt = phan_tich(hs)
    _ghi(_duong(root, TEP_JSON), json.dumps({"ho_so": hs, "lich_su": lich_su, "cap_nhat": ngay},
                                             ensure_ascii=False, indent=2))
    _ghi(_duong(root, TEP_MD), viet_md(hs, pt, ngay, lich_su))
    mem = _duong(root, ("memory", "MEMORY.md"))
    noi = mem.read_text(encoding="utf-8") if mem.is_file() else "# MEMORY\n"
    if "facts/ho-so-cong-vu.md" not in noi:
        _ghi(mem, noi.rstrip("\n") + "\n" + DONG_MEMORY + "\n")
    return {"ok": True, "ho_so": hs, "phan_tich": {**pt, "bo_cong_cu": trang_thai_skill(root, pt["bo_cong_cu"]),
                                                   "tro_ly": trang_thai_agent(root, pt["tro_ly"]),
                                                   "agent_goi_y": trang_thai_agents(root, pt["agent_goi_y"])}}


# ---------------- tool ----------------
def _cau_tro_ly(tl: dict | None) -> str:
    if not tl:
        return "Trợ lý theo vị trí: chưa chọn (công chức không giữ chức vụ chọn vai trò ở bước Vị trí việc làm)."
    trang = ("đã cài" if tl.get("da_cai") else "chưa cài: cài gói 'Trợ lý theo vị trí công tác' ở Kho cài đặt")
    return f"Trợ lý theo vị trí: {tl['ten']} ({tl['ma']}), agent `{tl['agent']}`, {trang}."

def _tool(args, ctx) -> str:
    root = str(getattr(ctx, "vault_root", "") or "")
    a = args or {}
    op = str(a.get("op") or "").strip().lower()
    if op == "danh_muc":
        cv = "; ".join(f"{c['ma']} = {c['ten']}" for c in DANH_MUC["chuc_vu"])
        return (f"Khối: {', '.join(k['ma'] + ' = ' + k['ten'] for k in DANH_MUC['khoi'])}.\nChức vụ: {cv}.\n"
                f"Lĩnh vực gợi ý: {', '.join(DANH_MUC['linh_vuc'])}.\n"
                f"Vai trò (vị trí công tác mẫu, mỗi vai trò một agent): "
                + "; ".join(f"{v['ma']} = {v['ten']} [{', '.join(v['khoi'])}]" for v in DANH_MUC.get("vai_tro") or []) + ".")
    if not root:
        return "ERROR: lượt này không gắn với brain nào."
    if op == "xem":
        d = doc(root)
        if not d:
            return ("Chưa có hồ sơ công vụ. Mời người dùng khai báo tại trang /ext/cbcc-ho-so/ hoặc hỏi lần lượt rồi gọi "
                    "op=luu sau khi họ xác nhận.")
        pt = phan_tich(d["ho_so"])
        bo = trang_thai_skill(root, pt["bo_cong_cu"])
        return (f"Hồ sơ: {json.dumps(d['ho_so'], ensure_ascii=False)}\nBậc: {pt['bac'] or 'không thuộc QĐ 368'}; "
                f"quyền: {pt['mo_ta_quyen']}\nBộ công cụ: "
                + "; ".join(f"{m['skill']} ({'đã cài' if m['da_cai'] else 'chưa cài'})" for m in bo)
                + "\n" + _cau_tro_ly(trang_thai_agent(root, pt["tro_ly"]))
                + _cau_agents(trang_thai_agents(root, pt["agent_goi_y"])))
    if op == "luu":
        kq = luu(root, a.get("ho_so") or {})
        if not kq["ok"]:
            return "ERROR: " + "; ".join(kq["loi"])
        pt = kq["phan_tich"]
        return (f"Đã lưu hồ sơ công vụ. Bậc: {pt['bac'] or 'không thuộc QĐ 368'}; quyền: {pt['mo_ta_quyen']}. "
                "Bộ công cụ: " + "; ".join(f"{m['skill']} ({'đã cài' if m['da_cai'] else 'chưa cài'})" for m in pt["bo_cong_cu"])
                + ". " + _cau_tro_ly(pt["tro_ly"]) + _cau_agents(pt["agent_goi_y"]))
    return "ERROR: op phải là xem, luu hoặc danh_muc."


# ---------------- trang ----------------
def _root_trang():
    try:
        import default_brain
        return default_brain.path(default_brain.brains_dir_from_env())
    except Exception:  # noqa: BLE001
        return None


async def _json(request) -> dict:
    try:
        d = await request.json()
        return d if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _trang(request, ctx):
    return (GOC / "page.html").read_text(encoding="utf-8")


def _api_danh_muc(request, ctx):
    return {k: DANH_MUC.get(k) for k in ("khoi", "chuc_vu", "quyen", "linh_vuc", "vai_tro", "vai_tro_theo_chuc_vu")}


def _api_ho_so(request, ctx):
    root = _root_trang()
    return {"ho_so": doc(root).get("ho_so") if root else None, "brain": Path(str(root)).name if root else ""}


async def _api_xem_truoc(request, ctx):
    hs, loi = chuan_hoa(await _json(request))
    pt = phan_tich(hs)
    root = _root_trang()
    return {"loi": loi, "goi_y_vai_tro": goi_y_vai_tro(hs),    # trang dùng đúng luật gợi ý của máy chủ
            "phan_tich": {**pt, "bo_cong_cu": trang_thai_skill(root, pt["bo_cong_cu"]),
                          "tro_ly": trang_thai_agent(root, pt["tro_ly"]),
                          "agent_goi_y": trang_thai_agents(root, pt["agent_goi_y"])}}


async def _api_luu(request, ctx):
    return luu(_root_trang(), await _json(request))


def register(ctx):
    ctx.register_tool(
        "cbcc_ho_so",
        "Hồ sơ công vụ CBCC OS của người dùng (đơn vị, chức vụ theo QĐ 368, vị trí việc làm, lĩnh vực, quyền). "
        "op=xem: hồ sơ, bậc, quyền, bộ công cụ. op=danh_muc: mã khối, chức vụ, lĩnh vực. op=luu ho_so={don_vi, tinh, "
        "khoi, co_quan, chuc_vu:[mã], chuc_vu_khac, vi_tri_viec_lam, vtvl_xac_nhan, vai_tro (mã, vd CQ-04), bo_goi_y_vai_tro (true khi người dùng chọn không dùng vai trò gợi ý), linh_vuc:[...], zalo_chinh, ho_ten}: "
        "CHỈ sau khi người dùng xác nhận bản tóm tắt. Trang khai báo: /ext/cbcc-ho-so/.",
        _tool,
        schema={
            "type": "object",
            "properties": {
                "op": {"type": "string", "enum": ["xem", "luu", "danh_muc"]},
                "ho_so": {"type": "object", "description": "Hồ sơ (op=luu)"},
            },
            "required": ["op"],
        },
        min_mode="safe",
        emoji="🪪",
    )
    ctx.register_http("", _trang)
    ctx.register_http("api/danh-muc", _api_danh_muc)
    ctx.register_http("api/ho-so", _api_ho_so)
    ctx.register_http("api/xem-truoc", _api_xem_truoc, methods=("POST",))
    ctx.register_http("api/luu", _api_luu, methods=("POST",))
