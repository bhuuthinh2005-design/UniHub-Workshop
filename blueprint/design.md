# UniHub Workshop — Technical Design

## Kiến trúc tổng thể

UniHub Workshop dùng kiến trúc modular monolith cho bản đồ án: một backend API chứa các module Auth, Workshop, Registration, Payment, Notification, Check-in, CSV Import và AI Summary. Frontend gồm ba web UI tách vai trò: student web, admin web và mobile check-in web.

Lý do chọn modular monolith:

- Phù hợp quy mô đồ án, dễ chạy local và dễ chấm.
- Vẫn thể hiện rõ ranh giới module để sau này tách service Payment/Notification/AI nếu cần.
- Các nghiệp vụ cần nhất quán mạnh như giữ chỗ và đăng ký được xử lý bằng transaction trong cùng database.

Trong production, có thể triển khai API sau load balancer, dùng PostgreSQL thay SQLite, Redis cho rate limit/session/cache, RabbitMQ/Kafka cho notification và import jobs.

## C4 Diagram

### Level 1 — System Context

```mermaid
C4Context
title UniHub Workshop - System Context
Person(student, "Sinh viên", "Xem lịch, đăng ký, nhận QR, check-in")
Person(organizer, "Ban tổ chức", "Quản trị workshop và thống kê")
Person(staff, "Nhân sự check-in", "Quét QR tại cửa phòng")
System(unihub, "UniHub Workshop", "Quản lý đăng ký, thanh toán, thông báo, check-in")
System_Ext(legacy, "Hệ thống sinh viên cũ", "Export CSV ban đêm")
System_Ext(payment, "Payment Gateway", "Thu phí workshop")
System_Ext(ai, "AI Model", "Tóm tắt nội dung PDF")
System_Ext(email, "Email Provider", "Gửi email xác nhận")
Rel(student, unihub, "HTTPS")
Rel(organizer, unihub, "HTTPS admin")
Rel(staff, unihub, "HTTPS sync; offline queue khi mất mạng")
Rel(legacy, unihub, "CSV file một chiều")
Rel(unihub, payment, "HTTPS charge/refund adapter")
Rel(unihub, ai, "Text summary request")
Rel(unihub, email, "Notification adapter")
```

### Level 2 — Container

```mermaid
C4Container
title UniHub Workshop - Container Diagram
Person(student, "Sinh viên")
Person(organizer, "Ban tổ chức")
Person(staff, "Nhân sự check-in")
Container(studentWeb, "Student Web App", "HTML/CSS/JS PWA", "Lịch workshop, đăng ký, xem QR")
Container(adminWeb, "Admin Web App", "HTML/CSS/JS", "CRUD workshop, upload PDF, thống kê")
Container(checkinApp, "Mobile Check-in App", "HTML/CSS/JS PWA", "Offline queue, sync check-in")
Container(api, "Backend API", "Python HTTP server", "Auth, RBAC, registration, payment, notification, import, AI summary")
ContainerDb(db, "Relational DB", "SQLite demo / PostgreSQL production", "Users, workshops, registrations, payments, checkins")
Container(cache, "Rate Limit Store", "In-memory demo / Redis production", "Token bucket counters, sessions")
Container(queue, "Background Jobs", "Thread demo / Worker production", "CSV import, notification fanout")
System_Ext(payment, "Payment Gateway")
System_Ext(ai, "AI Model")
System_Ext(legacy, "Legacy CSV Export")
Rel(student, studentWeb, "Uses")
Rel(organizer, adminWeb, "Uses")
Rel(staff, checkinApp, "Uses")
Rel(studentWeb, api, "JSON/HTTPS")
Rel(adminWeb, api, "JSON/HTTPS")
Rel(checkinApp, api, "JSON/HTTPS sync")
Rel(api, db, "SQL transaction")
Rel(api, cache, "Rate limit/session lookup")
Rel(api, queue, "Enqueue jobs")
Rel(queue, legacy, "Read CSV")
Rel(api, payment, "Payment adapter with circuit breaker")
Rel(api, ai, "Summary adapter")
```

## High-Level Architecture Diagram

