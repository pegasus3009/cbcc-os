# CBCC OS

Trợ lý AI công vụ cho cán bộ, công chức, viên chức UBND xã, phường (mô hình chính quyền địa phương 2 cấp). Bản fork của Javis OS, giấy phép MIT.

**Trạng thái: 0.1 thử nghiệm.** Chạy trên nền Javis OS 0.646.0, cộng các thay đổi dưới đây.

## Đã đổi so với Javis OS
| Hạng mục | Thay đổi | Bản |
|---|---|---|
| Kho cài đặt | Mặc định là **Civi Store** (`pegasus3009/cbcc-store`, công khai) thay cho Javis Store | 0.0 |
| Civi Store: kết nối | Kho lọc gói kết nối từ Javis Store mỗi ngày (job Quét Javis Store): 7 gói đã duyệt (Google Workspace, Gmail, Lịch, Sheets, Tasks, Zalo mở rộng, Playwright), giữ nguyên sha256; gói mới chờ Admin duyệt. Tên kho trên giao diện là "Civi Store" | 0.2 |
| Zalo | Kết nối Zalo mặc định **Chỉ đọc** (Javis: Toàn quyền) | 0.0 |
| Plugin `cbcc-zalo-guard` | Rào Zalo công vụ: chặn gửi tin khi chưa cho phép, ngoài lượt chat của chủ máy, tới nhóm ngoài danh sách, quá số tin mỗi giờ; chỉ đọc lịch sử các nhóm công việc đã chọn | 0.0 |
| Plugin `cbcc-ho-so` | **Hồ sơ công vụ**: trang khai báo 6 bước `/ext/cbcc-ho-so/` (đơn vị, khối và cơ quan, chức vụ, vị trí việc làm, lĩnh vực, xem trước bộ công cụ); tự tính bậc theo QĐ 368-QĐ/TW, quyền trong quy trình, đề xuất skill. Ghi vào bộ nhớ nên mọi lượt chat đều biết người dùng là ai. Tool `cbcc_ho_so` cho mọi engine | 0.1 |
| Cài đặt lần đầu | Xong trình cài đặt là chuyển thẳng tới trang khai báo hồ sơ công vụ | 0.1 |
| Tên, logo | Tiêu đề, thanh trên, thanh bên, ứng dụng cài trên điện thoại (PWA), trình cài Windows đổi thành **CBCC OS**; logo mới | 0.1 |
| Connector ẩn mặc định | Bản cài mới ẩn: Botcake, Google Ads, Google Analytics, Search Console, Substack, Cloudflare. Cài lại được từng cái ở trang Kết nối | 0.1 |
| Kênh cập nhật | Nút Cập nhật, kiểm tra bản mới, bộ cài lấy mã từ **`pegasus3009/cbcc-os`**, không từ Javis gốc (kéo từ Javis gốc sẽ ghi đè mọi thay đổi công vụ) | 0.1 |
| Bộ cài Windows | Cài vào `%USERPROFILE%\CBCCOS`, AppId riêng, tên CBCC OS; tệp cài `CBCCOS-Setup.exe` | 0.1 |
| Tên trợ lý | Mọi chữ hiển thị (giao diện, i18n, prompt hệ thống CLAUDE.md, thông báo) gọi trợ lý là **Civi**; "Javis OS" thành "CBCC OS", "Javis Store" thành "Civi Store". Từ đánh thức giọng nói nhận thêm "Civi" | 0.1 |
| Lời mời gắn sao | Tắt mặc định (lời mời gắn sao repo Javis gốc) | 0.1 |
| Mức quyền mặc định | Nhắc hẹn, loop, việc Kanban mặc định **auto** (chỉ ghi nháp; Javis: Toàn quyền). Chỉ người dùng nâng lên Toàn quyền ở trang Việc | 0.2 |
| Plugin `cbcc-an-toan` | Model tự đặt Toàn quyền thì bị từ chối; tài liệu `muc_do: mat` (hoặc có dấu MẬT đầu văn bản) không đọc, không ghi, không tìm được; tài liệu `noi-bo` chỉ đọc khi model chính được đơn vị duyệt (mặc định chỉ Ollama trên máy); AI không sửa được tệp cấu hình Zalo và tệp duyệt model, plugin `cbcc-*` và mã nguồn Civi; plugin trùng tên trong brain không đè được rào. Tool `cbcc_an_toan` (xem, quét) | 0.2 |
| Trợ lý theo vị trí công tác | Hồ sơ công vụ, bước 4: chọn 1 trong 25 vai trò khu vực công (khối Đảng, Chính quyền, MTTQ), tự gợi ý theo chức vụ cao nhất. Mỗi vai trò là một agent `vt-<mã>` trong gói `cbcc.vai-tro` của Civi Store | 0.2 |
| Trang hồ sơ: An toàn dữ liệu | Hiện model đang dùng, cảnh báo dữ liệu đi ra máy chủ nhà cung cấp, nút ghi nhận phê duyệt / bỏ phê duyệt | 0.2 |
| Plugin `cbcc-skill` | **Xưởng skill thẩm định** `/ext/cbcc-skill/`: tạo skill thẩm định hồ sơ từ 4 khung (cấp GCN lần đầu, chuyển mục đích, chuyển vị trí đất ở, đất đa mục đích) hoặc thủ tục tự đặt tên, hoàn thiện 9 bước có "Nhờ Civi gợi ý", lưu và khôi phục phiên bản, cảnh báo căn cứ hết hiệu lực. Tool `cbcc_skill`: gợi ý skill rồi hỏi người dùng chọn trước khi thẩm định, vá skill khi người dùng sửa kết luận (chỉ ghi khi họ đồng ý), đề xuất lên Civi Store (ẩn dữ liệu cá nhân, đóng zip, người dùng tự gửi, Admin duyệt) | 0.2 |
| Plugin `cbcc-hom-nay` | **Trang Hôm nay** `/ext/cbcc-hom-nay/`: việc đến hạn trong 3 ngày và quá hạn, văn bản đến chờ tiếp nhận (tệp trong `sources/van-ban-den/` chưa có phiếu) và đã tiếp nhận, thư mới trong hòm thư. Thả tệp văn bản đến vào trang để nạp vào kho (kiểm tra dấu mật trên bản tạm ngoài brain, tệp mật không được lưu), rồi chép câu nhờ Civi tiếp nhận; lập phiếu vẫn chờ người dùng xác nhận trong chat. Văn bản mật đã có chỉ đếm | 0.2 |
| Bộ màu | Xanh hành chính #1F4E8C, nền sáng xám xanh (Javis: cam). Plugin `cbcc-mac-dinh` chép `bo-mau.css` vào `branding/theme.css` (đường giao diện riêng lõi đã có); `theme.css` người quản trị tự viết thì giữ nguyên | 0.2 |
| Kernel `CLAUDE.md` | Trợ lý công vụ Civi: NGUỒN → QUY TRÌNH → SẢN PHẨM, Phiếu tự kiểm tra, không tự gửi, tự ban hành, không bịa số hiệu; bỏ phần trợ lý kinh doanh | 0.2 |

