---
bump: minor
title: Zalo bot reads ZIP, RAR, 7z and TAR attachments
---
## vi
### Thêm mới
- **Bot Zalo đọc được tệp nén.** Tệp ZIP, RAR, 7z, TAR, TAR.GZ gửi qua Zalo cá nhân được giải nén tạm, các tệp PDF, Word, Excel và tệp chữ bên trong được đọc vào một khối nội dung có giới hạn, kèm danh sách tệp nào đã đọc, bị cắt hay chưa đọc. Tệp nén có mật khẩu, có đường dẫn không an toàn, quá 500 tệp hoặc giải ra quá 200 MB thì bot báo rõ thay vì đoán.

### Cải thiện
- **Câu báo khi bot ở mức Chỉ đọc không còn gọi người gửi là khách.** Câu mới nói rõ cần nâng lên Được ghi trên trang Chatbot để bot mở được tệp.

## en
### Added
- **The Zalo bot reads packaged files.** ZIP, RAR, 7z, TAR and TAR.GZ files sent over personal Zalo are unpacked to a temporary folder, and the PDF, Word, Excel and text files inside are read into one bounded block, with a list of which files were read, cut or skipped. A password-protected package, an unsafe path, more than 500 files or more than 200 MB unpacked gets a clear message instead of a guess.

### Improved
- **The read-only notice no longer calls the sender a customer.** It now says to raise the bot to Can write on the Chatbot page so it can open files.
