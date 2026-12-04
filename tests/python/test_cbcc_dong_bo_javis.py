"""CBCC OS - cầu nối Javis gốc (tools/dong_bo_javis.py) trên hai repo giả nhỏ.

    python tests/run.py cbcc_dong_bo_javis
"""
from _paths import ROOT  # noqa: E402
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))
    if not cond:
        fails.append(name)


spec = importlib.util.spec_from_file_location("dong_bo_javis", ROOT / "tools/dong_bo_javis.py")
db = importlib.util.module_from_spec(spec)
spec.loader.exec_module(db)


def git(cwd, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


def ghi(goc, ten, noi_dung):
    p = Path(goc) / ten
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(noi_dung, encoding="utf-8")


tmp = Path(tempfile.mkdtemp(prefix="cbcc-db-"))
J, C = tmp / "javis", tmp / "cbcc"
J.mkdir()
git(J, "init", "-q", "-b", "main")
ghi(J, "VERSION", "0.1.0\n")
ghi(J, "CHANGELOG.md", "# Log\n\n## [0.1.0] - 2026-01-01\n### Thêm mới\n- **Đầu tiên.** x\n")
ghi(J, "server/a.py", "A = 1\n")
ghi(J, "server/main.py", "REPO = 'javis'\nX = 1\n")
ghi(J, "server/reminders.py", "MUC = 'full'\n")
ghi(J, "server/cu.py", "CU = 1\n")
ghi(J, "docs/x.md", "x\n")
git(J, "add", "-A")
git(J, "commit", "-qm", "goc")
goc_sha = git(J, "rev-parse", "HEAD")

# CBCC: bản chụp của Javis (không chung lịch sử), sửa main.py, xoá cu.py, có UPSTREAM.md và dong-bo/.
C.mkdir()
git(C, "init", "-q", "-b", "main")
for f in ("VERSION", "CHANGELOG.md", "server/a.py", "server/main.py", "server/reminders.py", "server/cu.py", "docs/x.md"):
    ghi(C, f, (J / f).read_text(encoding="utf-8"))
git(C, "add", "-A")
git(C, "commit", "-qm", "chup")
ghi(C, "server/main.py", "REPO = 'cbcc'  # CBCC OS\nX = 1\n")
(C / "server/cu.py").unlink()
ghi(C, "VERSION", "0.1.5\n")
ghi(C, "UPSTREAM.md", "# U\n\n## File của Javis đã sửa\n| File | Thay đổi | Vì sao |\n|---|---|---|\n"
                      "| `server/main.py` | REPO | x |\n\n## Cách kéo\n")
for f in ("bo-qua.txt", "nhay-cam.txt"):
    ghi(C, f"dong-bo/{f}", (ROOT / "dong-bo" / f).read_text(encoding="utf-8"))
ghi(C, "dong-bo/javis-goc.json", json.dumps({"repo": "x", "nhanh": "main", "sha": goc_sha, "phien_ban": "0.1.0"}))
git(C, "add", "-A")
git(C, "commit", "-qm", "cbcc")

kq0 = db.dong_bo(C, J, "HEAD")
check("chưa có gì mới: không làm gì", kq0["tu"] == kq0["den"] and not kq0["ap_sach"])
check("báo cáo khi không có gì mới", "Không có thay đổi mới" in db.bao_cao(kq0))

# Javis ra bản mới.
ghi(J, "VERSION", "0.2.0\n")
ghi(J, "CHANGELOG.md", "# Log\n\n## [0.2.0] - 2026-02-01\n### Thêm mới\n- **Tính năng B.** y\n- **Sửa C.** z\n\n"
                       "## [0.1.0] - 2026-01-01\n### Thêm mới\n- **Đầu tiên.** x\n")
ghi(J, "server/a.py", "A = 2\n")
ghi(J, "server/main.py", "REPO = 'javis-moi'\nX = 1\n")
ghi(J, "server/reminders.py", "MUC = 'full'\nMOI = 1\n")
ghi(J, "server/cu.py", "CU = 2\n")
ghi(J, "server/state_notified.json", "{}\n")
ghi(J, "server/moi.py", "M = 1\n")
git(J, "add", "-A")
git(J, "commit", "-qm", "0.2.0")

git(C, "checkout", "-q", "-b", "dong-bo-javis/0.2.0")
kq = db.dong_bo(C, J, "HEAD", commit=True, ngay="2026-02-02")
check("tệp Javis đổi, CBCC không đụng: áp sạch", "server/a.py" in kq["ap_sach"]
      and (C / "server/a.py").read_text() == "A = 2\n")
check("tệp mới của Javis: áp sạch", "server/moi.py" in kq["ap_sach"] and (C / "server/moi.py").is_file())
check("tệp CBCC đã sửa và Javis cũng sửa: xung đột", kq["xung_dot"] == ["server/main.py"], str(kq["xung_dot"]))
check("tệp xung đột có dấu ghép", "<<<<<<<" in (C / "server/main.py").read_text())
check("tệp CBCC đã xoá: không áp được", [p for p, _t, _l in kq["khong_ap"]] == ["server/cu.py"], str(kq["khong_ap"]))
check("VERSION, CHANGELOG, tệp trạng thái: bỏ qua",
      set(kq["bo_qua"]) == {"VERSION", "CHANGELOG.md", "server/state_notified.json"}, str(kq["bo_qua"]))
check("tệp nhạy cảm được đánh dấu (kể cả khi áp sạch)",
      {"server/reminders.py", "server/main.py"} <= set(kq["nhay_cam"]), str(kq["nhay_cam"]))
check("đọc bảng UPSTREAM.md: main.py là tệp CBCC đã sửa", kq["cbcc_da_sua"] == ["server/main.py"])
check("trích nhật ký đúng bản mới", kq["nhat_ky"] == [("0.2.0", "2026-02-01", ["Tính năng B.", "Sửa C."])],
      str(kq["nhat_ky"]))
check("VERSION theo bản Javis đích", (C / "VERSION").read_text().strip() == "0.2.0")
goc_moi = json.loads((C / "dong-bo/javis-goc.json").read_text())
check("ghi lại bản đã đồng bộ", goc_moi["sha"] == kq["den"] and goc_moi["phien_ban"] == "0.2.0"
      and goc_moi["ngay_dong_bo"] == "2026-02-02")
manh = (C / "changelog.d/dong-bo-javis-0-2-0.md").read_text(encoding="utf-8")
check("có mảnh nhật ký hai thứ tiếng, bump patch", manh.startswith("---\nbump: patch") and "## vi" in manh
      and "## en" in manh and "Tính năng B." in manh)
r = subprocess.run([sys.executable, str(ROOT / "tools/release.py"), "check", str(C / "changelog.d/dong-bo-javis-0-2-0.md")],
                   capture_output=True, text=True)
check("mảnh qua được release.py check", r.returncode == 0, r.stdout + r.stderr)
check("đã commit trên nhánh đồng bộ, không đụng main",
      git(C, "rev-parse", "--abbrev-ref", "HEAD") == "dong-bo-javis/0.2.0"
      and "Đồng bộ Javis OS 0.1.0 lên 0.2.0" in git(C, "log", "-1", "--format=%s")
      and git(C, "show", "main:VERSION") == "0.1.5")
bc = db.bao_cao(kq)
check("báo cáo nói rõ chưa merge được khi còn xung đột", "CHƯA MERGE ĐƯỢC" in bc and "server/main.py" in bc)
check("báo cáo có mục review an toàn", "Cần review an toàn" in bc and "server/reminders.py" in bc)
check("báo cáo nói bot không tự merge", "không tự merge" in bc)
check("không có em dash", "—" not in (ROOT / "tools/dong_bo_javis.py").read_text(encoding="utf-8") + bc + manh)

if fails:
    print(f"\nFAIL - test_cbcc_dong_bo_javis: {len(fails)} lỗi: {fails}")
    sys.exit(1)
print("\nOK - test_cbcc_dong_bo_javis: tất cả pass")
