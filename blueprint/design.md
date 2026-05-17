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
%%{init: {
  'theme': 'base',
  'themeVariables': {
    'fontSize': '16px',
    'fontFamily': 'Arial'
  }
}}%%
graph TB
    subgraph users[" "]
        student["👤 Sinh viên<br/>Xem lịch, đăng ký, nhận<br/>mã QR, check-in"]
        organizer["⚠️ Ban tổ chức<br/>Tạo sự kiện, quản lý,<br/>xem thống kê"]
        staff["👥 Nhân sự Check-in<br/>Quét QR tại cửa phòng<br/>sự kiện"]
    end

    unihub["🏢 UniHub Workshop<br/>System<br/>Hệ thống quản lý, đăng ký<br/>thanh toán, thông báo workshop"]

    subgraph external[" "]
        legacy["📁 Hệ thống QL SV<br/>(Cũ)<br/>Xuất file CSV định kỳ"]
        payment["💳 Payment Gateway<br/>Cổng thanh toán giả lập"]
        ai["🤖 AI Provider<br/>(OpenAI)<br/>Tóm tắt nội dung file PDF"]
        email["📬 Notification Service<br/>Gửi Email / Push App /<br/>Telegram"]
    end

    student -->|Sử dụng| unihub
    organizer -->|Quản trị| unihub
    staff -->|Sử dụng| unihub

    unihub -->|Nhập dữ liệu<br/>CSV Batch| legacy
    unihub -->|Thực hiện giao dịch<br/>API| payment
    unihub -->|Gửi văn bản lấy<br/>tóm tắt API| ai
    unihub -->|Kích hoạt thông báo<br/>API| email

    style users fill:#f0f0f0,stroke:#999,stroke-width:2px
    style external fill:#f0f0f0,stroke:#999,stroke-width:2px
    style unihub fill:#1168bd,stroke:#000,stroke-width:2px,color:#fff
    style student fill:#e1f0ff,stroke:#4a90e2,stroke-width:1px
    style organizer fill:#e1f0ff,stroke:#4a90e2,stroke-width:1px
    style staff fill:#e1f0ff,stroke:#4a90e2,stroke-width:1px
    style legacy fill:#3a3a3a,stroke:#555,stroke-width:1px,color:#fff
    style payment fill:#3a3a3a,stroke:#555,stroke-width:1px,color:#fff
    style ai fill:#3a3a3a,stroke:#555,stroke-width:1px,color:#fff
    style email fill:#3a3a3a,stroke:#555,stroke-width:1px,color:#fff
```


### Level 2 — Container

```mermaid
%%{init: {
  'theme': 'base',
  'themeVariables': {
    'fontSize': '14px',
    'fontFamily': 'Arial'
  }
}}%%
graph TB
    subgraph users[" "]
        student["👤 Sinh viên"]
        organizer["⚠️ Ban tổ chức"]
        staff["👥 Nhân sự Check-in"]
    end

    subgraph system["🏢 UniHub Workshop System"]
        subgraph frontends[" "]
            studentWeb["📱 Student Web App<br/>HTML/CSS/JS PWA<br/>Lịch, đăng ký, xem QR"]
            adminWeb["🖥️ Admin Web App<br/>HTML/CSS/JS<br/>CRUD workshop, upload PDF"]
            checkinApp["📲 Mobile Check-in<br/>HTML/CSS/JS PWA<br/>Offline queue, sync"]
        end

        api["🔷 Backend API<br/>Python HTTP Server<br/>Auth, RBAC, registration,<br/>payment, notification,<br/>import, AI summary"]

        subgraph storage[" "]
            db[("🗄️ Relational DB<br/>SQLite demo / PostgreSQL<br/>Users, workshops, registrations")]
            cache["⚡ Rate Limit Store<br/>In-memory / Redis<br/>Token bucket, sessions"]
            queue["📤 Background Jobs<br/>Thread / Worker<br/>CSV import, notifications"]
        end
    end

    subgraph external[" "]
        payment["💳 Payment Gateway<br/>API + Circuit Breaker"]
        ai["🤖 AI Model<br/>Summary adapter"]
        legacy["📁 Legacy CSV Export<br/>Student data"]
    end

    student -->|Sử dụng| studentWeb
    organizer -->|Quản trị| adminWeb
    staff -->|Sử dụng| checkinApp

    studentWeb -->|JSON/HTTPS| api
    adminWeb -->|JSON/HTTPS| api
    checkinApp -->|JSON/HTTPS sync| api

    api -->|SQL transaction| db
    api -->|Rate limit lookup| cache
    api -->|Enqueue jobs| queue

    queue -->|Read CSV| legacy
    api -->|Payment adapter| payment
    api -->|Summary adapter| ai

    style users fill:#f0f0f0,stroke:#999,stroke-width:2px
    style system fill:none,stroke:#333,stroke-width:3px
    style frontends fill:#f0f0f0,stroke:#999,stroke-width:2px
    style storage fill:#f0f0f0,stroke:#999,stroke-width:2px
    style external fill:#f0f0f0,stroke:#999,stroke-width:2px
    style api fill:#1168bd,stroke:none,color:#fff
    style db fill:#3a3a3a,stroke:#555,stroke-width:1px,color:#fff
    style cache fill:#3a3a3a,stroke:#555,stroke-width:1px,color:#fff
    style queue fill:#3a3a3a,stroke:#555,stroke-width:1px,color:#fff
    style payment fill:#3a3a3a,stroke:#555,stroke-width:1px,color:#fff
    style ai fill:#3a3a3a,stroke:#555,stroke-width:1px,color:#fff
    style legacy fill:#3a3a3a,stroke:#555,stroke-width:1px,color:#fff
    style studentWeb fill:#e1f0ff,stroke:#4a90e2,stroke-width:1px
    style adminWeb fill:#e1f0ff,stroke:#4a90e2,stroke-width:1px
    style checkinApp fill:#e1f0ff,stroke:#4a90e2,stroke-width:1px
