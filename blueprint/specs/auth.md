# Đặc tả: Auth và RBAC

## Mô tả

Hệ thống xác thực bằng email/mật khẩu, trả bearer token và kiểm soát quyền bằng role `student`, `organizer`, `checkin`.

## Luồng chính

1. Người dùng gửi email/mật khẩu đến `/api/login`.
2. Backend so khớp password hash và trạng thái `active`.
3. Backend tạo session token có hạn dùng.
4. Các API sau đó đọc `Authorization: Bearer <token>`.
5. Endpoint yêu cầu role nào thì kiểm tra role đó trước khi xử lý nghiệp vụ.

## Kịch bản lỗi

- Sai tài khoản hoặc mật khẩu: `401`.
- Token hết hạn hoặc thiếu token: `401`.
- Đúng token nhưng sai role: `403`.
- Sinh viên bị khóa qua CSV import: không tạo session mới.

## Ràng buộc

- Trang admin/check-in không được là lớp bảo mật duy nhất.
- Mọi API nhạy cảm phải kiểm tra role phía backend.

## Tiêu chí chấp nhận

- Sinh viên không gọi được API admin.
- Check-in staff không tạo/sửa workshop được.
- Organizer không cần quyền sinh viên để xem stats hoặc import CSV.
