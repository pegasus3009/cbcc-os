---
bump: patch
title: Guard against calling a missing self-learning method
---
## vi
### Sửa lỗi
- **Tự học không còn có thể hỏng âm thầm sau một lần đồng bộ.** Bản 0.704.1 gọi một hàm đã bị xoá, nên cứ 30 giây lại báo lỗi `'LearnFeature' object has no attribute 'tick'` và tính năng tự học ngừng chạy. Bản 0.704.2 đã sửa lời gọi; nay thêm một test chặn lỗi này quay lại ở lần đồng bộ sau, cho cả vòng lặp, Kanban, nhắc hẹn và thói quen vốn được gọi cùng một kiểu.

## en
### Fixed
- **Self-learning can no longer break silently after a sync.** Version 0.704.1 called a removed method, so every 30 seconds it logged `'LearnFeature' object has no attribute 'tick'` and self-learning stopped. Version 0.704.2 fixed the call; a test now keeps it from coming back with the next sync, for loops, Kanban, reminders and habits too, which the scheduler calls the same way.