Danh sách file của Javis bị sửa: [UPSTREAM.md](UPSTREAM.md).

## Cài đặt
**Điều kiện:** repo `pegasus3009/cbcc-os` phải để **công khai**. Bộ cài và nút Cập nhật tải mã từ repo này mà không có token.

**Windows** (sau khi CI đóng bộ cài lên release `desktop` của repo này):
```powershell
irm https://raw.githubusercontent.com/pegasus3009/cbcc-os/main/packaging/windows/get-javis.ps1 | iex
```
Hoặc tải `CBCCOS-Setup.exe` ở trang Releases.

**Sau khi cài:**
1. Trình cài đặt lần đầu: đặt tài khoản, chọn mô hình AI, bấm "Tiếp: khai báo hồ sơ công vụ".
2. Khai báo hồ sơ 6 bước. Sửa lại bất cứ lúc nào tại `/ext/cbcc-ho-so/` hoặc trang Plugin, nút "Mở trang".
   Mỗi sáng mở **Hôm nay** (`/ext/cbcc-hom-nay/`) để xem việc sắp đến hạn, văn bản đến, thư mới.
3. Kho cài đặt: cài gói **CBCC OS cơ bản**.
4. Thẩm định hồ sơ: cài gói **Thẩm định hồ sơ NN&MT** ở Kho cài đặt, hoặc dựng skill cho loại hồ sơ của mình ở **Xưởng skill thẩm định** (`/ext/cbcc-skill/`).
5. Kết nối Zalo bằng **tài khoản phụ**, giữ mức Chỉ đọc. Khai báo nhóm công việc trong `<brain>/Javis/cbcc/zalo-guard.json`:
   ```json
   {"cho_phep_gui": false, "gui_toi_da_moi_gio": 10,
    "nhom_duoc_phep": [{"id": "<threadId>", "ten": "Nhóm điều hành UBND"}]}
   ```
   Hoặc nhờ trợ lý: "thêm nhóm X vào danh sách được phép" (tool `cbcc_zalo_guard`). Quyền gửi (`cho_phep_gui`) chỉ người dùng sửa tay.

