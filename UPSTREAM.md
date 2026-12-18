# Đồng bộ với Javis OS gốc

CBCC OS bắt đầu từ một **bản chụp** của Javis OS, không mang theo lịch sử commit của Javis.

| | |
|---|---|
| Upstream | https://github.com/blogminhquy/javis-os |
| Bản chụp | `d11b24471ace52dc3953b7bd9d3a4a2dcfea64ef` (Javis OS 0.646.0, 27/11/2026) |
| Commit nhập | commit đầu tiên của repo này, "Nhập mã nguồn Javis OS 0.646.0" |

## Phần CBCC nằm trong file mới (không đụng file Javis)
- `system/plugins/cbcc-zalo-guard/`, `cbcc-ho-so/`, `cbcc-skill/` (Xưởng skill thẩm định), `cbcc-mac-dinh/` (ẩn connector bán hàng một lần qua `core_off`)
- `tests/python/test_cbcc_*.py` (có `test_cbcc_nguon_phat_hanh.py`: mọi nguồn cập nhật, image, kho phải là của CBCC), `CBCC.md`, `UPSTREAM.md`
- Cầu nối Javis: `tools/javis_sync.py`, `.github/workflows/dong-bo-javis.yml`, `dong-bo/`

## Nguyên tắc để còn cập nhật được
- Thay đổi của CBCC đặt vào **file mới** (plugin trong `system/plugins/cbcc-*`, tài liệu `CBCC.md`) hơn là sửa file của Javis.
- Khi buộc phải sửa file của Javis: sửa ít dòng nhất, ghi chú `CBCC OS:` ngay tại chỗ, và liệt kê trong bảng dưới.
- **Không sửa `server/main.py`** trừ khi không còn cách nào khác.

## File của Javis đã sửa
| File | Thay đổi | Vì sao |
|---|---|---|
| `server/packs_store.py` | `STORE_MAC_DINH` trỏ sang `pegasus3009/cbcc-store`; `LEGACY_STORE_URLS` gồm cả địa chỉ kho mới của Javis | Kho cài đặt mặc định là Civi Store |
| `system/mcp-catalog.json` | Zalo: `default_perm` `full` → `readonly`, sửa câu cảnh báo | An toàn công vụ: không tự gửi tin |
| `tests/python/test_kho_goi.py` | Kiểm tra kho mặc định là `cbcc-store` | Đi theo thay đổi trên |
| `README.md`, `docs/i18n/vi/README.md`, `QUICKSTART*.md`, `DEPLOY*.md` | Khối giới thiệu CBCC OS ở đầu README; đổi tên Javis → CBCC OS / Civi trong lời văn (giữ nguyên mã, biến `JAVIS_*`, đường dẫn, phần ghi công và ủng hộ tác giả Javis); lệnh cài, file compose, `git clone` trỏ về kho `pegasus3009/cbcc-os`; link Hostinger dùng mã giới thiệu của CBCC. Khi đồng bộ: giữ bản CBCC, chép tay phần hướng dẫn mới nếu có | |
| `server/main.py` | `GITHUB_REPO` → `pegasus3009/cbcc-os`; `RELEASE_RAW` → raw GitHub của CBCC (Javis: `git.javisos.com`) | Kiểm tra bản mới, đọc nhật ký từ repo CBCC |
| `server/deploy_info.py` | `OFFICIAL_IMAGE` → `ghcr.io/pegasus3009/cbcc-os`; không gợi ý "chuyển image" cho máy chạy image CBCC | Máy CBCC không bao giờ bị dẫn sang image Javis (không có rào công vụ) |
| `docker-compose.yml`, `docker-compose.hostinger.yml`, `docker-compose.build.yml`, `docker-compose.multi.yml`, `Dockerfile` | Image và nhãn nguồn trỏ về `ghcr.io/pegasus3009/cbcc-os` | Cùng lý do (trước 0.697 compose còn trỏ nhầm image Javis) |
| `server/chat_bridge.py` | `SYNC_SCRIPT_URL` tải từ repo CBCC | Mã chạy trên máy người dùng phải từ repo CBCC |
| `dashboard/console.js` | Hướng dẫn Docker ở trang Cập nhật (tải compose, ghim image) trỏ về CBCC | Cùng lý do |
| `server/updater.py` | `release_source()` → `pegasus3009/cbcc-os` | Nút Cập nhật không kéo Javis gốc đè lên |
| `server/self_upgrade.py` | `SOURCE_REPO` → `pegasus3009/cbcc-os` | Cùng lý do |
| `dashboard/app.js` | Xong trình cài đặt lần đầu chuyển tới `/ext/cbcc-ho-so/` (1 dòng) | Khai báo hồ sơ công vụ ngay |
| `dashboard/index.html`, `dashboard/manifest.json`, `dashboard/i18n/vi.json`, `en.json` | Tên CBCC OS ở tiêu đề, thanh trên, thanh bên, trình cài đặt, PWA | Thương hiệu |
| `dashboard/logo.png`, `favicon.png`, `icon-192.png`, `icon-512.png` | Logo CBCC OS | Thương hiệu |
| `.gitignore` | Bỏ qua `server/cbcc-mac-dinh.json` (dấu đã áp mặc định CBCC) và `server/branding/` (logo, bộ màu của máy đang chạy) | Như `core-off.json` |
| `tests/python/test_cloudflare_mac_dinh.py` | Chạy trên sổ gỡ trống riêng | Plugin `cbcc-mac-dinh` gỡ Cloudflare trên STATE_DIR dùng chung |
| `tests/python/test_packs_kho_state.py` | Chạy trên sổ gỡ trống riêng | Cùng lý do: trên STATE_DIR dùng chung, `load()` ít hơn `tat_ca()` |
| `tests/js/test_startup_bundle_single_page.js` | Trần JS lúc khởi động 3261 KB (Javis: 3260 KB) | Phần CBCC trong các tệp khởi động thêm khoảng 300 byte; đồng bộ Javis 0.704.1 vượt trần 247 byte |
| `.github/workflows/ci.yml` | Lấy các commit cũ cho test quay về từ `blogminhquy/javis-os` thay vì `origin` | Repo CBCC không có lịch sử Javis |
| `packaging/windows/*`, `packaging/macos/bootstrap.sh`, `.github/workflows/desktop-installers.yml` | Repo `pegasus3009/cbcc-os`, thư mục `CBCCOS`, AppId và tên CBCC OS | Bộ cài riêng |
| `tests/python/test_update_diagnose.py`, `test_desktop_installer.py`, `tests/js/test_linh_vat.js` | Đi theo các thay đổi trên | |

