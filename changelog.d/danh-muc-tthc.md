---
bump: minor
title: Administrative procedure catalogue lookup and skill workshop by procedure code
---
## vi
### Thêm mới
- **Tra danh mục thủ tục hành chính.** Tool `cbcc_tthc` cho biết một thủ tục do cấp tỉnh, cấp xã hay cả hai thực hiện, theo quyết định công bố nào, có dịch vụ công trực tuyến không, và nên đọc bằng skill trình ký lĩnh vực nào. Civi kết luận thẩm quyền bằng dữ liệu, không đoán. Kèm danh mục TP.HCM cập nhật đến 10/10/2026: 327 thủ tục có phần việc cấp xã.
- **Nạp danh mục mới.** Khi Thành phố ra thông báo mới, nạp tệp PDF hoặc JSON; Civi báo thủ tục thêm, bỏ, đổi cấp thực hiện, đổi quyết định công bố, và chỉ ghi khi bạn đồng ý.
- **Xưởng skill thẩm định tạo khung theo mã thủ tục**: tự điền tên, cấp thực hiện, quyết định công bố; gợi ý 20 thủ tục nên làm trước (danh sách ước đoán).

## en
### Added
- **Administrative procedure catalogue lookup.** Tool `cbcc_tthc` tells which level handles a procedure, under which publishing decision, whether it is online, and which signing-review skill fits. Ships the Ho Chi Minh City catalogue as of 10/10/2026 (327 procedures with a commune-level part).
- **Import a new catalogue** from PDF or JSON with a change report; writes only after you agree.
- **The review-skill workshop builds a template from a procedure code**, filling in name, level and publishing decision; suggests 20 procedures to start with (an estimate).
