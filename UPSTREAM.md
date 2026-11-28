# Đồng bộ với Javis OS gốc

CBCC OS bắt đầu từ một **bản chụp** của Javis OS, không mang theo lịch sử commit của Javis.

| | |
|---|---|
| Upstream | https://github.com/blogminhquy/javis-os |
| Bản chụp | `d11b24471ace52dc3953b7bd9d3a4a2dcfea64ef` (Javis OS 0.646.0, 27/11/2026) |
| Commit nhập | commit đầu tiên của repo này, "Nhập mã nguồn Javis OS 0.646.0" |

## Nguyên tắc để còn cập nhật được
- Thay đổi của CBCC đặt vào **file mới** (plugin trong `system/plugins/cbcc-*`, tài liệu `CBCC.md`) hơn là sửa file của Javis.
- Khi buộc phải sửa file của Javis: sửa ít dòng nhất, ghi chú `CBCC OS:` ngay tại chỗ, và liệt kê trong bảng dưới.
- **Không sửa `server/main.py`** trừ khi không còn cách nào khác.

## File của Javis đã sửa
| File | Thay đổi | Vì sao |
|---|---|---|
| `server/packs_store.py` | `STORE_MAC_DINH` trỏ sang `pegasus3009/cbcc-store` | Kho cài đặt mặc định là Kho CBCC OS |
| `system/mcp-catalog.json` | Zalo: `default_perm` `full` → `readonly`, sửa câu cảnh báo | An toàn công vụ: không tự gửi tin |
| `tests/python/test_kho_goi.py` | Kiểm tra kho mặc định là `cbcc-store` | Đi theo thay đổi trên |
| `README.md` | Thêm khối giới thiệu CBCC OS ở đầu, giữ nguyên phần còn lại | |

## Cách kéo bản mới của Javis về
Vì không chung lịch sử, kéo bằng cách áp phần khác biệt giữa hai bản của Javis:

```bash
git clone --depth 200 https://github.com/blogminhquy/javis-os /tmp/javis
cd /tmp/javis
git diff d11b24471ace52dc3953b7bd9d3a4a2dcfea64ef <SHA_MOI> > /tmp/javis.patch
cd <cbcc-os>
git checkout -b dong-bo-javis-<phien-ban>
git apply --3way /tmp/javis.patch     # xung đột chỉ nên rơi vào các file ở bảng trên
python3 tests/run.py                  # hoặc bộ test liên quan
```
Sau khi gộp: cập nhật dòng "Bản chụp" ở trên thành `<SHA_MOI>`.