```mermaid
flowchart LR
  Student["Student Web"] -->|login/register| API["Backend API"]
  Admin["Admin Web"] -->|CRUD/upload PDF/import| API
  Checkin["Mobile Check-in PWA"] -->|sync events| API
  Checkin -->|mất mạng| LocalQueue["Local offline queue"]
  LocalQueue -->|online restored| Checkin
  API --> RBAC["RBAC middleware"]
  RBAC --> Workshop["Workshop module"]
  RBAC --> Registration["Registration module"]
  Registration --> RateLimit["Token bucket limiter"]
  Registration --> Tx["DB transaction BEGIN IMMEDIATE"]
  Tx --> DB[("Relational DB")]
  Registration --> Payment["Payment adapter"]
  Payment --> Idem["Idempotency key store"]
  Payment --> Circuit["Circuit breaker"]
  Circuit --> Gateway["Payment Gateway"]
  Registration --> Notify["Notification service"]
  Notify --> AppN["In-app notification"]
  Notify --> Email["Email adapter"]
  Admin --> PDF["PDF upload"]
  PDF --> Extract["Text extraction/cleaning"]
  Extract --> AI["AI summary adapter"]
  AI --> DB
  Legacy["Legacy Student System"] -->|nightly CSV| CSV["data/students.csv"]
  CSV --> Importer["CSV importer"]
  Importer --> DB
```

Khi Payment Gateway lỗi kéo dài, chỉ module Payment bị degrade: API xem lịch, admin, import CSV và check-in vẫn dùng DB bình thường. Khi mạng check-in mất, mobile app lưu local queue, không cần API cho đến khi online.

## Thiết kế cơ sở dữ liệu

Chọn relational database cho dữ liệu lõi vì cần ràng buộc unique, foreign key, transaction và consistency mạnh khi giữ chỗ. Demo dùng SQLite WAL; production dùng PostgreSQL. Dữ liệu cache/rate limit production nên dùng Redis vì cần TTL và atomic counter nhanh. File PDF lưu object storage production; demo chỉ lưu tên file và summary.

Entity chính:

```mermaid
erDiagram
  STUDENTS ||--o| USERS : maps_to
  USERS ||--o{ SESSIONS : owns
  ROOMS ||--o{ WORKSHOPS : hosts
  USERS ||--o{ REGISTRATIONS : registers
  WORKSHOPS ||--o{ REGISTRATIONS : has
  REGISTRATIONS ||--o{ PAYMENTS : paid_by
  REGISTRATIONS ||--o| CHECKINS : checked_in
  USERS ||--o{ CHECKINS : scans
  USERS ||--o{ NOTIFICATIONS : receives

  STUDENTS {
    string student_code PK
    string email
    string full_name
    string faculty
    string status
  }
  USERS {
    string id PK
    string email UK
    string role
    string student_code FK
    bool active
  }
  WORKSHOPS {
    string id PK
    string title
    string speaker
    string starts_at
    string room_id FK
    int capacity
    int price_cents
    string status
    string summary
  }
  REGISTRATIONS {
    string id PK
    string student_user_id FK
    string workshop_id FK
    string status
    string qr_token UK
    string expires_at
  }
  PAYMENTS {
    string id PK
    string registration_id FK
    string idempotency_key UK
    int amount_cents
    string status
    string gateway_ref
  }
  CHECKINS {
    string id PK
    string registration_id FK
    string device_event_id UK
    string status
  }
```

Ràng buộc quan trọng:

- `UNIQUE(student_user_id, workshop_id)` chống một sinh viên đăng ký trùng workshop.
- `UNIQUE(idempotency_key)` chống thanh toán trùng.
- `UNIQUE(device_event_id)` chống sync offline trùng sự kiện.
- `qr_token` unique để check-in xác thực registration.

## Luồng nghiệp vụ quan trọng

### Đăng ký workshop có phí

1. Sinh viên login và bấm đăng ký.
2. Client sinh `Idempotency-Key` và gửi API.
3. API kiểm tra RBAC role `student` và token bucket.
4. API mở transaction `BEGIN IMMEDIATE`, đọc workshop, kiểm tra số chỗ đã confirmed hoặc pending chưa hết hạn.
5. Nếu còn chỗ, tạo registration `pending_payment` với TTL 15 phút và payment `pending`.
6. API gọi payment adapter ngoài transaction.
7. Nếu gateway thành công: cập nhật payment `succeeded`, registration `confirmed`, xóa TTL giữ chỗ, gửi thông báo app/email và trả QR payload.
8. Nếu timeout/lỗi: payment `timeout/failed`, registration vẫn `pending_payment` đến khi hết hạn; client retry bằng cùng idempotency key.
9. Nếu circuit breaker `OPEN`: không gọi gateway, trả thông báo degrade; các chức năng khác vẫn hoạt động.

### Check-in offline và đồng bộ lại

