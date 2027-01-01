---
bump: minor
title: CBCC OS desktop and mobile clients
---
## vi
### Thêm mới
- **Kiểm tra và đẩy lại** trong trạng thái GitHub cho phép chạy lại kiểm tra khi thay đổi chưa được commit.
- **Ứng dụng thử nghiệm** cho Windows, macOS, Android và trình giả lập iOS. Nhập địa chỉ máy chủ của đơn vị để mở CBCC OS.

### Sửa lỗi
- Kiểm tra trước khi đẩy mã chọn đúng bước dựng cho từng hệ điều hành và báo khi Gradle thiếu Java.

## en
### Added
- **Check and push again** in GitHub status reruns local checks even before the first commit.
- **Preview clients** for Windows, macOS, Android and the iOS simulator. Enter your organization's server address to open CBCC OS.

### Fixed
- Local checks select platform-specific build steps and report when Gradle cannot find Java.