| Khoảng 950 file chuỗi hiển thị (`server/`, `dashboard/`, `system/`, `CLAUDE.md`, `tests/`) | Đổi tên trợ lý Javis thành Civi, chỉ trong chuỗi ký tự (không đổi tên biến, tool, đường dẫn). Làm bằng script tách chuỗi (Python tokenize, JS acorn); khi kéo bản mới gặp xung đột ở chuỗi thì nhận bản Javis rồi đổi lại | `REVIEWED_CLAUDE_MD_SHA256` đổi theo CLAUDE.md mới. KHÔNG đổi các file bị khoá băm: `server/improvement_*.py`, `turn_context.py`, `claude_cli.py`, `claude_sdk_engine.py`, `plan_accounts.py`, `system/plugins/javis-goal/plugin.py` |
| `server/reminders.py` (`MUC_QUYEN_MAC_DINH`), `system/plugins/javis-schedule/plugin.py` (`_LOOP_MODE_MAC_DINH`), `system/plugins/javis-task/plugin.py` (`_MODE_MAC_DINH`), `dashboard/tasks.js` (form) | Mức quyền mặc định `full` → `auto` cho nhắc hẹn, loop, việc Kanban; mô tả tool sửa theo | An toàn công vụ: AI không tự gửi, tự ban hành |
| `server/background_prompt.py` | Câu mặc định mức quyền của việc nền; hash `REVIEWED_CLAUDE_MD_SHA256` | Đi theo kernel |
| `CLAUDE.md` | Kernel công vụ: vai trò NGUỒN → QUY TRÌNH → SẢN PHẨM, mục "Public-service safety", mức quyền auto, Zalo phụ; bỏ mục hộp thư khách hàng, Data Cache doanh thu, công thức phân tích kinh doanh. Phần kỹ thuật (engine, tool, bộ nhớ) giữ nguyên | Kéo bản mới: nhận phần kỹ thuật của Javis, giữ các mục CBCC |
| `server/claude_secret_hook.py` | Thêm `EXTRA_HOOKS` (danh sách hook PreToolUse plugin gắn thêm), `add_to_options` gắn cả danh sách | Plugin `cbcc-an-toan` rào tool riêng của Claude Code mà không bọc `ClaudeSDK._options` |
| `tests/python/test_nhac_hen_muc_quyen.py`, `test_javis_schedule.py`, `test_team_gate_factory_0207.py`, `test_team_work_tools.py`, `test_improvement_trial_catalog.py`, `test_giao_viec_moi_engine.py`, `test_zalo_mcp.py`, `tests/js/test_level_note_0275.js`, `test_tasks_review_0426.js` | Kỳ vọng theo chính sách CBCC (mặc định auto, model truyền full bị từ chối, Zalo chỉ đọc) | Đi theo các thay đổi trên |
| `tests/python/test_improvement_trial_records.py` | Lấy nguyên bản từ Javis `c2876c5` (sửa test chập chờn do dọn rác SQLite, 2026-12-02) | Khi kéo bản mới thì trùng với Javis |
| `.claude/skills/javis-builder/SKILL.md` | Mẫu loop và rào an toàn: `mode: auto` mặc định, không ghi `full`, không bỏ trống `mode` | Đi theo mức quyền CBCC |
| `tests/python/test_prefix_slim.py` | Luật giữ trong CLAUDE.md là `mode: auto` | Đi theo kernel |
| `server/self_improve.py`, `server/improvement_trial_catalog.py` | Loop thiếu hoặc lạ `mode` chạy `auto` (Javis: `full`); route `/loops` và `/loops/toggle` chỉ nhận Toàn quyền và lệnh bật từ trang | Vá A2, A9, A11 |
| `server/reminders.py` | `from_dashboard()`; route `/reminders` và `/reminders/update` từ chối `full` không đến từ trang, hạ việc Toàn quyền về auto khi model sửa nội dung | Vá A9 |
| `server/main.py` | `TEAM_WORK_MODE = "auto"` | Team giao việc không chạy Toàn quyền |
| `requirements.txt` | Trần `claude-agent-sdk<0.2.190` (Javis: `<0.3`), vì 0.2.190 đổi cách ghép cờ và làm đỏ `test_improvement_query_dispatch.py` | Bỏ khi kéo bản Javis đã sửa `improvement_query_dispatch.py` |
| `server/plugins_host.py` | `_is_locked_slug`: plugin đi kèm `cbcc-*` không bị gói, người dùng hay brain đè | Vá A8 |

