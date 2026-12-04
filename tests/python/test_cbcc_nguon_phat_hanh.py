"""CBCC OS - mọi nguồn cập nhật, image, kho của CBCC OS phải là của CBCC, không phải của Javis gốc.

Javis gốc đổi hạ tầng (0.685.0: git.javisos.com). Một lần đồng bộ lơ đãng có thể khiến máy CBCC tự cập nhật bằng mã hoặc
image của Javis, mất rào an toàn công vụ. Kiểm thử này đọc mã nguồn (không chạy server) nên rẻ và chạy ở mọi CI.

    python tests/run.py cbcc_nguon_phat_hanh
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import re
import sys

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))
    if not cond:
        fails.append(name)


def doc(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


CBCC = "pegasus3009/cbcc-os"
main = doc("server/main.py")
check("main.GITHUB_REPO là repo CBCC", re.search(r'^GITHUB_REPO = "pegasus3009/cbcc-os"', main, re.M) is not None)
m = re.search(r'^RELEASE_RAW = "([^"]+)"', main, re.M)
check("main.RELEASE_RAW (VERSION, CHANGELOG) đọc từ repo CBCC", bool(m) and CBCC in m.group(1), m.group(1) if m else "")
check("updater kéo mã từ repo CBCC", f'"https://github.com/{CBCC}.git"' in doc("server/updater.py"))
check("self_upgrade lấy nguồn từ repo CBCC", CBCC in re.search(r"^SOURCE_REPO\s*=.*$", doc("server/self_upgrade.py"), re.M).group(0))
ps = doc("server/packs_store.py")
check("kho mặc định là Civi Store", re.search(r'STORE_MAC_DINH = \("https://raw\.githubusercontent\.com/pegasus3009/cbcc-store/', ps) is not None)
check("địa chỉ kho của Javis (cũ, mới) quy về Civi Store", "https://git.javisos.com/javis-store/raw/index.json" in ps
      and "blogminhquy/javis-store/main/index.json" in ps)

import deploy_info  # noqa: E402
check("image chính thức là image CBCC", deploy_info.OFFICIAL_IMAGE == "ghcr.io/pegasus3009/cbcc-os")
_mode, _src = deploy_info.deploy_mode, os.environ.get("JAVIS_IMAGE_SOURCE")
deploy_info.deploy_mode = lambda: "docker"
try:
    os.environ["JAVIS_IMAGE_SOURCE"] = "ghcr.io/pegasus3009/cbcc-os"
    check("máy chạy image CBCC không bị gợi ý chuyển image", deploy_info.pulls_from_github() is False)
finally:
    deploy_info.deploy_mode = _mode
    if _src is None:
        os.environ.pop("JAVIS_IMAGE_SOURCE", None)
    else:
        os.environ["JAVIS_IMAGE_SOURCE"] = _src

for f in ("docker-compose.yml", "docker-compose.hostinger.yml", "docker-compose.build.yml"):
    imgs = re.findall(r"^\s*image:\s*(\S+)", doc(f), re.M)
    app = [i for i in imgs if "javis-os" in i or "cbcc-os" in i]
    check(f"{f}: image ứng dụng là của CBCC", bool(app) and all(i.startswith("ghcr.io/pegasus3009/cbcc-os") for i in app),
          str(app))
check("tệp đồng bộ cho Gate tải từ repo CBCC", f"raw.githubusercontent.com/{CBCC}/main/tools/javis-sync/" in doc("server/chat_bridge.py"))
js = doc("dashboard/console.js")
check("hướng dẫn Docker trên trang Cập nhật trỏ về CBCC",
      "git.javisos.com/javis-os/raw/docker-compose" not in js and "<code>git.javisos.com/javis-os:" not in js)

if fails:
    print(f"\nFAIL - test_cbcc_nguon_phat_hanh: {len(fails)} lỗi: {fails}")
    sys.exit(1)
print("\nOK - test_cbcc_nguon_phat_hanh: tất cả pass")
