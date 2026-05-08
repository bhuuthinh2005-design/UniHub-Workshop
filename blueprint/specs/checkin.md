# Đặc tả: Check-in offline

## Mô tả

Nhân sự check-in dùng mobile web app để ghi nhận QR token. App hoạt động offline bằng local queue và sync khi có mạng.

## Luồng chính

1. Staff đăng nhập role `checkin`.
2. App nhận QR token từ camera native hoặc nhập thủ công.
3. App tạo event gồm `device_event_id`, `qr_token`, `scanned_at`.
4. Event được lưu local trước.
5. Khi online, app gửi batch đến `/api/checkins/sync`.
6. Backend validate registration confirmed và ghi check-in.
7. Client xóa event đã accepted hoặc duplicate khỏi queue.

## Kịch bản lỗi

- Mất mạng: event vẫn nằm trong local queue.
- Sync lại cùng event: backend trả duplicate nhờ `device_event_id`.
- QR không hợp lệ/chưa thanh toán: trả rejected, client giữ lại để xử lý.
- Sinh viên đã check-in: trả duplicate_registration.

## Ràng buộc

- Không mất event khi reload trang.
- Sync phải idempotent.
- Chỉ role `checkin` được gọi API sync.

## Tiêu chí chấp nhận

- Có thể check-in khi offline và sync sau.
- Gửi lại cùng batch không tạo check-in trùng.
- Token chưa confirmed không được accepted.
