---
bump: minor
title: Dossier review skill workshop and Civi Store review pack
---
## vi
### Thêm mới
- **Xưởng skill thẩm định (`/ext/cbcc-skill/`).** Tạo skill thẩm định hồ sơ từ 4 khung (cấp GCN lần đầu, chuyển mục đích sử dụng đất, chuyển vị trí đất ở, đất đa mục đích) hoặc thủ tục tự đặt tên, hoàn thiện theo 9 bước có nút "Nhờ Civi gợi ý", thanh mức hoàn thiện, lưu bản cũ mỗi lần sửa và khôi phục được.
- **Tool `cbcc_skill` cho mọi engine.** Trước khi thẩm định, Civi gợi ý skill khớp hồ sơ và hỏi người dùng chọn bằng nút bấm. Người dùng sửa kết luận thì Civi đề xuất bản vá cho skill, chỉ ghi khi người dùng đồng ý.
- **Đề xuất skill lên Civi Store.** Kiểm theo Hiến chương, tự ẩn tên, số định danh, điện thoại, số thửa, tờ bản đồ; đóng zip trong `exports/de-xuat-skill/` và mở mẫu đề xuất. Người dùng tự gửi, Admin duyệt.
- **Cảnh báo căn cứ.** Báo khi văn bản trong mục Căn cứ pháp lý đã hết hiệu lực hoặc skill quá 180 ngày chưa cập nhật.

### Cải thiện
- Hồ sơ công vụ lĩnh vực Đất đai, Nông nghiệp và môi trường gợi ý skill `dv-tham-dinh-gcn-lan-dau` của gói "Thẩm định hồ sơ NN&MT" trên Civi Store.

## en
### Added
- **Dossier review skill workshop (`/ext/cbcc-skill/`).** Build review skills from 4 templates (first land certificate, land use change, residential plot relocation, multi-purpose land) or a custom procedure, finish them in 9 guided steps with an "Ask Civi" helper, a completeness bar, a saved copy on every edit and restore.
- **`cbcc_skill` tool for every engine.** Before a review Civi suggests the matching skill and asks the user to pick one with buttons. When the user corrects a conclusion, Civi proposes a skill patch and writes it only after the user agrees.
- **Propose a skill to Civi Store.** Checks the skill charter, masks names, ID and phone numbers, plot and map sheet numbers, packs a zip in `exports/de-xuat-skill/` and opens the proposal form. The user sends it, the Admin reviews.
- **Legal basis warnings.** Flags expired documents in the legal basis table and skills not updated for 180 days.

### Improved
- The civil-service profile for land and environment fields suggests `dv-tham-dinh-gcn-lan-dau` from the Civi Store review pack.
