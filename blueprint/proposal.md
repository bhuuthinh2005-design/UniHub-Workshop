# UniHub Workshop — Project Proposal

## Vấn đề

Tuần lễ kỹ năng và nghề nghiệp có 5 ngày, mỗi ngày 8-12 workshop diễn ra song song ở nhiều phòng. Google Form và email thủ công không còn phù hợp vì:

- Không hiển thị số chỗ còn lại theo thời gian thực.
- Khó chống trùng đăng ký và tranh chấp chỗ cuối.
- Email xác nhận, đổi phòng, hủy workshop đều phụ thuộc thao tác thủ công.
- Check-in tại cửa phòng không có dữ liệu tập trung và dễ mất dữ liệu khi mạng yếu.
- Dữ liệu sinh viên từ hệ thống cũ chỉ có CSV ban đêm, cần nhập định kỳ có kiểm soát.

## Mục tiêu

- Sinh viên xem lịch, phòng, sơ đồ phòng, số chỗ còn lại và đăng ký workshop.
- Hỗ trợ workshop miễn phí và có phí, có cơ chế chống trừ tiền hai lần.
- Sau khi đăng ký thành công, sinh viên nhận thông báo app/email và QR payload dùng check-in.
- Ban tổ chức tạo/sửa/hủy workshop, upload PDF để tạo AI summary và xem thống kê.
- Nhân sự check-in dùng mobile web app, ghi nhận offline và tự đồng bộ khi có mạng.
- Hệ thống chịu được tải mở đăng ký khoảng 12.000 sinh viên trong 10 phút đầu, trong đó 60% dồn vào 3 phút đầu bằng rate limiting, lock giao dịch và graceful degradation.

## Người dùng và nhu cầu

| Nhóm | Nhu cầu chính | Điều quan trọng nhất |
| --- | --- | --- |
| Sinh viên | Xem lịch, đăng ký, nhận xác nhận, check-in | Công bằng, nhanh, không bị đăng ký nhầm hoặc thanh toán hai lần |
| Ban tổ chức | Quản lý workshop, đổi phòng/giờ, hủy, xem thống kê | Kiểm soát truy cập, cập nhật an toàn, số liệu đúng |
| Nhân sự check-in | Quét QR tại cửa phòng bằng mobile | Hoạt động được khi mất mạng, đồng bộ không trùng |

## Phạm vi

Trong phạm vi:

- Web app sinh viên, web admin, mobile web app check-in.
- Backend API, SQLite database demo, seed data.
- RBAC cho 3 vai trò.
- Đăng ký miễn phí/có phí, giữ chỗ, payment adapter, circuit breaker, idempotency key.
- Thông báo app/email lưu trong hệ thống, thiết kế mở rộng kênh.
- AI summary local adapter cho file PDF/text.
- Import CSV sinh viên định kỳ và thủ công.

Ngoài phạm vi production:

- Payment gateway thật.
- Email SMTP thật.
- Hạ tầng cloud, CDN, WAF production.
- QR code chuẩn có thể quét bằng mọi app. Demo dùng QR payload/token để kiểm thử offline không cần thư viện ngoài.

## Rủi ro và ràng buộc

- Tranh chấp chỗ ngồi: cần giao dịch database có lock khi tạo registration.
- Tải đột biến: cần rate limit nhiều tầng, client retry có kiểm soát và API không bị spam.
- Payment không ổn định: không được kéo sập luồng xem lịch/check-in/admin; cần circuit breaker.
- Chống trừ tiền hai lần: mọi request thanh toán phải có idempotency key lưu bền vững.
- Check-in offline: mobile app phải lưu local queue và sync idempotent.
- Tích hợp một chiều CSV: import phải validate, upsert, log lỗi và không chặn app đang chạy.