1. Staff login trên mobile app.
2. Khi quét/nhập QR, app tạo `device_event_id`, `qr_token`, `scanned_at`.
3. Nếu offline hoặc API lỗi, event lưu trong localStorage queue.
4. Khi online, app gửi batch events đến `/api/checkins/sync`.
5. API kiểm tra role `checkin`, validate registration `confirmed`, ghi checkin trong transaction.
6. Event trùng `device_event_id` trả `duplicate`; registration đã check-in trả `duplicate_registration`.
7. Client xóa khỏi queue các event đã accepted/duplicate, giữ lại event rejected để nhân sự xử lý.

### Nhập dữ liệu CSV đêm

1. Legacy system export `data/students.csv`.
2. Background scheduler hoặc admin chạy import.
3. Importer kiểm tra header bắt buộc, đọc từng dòng, validate mã sinh viên/email/tên.
4. Dữ liệu hợp lệ được upsert vào `students` và `users`.
5. Dữ liệu trùng được update, không tạo duplicate.
6. Dòng lỗi bị skip và ghi số lượng; lỗi file ghi `import_jobs` status `failed`.
7. Import chạy trong transaction riêng, không chặn API xem lịch/đăng ký.

## Thiết kế kiểm soát truy cập

Mô hình RBAC:

| Role | Quyền |
| --- | --- |
| `student` | Xem workshop, đăng ký, xem vé/thông báo của bản thân |
| `organizer` | Tạo/sửa/hủy workshop, upload PDF, xem stats, chạy import CSV |
| `checkin` | Truy cập mobile check-in và sync QR events |

API kiểm tra token bearer trong bảng `sessions`, sau đó kiểm tra role ở từng endpoint. Trang admin và check-in chỉ là UI; bảo mật thật nằm ở API. Ví dụ, nếu sinh viên gọi `/api/admin/stats`, API trả `403` dù frontend bị sửa bằng DevTools.

## Thiết kế các cơ chế bảo vệ hệ thống

### Kiểm soát tải đột biến

Áp dụng Token Bucket nhiều tầng:

- Theo IP: giới hạn request burst từ cùng địa chỉ.
- Theo user/action: hạn chế sinh viên bấm đăng ký liên tục.
- Global registration bucket: bảo vệ endpoint đăng ký trong phút mở cổng.

Token Bucket phù hợp vì cho phép burst ngắn hợp lý nhưng vẫn kiểm soát tốc độ trung bình. Khi vượt ngưỡng, API trả `429` và `retry_after` để client đợi.

### Xử lý cổng thanh toán không ổn định

Payment adapter được bọc Circuit Breaker:

- `CLOSED`: gọi gateway bình thường.
- Sau 3 lỗi liên tiếp, chuyển `OPEN` trong 30 giây.
- `OPEN`: không gọi gateway, trả graceful degradation cho luồng thanh toán.
- Hết cooldown chuyển `HALF_OPEN`; một request thử thành công thì về `CLOSED`, lỗi thì mở lại.

Khi circuit open, chỉ workshop có phí bị ảnh hưởng. Lịch workshop, workshop miễn phí, admin, import CSV và check-in vẫn hoạt động.

### Chống trừ tiền hai lần

Client gửi `Idempotency-Key` cho mỗi ý định thanh toán. Backend lưu key unique trong bảng `payments`. Nếu client retry cùng key:

- Nếu payment đã tồn tại, API trả lại kết quả cũ thay vì tạo giao dịch mới.
- Nếu gateway timeout, sinh viên retry cùng key để tiếp tục cùng payment intent.
- Key được lưu bền vững; production có thể thêm TTL dọn dẹp sau 24-48 giờ tùy chính sách gateway.

## Các quyết định kỹ thuật quan trọng (ADR)

### ADR-01: Modular monolith trước microservices

Chọn modular monolith để giảm độ phức tạp triển khai local, nhưng vẫn giữ ranh giới module rõ. Đánh đổi là scale độc lập từng module chưa có ngay; production có thể tách Payment/Notification/Importer thành worker service.

### ADR-02: Relational database cho registration

Chọn SQL vì giữ chỗ cần transaction và unique constraints. NoSQL phù hợp log/event nhưng không phải nguồn sự thật cho chỗ ngồi.

### ADR-03: Token Bucket thay Fixed Window

Fixed Window dễ tạo burst ở ranh giới phút. Token Bucket mượt hơn, công bằng hơn và dễ trả `retry_after`.

### ADR-04: Offline-first check-in

Mobile check-in ghi local queue trước, sync sau. Đánh đổi là có thể phát hiện QR không hợp lệ muộn, nhưng không mất dữ liệu khi mạng yếu.
