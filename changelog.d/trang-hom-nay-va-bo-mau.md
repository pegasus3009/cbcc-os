---
bump: minor
title: CBCC OS colour theme and a Today page
---
## vi
### Tính năng mới
- **Trang Hôm nay** (`/ext/cbcc-hom-nay/`, mở từ trang Plugin): một màn hình gom việc đến hạn trong 3 ngày và việc quá hạn, văn bản đến chờ tiếp nhận trong `sources/van-ban-den/`, văn bản đã tiếp nhận, thư mới trong hòm thư. Bấm một việc là mở đúng việc đó ở trang Việc. Trang chỉ đọc; văn bản mật chỉ đếm, không hiện số ký hiệu, trích yếu.

### Cải thiện
- **Bộ màu CBCC OS**: xanh hành chính, nền sáng xám xanh thay cho tông cam của Javis. Áp tự động qua giao diện riêng (`branding/theme.css`), không sửa tệp nào của dashboard. Ai đã tự viết `theme.css` thì được giữ nguyên.

## en
### New
- **Today page** (`/ext/cbcc-hom-nay/`, opened from the Plugins page): tasks due within 3 days and overdue, incoming documents waiting in `sources/van-ban-den/`, documents received, and new inbox items on one screen. A task opens on the Tasks page. Read-only; secret documents are only counted.

### Improved
- **CBCC OS colour theme**: civil-service blue on a light grey-blue background instead of the orange Javis tone. Applied through the operator theme (`branding/theme.css`), no dashboard file is edited. A `theme.css` the operator wrote is kept.
