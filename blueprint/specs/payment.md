# Đặc tả: Payment

## Mô tả

Payment xử lý workshop có phí, chống trừ tiền hai lần bằng idempotency key và cô lập lỗi gateway bằng circuit breaker.

## Luồng chính

1. Client sinh `Idempotency-Key`.
2. Backend tạo payment `pending` gắn với registration `pending_payment`.
3. Backend kiểm tra circuit breaker.
4. Nếu circuit cho phép, backend gọi payment adapter.
5. Thành công: payment `succeeded`, registration `confirmed`, gửi thông báo.
6. Timeout/lỗi: payment `timeout/failed`, registration giữ `pending_payment` đến TTL.
7. Retry cùng key trả lại payment intent cũ.

## Kịch bản lỗi

- Gateway timeout: không tạo giao dịch mới khi retry cùng key.
- Gateway lỗi liên tiếp: circuit `OPEN`, API không gọi gateway trong cooldown.
- Client gửi lại request do mất mạng: unique idempotency key trả kết quả cũ.

## Ràng buộc

- `payments.idempotency_key` unique.
- Payment lỗi không được làm sập endpoint xem lịch.
- Không xác nhận QR nếu payment chưa `succeeded`.

## Tiêu chí chấp nhận

- Cùng idempotency key không sinh hai payment.
- Sau nhiều lỗi, circuit breaker open và trả graceful message.
- Workshop miễn phí vẫn đăng ký được khi gateway down.
