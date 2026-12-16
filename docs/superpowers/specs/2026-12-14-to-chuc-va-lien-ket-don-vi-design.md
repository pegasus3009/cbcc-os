# CBCC OS cho tổ chức: nhiều người dùng, kho chung, liên kết đơn vị

Ngày: 2026-12-14. Trạng thái: bản thiết kế, chủ repo đã duyệt hướng đi.

## 1. Ý định

Hôm nay mỗi bản CBCC OS phục vụ đúng một người: một tài khoản chủ, mọi trí nhớ, hội thoại, việc, kết nối đều của người đó. Chủ repo muốn CBCC OS thành phần mềm **của tổ chức**:

- Một cơ quan, đơn vị (gọi chung là **tổ chức**) hoặc một **cộng đồng** cài một bản, có tài khoản **quản trị**, cấp tài khoản và phân quyền cho người dùng.
- Các tổ chức **kết nối với nhau** để dùng chung tài nguyên; nhiều tổ chức nối thành mạng để mở rộng.
- **Dữ liệu của từng tổ chức lưu riêng.**
- **Cá nhân** vẫn cài dùng một mình được, rồi **tham gia** tổ chức hay cộng đồng sau.

Vì sao (cách đọc của người viết, chủ repo chưa nói ngược lại): một xã, phường cài một lần cho toàn bộ cán bộ thay vì mỗi người một máy; các đơn vị dùng lại skill, mẫu, tri thức của nhau thay vì mỗi nơi tự làm lại.

Luật chia sẻ do chủ repo chốt: **hai đơn vị đã kết nối chỉ thấy những gì bên kia đánh dấu chia sẻ.**

## 2. Mục tiêu, không làm, phản mục tiêu

**Mục tiêu**
1. Một bản cài có nhiều người dùng, ba vai trò, mỗi người một không gian riêng.
2. Kho chung của tổ chức: mọi người đọc, người được giao mới sửa.
3. Liên kết hai tổ chức bằng mã mời; mỗi bên chỉ thấy danh mục bên kia chia sẻ; nối nhiều tổ chức thành mạng.
4. Bản cài cá nhân tham gia tổ chức hay cộng đồng, dữ liệu riêng vẫn của cá nhân.

**Không làm (lần này)**
- Một máy chủ trung tâm chứa nhiều tổ chức trong cùng một tiến trình (SaaS đa thuê bao).
- Đăng nhập bằng định danh nhà nước (VNeID), LDAP, SSO.
- Sửa chung thời gian thực một tài liệu giữa nhiều người.
- Đồng bộ hai chiều tự động dữ liệu giữa các tổ chức.
- Liên thông hệ thống quản lý văn bản (QLVB) chính thức.

**Phản mục tiêu (xảy ra thì coi là hỏng, dù tính năng chạy)**
- Bất kỳ dữ liệu nào của tổ chức A tới được tổ chức B khi A chưa đánh dấu chia sẻ cho B.
- Người dùng thường chạm được chức năng quản trị, hoặc đọc được không gian riêng của người khác.
- Hội thoại, trí nhớ cá nhân, khoá kết nối, mật khẩu đi ra khỏi bản cài.
- Nhiều người dùng chung một gói thuê bao AI cá nhân (trái điều khoản hãng, có nguy cơ khoá tài khoản; CLAUDE.md đã cảnh báo).
- Tài liệu `muc_do: mat` được chia sẻ, đọc hay nạp ở bất cứ đâu.
- Mỗi lần đồng bộ mã từ Javis OS gốc thành một trận sửa xung đột lớn.

## 3. Ràng buộc từ hiện trạng

