# Đặc tả: Đăng ký workshop

## Mô tả

Sinh viên xem workshop, biết số chỗ còn lại và đăng ký. Workshop miễn phí xác nhận ngay; workshop có phí đi qua luồng payment.

## Luồng chính

1. Sinh viên gọi `/api/workshops`.
2. Backend trả workshop published, phòng, sơ đồ phòng, giá, số chỗ còn lại.
3. Sinh viên bấm đăng ký.
4. Backend rate limit, kiểm tra role, mở transaction.
5. Backend đếm registration `confirmed` và `pending_payment` chưa hết hạn.
6. Nếu còn chỗ, tạo registration.
7. Với workshop miễn phí, registration chuyển `confirmed`, sinh QR payload và gửi thông báo.
8. Với workshop có phí, registration chuyển `pending_payment`, sau đó gọi payment.

## Kịch bản lỗi

- Hết chỗ: trả `409`, không tạo registration.
- Sinh viên đăng ký lại workshop đã confirmed: trả registration cũ.
- Request quá dày: trả `429 retry_after`.
- Workshop bị hủy: không cho đăng ký mới.

## Ràng buộc

- Không được vượt capacity dù nhiều request đồng thời.
- Một sinh viên chỉ có một registration cho một workshop.
- Pending payment phải có TTL để không giữ chỗ vĩnh viễn.

## Tiêu chí chấp nhận

- Hai sinh viên không thể cùng nhận chỗ cuối.
- Workshop miễn phí trả QR ngay.
- Workshop có phí không xác nhận nếu payment chưa thành công.
