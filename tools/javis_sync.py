"""Cầu nối với Javis OS gốc: chuẩn bị một nhánh đồng bộ để người dùng DUYỆT, không bao giờ tự merge.

    python tools/javis_sync.py --javis /duong/dan/ban-clone-javis [--to <sha>] [--report /tmp/bao-cao.md] [--commit]

CBCC OS là bản chụp Javis 0.646.0, không chung lịch sử commit. Lần đồng bộ lấy phần khác biệt của Javis giữa bản đã
đồng bộ lần trước (`dong-bo/javis-goc.json`) và bản đích, áp TỪNG TỆP bằng `git apply --3way`, rồi xếp mỗi tệp
vào một nhóm:
  - ap_sach:     áp xong, không xung đột.
  - xung_dot:    áp được nhưng có dấu xung đột (thường là tệp CBCC đã sửa). Cần ghép tay trước khi merge.
  - khong_ap:    không áp được (tệp đã bị CBCC xoá, đổi tên...). Cần xem tay.
  - bo_qua:      khớp `dong-bo/bo-qua.txt` (VERSION, nhật ký, tệp trạng thái...).
Tệp khớp `dong-bo/nhay-cam.txt` được đánh dấu "cần review an toàn" dù áp sạch.

Với --commit: ghi `VERSION` theo phiên bản Javis đích (để điều kiện phiên bản của gói Javis Store vẫn đúng), thêm mục
nhật ký cho bản đó vào CHANGELOG.md và CHANGELOG.en.md, cập nhật `dong-bo/javis-goc.json`, và commit trên nhánh. Còn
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

ROOT = Path(__file__).resolve().parent.parent
BASE_FILE = "dong-bo/javis-goc.json"


def _git(cwd, *args, check=True, input_bytes=None) -> str:
    r = subprocess.run(["git", *args], cwd=str(cwd), input=input_bytes, capture_output=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:3])}: {r.stderr.decode('utf-8', 'replace').strip()[:400]}")
    return r.stdout.decode("utf-8", "replace")


def read_patterns(p: Path) -> list:
    if not p.is_file():
        return []
    return [d.strip() for d in p.read_text(encoding="utf-8").splitlines() if d.strip() and not d.lstrip().startswith("#")]


def matches(path: str, patterns: list) -> bool:
    return any(fnmatch.fnmatchcase(path, m) for m in patterns)


def cbcc_modified_files(root: Path) -> set:
    """Đường dẫn trong bảng "File của Javis đã sửa" của UPSTREAM.md (cột đầu, trong dấu `)."""
    p = root / "UPSTREAM.md"
    if not p.is_file():
        return set()
    t = p.read_text(encoding="utf-8")
    m = re.search(r"^## File của Javis đã sửa\s*$(.*?)(?=^## )", t, re.M | re.S)
    out = set()
    for line in (m.group(1) if m else "").splitlines():
        if line.startswith("|") and not line.startswith("|---") and not line.startswith("| File"):
            cell = line.split("|")[1]
            out.update(re.findall(r"`([^`]+)`", cell))
    return out


def version_at(javis: Path, sha: str) -> str:
    try:
        return _git(javis, "show", f"{sha}:VERSION").strip()
    except RuntimeError:
        return ""


def _version_key(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3]) or (0,)


def changelog_entries(javis: Path, sha: str, base: str, target: str) -> list:
    """[(phiên bản, ngày, [dòng tóm tắt])] của các bản Javis sau `tu` đến `den`, lấy từ CHANGELOG.md đích."""
    try:
        t = _git(javis, "show", f"{sha}:CHANGELOG.md")
    except RuntimeError:
        return []
    out = []
    for m in re.finditer(r"^## \[(\d+\.\d+\.\d+)\] - (\S+)\s*$(.*?)(?=^## \[|\Z)", t, re.M | re.S):
        v, day, body = m.group(1), m.group(2), m.group(3)
        if not (_version_key(base) < _version_key(v) <= _version_key(target)):
            continue
        heads = [re.sub(r"\*\*(.+?)\*\*.*", r"\1", d[2:]).strip() for d in body.splitlines() if d.startswith("- ")]
        out.append((v, day, heads))
    return out


def sync(root: Path, javis: Path, target: str, commit: bool = False, day: str | None = None) -> dict:
    cfg = json.loads((root / BASE_FILE).read_text(encoding="utf-8"))
    base = cfg["sha"]
    target = _git(javis, "rev-parse", target).strip()
    v_base, v_target = cfg.get("phien_ban") or version_at(javis, base), version_at(javis, target)
    res = {"base": base, "target": target, "v_base": v_base, "v_target": v_target, "clean": [], "conflict": [], "failed": [],
          "skipped": [], "sensitive": [], "cbcc_modified": [], "changelog": []}
    if base == target:
        return res
    # Áp thẳng vào bản làm việc: chỉ chạy trên nhánh riêng, sạch, để không bao giờ làm bẩn main.
    branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD").strip()
    if branch in ("main", "master", "HEAD"):
        raise SystemExit(f"Dừng: đang ở nhánh '{branch}'. Tạo nhánh riêng trước (git checkout -b dong-bo-javis/thu).")
    if _git(root, "status", "--porcelain", "--untracked-files=no").strip():
        raise SystemExit("Dừng: bản làm việc còn thay đổi chưa commit. Commit hoặc cất đi trước khi đồng bộ.")
    skip = read_patterns(root / "dong-bo/bo-qua.txt")
    sensitive = read_patterns(root / "dong-bo/nhay-cam.txt")
    modified = cbcc_modified_files(root)
    changed = [d.split("\t") for d in _git(javis, "diff", "--name-status", "--no-renames", base, target).splitlines() if d]
    for status, path in ((d[0], d[-1]) for d in changed):
        if matches(path, skip):
            res["skipped"].append(path)
            continue
        patch = _git(javis, "diff", "--binary", "--no-renames", base, target, "--", path)
        r = subprocess.run(["git", "apply", "--3way", "--index", "-"], cwd=str(root), input=patch.encode("utf-8"),
                           capture_output=True)
        err = r.stderr.decode("utf-8", "replace")
        if r.returncode == 0:
            res["clean"].append(path)
        elif "with conflicts" in err:
            res["conflict"].append(path)
        else:
            res["failed"].append((path, status, err.strip().splitlines()[-1][:160] if err.strip() else ""))
        if matches(path, sensitive):
            res["sensitive"].append(path)
        if path in modified:
            res["cbcc_modified"].append(path)
    res["changelog"] = changelog_entries(javis, target, v_base, v_target)
    if commit:
        _write_and_commit(root, cfg, res, day or _dt.date.today().isoformat())
    return res


def next_version(current: str, v_target: str) -> str:
    """Số của bản CBCC sau khi đồng bộ: bằng bản Javis đích, trừ khi CBCC đã ở số đó hoặc cao hơn (thì tăng patch).
    Theo số của Javis để điều kiện phiên bản của gói Javis Store (vd `>=0.73.0`) vẫn đúng."""
    if v_target and _version_key(v_target) > _version_key(current):
        return v_target
    a, b, c = (list(_version_key(current)) + [0, 0, 0])[:3]
    return f"{a}.{b}.{c + 1}"


def changelog_blocks(res: dict, version: str, day: str) -> tuple:
    """(khối tiếng Việt, khối tiếng Anh) cho CHANGELOG.md và CHANGELOG.en.md, mỗi khối một nhóm `###`."""
    entries = res["changelog"][:40]
    more = len(res["changelog"]) - len(entries)
    vi = [f"## [{version}] - {day}", "### Cải thiện",
          f"- **Cập nhật lõi từ Javis OS {res['v_base']} lên {res['v_target']}**, đã qua duyệt. Các bản Javis đi kèm:"]
    vi += [f"  - Javis {v} ({d}): " + "; ".join(h[:3]) for v, d, h in entries if h]
    en = [f"## [{version}] - {day}", "### Improved",
          f"- **Core updates from Javis OS {res['v_base']} to {res['v_target']}**, reviewed and approved. Javis releases included:"]
    en += [f"  - Javis {v} ({d})." for v, d, _h in entries]
    if more > 0:
        vi.append(f"  - và {more} bản khác, xem CHANGELOG của Javis OS.")
        en.append(f"  - and {more} more releases, see the Javis OS changelog.")
    return "\n".join(vi) + "\n", "\n".join(en) + "\n"


def _prepend_entry(path: Path, block: str) -> None:
    """Chèn khối lên trên bản mới nhất (trước dòng `## [` đầu tiên). Tệp không có thì bỏ qua."""
    if not path.is_file():
        return
    t = path.read_text(encoding="utf-8")
    i = t.find("\n## [")
    t = (t + "\n" + block) if i < 0 else (t[:i + 1] + block + "\n" + t[i + 1:])
    path.write_text(t, encoding="utf-8")


def _write_and_commit(root: Path, cfg: dict, res: dict, day: str) -> None:
    # VERSION và nhật ký ghi thẳng (không qua changelog.d): CI đòi VERSION khớp mục mới nhất của CHANGELOG, và khi
    # merge thì bot phát hành không còn mảnh nào nên chỉ build, giữ đúng số này.
    current = (root / "VERSION").read_text(encoding="utf-8").strip() if (root / "VERSION").is_file() else "0.0.0"
    version = next_version(current, res["v_target"])
    (root / "VERSION").write_text(version + "\n", encoding="utf-8")
    vi, en = changelog_blocks(res, version, day)
    _prepend_entry(root / "CHANGELOG.md", vi)
    _prepend_entry(root / "CHANGELOG.en.md", en)
    cfg.update({"sha": res["target"], "phien_ban": res["v_target"], "ngay_dong_bo": day})
    (root / BASE_FILE).write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "-c", "user.name=civi-dong-bo", "-c", "user.email=dong-bo@cbcc-os.invalid", "commit", "-q", "-m",
         f"Đồng bộ Javis OS {res['v_base']} lên {res['v_target']} (chờ duyệt)\n\n"
         f"Áp sạch {len(res['clean'])} tệp, xung đột {len(res['conflict'])}, không áp được {len(res['failed'])}, "
         f"bỏ qua {len(res['skipped'])}. Javis {res['base'][:7]}..{res['target'][:7]}.")


def report(res: dict, repo: str = "blogminhquy/javis-os") -> str:
    if res["base"] == res["target"]:
        return "Không có thay đổi mới từ Javis OS."
    needs_merge = bool(res["conflict"] or res["failed"])
    d = [f"## Đồng bộ Javis OS {res['v_base']} → {res['v_target']}",
         "",
         f"Javis `{res['base'][:7]}..{res['target'][:7]}` ([so sánh](https://github.com/{repo}/compare/{res['base']}...{res['target']})).",
         "",
         "**Trạng thái: " + ("CHƯA MERGE ĐƯỢC, còn tệp cần ghép tay" if needs_merge else "chờ duyệt") + ".** "
         "Bot không tự merge. Người duyệt xem mục an toàn, chờ CI xanh, rồi mới merge.",
         "",
         "| Nhóm | Số tệp |", "|---|---|",
         f"| Áp sạch | {len(res['clean'])} |", f"| Xung đột, cần ghép tay | {len(res['conflict'])} |",
         f"| Không áp được | {len(res['failed'])} |", f"| Bỏ qua theo `dong-bo/bo-qua.txt` | {len(res['skipped'])} |",
         ""]
    if res["sensitive"]:
        d += ["### Cần review an toàn công vụ", "Javis đổi các tệp ảnh hưởng tới rào an toàn, quyền, cập nhật. "
              "Đối chiếu với `CBCC.md` và chạy `test_cbcc_vao_ro.py` trước khi duyệt:", ""]
        d += [f"- `{p}`" + (" (xung đột)" if p in res["conflict"] else "") for p in res["sensitive"]] + [""]
    if res["conflict"]:
        d += ["### Xung đột cần ghép tay", "Giữ thay đổi CBCC (ghi `CBCC OS:` tại chỗ), nhận phần mới của Javis:", ""]
        d += [f"- `{p}`" + (" (CBCC đã sửa, có trong UPSTREAM.md)" if p in res["cbcc_modified"] else "")
              for p in res["conflict"]] + [""]
    if res["failed"]:
        d += ["### Không áp được", ""] + [f"- `{p}` ({tt}): {err}" for p, tt, err in res["failed"]] + [""]
    wf = [p for p in res["skipped"] if p.startswith(".github/workflows/")]
    if wf:
        d += ["### Workflow GitHub Actions Javis đã đổi (bot không áp)",
                  "Token đồng bộ không có quyền sửa workflow. Xem từng tệp, cần thì áp tay "
                  "(so sánh ở link phía trên):", ""] + [f"- `{p}`" for p in wf] + [""]
    if res["changelog"]:
        d += [f"### Thay đổi của Javis ({len(res['changelog'])} bản)", ""]
        for v, day, line in res["changelog"][:60]:
            d.append(f"- **{v}** ({day}): " + "; ".join(line[:3]) + (" ..." if len(line) > 3 else ""))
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
    ap.add_argument("--to", default="HEAD", help="commit Javis đích (mặc định HEAD)")
    ap.add_argument("--report", default="", help="ghi báo cáo markdown ra tệp này")
    ap.add_argument("--commit", action="store_true")
    a = ap.parse_args(argv)
    # Repo được đồng bộ là repo của thư mục đang đứng (workflow đứng ở nhánh đồng bộ), không phải nơi để tệp này.
    root = Path(_git(Path.cwd(), "rev-parse", "--show-toplevel").strip())
    res = sync(root, Path(a.javis), a.to, commit=a.commit)
    bc = report(res)
    if a.report:
        Path(a.report).write_text(bc, encoding="utf-8")
    print(json.dumps({k: (len(v) if isinstance(v, list) else v) for k, v in res.items()}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