## Giới hạn đã biết
- Xưởng skill thẩm định: nút "Nhờ Civi gợi ý" chép sẵn câu hỏi để dán vào chat Civi (trang plugin chưa gọi thẳng model). Lọc dữ liệu cá nhân khi đề xuất dựa trên mẫu chữ (họ tên sau Ông/Bà, số định danh, điện thoại, email, số thửa, tờ bản đồ): vẫn đọc lại gói trước khi gửi, vì Civi Store công khai.
- **Không cài chung một máy với Javis OS**: hai bản dùng chung cổng 7777 và tên mục tự khởi động `JavisOS`.
- Trang hồ sơ công vụ lưu vào **brain mặc định**; tool `cbcc_ho_so` lưu vào brain của lượt chat.
- Bản cho macOS vẫn tên `JavisOS-macOS.dmg`.
- Giữ nguyên chữ "Javis" có chủ đích: tên tool (`javis_*`), biến môi trường `JAVIS_*`, thư mục `<brain>/Javis/`, mã nguồn, tài liệu `docs/` và ghi công tác giả gốc. Đổi những thứ này sẽ làm hỏng brain cũ và khó kéo bản mới từ Javis.
- Sửa tên khi nhận giọng nói (nghe nhầm thành "Giá vít"...) vẫn sửa về "Javis", chưa có bộ sửa riêng cho "Civi".
- 12 đường lách của review độc lập 03/12/2026 (A1-A12) và 8 đường của lần review lại 04/12/2026 (R1-R8) đã vá, mỗi đường có một kiểm thử tái hiện trong `tests/python/test_cbcc_vao_ro.py`.
- Chưa rào: `javis_memory op=edit` ghi tệp bộ nhớ không qua kiểm `muc_do`; một plugin khác người dùng bật, chạy sau `cbcc-an-toan` và sửa tham số tool, thì tham số mới không được kiểm lại. Brain trên 20.000 tệp thì tìm theo nội dung bị chặn hẳn.
- Rào `muc_do` nhận dạng frontmatter (mọi cách viết), dấu MẬT / TỐI MẬT / TUYỆT MẬT / "Độ mật:" ở 25 dòng đầu, kể cả tệp PDF, DOCX, XLSX. KHÔNG phủ lệnh shell (Bash, `javis_terminal`) và tool riêng của Codex, Grok, Antigravity; PDF scan (ảnh) không bóc được chữ thì bị chặn luôn. Tài liệu mật vẫn phải để ngoài brain; dùng `cbcc_an_toan op=quet` để rà.
- Route của lõi nhận mức Toàn quyền chỉ khi lời gọi có dấu hiệu trình duyệt (Origin, Sec-Fetch-Site) hoặc phiên đăng nhập. Model có shell giả được header: đây là rào chống model tự tiện, không phải rào chống kẻ đã có shell trên máy.
- Claude Code chạy Grep từ thư mục CHA của brain thì hook không nhận ra brain; Grep qua Hub thì có.
- Duyệt model tính trên MỌI model có thể chạy lượt đó: model chính, các thẻ dự phòng, model chạy nền và model riêng của trợ lý. Một model chưa duyệt là chặn tài liệu nội bộ.
- Rào Zalo không phân biệt "người dùng bấm đồng ý" với "model tự gửi trong lượt chat của chủ". Chốt chặn chính vẫn là mức quyền kết nối.
- Đọc bộ đệm tin chung (`zalo_get_messages`) không lọc theo nhóm: tài khoản phụ chỉ nên tham gia nhóm công việc.

## Lộ trình
| Bản | Nội dung |
|---|---|
| 0.0 | Civi Store, Zalo Chỉ đọc, Rào Zalo, gói cơ bản |
| 0.1 (hiện tại) | Hồ sơ công vụ và trang khai báo 6 bước, đổi tên và logo, ẩn connector bán hàng, kênh cập nhật và bộ cài Windows riêng |
| 0.2 | Đủ 6 skill gói cơ bản, Xưởng năng lực cho Admin, đổi tên tệp bộ cài, chạy song song được với Javis |
| 0.3 | Vòng cơ quan: kho văn bản đơn vị, gói đơn vị |
