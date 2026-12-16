"""Chuẩn hóa danh mục TTHC và gán skill trình ký theo lĩnh vực (Điều 15 NĐ 150/2025/NĐ-CP)."""
import json, re, sys, unicodedata
CAP = ["tinh", "xa", "tinh_va_xa", "tinh_xa_khac", "khac", "lien_thong"]
def kd(s):
    s = unicodedata.normalize("NFD", s or "").replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in s if unicodedata.category(c) != "Mn").lower()
# (từ khóa lĩnh vực không dấu, skill). Thứ tự quan trọng: khớp đầu tiên thắng.
LUAT = [
 (r"hop tac quoc te|doi ngoai|bien gioi", "dv-trinh-ky-doi-ngoai"),
 (r"tiep cong dan|khieu nai|to cao|xu ly don|tham nhung", "dv-trinh-ky-van-phong"),
 (r"ho tich|chung thuc|nuoi con nuoi|hoa giai|tro giup phap ly|boi thuong nha nuoc|luat su|cong chung|giam dinh|thua phat|ly lich tu phap|quoc tich|dau gia|trong tai|tu van phap luat|pho bien|thi hanh an|xu ly vi pham hanh chinh|lien thong", "dv-trinh-ky-tu-phap-ho-tich"),
 (r"tai chinh dat dai|dat dai|do dac|ban do", "dv-trinh-ky-dat-dai"),
 (r"giao duc|dao tao|mam non|pho thong|trung hoc|nghe nghiep|thi, tuyen sinh|van bang", "dv-trinh-ky-giao-duc"),
 (r"y te|bao tro xa hoi|tre em|ba me|dan so|te nan|kham benh|\bduoc\b|my pham|an toan thuc pham|trang thiet bi|bao hiem y te|phong chong benh|y hoc|ma tuy", "dv-trinh-ky-y-te"),
 (r"cong chuc|vien chuc|noi vu|\bhoi\b|ve quy\b|hoi, quy|thi dua|khen thuong|van thu|luu tru|thanh nien|lao dong|tien luong|viec lam|bao hiem xa hoi|nguoi co cong|^chinh sach$|binh dang gioi|ton giao|tin nguong|dan toc|chinh quyen dia phuong|cai cach|to chuc hanh chinh", "dv-trinh-ky-noi-vu"),
 (r"van hoa|gia dinh|the duc|the thao|du lich|di san|quang cao|bao chi|xuat ban|phat thanh|thong tin|vien thong|buu chinh|cong nghe|khoa hoc|so huu tri tue|tieu chuan|do luong|nang luong nguyen tu|buc xa|chuyen doi so|tan so|internet|chu ky so|giao dich dien tu|my thuat|lu hanh|van hoc|chat luong san pham|khcn|nhiep anh|trien lam|nghe thuat|dien anh|thu vien", "dv-trinh-ky-van-hoa-khcn-thong-tin"),
 (r"quy hoach|xay dung|nha o|kinh doanh bat dong san|duong bo|duong thuy|hang hai|duong sat|hang khong|giao thong|dang kiem|ha tang|vat lieu|kien truc|hang hoa nguy hiem", "dv-trinh-ky-xay-dung"),
 (r"thuy loi|lam nghiep|kiem lam|thuy san|chan nuoi|thu y|trong trot|bao ve thuc vat|giam ngheo|de dieu|thien tai|nong thon|ptnt|moi truong|tai nguyen nuoc|khoang san|dia chat|bien va hai dao|kho tuong|tran dau|an toan dap|nong nghiep|bao ton thien nhien|da dang sinh hoc|bien doi khi hau|khi tuong|chuong trinh muc tieu quoc gia", "dv-trinh-ky-nong-nghiep-moi-truong"),
 (r"cong thuong|thuong mai|\bcho\b|dien luc|hoa chat|xuat nhap khau|xuc tien|nguoi tieu dung|cong nghiep|khuyen cong|xang dau|luu thong hang hoa|ban hang da cap|dau khi|thu cong my nghe|\bruou\b|thuoc la", "dv-trinh-ky-cong-thuong"),
 (r"hop tac xa|to hop tac|ho kinh doanh|doanh nghiep|ngan sach|tai san|cong san|dau tu|dau thau|\bthue\b|\bgia\b|kinh doanh bao hiem|ke toan|kiem toan|tai chinh|thong ke|hoat dong cua kinh doanh|xo so|chung khoan|quan ly no", "dv-trinh-ky-tai-chinh-ke-hoach"),
 (r"cu tru|phong chay|chua chay|xuat nhap canh|can cuoc|quoc phong|quan su|an ninh|trat tu", ""),
]
def skill_cua(lv, so):
    t = kd(lv)
    for mau, sk in LUAT:
        if re.search(mau, t):
            return sk
    s = kd(so)
    if "tu phap" in s: return "dv-trinh-ky-tu-phap-ho-tich"
    if "giao duc" in s: return "dv-trinh-ky-giao-duc"
    if "y te" in s or "an toan thuc pham" in s: return "dv-trinh-ky-y-te"
    if "noi vu" in s or "ton giao" in s: return "dv-trinh-ky-noi-vu"
    if "thanh tra" in s: return "dv-trinh-ky-van-phong"
    return None
def chuan_hoa(raw):
    ra = []
    for r in raw:
        cap = [CAP[k] for k, x in enumerate(r["cot"]) if x]
        lv = re.sub(r"(?i)^lĩnh vực\s+", "", r["lv"]).strip()
        lv = {"Tai chính đất đai": "Tài chính đất đai"}.get(lv, lv)
        qd = r["qd"].replace(" ngày", ", ngày").strip()
        ra.append({"ma": r["ma"], "ten": r["ten"], "linh_vuc": lv, "co_quan_quan_ly": r["so"], "cap": cap,
                   "quyet_dinh_cong_bo": qd, "dvc": "toan_trinh" if r["tt"] else ("mot_phan" if r["mp"] else ""),
                   "phi_dia_gioi": r["pdg"], "skill": skill_cua(lv, r["so"])})
    return ra
if __name__ == "__main__":
    raw = json.load(open(sys.argv[1]))
    out = chuan_hoa(raw)
    meta = {"nguon": sys.argv[3] if len(sys.argv) > 3 else "", "cap_nhat_den": sys.argv[4] if len(sys.argv) > 4 else ""}
    json.dump({"_meta": meta, "thu_tuc": out}, open(sys.argv[2], "w"), ensure_ascii=False, indent=0)
    xa = [x for x in out if set(x["cap"]) & {"xa", "tinh_va_xa", "tinh_xa_khac"}]
    import collections
    print(len(out), "xa", len(xa), "chua gan skill (xa):", collections.Counter(x["linh_vuc"] for x in xa if x["skill"] is None))
    print(collections.Counter(x["skill"] for x in xa))
