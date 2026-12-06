---
bump: patch
title: Claude sign-in waits longer and says why no link came back
---
## vi
### Sửa lỗi
- **Thêm tài khoản Claude Code không còn báo "claude CLI không in URL" khi máy chậm.** Civi đợi tới 45 giây thay vì 12 giây, vì lần chạy đầu trên máy Windows văn phòng thường chậm. Nếu vẫn không có link, thông báo nêu Claude đã in gì và chỉ cách đăng nhập bằng PowerShell.

## en
### Fixed
- **Adding a Claude Code account no longer fails with "the claude CLI printed no URL" on a slow machine.** Civi waits up to 45 seconds instead of 12, since the first run on an office Windows PC is often slow. If no link comes, the message shows what Claude printed and how to sign in from PowerShell.
