---
bump: patch
title: Repo Library attaches Python MCP servers with settings
---

## vi

### Cải thiện
- Nút Gắn MCP nay chạy được cả MCP viết bằng Python (qua `uvx`, có sẵn trong image), kể cả gói có phần mở rộng như `docling-mcp[local]`.
- Công thức gắn được mang theo vài biến môi trường đơn giản (ví dụ chế độ chạy tại máy). Các biến đổi đường nạp mã, nguồn tải gói, proxy hay chứng chỉ luôn bị từ chối.

## en

### Improved
- The Attach MCP button now runs Python MCP servers too (through `uvx`, already in the image), including packages with extras such as `docling-mcp[local]`.
- An attach recipe may carry a few plain environment settings (for example a local mode). Settings that change how code loads, where packages download from, the proxy or the certificates are always refused.
