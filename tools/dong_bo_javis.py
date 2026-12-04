"""Cầu nối với Javis OS gốc: chuẩn bị một nhánh đồng bộ để người dùng DUYỆT, không bao giờ tự merge.

    python tools/dong_bo_javis.py --javis /duong/dan/ban-clone-javis [--den <sha>] [--nhanh dong-bo-javis/x]
                                  [--bao-cao /tmp/bao-cao.md] [--commit]

CBCC OS là bản chụp Javis 0.646.0, không chung lịch sử commit. Lần đồng bộ lấy phần khác biệt của Javis giữa bản đã
đồng bộ lần trước (`dong-bo/javis-goc.json`) và bản đích, áp TỪNG TỆP bằng `git apply --3way`, rồi xếp mỗi tệp
vào một nhóm:
  - ap_sach:     áp xong, không xung đột.
  - xung_dot:    áp được nhưng có dấu xung đột (thường là tệp CBCC đã sửa). Cần ghép tay trước khi merge.
  - khong_ap:    không áp được (tệp đã bị CBCC xoá, đổi tên...). Cần xem tay.
  - bo_qua:      khớp `dong-bo/bo-qua.txt` (VERSION, nhật ký, tệp trạng thái...).
Tệp khớp `dong-bo/nhay-cam.txt` được đánh dấu "cần review an toàn" dù áp sạch.

Với --commit: ghi `VERSION` = phiên bản Javis đích (để điều kiện phiên bản của gói Javis Store vẫn đúng), một mảnh
`changelog.d/dong-bo-javis-<phien-ban-noi-gach>.md` (bump patch), cập nhật `dong-bo/javis-goc.json`, và commit trên nhánh. Còn
xung đột thì vẫn commit kèm dấu xung đột: PR sẽ ở dạng nháp và CI đỏ cho đến khi ghép xong. Không đẩy, không mở PR:
việc đó là của workflow `dong-bo-javis.yml`.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import fnmatch
import json
import re
import subprocess
import sys
from pathlib import Path

GOC = Path(__file__).resolve().parent.parent
TEP_GOC = "dong-bo/javis-goc.json"


def _git(cwd, *args, check=True, input_bytes=None) -> str:
    r = subprocess.run(["git", *args], cwd=str(cwd), input=input_bytes, capture_output=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:3])}: {r.stderr.decode('utf-8', 'replace').strip()[:400]}")
    return r.stdout.decode("utf-8", "replace")


def doc_mau(p: Path) -> list:
    if not p.is_file():
        return []
    return [d.strip() for d in p.read_text(encoding="utf-8").splitlines() if d.strip() and not d.lstrip().startswith("#")]


def khop(duong: str, mau: list) -> bool:
    return any(fnmatch.fnmatchcase(duong, m) for m in mau)


def tep_cbcc_da_sua(root: Path) -> set:
    """Đường dẫn trong bảng "File của Javis đã sửa" của UPSTREAM.md (cột đầu, trong dấu `)."""
    p = root / "UPSTREAM.md"
    if not p.is_file():
        return set()
    t = p.read_text(encoding="utf-8")
    m = re.search(r"^## File của Javis đã sửa\s*$(.*?)(?=^## )", t, re.M | re.S)
    out = set()
    for dong in (m.group(1) if m else "").splitlines():
        if dong.startswith("|") and not dong.startswith("|---") and not dong.startswith("| File"):
            cot = dong.split("|")[1]
            out.update(re.findall(r"`([^`]+)`", cot))
    return out


def phien_ban(javis: Path, sha: str) -> str:
    try:
        return _git(javis, "show", f"{sha}:VERSION").strip()
    except RuntimeError:
        return ""


def _so(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3]) or (0,)


def trich_nhat_ky(javis: Path, sha: str, tu: str, den: str) -> list:
    """[(phiên bản, ngày, [dòng tóm tắt])] của các bản Javis sau `tu` đến `den`, lấy từ CHANGELOG.md đích."""
    try:
        t = _git(javis, "show", f"{sha}:CHANGELOG.md")
    except RuntimeError:
        return []
    out = []
    for m in re.finditer(r"^## \[(\d+\.\d+\.\d+)\] - (\S+)\s*$(.*?)(?=^## \[|\Z)", t, re.M | re.S):
        v, ngay, than = m.group(1), m.group(2), m.group(3)
        if not (_so(tu) < _so(v) <= _so(den)):
            continue
        dau = [re.sub(r"\*\*(.+?)\*\*.*", r"\1", d[2:]).strip() for d in than.splitlines() if d.startswith("- ")]
        out.append((v, ngay, dau))
    return out


def dong_bo(root: Path, javis: Path, den: str, commit: bool = False, ngay: str | None = None) -> dict:
    cfg = json.loads((root / TEP_GOC).read_text(encoding="utf-8"))
    tu = cfg["sha"]
    den = _git(javis, "rev-parse", den).strip()
    v_tu, v_den = cfg.get("phien_ban") or phien_ban(javis, tu), phien_ban(javis, den)
    kq = {"tu": tu, "den": den, "v_tu": v_tu, "v_den": v_den, "ap_sach": [], "xung_dot": [], "khong_ap": [],
          "bo_qua": [], "nhay_cam": [], "cbcc_da_sua": [], "nhat_ky": []}
    if tu == den:
        return kq
    bo_qua = doc_mau(root / "dong-bo/bo-qua.txt")
    nhay = doc_mau(root / "dong-bo/nhay-cam.txt")
    da_sua = tep_cbcc_da_sua(root)
    doi = [d.split("\t") for d in _git(javis, "diff", "--name-status", "--no-renames", tu, den).splitlines() if d]
    for trang_thai, duong in ((d[0], d[-1]) for d in doi):
        if khop(duong, bo_qua):
            kq["bo_qua"].append(duong)
            continue
        vá = _git(javis, "diff", "--binary", "--no-renames", tu, den, "--", duong)
        r = subprocess.run(["git", "apply", "--3way", "--index", "-"], cwd=str(root), input=vá.encode("utf-8"),
                           capture_output=True)
        loi = r.stderr.decode("utf-8", "replace")
        if r.returncode == 0:
            kq["ap_sach"].append(duong)
        elif "with conflicts" in loi:
            kq["xung_dot"].append(duong)
        else:
            kq["khong_ap"].append((duong, trang_thai, loi.strip().splitlines()[-1][:160] if loi.strip() else ""))
        if khop(duong, nhay):
            kq["nhay_cam"].append(duong)
        if duong in da_sua:
            kq["cbcc_da_sua"].append(duong)
    kq["nhat_ky"] = trich_nhat_ky(javis, den, v_tu, v_den)
    if commit:
        _ghi_va_commit(root, cfg, kq, ngay or _dt.date.today().isoformat())
    return kq


def _manh_nhat_ky(kq: dict) -> str:
    dong_vi = [f"- Javis {v} ({ngay}): " + "; ".join(d[:3]) for v, ngay, d in kq["nhat_ky"][:40] if d]
    con = len(kq["nhat_ky"]) - 40
    if con > 0:
        dong_vi.append(f"- và {con} bản khác, xem CHANGELOG của Javis OS.")
    dong_en = [f"- Javis {v} ({ngay})." for v, ngay, _d in kq["nhat_ky"][:40]]
    if con > 0:
        dong_en.append(f"- and {con} more releases, see the Javis OS changelog.")
    return ("---\nbump: patch\ntitle: Core updates from Javis OS " + kq["v_den"] + "\n---\n## vi\n### Cải thiện\n"
            f"- **Cập nhật lõi từ Javis OS {kq['v_tu']} lên {kq['v_den']}**, đã qua duyệt. Các thay đổi đi kèm:\n"
            + "\n".join("  " + d for d in dong_vi) + "\n\n## en\n### Improved\n"
            f"- **Core updates from Javis OS {kq['v_tu']} to {kq['v_den']}**, reviewed and approved. Releases included:\n"
            + "\n".join("  " + d for d in dong_en) + "\n")


def ten_manh(kq: dict) -> str:
    """Tên mảnh nhật ký: chỉ a-z, 0-9, '-' (luật của tools/release.py)."""
    return "dong-bo-javis-" + re.sub(r"[^0-9a-z]+", "-", (kq["v_den"] or kq["den"][:7]).lower()).strip("-") + ".md"


def _ghi_va_commit(root: Path, cfg: dict, kq: dict, ngay: str) -> None:
    if kq["v_den"]:
        (root / "VERSION").write_text(kq["v_den"] + "\n", encoding="utf-8")
    (root / "changelog.d").mkdir(exist_ok=True)
    (root / f"changelog.d/{ten_manh(kq)}").write_text(_manh_nhat_ky(kq), encoding="utf-8")
    cfg.update({"sha": kq["den"], "phien_ban": kq["v_den"], "ngay_dong_bo": ngay})
    (root / TEP_GOC).write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "-c", "user.name=civi-dong-bo", "-c", "user.email=dong-bo@cbcc-os.invalid", "commit", "-q", "-m",
         f"Đồng bộ Javis OS {kq['v_tu']} lên {kq['v_den']} (chờ duyệt)\n\n"
         f"Áp sạch {len(kq['ap_sach'])} tệp, xung đột {len(kq['xung_dot'])}, không áp được {len(kq['khong_ap'])}, "
         f"bỏ qua {len(kq['bo_qua'])}. Javis {kq['tu'][:7]}..{kq['den'][:7]}.")


def bao_cao(kq: dict, repo: str = "blogminhquy/javis-os") -> str:
    if kq["tu"] == kq["den"]:
        return "Không có thay đổi mới từ Javis OS."
    can_ghep = bool(kq["xung_dot"] or kq["khong_ap"])
    d = [f"## Đồng bộ Javis OS {kq['v_tu']} → {kq['v_den']}",
         "",
         f"Javis `{kq['tu'][:7]}..{kq['den'][:7]}` ([so sánh](https://github.com/{repo}/compare/{kq['tu']}...{kq['den']})).",
         "",
         "**Trạng thái: " + ("CHƯA MERGE ĐƯỢC, còn tệp cần ghép tay" if can_ghep else "chờ duyệt") + ".** "
         "Bot không tự merge. Người duyệt xem mục an toàn, chờ CI xanh, rồi mới merge.",
         "",
         "| Nhóm | Số tệp |", "|---|---|",
         f"| Áp sạch | {len(kq['ap_sach'])} |", f"| Xung đột, cần ghép tay | {len(kq['xung_dot'])} |",
         f"| Không áp được | {len(kq['khong_ap'])} |", f"| Bỏ qua theo `dong-bo/bo-qua.txt` | {len(kq['bo_qua'])} |",
         ""]
    if kq["nhay_cam"]:
        d += ["### Cần review an toàn công vụ", "Javis đổi các tệp ảnh hưởng tới rào an toàn, quyền, cập nhật. "
              "Đối chiếu với `CBCC.md` và chạy `test_cbcc_vao_ro.py` trước khi duyệt:", ""]
        d += [f"- `{p}`" + (" (xung đột)" if p in kq["xung_dot"] else "") for p in kq["nhay_cam"]] + [""]
    if kq["xung_dot"]:
        d += ["### Xung đột cần ghép tay", "Giữ thay đổi CBCC (ghi `CBCC OS:` tại chỗ), nhận phần mới của Javis:", ""]
        d += [f"- `{p}`" + (" (CBCC đã sửa, có trong UPSTREAM.md)" if p in kq["cbcc_da_sua"] else "")
              for p in kq["xung_dot"]] + [""]
    if kq["khong_ap"]:
        d += ["### Không áp được", ""] + [f"- `{p}` ({tt}): {loi}" for p, tt, loi in kq["khong_ap"]] + [""]
    if kq["nhat_ky"]:
        d += [f"### Thay đổi của Javis ({len(kq['nhat_ky'])} bản)", ""]
        for v, ngay, dong in kq["nhat_ky"][:60]:
            d.append(f"- **{v}** ({ngay}): " + "; ".join(dong[:3]) + (" ..." if len(dong) > 3 else ""))
        d.append("")
    d += ["### Cách duyệt",
          "1. Đọc danh sách thay đổi; phần nào CBCC không dùng thì ghi vào `dong-bo/bo-qua.txt` trên nhánh này rồi "
          "chạy lại workflow \"Đồng bộ Javis\".",
          "2. Xem kỹ mục an toàn. Ghép xong xung đột (có thể nhờ Claude Code trên nhánh này).",
          "3. CI xanh thì merge. Bot phát hành sẽ đánh số và ghi nhật ký."]
    return "\n".join(d)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--javis", required=True, help="bản clone Javis OS (đủ lịch sử từ bản đã đồng bộ)")
    ap.add_argument("--den", default="HEAD", help="commit Javis đích (mặc định HEAD)")
    ap.add_argument("--bao-cao", default="", help="ghi báo cáo markdown ra tệp này")
    ap.add_argument("--commit", action="store_true")
    a = ap.parse_args(argv)
    kq = dong_bo(GOC, Path(a.javis), a.den, commit=a.commit)
    bc = bao_cao(kq)
    if a.bao_cao:
        Path(a.bao_cao).write_text(bc, encoding="utf-8")
    print(json.dumps({k: (len(v) if isinstance(v, list) else v) for k, v in kq.items()}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
