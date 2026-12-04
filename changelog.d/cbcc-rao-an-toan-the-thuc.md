---
bump: minor
title: Safety rails hardened, Word format checker, civil-service profile fixes
---
## vi
### Thêm mới
- **Đo thể thức tệp Word (tool `cbcc_kiem_the_thuc`).** Đo khổ giấy, lề, phông, cỡ chữ, giãn dòng, số trang, quốc hiệu, tiêu ngữ, số ký hiệu, ngày tháng theo Phụ lục I Nghị định 30/2020/NĐ-CP, hoặc theo thể thức văn bản quy phạm pháp luật. Mục máy không kết luận được thì báo "cần xem".
- Người có quyền soạn thảo hoặc duyệt được gợi ý skill quy trình dự thảo chuẩn của gói "CBCC OS cơ bản".

### Cải thiện
- Trang Hồ sơ công vụ giữ lựa chọn "Chưa chọn" vai trò, và gợi ý vai trò theo đúng luật của máy chủ khi kiêm nhiệm nhiều chức vụ.
- Thanh bên ghi "Dựa trên Javis OS".

### Bảo mật
- **Rào an toàn công vụ chặn được 20 đường lách đã biết.** Nhận tài liệu mật ở mọi cách viết và trong tệp PDF, DOCX, XLSX; không cho hạ mức độ tài liệu; kiểm mọi model có thể chạy lượt đó, không chỉ model chính. Model không tự đặt Toàn quyền, không tự bật loop, không sửa việc người dùng đã nâng Toàn quyền. Plugin trùng tên trong brain không đè được rào.
- Loop thiếu mức quyền chạy mức `auto` (chỉ ghi nháp); việc giao cho Team chạy mức `auto`.

## en
### Added
- **Word format checker (`cbcc_kiem_the_thuc` tool).** Measures paper, margins, font, size, line spacing, page numbers and the header lines against the Vietnamese administrative format rules, or the legal normative format. Items a machine cannot judge are marked "needs review".
- Drafters and reviewers are offered the standard drafting process skill from the "CBCC OS basics" pack.

### Improved
- The civil-service profile page keeps an explicit "no role" choice, and suggests roles with the server's own rule when someone holds several positions.
- The sidebar reads "Based on Javis OS".

### Security
- **The public-service safety rails block 20 known bypasses.** Secret documents are recognised in any spelling and inside PDF, DOCX and XLSX files; document levels cannot be lowered; every model that may run a turn is checked, not just the main one. The model cannot set Full access, switch a loop on, or edit work the user raised to Full access. A same-named plugin in the brain cannot replace the rails.
- Loops without a level run at `auto` (drafts only); work handed to a Team runs at `auto`.