- **Một tài khoản chủ**: khối `auth` trong `settings.json` (username, password_hash, salt, totp). Phiên đăng nhập là `{token: ts}` trong `STATE_DIR/.sessions.json`, siêu dữ liệu trong `SESSION_META`, không gắn với người nào (`config.new_session`, `config.valid_session`).
- **Cổng đăng nhập** là một middleware trong `server/main.py` (`_AUTH_PUBLIC_EXACT` và danh sách đường công khai): có phiên hợp lệ là qua, không phân biệt ai.
- **456 route** trong `main.py` (36.000 dòng) cộng các route trong `server/routes/`. Rất nhiều route nhận tham số `brain` từ trình duyệt.
- **Nhiều bộ não** đã có (`BRAINS_DIR=/brains`, mỗi bộ não một thư mục): nền tự nhiên cho không gian riêng của từng người.
- **Bộ não AI** chạy bằng gói thuê bao của chủ máy (Claude Code, Codex, Grok Build, Antigravity) hoặc API key.
- CBCC OS là **bản fork của Javis OS** và đồng bộ định kỳ với bản gốc: mã mới phải nằm ở module riêng, móc vào `main.py` càng ít chỗ càng tốt.
- Mỗi bản cài là một container Docker trên VPS nhỏ (2 CPU, 8 GB), dữ liệu trên volume `/data`, `/brains`.
- Đã có sẵn thư viện `cryptography` (dùng được Ed25519).
- Quy ước repo: định danh tiếng Anh, chữ trên màn hình qua i18n, `changelog.d/`, không dấu gạch dài.
- Pháp lý: Luật Bảo vệ dữ liệu cá nhân 91/2025/QH15 (dùng tối thiểu), quy định bảo vệ bí mật nhà nước (tài liệu mật không xử lý).

## 4. Các hướng đã cân nhắc

| Hướng | Cách làm | Được | Mất |
|---|---|---|---|
| **A. Mỗi tổ chức một bản cài, liên kết ngang hàng** (đã chọn) | Tổ chức nào cũng chạy bản riêng (VPS hoặc container riêng). Trong bản: nhiều người dùng, vai trò. Giữa các bản: liên kết có ký số, chỉ trao danh mục đã chia sẻ. | Dữ liệu tách hẳn về vật lý; hợp với cách CBCC OS đang cài; một đơn vị hỏng hay bị lộ không kéo đơn vị khác; không cần ai vận hành máy chủ trung tâm. | Mỗi đơn vị tự lo máy; liên kết phải tự xây (ký số, mời, thu hồi). |
| B. Một máy chủ trung tâm nhiều tổ chức | Mọi tổ chức ở chung một bản, tách bằng mã tổ chức trong dữ liệu. | Một nơi cập nhật; chia sẻ chỉ là đổi quyền. | Viết lại gần như toàn bộ 456 route; một lỗi phân quyền là lộ giữa các tổ chức; xa rời Javis gốc; một máy chủ chịu tải cả mạng. |
| C. Lai: thư mục trung tâm + bản cài riêng | Như A, thêm một dịch vụ trung tâm giữ danh bạ đơn vị và chuyển tiếp lời mời. | Tìm đơn vị dễ hơn. | Thêm một hệ thống phải vận hành và tin cậy; không cần cho giai đoạn đầu. Để ngỏ, làm sau nếu mạng lớn. |

Chủ repo chọn hướng A (duyệt thiết kế ngày 2026-12-14).

## 5. Thiết kế

Làm theo **bốn giai đoạn**, mỗi giai đoạn phát hành được riêng và hữu ích riêng. Thứ tự: 1 → 2 → 3 → 4.

### Giai đoạn 1: Nhiều người dùng và phân quyền trong một bản cài

**Chế độ bản cài.** Thêm cài đặt `mode`: `personal` (mặc định, như hôm nay) hoặc `organization` (tổ chức) hoặc `community` (cộng đồng). Bản đang chạy giữ `personal`, không đổi gì. Quản trị chuyển sang `organization`/`community` trong trang mới **Tổ chức**; chuyển là một chiều trừ khi chỉ còn một người dùng.

**Tài khoản.**
- Kho tài khoản mới `STATE_DIR/users.json` (mã hoá trường bí mật như `settings.json`): `id`, `username`, `display_name`, `role`, `password_hash`, `salt`, `totp`, `status` (`active` | `locked`), `brain`, `created`, `last_login`, `is_editor` (dùng ở giai đoạn 2).
- Khi bật chế độ tổ chức, tài khoản chủ hiện có thành người dùng đầu tiên, vai trò quản trị, giữ nguyên mật khẩu và 2FA. Khối `auth` cũ giữ lại để bản Javis cũ đọc được và để khôi phục bằng biến môi trường vẫn chạy (khôi phục luôn về tài khoản quản trị đầu tiên).
- Quản trị tạo tài khoản bằng **mã kích hoạt dùng một lần** (hết hạn 72 giờ): người dùng tự đặt mật khẩu, quản trị không bao giờ biết mật khẩu. Quản trị khoá, mở khoá, đặt lại (phát mã mới), đổi vai trò, xoá (xoá tài khoản; bộ não riêng chuyển vào kho lưu trữ, chỉ quản trị mở được, xoá hẳn sau thời hạn quản trị đặt).
- Không lưu số CCCD, điện thoại, ngày sinh của người dùng.