## Cầu nối với Javis gốc (cập nhật lõi qua phê duyệt)
Bản Javis đã đồng bộ lần cuối ghi trong `dong-bo/javis-goc.json` (sha, phiên bản, ngày). Bảng "Bản chụp" ở đầu tệp
là mốc ban đầu, không cập nhật nữa.

**Workflow "Đồng bộ Javis"** chạy 08:17 sáng thứ Hai, hoặc bấm Run workflow (có thể nhập commit, tag Javis cần lấy):
1. So bản đã đồng bộ với bản Javis đích. Áp **từng tệp** bằng `git apply --3way` trên nhánh `dong-bo-javis/<phiên bản>`.
2. Xếp mỗi tệp vào một nhóm: áp sạch, xung đột (cần ghép tay), không áp được, bỏ qua (`dong-bo/bo-qua.txt`).
   Thay đổi workflow `.github/workflows/` luôn bị bỏ qua và liệt kê riêng: token đồng bộ cố ý không có quyền
   Workflows, để bot không sửa được CI. Đánh dấu
   tệp ảnh hưởng an toàn công vụ (`dong-bo/nhay-cam.txt`) và tệp CBCC đã sửa (bảng ở trên).
3. Ghi `VERSION` = phiên bản Javis đích (CBCC đã cao hơn thì tăng patch), để điều kiện phiên bản của các gói Javis
   Store vẫn đúng. Thêm mục nhật ký cho bản đó vào `CHANGELOG.md` và `CHANGELOG.en.md` (tóm tắt các bản Javis được
   kéo về), và cập nhật `dong-bo/javis-goc.json`.
4. Mở **một PR chờ duyệt**, báo cáo nằm ở thân PR. Còn xung đột thì PR ở dạng nháp. **Bot không bao giờ tự merge.**
5. Đang có PR đồng bộ chưa xử lý thì bot không đè, chỉ bình luận rằng Javis đã có bản mới hơn.

**Người duyệt (chủ repo):**
- Phần nào CBCC không dùng: thêm vào `dong-bo/bo-qua.txt` (trên `main`), đóng PR, chạy lại workflow.
- Xem kỹ mục "Cần review an toàn công vụ". Mọi thay đổi ở đó phải giữ các luật trong `CBCC.md`.
  `test_cbcc_vao_ro.py` phải xanh.
- Ghép xung đột: giữ thay đổi CBCC (có ghi chú `CBCC OS:`), nhận phần mới của Javis. Có thể nhờ Claude Code làm trên
  nhánh của PR.
- CI xanh thì merge. Bot phát hành không có mảnh nào để đánh số nên giữ đúng số của lần đồng bộ, chỉ build.

Chạy tay trên máy (cùng công cụ với workflow):
```bash
git clone --filter=blob:none https://github.com/blogminhquy/javis-os /tmp/javis
git checkout -b dong-bo-javis/thu origin/main
python3 tools/javis_sync.py --javis /tmp/javis --report /tmp/bao-cao.md --commit
```
