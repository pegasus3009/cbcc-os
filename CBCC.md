# CBCC OS

Trợ lý AI công vụ cho cán bộ, công chức, viên chức UBND xã, phường (mô hình chính quyền địa phương 2 cấp). Bản fork của Javis OS, giấy phép MIT.

**Trạng thái: 0.0 thử nghiệm.** Chạy như Javis OS 0.646.0, cộng các thay đổi dưới đây.

## Đã đổi so với Javis OS
| Hạng mục | Thay đổi |
|---|---|
| Kho cài đặt | Mặc định là **Kho CBCC OS** (`pegasus3009/cbcc-store`) thay cho Javis Store |
| Zalo | Kết nối Zalo mặc định **Chỉ đọc** (Javis: Toàn quyền) |
| Plugin mới `cbcc-zalo-guard` | Rào Zalo công vụ: chặn gửi tin khi chưa cho phép, ngoài lượt chat của chủ máy, tới nhóm ngoài danh sách, quá số tin mỗi giờ; chỉ đọc lịch sử các nhóm công việc đã chọn |

Danh sách file của Javis bị sửa: [UPSTREAM.md](UPSTREAM.md).

## Cài bản 0.0
1. Cài như Javis OS (bộ cài Windows, macOS, Docker: xem phần README của Javis), nhưng lấy mã từ repo này.
2. Kho CBCC OS đang để **riêng tư** và chưa có ô nhập token trên giao diện: thêm token GitHub chỉ đọc vào `settings.json` (khóa `packs.tokens`, host `raw.githubusercontent.com`), xem README của kho. Khi kho chuyển sang công khai thì bỏ bước này.
3. Cài gói **CBCC OS cơ bản** từ Kho, vào brain đang dùng.
4. Tạo hồ sơ công vụ `memory/facts/ho-so-cong-vu.md` theo mẫu trong gói, thêm một dòng trỏ tới nó trong `memory/MEMORY.md`.
5. Kết nối Zalo bằng **tài khoản phụ**, giữ mức Chỉ đọc. Khai báo nhóm công việc:
   `<brain>/Javis/cbcc/zalo-guard.json`
   ```json
   {"cho_phep_gui": false, "gui_toi_da_moi_gio": 10,
    "nhom_duoc_phep": [{"id": "<threadId>", "ten": "Nhóm điều hành UBND"}]}
   ```
   Hoặc nhờ trợ lý: "thêm nhóm X vào danh sách được phép" (tool `cbcc_zalo_guard`). Quyền gửi (`cho_phep_gui`) chỉ người dùng sửa tay.

## Giới hạn đã biết
- Rào Zalo không phân biệt được "người dùng đã bấm đồng ý" với "model tự gửi trong lượt chat của chủ". Chốt chặn chính vẫn là mức quyền kết nối: để Chỉ đọc nếu không thật cần gửi.
- Đọc bộ đệm tin chung (`zalo_get_messages`) không lọc theo nhóm: vì vậy tài khoản phụ chỉ nên tham gia nhóm công việc.
- Tên sản phẩm, logo, giao diện vẫn là Javis; màn hình khai báo hồ sơ công vụ chưa có (bản 0.1).

## Lộ trình
| Bản | Nội dung |
|---|---|
| 0.0 (hiện tại) | Kho CBCC OS, Zalo Chỉ đọc, Rào Zalo, gói cơ bản (skill tiếp nhận văn bản đến) |
| 0.1 | Plugin hồ sơ công vụ, màn hình khai báo 6 bước, đổi tên và logo, ẩn module bán hàng, bộ cài riêng |
| 0.2 | Đủ 6 skill gói cơ bản, Xưởng năng lực cho Admin |
| 0.3 | Vòng cơ quan: kho văn bản đơn vị, gói đơn vị |