**Ba vai trò.**
| Vai trò | Được làm |
|---|---|
| `admin` Quản trị | Mọi thứ: người dùng, kết nối, gói, cấu hình AI, nhật ký, kho chung, liên kết đơn vị. |
| `staff` Cán bộ | Chat với Civi trong không gian riêng; tệp, trí nhớ, việc, nhắc việc của chính mình; dùng kết nối và skill được quản trị cho phép; đọc kho chung; xem Civi Store (không cài). |
| `viewer` Chỉ xem | Đọc kho chung và những gì được chia sẻ cho mình; không chat với AI, không ghi. Dùng cho cộng đồng, khách. |

**Phiên gắn với người.** `SESSION_META[token]` thêm `user_id`. Phiên cũ không có `user_id` được coi là của quản trị đầu tiên (để không ai bị đăng xuất khi nâng cấp). Khoá tài khoản thì thu hồi mọi phiên của người đó ngay.

**Phân quyền theo route, mặc định cấm.**
- Bảng chính sách `server/org_policy.py`: mỗi route (theo mẫu đường dẫn và phương thức) có một mức: `public`, `self` (mọi người đã đăng nhập, chỉ trong phạm vi của mình), `viewer`, `admin`.
- Middleware cổng đăng nhập hiện có hỏi bảng này sau khi xác định người dùng. **Route không có trong bảng thì chỉ quản trị dùng được.** Thêm route mới mà quên khai chính sách thì người thường không chạm được, không lộ.
- Kiểm thử bắt buộc: mọi route đã đăng ký phải có dòng chính sách (cùng kiểu `test_route_table`), và danh sách route mở cho `staff`/`viewer` được duyệt tay khi đổi.
- Chế độ `personal`: bảng chính sách không áp dụng, hành vi như hôm nay.

**Phạm vi bộ não (chống đọc chéo).**
- Mỗi người dùng có một bộ não riêng, tạo từ mẫu khi kích hoạt tài khoản.
- Một hàm duy nhất `org_scope.resolve_brain(user, requested)` quyết định bộ não được phép: người thường chỉ được bộ não của mình (đọc, ghi) và kho chung (đọc; ghi nếu `is_editor`). Bộ não khác: từ chối 403, ghi nhật ký.
- Mọi route nhận `brain` và mọi công cụ hub đọc, ghi tệp (`javis_read_file`, `javis_write_file`, `javis_list_dir`, `javis_search_files`, `javis_edit_file`, `javis_memory`...) đi qua hàm này. Không tin tham số `brain` từ trình duyệt.
- Phiên chat, hàng việc Kanban, nhắc việc, vòng lặp, việc nền gắn `owner_user_id`; danh sách chỉ trả của người hỏi (quản trị xem được tất cả ở trang quản trị, không đọc nội dung hội thoại riêng trừ khi người dùng chia sẻ).
- Việc nền của người thường chạy ở mức `auto` hoặc `suggest`, không bao giờ `full` (như luật hiện nay).

**AI trong chế độ tổ chức.**
- Quản trị cấu hình bộ não AI cho cả tổ chức. Mặc định chỉ bật các bộ não chạy bằng **API key do tổ chức trả** (OpenRouter, Anthropic API, OpenAI API, Gemini, ...).
- Bộ não chạy bằng **gói thuê bao cá nhân** (Claude Code, Codex, Grok Build, Antigravity) chỉ dùng cho chính tài khoản quản trị đã đăng nhập gói đó; người dùng khác không được chạy trên gói của người khác. Cho mỗi người tự đăng nhập gói của mình để sau (cần thư mục đăng nhập riêng từng người).
- Hạn mức theo người dùng: số lượt hoặc token mỗi ngày, quản trị đặt; hết hạn mức thì báo, không âm thầm dừng.

**Kết nối (MCP) và gói.**
- Chỉ quản trị cài gói, thêm kết nối.
- Mỗi kết nối có thêm "Ai được dùng": chỉ quản trị / mọi cán bộ / danh sách người cụ thể, và mức quyền tối đa cho người thường. Hub lọc công cụ theo người đang chat.
- Kết nối mang tài khoản cá nhân (ví dụ Zalo phụ của một người) để giai đoạn sau; giai đoạn 1 kết nối là của tổ chức.