```

## High-Level Architecture Diagram

```mermaid
%%{init: {'theme': 'base', 'themeVariables': { 'fontSize': '16px', 'fontFamily': 'Arial'}}}%%
flowchart TD
  %% --- Các Actor/Frontend ---
  subgraph Clients [Giao diện người dùng]
    Student["Student Web App"]
    Admin["Admin Web App"]
    Checkin["Mobile Check-in PWA"]
  end

  %% --- Backend Core ---
  subgraph Backend [Backend API - Modular Monolith]
    direction TB
    API["API Gateway / Entry Point"]
    RBAC["RBAC & Auth Middleware"]
    
    subgraph Modules [Business Logic Modules]
      %% Module Workshop được mở rộng
      subgraph WorkshopModule [Workshop Module]
        WS_Logic["Workshop Management\n(CRUD/Schedules)"]
        PDF_Proc["PDF Processor\n(Extraction & Cleaning)"]
        AI_Adap["AI Summary Adapter\n(OpenAI)"]
      end

      %% Module Đăng ký
      subgraph RegModule [Registration Module]
        Reg_Logic["Registration Logic"]
        RateLimit["Rate Limiter\n(Token Bucket)"]
        Tx["Transaction Manager"]
      end
    end

    %% Dịch vụ hỗ trợ
    Payment["Payment Service\n(Idempotency & Circuit Breaker)"]
    Notify["Notification Service\n(In-app & Email)"]
    Importer["CSV Data Importer"]
  end

  %% --- Infrastructure/External ---
  DB[("Relational DB\n(PostgreSQL/SQLite)")]
  Gateway["External Payment Gateway"]
  AI_Service["OpenAI / AI Service"]
  Legacy["Legacy Student System\n(CSV Export)"]

  %% --- Các kết nối luồng nghiệp vụ ---
  
  %% Khách hàng vào API
  Student & Admin & Checkin --> API
  API --> RBAC

  %% Luồng Workshop
  RBAC --> WS_Logic
  WS_Logic --> DB
  Admin -->|"Upload PDF"| PDF_Proc
  PDF_Proc --> AI_Adap
  AI_Adap --> AI_Service
  AI_Adap -->|"Save Summary"| DB

  %% Luồng Đăng ký
  RBAC --> Reg_Logic
  Reg_Logic --> RateLimit
  RateLimit --> Tx
  Tx --> DB
  Reg_Logic --> Payment
  Payment --> Gateway
  Reg_Logic --> Notify

  %% Luồng Import & Check-in Offline
  Legacy -->|"Nightly CSV"| Importer
  Importer --> DB
  Checkin <-->|"Offline Queue/Sync"| API

  %% --- Tùy chỉnh màu sắc (Styles) ---
  style API fill:#f9f,stroke:#333,stroke-width:2px
  style DB fill:#1168bd,stroke:#000,stroke-width:2px,color:#fff
  style WorkshopModule fill:#e1f5fe,stroke:#01579b,stroke-width:2px
  style RegModule fill:#fff3e0,stroke:#e65100,stroke-width:2px
  style AI_Service fill:#f1f8e9,stroke:#33691e,stroke-width:2px
  style Gateway fill:#fce4ec,stroke:#880e4f,stroke-width:2px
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
