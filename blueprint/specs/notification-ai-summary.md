# Đặc tả: Notification và AI Summary

## Mô tả

Notification gửi xác nhận qua app/email và thiết kế mở để thêm kênh Telegram. AI Summary cho phép admin upload PDF/text, hệ thống trích nội dung, làm sạch và tạo tóm tắt hiển thị ở trang workshop.

## Luồng chính: Notification

1. Nghiệp vụ đăng ký/hủy workshop phát event nội bộ.
2. `NotificationService` duyệt danh sách channel.
3. Mỗi channel ghi một notification record với trạng thái `sent`.
4. Student web đọc `/api/my/notifications` để hiển thị in-app.

## Luồng chính: AI Summary

1. Organizer upload file ở admin.
2. Backend nhận base64 content.
3. Text extraction đọc chuỗi văn bản từ PDF/text.
4. Cleaning chuẩn hóa whitespace.
5. Summary adapter tạo bản tóm tắt ngắn và lưu vào `workshops.summary`.

## Kịch bản lỗi

- File không trích xuất được text: summary fallback yêu cầu cập nhật thủ công.
- Notification channel lỗi production: channel đó retry qua queue, không rollback registration.
- Kênh mới như Telegram: thêm adapter vào danh sách channel, không đổi nghiệp vụ đăng ký.

## Ràng buộc

- Notification không được làm thất bại transaction đăng ký sau khi registration đã xác nhận.
- Summary không được ghi đè các trường workshop khác.
- Admin upload phải yêu cầu role `organizer`.

## Tiêu chí chấp nhận

- Đăng ký thành công tạo ít nhất app/email notification.
- Upload file cập nhật summary hiển thị ở danh sách workshop.
- Thêm channel mới không cần sửa code registration.