**Màn hình.**
```
Người thường (staff)          Quản trị (admin)
------------------------      ------------------------------
Chat | Bộ não của tôi |       (tất cả như hôm nay)
Việc | Kho chung (đọc) |      + Tổ chức: Người dùng, Vai trò,
Civi Store (xem)              Hạn mức AI, Nhật ký, Chế độ
```
Trang **Người dùng**: danh sách (tên, vai trò, trạng thái, đăng nhập lần cuối), nút Tạo, Khoá, Phát mã đặt lại, Đổi vai trò.

**Nhật ký.** `security_log` ghi thêm `user` cho đăng nhập, thao tác quản trị, lần bị từ chối vì phân quyền. Trang Nhật ký của quản trị lọc theo người.

### Giai đoạn 2: Kho chung của tổ chức

- Một bộ não đặc biệt `kho-chung`, tạo khi bật chế độ tổ chức.
- Mọi người dùng đọc; quản trị và người có `is_editor` ghi.
- Civi tự dùng kho chung làm nguồn **Tham khảo** khi trả lời (cùng cơ chế tìm trong bộ não hiện có), ghi rõ trích từ kho chung.
- Skill, agent, workflow trong kho chung dùng được cho mọi người (như skill hệ thống).
- Người thường bấm **Đề xuất đưa vào kho chung** trên một tệp của mình; quản trị hoặc biên tập viên duyệt thì tệp được chép sang (bản chép, ghi người đề xuất và ngày).
- Tài liệu `muc_do: mat` không bao giờ được đề xuất, chép hay chia sẻ; `noi-bo` chỉ trong tổ chức, không ra khỏi bản cài.

### Giai đoạn 3: Liên kết đơn vị

**Danh tính đơn vị.** Mỗi bản cài chế độ tổ chức/cộng đồng sinh một cặp khoá Ed25519 (khoá riêng mã hoá trong `STATE_DIR`, như các bí mật khác) và một hồ sơ đơn vị: tên, cấp (xã, phường, tỉnh, sở...), địa bàn, địa chỉ HTTPS công khai. Vân tay khoá công khai (12 ký tự) hiện trong trang Tổ chức để hai quản trị đọc cho nhau qua điện thoại khi cần chắc chắn.

**Mời và nhận.**
1. Quản trị A bấm **Tạo mã mời liên kết**: một chuỗi (hoặc QR) chứa địa chỉ của A, khoá công khai của A, mã dùng một lần, hạn 72 giờ.
2. Quản trị B dán mã vào trang Liên kết. Bản B gọi `POST https://A/federation/handshake`, gửi hồ sơ và khoá công khai của B, ký bằng khoá của B.
3. Quản trị A thấy yêu cầu (tên B, vân tay) và bấm Chấp nhận. Hai bên lưu nhau trong `peers.json`: địa chỉ, khoá công khai, tên, trạng thái, ngày.
4. Không có bước nào cần máy chủ trung tâm.

**Danh mục chia sẻ.**
- Mỗi tổ chức có trang **Chia sẻ**: chọn từng mục để chia sẻ và chọn **cho ai** (một đơn vị, vài đơn vị, mọi đơn vị đã liên kết).
- Mục chia sẻ được: skill, agent, workflow tự xây; tệp hoặc thư mục trong **kho chung**; gói Civi Store tự đóng.
- **Không bao giờ chia sẻ được**: bộ não riêng của người dùng, hội thoại, trí nhớ, việc, kết nối và khoá của chúng, nhật ký, tài liệu `mat` hay `noi-bo`, danh sách người dùng. Đây là luật của mã, không phải tuỳ chọn.
- Mặc định không chia sẻ gì.

**Truyền tải.**
- HTTPS. Mỗi yêu cầu giữa hai đơn vị ký bằng khoá đơn vị, kèm thời điểm và số dùng một lần (chống phát lại, lệch tối đa 5 phút).
- Bên nhận kiểm chữ ký bằng khoá đã lưu, rồi **chỉ trả mục đã chia sẻ cho đúng đơn vị đó**; mục không chia sẻ trả "không tồn tại", không lộ là có.
- Kiểu kéo: B xem danh mục của A, chọn **Nhập** (skill, gói: cài như gói Civi Store, qua màn hình xác nhận, vào trạng thái tắt) hoặc **Đọc** (tài liệu: xem trực tiếp, hoặc chép về kho chung của B kèm nhãn nguồn "Đơn vị A, ngày ...").
- Đường liên kết mở ra công khai (`/federation/*`) chỉ nhận yêu cầu có chữ ký của đơn vị đã liên kết (trừ bước handshake có mã mời), có giới hạn tần suất.

