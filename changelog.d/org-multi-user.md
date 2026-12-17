---
bump: minor
title: Organization mode: multiple users and roles
---
## vi
### Thêm mới
- **Chế độ tổ chức: một máy Civi cho nhiều người trong đơn vị.** Bật ở trang Tài khoản. Tài khoản đang dùng trở thành quản trị đầu tiên, phiên đăng nhập cũ vẫn giữ nguyên, các cuộc trò chuyện cũ vẫn còn. Chế độ cá nhân giữ nguyên như trước.
- **Ba vai trò: Quản trị, Cán bộ, Chỉ xem.** Quản trị tạo, khoá, đổi vai trò và xoá tài khoản ở trang Tổ chức. Cán bộ không vào được trang quản trị và không cài gói. Tài khoản Chỉ xem không chat với AI và không ghi gì.
- **Mã kích hoạt thay cho mật khẩu do quản trị đặt.** Mỗi mã dùng một lần, hết hạn sau 72 giờ, chỉ lưu dạng băm. Người dùng bấm Kích hoạt tài khoản ở màn đăng nhập và tự đặt mật khẩu; quản trị không bao giờ thấy mật khẩu. Khoá một tài khoản là đăng xuất người đó ngay trên mọi máy.
- **Bộ não riêng cho từng người.** Mỗi người chỉ dùng bộ não của mình và đọc kho chung (chỉ người được giao biên tập mới ghi vào kho chung). Mọi lối khác tới bộ não của người khác đều bị chặn và ghi vào nhật ký bảo mật.
- **Mặc định là chặn.** Trang và lệnh nào chưa được mở rõ cho một vai trò thì chỉ quản trị dùng được.
- **Giới hạn AI theo tài khoản.** Lượt chat của cán bộ chỉ chạy trên máy AI dùng API key, không bao giờ trên gói thuê bao của quản trị. Việc nền của cán bộ chạy ở mức tự động hoặc gợi ý. Quản trị đặt số lượt chat AI mỗi ngày, chung hoặc riêng từng người.
- **Phân quyền kết nối.** Quản trị chọn ai được dùng từng kết nối MCP trong khung chat và mức tối đa kết nối đó được làm trong lượt của cán bộ.

## en
### Added
- **Organization mode: one Civi install for many people in a unit.** Turn it on from the Account page. The account in use becomes the first admin, its signed-in sessions stay signed in and its old chats stay. Personal mode is unchanged.
- **Three roles: Admin, Staff, Viewer.** An admin creates, locks, re-roles and deletes accounts on the Organization page. Staff never reach admin pages and never install packs. A viewer never chats with the AI and never writes.
- **Activation codes instead of passwords set by the admin.** Each code works once, expires after 72 hours and is stored only as a hash. The person presses Activate account on the sign-in screen and sets their own password; the admin never sees it. Locking an account signs the person out at once on every device.
- **A private brain for each person.** Each person uses only their own brain and reads the shared store (only people given editing rights write to it). Every other way into someone else's brain is refused and written to the security log.
- **Deny by default.** A page or action not opened to a role on purpose stays admin-only.
- **AI limits per account.** A staff member's chat turns run only on API-key engines, never on the admin's subscription plans. Staff background work runs at automatic or suggest. The admin sets a daily number of AI chat turns, for everyone or per person.
- **Connector access.** The admin chooses who may use each MCP connector in chat and the highest level it may act at in a staff member's turn.
