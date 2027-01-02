# CBCC OS cho máy tính và điện thoại

Bản thử nghiệm kết nối tới máy chủ CBCC OS đã chạy. Bộ cài máy chủ Windows và macOS hiện có vẫn hoạt động riêng. Ứng dụng mới không tự cài Python, mô hình AI hay máy chủ.

## Kết nối

Nhập địa chỉ HTTPS gốc do đơn vị cấp, ví dụ `https://cbcc.example.org`. Không dán liên kết đăng nhập. Trên máy tính có thể chọn máy chủ cục bộ tại `http://127.0.0.1:7777`. Điện thoại phải truy cập được máy chủ qua HTTPS.

- Windows và macOS mở bảng điều khiển trong cửa sổ Tauri giới hạn điều hướng trong cùng nguồn. Đóng cửa sổ để đổi máy chủ. Luồng đăng nhập chuyển hướng sang tên miền khác cần thử riêng.
- Android và iOS dùng Capacitor Browser mở thẻ trình duyệt hệ thống trong ứng dụng. Đóng thẻ để đổi máy chủ.
- Mỗi thiết bị đăng nhập riêng. Ứng dụng nhớ địa chỉ sau khi mở cửa sổ, không kiểm tra máy chủ có trực tuyến hay không. Trên máy dùng chung, đăng xuất trong CBCC OS trước khi quên địa chỉ.

## Dựng bản thử

Workflow `CBCC OS clients` chạy khi thay đổi mã ứng dụng vào main hoặc khi khởi chạy thủ công. Tải kết quả ở Artifacts của lần chạy thành công. Khi cả bốn bản dựng trên main thành công, GitHub Releases nhận các gói thử nghiệm và SHA256SUMS.txt. Trang /download chọn bản đầy đủ mới nhất. Không phát hành lên cửa hàng.

Từ thư mục clients với Node 22, chạy `npm ci` và `npm test`. Mỗi nền tảng dùng một trong các cách sau.

- Windows hoặc macOS có Rust và công cụ xây dựng Tauri 2. Chạy `npm run prepare:app -- desktop` rồi `npm run tauri -- build --bundles nsis` trên Windows hoặc `npm run tauri -- build --bundles dmg` trên macOS.
- Android có JDK 21 và Android SDK 36. Chạy `npm run prepare:app -- android`, vào android rồi chạy `./gradlew assembleDebug`. APK nằm trong app/build/outputs/apk/debug. Khóa debug có thể thay đổi giữa các máy dựng.
- iOS trên macOS có Xcode. Chạy `npm run prepare:app -- ios` rồi `npx cap open ios`. Chọn máy giả lập. Cài trên thiết bị thật cần thiết lập ký trong Xcode.

Các thư mục android, ios và biểu tượng được tạo lại từ mã nguồn. Đưa tùy chỉnh vào prepare.mjs. Mã ứng dụng dự kiến là vn.fineai.cbccos, cần xác nhận trước khi đăng ký phát hành.

Trước khi phát hành, thử đăng nhập, tải tệp, mở lại phiên, đổi máy chủ, đăng xuất và mất mạng trên từng hệ điều hành. Bản thử chưa có ký phân phối, tự cập nhật ứng dụng, thông báo đẩy gốc hoặc đăng nhập sinh trắc học.