**Thu hồi.**
- Bỏ chia sẻ một mục: từ lúc đó bên kia không đọc được nữa. Bản đã chép về bên kia vẫn còn ở bên kia, màn hình nói rõ điều này trước khi chia sẻ.
- Huỷ liên kết: mọi yêu cầu sau đó bị từ chối; bên kia thấy trạng thái "đã huỷ".

**Mạng nhiều đơn vị.**
- Liên kết luôn là **từng cặp**. Mạng là nhiều cặp, thường quanh một đơn vị đầu mối (ví dụ cấp trên liên kết với các xã, phường).
- **Không chia sẻ bắc cầu**: đầu mối chỉ chia sẻ được thứ của chính mình. Một mục đã nhập từ đơn vị khác chỉ chia sẻ tiếp được khi đơn vị gốc đã đánh dấu "cho chia sẻ lại" lúc chia sẻ; nhãn nguồn đi theo mục.
- Trang Liên kết có danh bạ: các đơn vị đã liên kết, gợi ý đơn vị mà đầu mối giới thiệu (đầu mối chỉ giới thiệu tên và địa chỉ của đơn vị đã đồng ý được giới thiệu), mỗi kết nối mới vẫn qua mã mời.

### Giai đoạn 4: Cá nhân tham gia tổ chức hay cộng đồng

Bản cài cá nhân (`personal`) có nút **Tham gia tổ chức**. Hai cách, người dùng chọn:

1. **Kết nối làm thành viên** (mặc định): nhập mã mời thành viên do quản trị tổ chức phát. Bản cá nhân thành một "đơn vị thành viên" liên kết với tổ chức (cùng cơ chế giai đoạn 3, thêm loại liên kết `member`). Người dùng thấy những gì tổ chức chia sẻ cho thành viên (kho chung, skill, mẫu). **Dữ liệu riêng ở lại máy mình**, tổ chức chỉ thấy tên và trạng thái. Rời tổ chức là huỷ liên kết, dữ liệu riêng còn nguyên.
2. **Chuyển vào tổ chức**: dùng mã kích hoạt tài khoản của tổ chức, bản cá nhân xuất bộ não riêng (dùng `brain_export`) và nhập vào tài khoản mới trên bản cài tổ chức sau khi người dùng xem danh sách những gì sẽ chuyển. Hội thoại cũ, khoá kết nối, đăng nhập AI không chuyển.

**Cộng đồng** khác tổ chức ở một chỗ: quản trị có thể bật **tự tham gia**: ai có đường dẫn công khai thì gửi yêu cầu, quản trị duyệt (hoặc tự duyệt nếu quản trị chọn). Vai trò mặc định của người mới là `viewer`.

## 6. Bảo mật và pháp lý

- Phân quyền mặc định cấm, cả trong bản cài (route không khai là chỉ quản trị) lẫn giữa các bản (mục không chia sẻ là không tồn tại).
- Khoá riêng của đơn vị, mật khẩu, khoá kết nối không bao giờ rời bản cài.
- Tài liệu `mat`: không đọc, không nạp, không chia sẻ; `noi-bo`: chỉ trong bản cài.
- Dữ liệu cá nhân tối thiểu: tài khoản chỉ giữ tên đăng nhập, tên hiển thị, vai trò.
- Nhật ký đủ để trả lời: ai đăng nhập, ai đổi quyền, ai chia sẻ gì cho đơn vị nào, đơn vị nào đã đọc mục nào.
- Civi vẫn không tự gửi, tự ban hành, tự trình ký với bất kỳ vai trò nào.

## 7. Giữ đồng bộ được với Javis OS

- Mã mới nằm ở module riêng: `server/org_users.py`, `server/org_policy.py`, `server/org_scope.py`, `server/federation/` (khoá, handshake, danh mục, ký), `server/routes/org.py`, `dashboard/org.js`.
- `main.py` chỉ thêm vài móc: middleware hỏi chính sách, `resolve_brain` ở các route nhận `brain`, `owner_user_id` khi tạo phiên chat, việc, nhắc. Mỗi móc là một dòng gọi sang module mới.
- Chế độ `personal` chạy đúng như hôm nay: một bản đồng bộ từ Javis không cần biết tới tổ chức.

## 8. Kiểm thử

