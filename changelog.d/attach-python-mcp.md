---
bump: patch
title: Repo Library attaches Python MCP servers with their own settings
---

## vi

### Cải thiện
- Nút Gắn MCP nay chạy được cả MCP viết bằng Python (qua `uvx`, có sẵn trong image), kể cả gói có phần mở rộng như `docling-mcp[local]`.
- Công thức gắn được mang vài cài đặt riêng của chính gói đó (ví dụ chế độ chạy tại máy), và thẻ xác nhận hiện đủ các cài đặt này trước khi gắn.

### Bảo mật
- Công thức gắn chỉ còn nhận đúng tên gói và vài tuỳ chọn biết trước (`-y`, `--from`, `--python`, `--torch-backend`). Tuỳ chọn đổi nguồn tải gói hay chèn thêm gói (`--index-url`, `--with`, `--registry`, đường dẫn git hay URL) bị từ chối, và bỏ hẳn cách chạy bằng `docker`.

## en

### Improved
- The Attach MCP button now runs Python MCP servers too (through `uvx`, already in the image), including packages with extras such as `docling-mcp[local]`.
- An attach recipe may carry a few settings of the package itself (for example a local mode), and the confirm card shows them before attaching.

### Security
- An attach recipe now accepts only the package name and a few known options (`-y`, `--from`, `--python`, `--torch-backend`). Options that change where packages come from or add other packages (`--index-url`, `--with`, `--registry`, git paths or URLs) are refused, and running through `docker` is gone.
