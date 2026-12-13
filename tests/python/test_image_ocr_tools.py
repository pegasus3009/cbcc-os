"""The Docker image carries the OCR tools the Civi Store connector `cbcc-ocr-pdf` needs.

That connector runs OCRmyPDF, which calls the `tesseract` and `gs` programs. The container runs as a non-root user, so
nothing can install them after the build: they must be in the image, with the Vietnamese language data, in a layer that
runs as root before `USER javis`, and the build argument must be able to leave them out.

Run:
    python tests/run.py image_ocr_tools
"""
from _paths import ROOT  # noqa: E402,F401
import re
from pathlib import Path

fails = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        fails.append(name)


text = Path(ROOT, "Dockerfile").read_text(encoding="utf-8")
m = re.search(r"ARG WITH_OCR_TOOLS=1\nRUN (.+?)\n\n", text, re.S)
check("OCR layer present, on by default", bool(m))
layer = m.group(1) if m else ""
for pkg in ("tesseract-ocr", "tesseract-ocr-vie", "ghostscript"):
    check(f"installs {pkg}", re.search(r"(^|\s)" + re.escape(pkg) + r"(\s|$)", layer) is not None)
check("switch can leave it out", '"$WITH_OCR_TOOLS" = "1"' in layer)
check("apt lists removed in the same layer", "rm -rf /var/lib/apt/lists/*" in layer)
check("installed before dropping root", m is not None and text.index("ARG WITH_OCR_TOOLS") < text.index("\nUSER javis"))

print("\n" + ("PASS" if not fails else f"FAIL {len(fails)}: {fails}"))
raise SystemExit(1 if fails else 0)