- Mọi route có dòng chính sách; danh sách route mở cho `staff`/`viewer` chụp lại và so khi đổi.
- Cách ly: người A không đọc, liệt kê, tìm thấy, sửa được tệp, phiên chat, việc, nhắc của người B qua bất kỳ route nào hay công cụ hub nào (kiểm thử sinh tự động trên mọi route nhận `brain`).
- Vai trò: `viewer` không chat AI, không ghi; `staff` không vào trang quản trị, không cài gói.
- Liên kết: chữ ký sai, hết hạn, phát lại, đơn vị lạ, đơn vị đã huỷ đều bị từ chối; mục không chia sẻ trả không tồn tại; không chia sẻ bắc cầu khi chưa cho phép.
- Kiểm thử hai bản cài thật (hai container trong CI) đi trọn: mời, nhận, chia sẻ, nhập skill, đọc tài liệu, thu hồi.
- Nâng cấp: bản `personal` đang chạy lên bản mới không đổi hành vi, không đăng xuất ai.

## 9. Quyết định của người viết (chủ repo kiểm lại khi đọc)

1. **Mức mật của tệp không ghi `muc_do`.** Trong bản cài: tệp không ghi coi là `noi-bo` (chỉ trong tổ chức). Ra khỏi bản cài (chia sẻ cho đơn vị khác): chỉ những mục quản trị tự đánh dấu "được chia sẻ ra ngoài" lúc thêm vào danh mục, kể cả PDF, DOCX, ảnh (không ghi được frontmatter thì nhãn nằm trong danh mục chia sẻ). Không có nhãn thì không ra ngoài. Tệp có dấu hiệu mật (frontmatter `mat`, hoặc plugin `cbcc-an-toan` từ chối) không vào danh mục được; dùng lại đúng cổng của `cbcc-an-toan`, không viết cổng thứ hai.
2. **Dữ liệu đang có khi chuyển sang chế độ tổ chức** thuộc quản trị đầu tiên: mọi bộ não, phiên chat, việc, nhắc, vòng lặp, việc nền nhận `owner_user_id` của người đó. Bộ não mặc định là bộ não riêng của quản trị. `kho-chung` tạo mới, rỗng; quản trị tự chép vào. Bản `personal` nâng cấp không đổi gì.
3. **Kênh bot và tự động hoá của cả tổ chức** (Zalo, Telegram, Messenger, hộp thư, cảnh báo) do quản trị quản lý. Trong chế độ tổ chức chúng phải chạy bằng bộ não API key của tổ chức, không chạy bằng gói thuê bao cá nhân; trả lời từ bộ não quản trị chọn cho từng kênh (thường là `kho-chung` hoặc một bộ não riêng cho kênh). Cảnh báo bảo mật gửi tới mọi quản trị.
4. **Giai đoạn 1 không có chia sẻ giữa người với người trong một bản cài.** `viewer` đọc `kho-chung`; quản trị chỉ thấy siêu dữ liệu (danh sách phiên, thời điểm, số lượt), không thấy nội dung hội thoại riêng trên giao diện. Chia sẻ giữa người với người để giai đoạn sau nếu cần.
5. **Móc vào mã Javis là lớp riêng của bản fork**, không chờ bản gốc nhận. Thực thi tập trung: middleware HTTP kiểm và ép tham số `brain` (truy vấn, form, JSON); cổng WebSocket (`/ws`, `/ws/terminal`) kiểm người dùng lúc bắt tay; hub MCP nhận người dùng từ phiên (thêm định danh người dùng cạnh `X-Javis-Vault`) và gọi `resolve_brain`. Chỉ sửa tại chỗ những route mà cách tập trung không phủ được, có kiểm thử liệt kê chúng.
6. **Liên kết khi không có địa chỉ HTTPS công khai.** Bên được đọc phải có địa chỉ công khai (bản tổ chức chạy trên tên miền như cbcc.fineai.vn). Bản cá nhân sau NAT chỉ kéo về: thành viên chủ động gọi tổ chức, gửi nhịp trạng thái định kỳ; tổ chức không bao giờ gọi ngược vào máy thành viên. "Đã huỷ" được biết ở lần gọi kế tiếp.

## 10. Để lại cho người xây

- Định dạng chi tiết `users.json`, `peers.json`, danh mục chia sẻ; cách mã hoá trường bí mật (theo cách `settings.json` đang làm).
- Định dạng mã mời (chuỗi base64url hay QR), số dùng một lần, cách lưu chống phát lại.
- Bố cục từng trang mới, chữ trên màn hình (qua i18n).
- Con số mặc định của hạn mức AI, thời hạn lưu bộ não của tài khoản đã xoá.
- Cách chia việc trong từng giai đoạn và thứ tự PR.
