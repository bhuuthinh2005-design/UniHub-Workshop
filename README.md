# UniHub Workshop

Hệ thống demo cho đồ án “Tuần lễ kỹ năng và nghề nghiệp”: sinh viên xem lịch và đăng ký workshop, admin quản trị, nhân sự check-in đồng bộ offline, nhập CSV sinh viên, tạo AI summary từ file PDF/text.

## Yêu cầu

- Python 3.11+.
- Không cần cài package ngoài. Backend dùng Python standard library và SQLite.

## Khởi chạy

```powershell
python src/app.py
```

Mở các trang:

- Sinh viên: http://127.0.0.1:8000/
- Admin: http://127.0.0.1:8000/admin
- Check-in mobile: http://127.0.0.1:8000/checkin

Database SQLite tự tạo tại `data/unihub.sqlite3` khi chạy lần đầu.

## Tài khoản mẫu

Mật khẩu của tất cả tài khoản mẫu là `password`.

| Vai trò | Email |
| --- | --- |
| Sinh viên | `sv001@uni.edu` |
| Sinh viên | `sv002@uni.edu` |
| Ban tổ chức | `organizer@uni.edu` |
| Nhân sự check-in | `checkin@uni.edu` |

## Dữ liệu mẫu

- Seed workshop, phòng và người dùng được tạo trong `src/app.py`.
- File CSV nhập sinh viên ban đêm nằm tại `data/students.csv`.
- Admin có nút “Nhập CSV sinh viên” để chạy import thủ công; app cũng có background scheduler theo biến `CSV_IMPORT_INTERVAL_SECONDS`, mặc định 24 giờ.

## Kiểm thử các luồng chính

1. Vào trang sinh viên, đăng nhập `sv001@uni.edu / password`.
2. Đăng ký workshop miễn phí để nhận QR payload và thông báo.
3. Đăng ký workshop có phí để chạy qua payment gateway, idempotency key và circuit breaker.
4. Copy token `UHW:...`, mở trang check-in, đăng nhập `checkin@uni.edu / password`, nhập token và bấm “Ghi nhận”.
5. Tắt mạng trình duyệt hoặc dùng DevTools offline, nhập thêm token; dữ liệu nằm trong localStorage và sẽ sync lại khi online.
6. Vào admin, đăng nhập `organizer@uni.edu / password`, xem thống kê, tạo/hủy workshop, upload file PDF/text để tạo summary.

## Payment gateway mode

Có thể mô phỏng lỗi gateway bằng biến môi trường:

```powershell
$env:PAYMENT_GATEWAY_MODE="flaky"; python src/app.py
```

Giá trị hỗ trợ:

- `ok`: luôn thành công.
- `flaky`: timeout ngẫu nhiên.
- `slow`: luôn timeout.
- `down`: luôn lỗi kết nối.

Sau 3 lỗi liên tiếp, circuit breaker chuyển sang `OPEN`, trả lỗi graceful cho luồng thanh toán nhưng các trang xem lịch, admin, check-in, CSV vẫn hoạt động.

## Cấu trúc

```text
blueprint/
  proposal.md
  design.md
  specs/
    auth.md
    registration.md
    payment.md
    checkin.md
    csv-import.md
    notification-ai-summary.md
src/
  app.py
  static/
data/
  students.csv
```

## Ghi chú về QR

Bản demo không phụ thuộc thư viện ngoài nên QR được biểu diễn bằng SVG payload và chuỗi token `UHW:...`. Trang check-in hỗ trợ nhập token thủ công; nếu trình duyệt hỗ trợ `BarcodeDetector`, nút camera native có thể đọc payload từ QR chuẩn do thiết bị khác tạo.
