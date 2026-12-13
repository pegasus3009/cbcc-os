---
bump: patch
title: Image ships OCR tools for scanned documents
---

## vi

### Thêm mới
- Image CBCC OS có sẵn Tesseract (kèm dữ liệu tiếng Việt) và Ghostscript, để kết nối OCR văn bản scan trong Civi Store chạy được ngay, không phải cài thêm gì. Tăng khoảng 40 MB; bỏ ra được bằng `--build-arg WITH_OCR_TOOLS=0`.

## en

### Added
- The CBCC OS image ships Tesseract (with Vietnamese data) and Ghostscript, so the Civi Store OCR connector for scanned documents works right away. About 40 MB more; leave it out with `--build-arg WITH_OCR_TOOLS=0`.
