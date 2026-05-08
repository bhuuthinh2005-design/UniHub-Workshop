from __future__ import annotations

import base64
import csv
import hashlib
import html
import json
import os
import random
import re
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from http import HTTPStatus
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlparse


ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
STATIC_DIR = Path(__file__).resolve().parent / "static"
DB_PATH = DATA_DIR / "unihub.sqlite3"
CSV_PATH = DATA_DIR / "students.csv"
PASSWORD = "password"
SESSION_TTL_SECONDS = 60 * 60 * 10
PENDING_PAYMENT_TTL_SECONDS = 15 * 60


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def hash_password(password: str) -> str:
    return hashlib.sha256(("unihub:" + password).encode()).hexdigest()


def make_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


def qr_access_code(registration_id: str, qr_token: str) -> str:
    return hashlib.sha256(f"{registration_id}:{qr_token}:qr-access".encode()).hexdigest()[:28]


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


class TokenBucket:
    def __init__(self) -> None:
        self.buckets: dict[str, tuple[float, float]] = {}
        self.lock = threading.Lock()

    def allow(self, key: str, capacity: int, refill_per_second: float) -> tuple[bool, float]:
        now = time.monotonic()
        with self.lock:
            tokens, last = self.buckets.get(key, (float(capacity), now))
            tokens = min(float(capacity), tokens + (now - last) * refill_per_second)
            if tokens >= 1:
                self.buckets[key] = (tokens - 1, now)
                return True, 0.0
            retry_after = (1 - tokens) / refill_per_second if refill_per_second else 1
            self.buckets[key] = (tokens, now)
            return False, max(0.2, retry_after)


rate_limiter = TokenBucket()


class CircuitBreaker:
    def __init__(self, threshold: int = 3, cooldown: int = 30) -> None:
        self.threshold = threshold
        self.cooldown = cooldown
        self.state = "CLOSED"
        self.failures = 0
        self.opened_until = 0.0
        self.lock = threading.Lock()

    def before_call(self) -> tuple[bool, str]:
        with self.lock:
            now = time.monotonic()
            if self.state == "OPEN" and now >= self.opened_until:
                self.state = "HALF_OPEN"
                return True, self.state
            if self.state == "OPEN":
                return False, self.state
            return True, self.state

    def after_success(self) -> None:
        with self.lock:
            self.state = "CLOSED"
            self.failures = 0
            self.opened_until = 0.0

    def after_failure(self) -> None:
        with self.lock:
            self.failures += 1
            if self.state == "HALF_OPEN" or self.failures >= self.threshold:
                self.state = "OPEN"
                self.opened_until = time.monotonic() + self.cooldown

    def snapshot(self) -> dict:
        with self.lock:
            retry_after = max(0, int(self.opened_until - time.monotonic()))
            return {"state": self.state, "failures": self.failures, "retry_after": retry_after}


payment_breaker = CircuitBreaker()


class PaymentGateway:
    """A local gateway adapter that behaves like an unreliable external service."""

    def charge(self, payment_id: str, amount_cents: int, idempotency_key: str) -> dict:
        mode = os.environ.get("PAYMENT_GATEWAY_MODE", "ok").lower()
        if mode == "down":
            raise ConnectionError("payment gateway is down")
        if mode == "slow":
            time.sleep(2.2)
            raise TimeoutError("payment gateway timed out")
        if mode == "flaky" and random.random() < 0.45:
            raise TimeoutError("intermittent payment timeout")
        return {
            "gateway_ref": "gw_" + hashlib.sha1(f"{payment_id}:{idempotency_key}".encode()).hexdigest()[:18],
            "authorized_amount": amount_cents,
        }


payment_gateway = PaymentGateway()


def init_db() -> None:
    DATA_DIR.mkdir(exist_ok=True)
    with connect() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS students (
                student_code TEXT PRIMARY KEY,
                email TEXT UNIQUE NOT NULL,
                full_name TEXT NOT NULL,
                faculty TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('student','organizer','checkin')),
                student_code TEXT,
                full_name TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                FOREIGN KEY(student_code) REFERENCES students(student_code)
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id)
            );
            CREATE TABLE IF NOT EXISTS rooms (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                map_url TEXT NOT NULL,
                capacity INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS workshops (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                speaker TEXT NOT NULL,
                description TEXT NOT NULL,
                summary TEXT NOT NULL DEFAULT '',
                starts_at TEXT NOT NULL,
                ends_at TEXT NOT NULL,
                room_id TEXT NOT NULL,
                capacity INTEGER NOT NULL,
                price_cents INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL CHECK(status IN ('draft','published','cancelled')),
                pdf_filename TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(room_id) REFERENCES rooms(id)
            );
            CREATE TABLE IF NOT EXISTS registrations (
                id TEXT PRIMARY KEY,
                student_user_id TEXT NOT NULL,
                workshop_id TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('pending_payment','confirmed','cancelled','expired')),
                qr_token TEXT UNIQUE NOT NULL,
                expires_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(student_user_id, workshop_id),
                FOREIGN KEY(student_user_id) REFERENCES users(id),
                FOREIGN KEY(workshop_id) REFERENCES workshops(id)
            );
            CREATE TABLE IF NOT EXISTS payments (
                id TEXT PRIMARY KEY,
                registration_id TEXT NOT NULL,
                idempotency_key TEXT UNIQUE NOT NULL,
                amount_cents INTEGER NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('pending','succeeded','failed','timeout','circuit_open')),
                gateway_ref TEXT,
                error TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(registration_id) REFERENCES registrations(id)
            );
            CREATE TABLE IF NOT EXISTS notifications (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                channel TEXT NOT NULL,
                type TEXT NOT NULL,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id)
            );
            CREATE TABLE IF NOT EXISTS checkins (
                id TEXT PRIMARY KEY,
                registration_id TEXT NOT NULL,
                workshop_id TEXT NOT NULL,
                student_user_id TEXT NOT NULL,
                scanner_user_id TEXT NOT NULL,
                device_event_id TEXT UNIQUE NOT NULL,
                scanned_at TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(registration_id) REFERENCES registrations(id),
                FOREIGN KEY(workshop_id) REFERENCES workshops(id),
                FOREIGN KEY(student_user_id) REFERENCES users(id),
                FOREIGN KEY(scanner_user_id) REFERENCES users(id)
            );
            CREATE TABLE IF NOT EXISTS import_jobs (
                id TEXT PRIMARY KEY,
                source_path TEXT NOT NULL,
                status TEXT NOT NULL,
                total_rows INTEGER NOT NULL DEFAULT 0,
                imported_rows INTEGER NOT NULL DEFAULT 0,
                skipped_rows INTEGER NOT NULL DEFAULT 0,
                error TEXT,
                created_at TEXT NOT NULL
            );
            """
        )
        seed_data(db)


def seed_data(db: sqlite3.Connection) -> None:
    now = utcnow()
    rooms = [
        ("room_a101", "A101 - Innovation Hall", "/static/maps/a101.svg", 60),
        ("room_b202", "B202 - Career Lab", "/static/maps/b202.svg", 90),
        ("room_c303", "C303 - Studio", "/static/maps/c303.svg", 45),
    ]
    db.executemany("INSERT OR IGNORE INTO rooms(id,name,map_url,capacity) VALUES(?,?,?,?)", rooms)

    students = [
        ("SV001", "sv001@uni.edu", "Nguyễn An", "Công nghệ thông tin", "active", now),
        ("SV002", "sv002@uni.edu", "Trần Bình", "Kinh tế", "active", now),
        ("SV003", "sv003@uni.edu", "Lê Chi", "Thiết kế", "active", now),
    ]
    db.executemany(
        """
        INSERT INTO students(student_code,email,full_name,faculty,status,updated_at) VALUES(?,?,?,?,?,?)
        ON CONFLICT(student_code) DO UPDATE SET
            email=excluded.email,
            full_name=excluded.full_name,
            faculty=excluded.faculty,
            status=excluded.status,
            updated_at=excluded.updated_at
        """,
        students,
    )
    users = [
        ("user_sv001", "sv001@uni.edu", hash_password(PASSWORD), "student", "SV001", "Nguyễn An", 1, now),
        ("user_sv002", "sv002@uni.edu", hash_password(PASSWORD), "student", "SV002", "Trần Bình", 1, now),
        ("user_org", "organizer@uni.edu", hash_password(PASSWORD), "organizer", None, "Ban Tổ chức", 1, now),
        ("user_checkin", "checkin@uni.edu", hash_password(PASSWORD), "checkin", None, "Nhân sự Check-in", 1, now),
    ]
    db.executemany(
        """
        INSERT INTO users(id,email,password_hash,role,student_code,full_name,active,created_at) VALUES(?,?,?,?,?,?,?,?)
        ON CONFLICT(email) DO UPDATE SET
            role=excluded.role,
            student_code=excluded.student_code,
            full_name=excluded.full_name,
            active=excluded.active
        """,
        users,
    )
    workshops = [
        (
            "ws_ai_resume",
            "Phòng khám CV cùng AI",
            "Ms. Linh Phạm",
            "Thực hành biên tập CV với công cụ AI, tập trung vào cách viết thành tích đo được và điều chỉnh hồ sơ cho từng vị trí.",
            "Workshop giúp sinh viên nâng cấp CV bằng AI, nhận phản hồi trực tiếp và chuẩn bị hồ sơ ứng tuyển chuyên nghiệp hơn.",
            "2026-05-18T08:30:00+07:00",
            "2026-05-18T10:00:00+07:00",
            "room_a101",
            60,
            0,
            "published",
            None,
            now,
            now,
        ),
        (
            "ws_cloud",
            "Khởi đầu sự nghiệp Cloud",
            "Mr. Quân Đỗ",
            "Tổng quan các vị trí Cloud Engineer, DevOps và lộ trình chứng chỉ nên bắt đầu cho sinh viên mới vào ngành.",
            "Workshop có phí về lộ trình nghề nghiệp Cloud, bài tập triển khai nhỏ và cách chuẩn bị portfolio kỹ thuật.",
            "2026-05-18T09:00:00+07:00",
            "2026-05-18T11:00:00+07:00",
            "room_b202",
            90,
            50000,
            "published",
            None,
            now,
            now,
        ),
        (
            "ws_interview",
            "Luyện phỏng vấn nhanh",
            "HR Partner Team",
            "Phỏng vấn thử theo nhóm nhỏ, nhận feedback về câu trả lời, tác phong và cách kể câu chuyện kinh nghiệm.",
            "Sinh viên thực hành phỏng vấn nhanh và nhận góp ý trực tiếp từ đội ngũ HR.",
            "2026-05-19T13:30:00+07:00",
            "2026-05-19T15:00:00+07:00",
            "room_c303",
            45,
            0,
            "published",
            None,
            now,
            now,
        ),
    ]
    db.executemany(
        """
        INSERT INTO workshops(
            id,title,speaker,description,summary,starts_at,ends_at,room_id,capacity,price_cents,status,pdf_filename,created_at,updated_at
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET
            title=excluded.title,
            speaker=excluded.speaker,
            description=excluded.description,
            summary=excluded.summary,
            starts_at=excluded.starts_at,
            ends_at=excluded.ends_at,
            room_id=excluded.room_id,
            capacity=excluded.capacity,
            price_cents=excluded.price_cents,
            status=excluded.status,
            updated_at=excluded.updated_at
        """,
        workshops,
    )


class NotificationService:
    channels = ("app", "email")

    @classmethod
    def send(cls, db: sqlite3.Connection, user_id: str, type_: str, title: str, body: str) -> None:
        for channel in cls.channels:
            db.execute(
                "INSERT INTO notifications(id,user_id,channel,type,title,body,status,created_at) VALUES(?,?,?,?,?,?,?,?)",
                (make_id("ntf"), user_id, channel, type_, title, body, "sent", utcnow()),
            )


class SummaryModel:
    @staticmethod
    def extract_text(raw: bytes) -> str:
        decoded = raw.decode("latin-1", errors="ignore")
        strings = re.findall(r"\(([^()]{8,})\)", decoded)
        text = " ".join(strings) if strings else decoded
        text = re.sub(r"\s+", " ", text)
        return text.strip()

    @classmethod
    def summarize(cls, raw: bytes) -> str:
        text = cls.extract_text(raw)
        if not text:
            return "Chưa trích xuất được nội dung từ file PDF. Ban tổ chức cần cập nhật mô tả thủ công."
        sentences = re.split(r"(?<=[.!?])\s+", text)
        summary = " ".join(sentences[:3]).strip()
        return summary[:700] or text[:700]


def import_students_csv(path: Path = CSV_PATH) -> dict:
    job_id = make_id("imp")
    total = imported = skipped = 0
    error = None
    status = "succeeded"
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            required = {"student_code", "email", "full_name", "faculty", "status"}
            if not required.issubset(set(reader.fieldnames or [])):
                raise ValueError("CSV must contain: " + ", ".join(sorted(required)))
            with connect() as db:
                db.execute("BEGIN")
                for row in reader:
                    total += 1
                    code = (row.get("student_code") or "").strip()
                    email = (row.get("email") or "").strip().lower()
                    name = (row.get("full_name") or "").strip()
                    faculty = (row.get("faculty") or "").strip()
                    student_status = (row.get("status") or "active").strip() or "active"
                    if not code or "@" not in email or not name:
                        skipped += 1
                        continue
                    db.execute(
                        """
                        INSERT INTO students(student_code,email,full_name,faculty,status,updated_at)
                        VALUES(?,?,?,?,?,?)
                        ON CONFLICT(student_code) DO UPDATE SET
                            email=excluded.email,
                            full_name=excluded.full_name,
                            faculty=excluded.faculty,
                            status=excluded.status,
                            updated_at=excluded.updated_at
                        """,
                        (code, email, name, faculty, student_status, utcnow()),
                    )
                    db.execute(
                        """
                        INSERT INTO users(id,email,password_hash,role,student_code,full_name,active,created_at)
                        VALUES(?,?,?,?,?,?,?,?)
                        ON CONFLICT(email) DO UPDATE SET
                            student_code=excluded.student_code,
                            full_name=excluded.full_name,
                            active=excluded.active
                        """,
                        (make_id("user"), email, hash_password(PASSWORD), "student", code, name, 1 if student_status == "active" else 0, utcnow()),
                    )
                    imported += 1
                db.execute(
                    "INSERT INTO import_jobs(id,source_path,status,total_rows,imported_rows,skipped_rows,error,created_at) VALUES(?,?,?,?,?,?,?,?)",
                    (job_id, str(path), status, total, imported, skipped, None, utcnow()),
                )
                db.commit()
    except Exception as exc:
        status = "failed"
        error = str(exc)
        with connect() as db:
            db.execute(
                "INSERT INTO import_jobs(id,source_path,status,total_rows,imported_rows,skipped_rows,error,created_at) VALUES(?,?,?,?,?,?,?,?)",
                (job_id, str(path), status, total, imported, skipped, error, utcnow()),
            )
            db.commit()
    return {"job_id": job_id, "status": status, "total": total, "imported": imported, "skipped": skipped, "error": error}


def schedule_csv_import() -> None:
    interval = int(os.environ.get("CSV_IMPORT_INTERVAL_SECONDS", "86400"))

    def loop() -> None:
        while True:
            if CSV_PATH.exists():
                import_students_csv(CSV_PATH)
            time.sleep(interval)

    threading.Thread(target=loop, daemon=True).start()


def row_to_dict(row: sqlite3.Row | None) -> dict | None:
    return dict(row) if row else None


def read_json(handler: BaseHTTPRequestHandler) -> dict:
    length = int(handler.headers.get("Content-Length", "0"))
    if length <= 0:
        return {}
    return json.loads(handler.rfile.read(length).decode("utf-8"))


class ApiError(Exception):
    def __init__(self, status: int, message: str, details: dict | None = None) -> None:
        self.status = status
        self.message = message
        self.details = details or {}


class Handler(BaseHTTPRequestHandler):
    server_version = "UniHubWorkshop/1.0"

    def log_message(self, fmt: str, *args) -> None:
        print(f"[{utcnow()}] {self.address_string()} {fmt % args}")

    def send_json(self, status: int, payload: dict, headers: dict | None = None) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(raw)

    def send_text(self, status: int, text: str, content_type: str = "text/plain; charset=utf-8") -> None:
        raw = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def bearer_token(self) -> str:
        auth = self.headers.get("Authorization", "")
        return auth.removeprefix("Bearer ").strip()

    def do_GET(self) -> None:
        try:
            parsed = urlparse(self.path)
            if parsed.path.startswith("/api/"):
                self.handle_api("GET", parsed.path, parse_qs(parsed.query))
            else:
                self.serve_static(parsed.path)
        except ApiError as exc:
            self.send_json(exc.status, {"error": exc.message, **exc.details})
        except Exception as exc:
            self.send_json(500, {"error": str(exc)})

    def do_POST(self) -> None:
        try:
            parsed = urlparse(self.path)
            self.handle_api("POST", parsed.path, parse_qs(parsed.query))
        except ApiError as exc:
            self.send_json(exc.status, {"error": exc.message, **exc.details})
        except Exception as exc:
            self.send_json(500, {"error": str(exc)})

    def do_PUT(self) -> None:
        try:
            parsed = urlparse(self.path)
            self.handle_api("PUT", parsed.path, parse_qs(parsed.query))
        except ApiError as exc:
            self.send_json(exc.status, {"error": exc.message, **exc.details})
        except Exception as exc:
            self.send_json(500, {"error": str(exc)})

    def do_DELETE(self) -> None:
        try:
            parsed = urlparse(self.path)
            self.handle_api("DELETE", parsed.path, parse_qs(parsed.query))
        except ApiError as exc:
            self.send_json(exc.status, {"error": exc.message, **exc.details})
        except Exception as exc:
            self.send_json(500, {"error": str(exc)})

    def serve_static(self, path: str) -> None:
        routes = {"/": "index.html", "/admin": "admin.html", "/checkin": "checkin.html"}
        filename = routes.get(path, path.removeprefix("/static/") if path.startswith("/static/") else path.removeprefix("/"))
        target = (STATIC_DIR / filename).resolve()
        if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.exists() or target.is_dir():
            raise ApiError(404, "not found")
        types = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml"}
        raw = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", types.get(target.suffix, "application/octet-stream"))
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def auth_user(self, roles: tuple[str, ...] | None = None) -> dict:
        token = self.bearer_token()
        if not token:
            raise ApiError(401, "missing bearer token")
        with connect() as db:
            row = db.execute(
                """
                SELECT u.* FROM sessions s
                JOIN users u ON u.id=s.user_id
                WHERE s.token=? AND s.expires_at>? AND u.active=1
                """,
                (token, utcnow()),
            ).fetchone()
        if not row:
            raise ApiError(401, "invalid or expired session")
        user = dict(row)
        if roles and user["role"] not in roles:
            raise ApiError(403, "forbidden")
        return user

    def rate_limit(self, user: dict | None, action: str) -> None:
        ip = self.client_address[0]
        checks = [(f"ip:{ip}:{action}", 40, 40 / 60)]
        if action == "register":
            checks.append(("global:register", 90, 90))
        if user:
            checks.append((f"user:{user['id']}:{action}", 4, 1))
        for key, capacity, refill in checks:
            allowed, retry = rate_limiter.allow(key, capacity, refill)
            if not allowed:
                raise ApiError(429, "rate limit exceeded", {"retry_after": round(retry, 2)})

    def handle_api(self, method: str, path: str, query: dict) -> None:
        if method == "POST" and path == "/api/login":
            return self.login()
        if method == "POST" and path == "/api/logout":
            return self.logout()
        if method == "GET" and path == "/api/health":
            return self.send_json(200, {"ok": True, "payment_circuit": payment_breaker.snapshot()})
        if method == "GET" and path == "/api/workshops":
            return self.list_workshops()
        if method == "GET" and re.fullmatch(r"/api/workshops/[^/]+", path):
            return self.get_workshop(path.rsplit("/", 1)[1])
        if method == "POST" and re.fullmatch(r"/api/workshops/[^/]+/register", path):
            return self.register(path.split("/")[-2])
        if method == "GET" and re.fullmatch(r"/api/registrations/[^/]+/qr.svg", path):
            return self.qr_svg(path.split("/")[-2], query)
        if method == "GET" and path == "/api/me":
            return self.send_json(200, {"user": self.auth_user()})
        if method == "GET" and path == "/api/my/registrations":
            return self.my_registrations()
        if method == "GET" and path == "/api/my/notifications":
            return self.my_notifications()
        if method == "POST" and path == "/api/checkins/sync":
            return self.sync_checkins()
        if method == "GET" and path == "/api/admin/workshops":
            return self.admin_list_workshops()
        if method == "POST" and path == "/api/admin/workshops":
            return self.admin_create_workshop()
        if method == "PUT" and re.fullmatch(r"/api/admin/workshops/[^/]+", path):
            return self.admin_update_workshop(path.rsplit("/", 1)[1])
        if method == "DELETE" and re.fullmatch(r"/api/admin/workshops/[^/]+", path):
            return self.admin_cancel_workshop(path.rsplit("/", 1)[1])
        if method == "POST" and re.fullmatch(r"/api/admin/workshops/[^/]+/pdf", path):
            return self.admin_upload_pdf(path.split("/")[-2])
        if method == "GET" and path == "/api/admin/stats":
            return self.admin_stats()
        if method == "POST" and path == "/api/admin/import-students":
            return self.admin_import_students()
        if method == "GET" and path == "/api/admin/import-jobs":
            return self.admin_import_jobs()
        raise ApiError(404, "api route not found")

    def login(self) -> None:
        body = read_json(self)
        email = (body.get("email") or "").strip().lower()
        password = body.get("password") or ""
        with connect() as db:
            row = db.execute("SELECT * FROM users WHERE email=? AND password_hash=? AND active=1", (email, hash_password(password))).fetchone()
            if not row:
                raise ApiError(401, "invalid credentials")
            token = make_id("ses")
            expires = (datetime.now(timezone.utc) + timedelta(seconds=SESSION_TTL_SECONDS)).isoformat(timespec="seconds")
            db.execute("INSERT INTO sessions(token,user_id,expires_at,created_at) VALUES(?,?,?,?)", (token, row["id"], expires, utcnow()))
            db.commit()
        self.send_json(200, {"token": token, "user": dict(row)})

    def logout(self) -> None:
        token = self.bearer_token()
        if token:
            with connect() as db:
                db.execute("DELETE FROM sessions WHERE token=?", (token,))
                db.commit()
        self.send_json(200, {"ok": True})

    def workshop_payload(self, db: sqlite3.Connection, row: sqlite3.Row, user_id: str | None = None) -> dict:
        active_count = db.execute(
            """
            SELECT COUNT(*) FROM registrations
            WHERE workshop_id=? AND (status='confirmed' OR (status='pending_payment' AND expires_at>?))
            """,
            (row["id"], utcnow()),
        ).fetchone()[0]
        payload = dict(row)
        payload["remaining_seats"] = max(0, row["capacity"] - active_count)
        payload["price"] = row["price_cents"] / 100
        if user_id:
            reg = db.execute("SELECT * FROM registrations WHERE workshop_id=? AND student_user_id=?", (row["id"], user_id)).fetchone()
            payload["my_registration"] = row_to_dict(reg)
        return payload

    def list_workshops(self) -> None:
        maybe_user = None
        auth = self.headers.get("Authorization", "")
        if auth.startswith("Bearer "):
            try:
                maybe_user = self.auth_user()
            except ApiError:
                maybe_user = None
        with connect() as db:
            rows = db.execute(
                """
                SELECT w.*, r.name AS room_name, r.map_url FROM workshops w
                JOIN rooms r ON r.id=w.room_id
                WHERE w.status='published'
                ORDER BY w.starts_at
                """
            ).fetchall()
            data = [self.workshop_payload(db, row, maybe_user["id"] if maybe_user else None) for row in rows]
        self.send_json(200, {"workshops": data})

    def get_workshop(self, workshop_id: str) -> None:
        with connect() as db:
            row = db.execute(
                "SELECT w.*, r.name AS room_name, r.map_url FROM workshops w JOIN rooms r ON r.id=w.room_id WHERE w.id=?",
                (workshop_id,),
            ).fetchone()
            if not row:
                raise ApiError(404, "workshop not found")
            self.send_json(200, {"workshop": self.workshop_payload(db, row)})

    def register(self, workshop_id: str) -> None:
        user = self.auth_user(("student",))
        self.rate_limit(user, "register")
        idempotency_key = self.headers.get("Idempotency-Key") or read_json(self).get("idempotency_key") or make_id("idem")
        now = utcnow()
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            workshop = db.execute("SELECT * FROM workshops WHERE id=? AND status='published'", (workshop_id,)).fetchone()
            if not workshop:
                raise ApiError(404, "workshop not available")
            existing_payment = db.execute(
                "SELECT p.*, r.status AS registration_status FROM payments p JOIN registrations r ON r.id=p.registration_id WHERE p.idempotency_key=?",
                (idempotency_key,),
            ).fetchone()
            if existing_payment:
                db.commit()
                return self.send_json(200, {"payment": dict(existing_payment), "idempotent_replay": True})
            existing = db.execute(
                "SELECT * FROM registrations WHERE student_user_id=? AND workshop_id=?",
                (user["id"], workshop_id),
            ).fetchone()
            if existing and existing["status"] == "confirmed":
                db.commit()
                return self.send_json(200, {"registration": dict(existing), "already_registered": True})
            active_count = db.execute(
                """
                SELECT COUNT(*) FROM registrations
                WHERE workshop_id=? AND (status='confirmed' OR (status='pending_payment' AND expires_at>?))
                """,
                (workshop_id, now),
            ).fetchone()[0]
            if active_count >= workshop["capacity"]:
                db.rollback()
                raise ApiError(409, "workshop is full")
            reg_id = existing["id"] if existing else make_id("reg")
            qr_token = existing["qr_token"] if existing else "UHW:" + uuid.uuid4().hex
            if workshop["price_cents"] <= 0:
                if existing:
                    db.execute(
                        "UPDATE registrations SET status='confirmed', expires_at=NULL, updated_at=? WHERE id=?",
                        (now, reg_id),
                    )
                else:
                    db.execute(
                        "INSERT INTO registrations(id,student_user_id,workshop_id,status,qr_token,expires_at,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                        (reg_id, user["id"], workshop_id, "confirmed", qr_token, None, now, now),
                    )
                NotificationService.send(db, user["id"], "registration_confirmed", "Đăng ký thành công", f"Bạn đã đăng ký {workshop['title']}. QR token: {qr_token}")
                reg = db.execute("SELECT * FROM registrations WHERE id=?", (reg_id,)).fetchone()
                db.commit()
                return self.send_json(201, {"registration": dict(reg), "qr_svg": f"/api/registrations/{reg_id}/qr.svg?access={qr_access_code(reg_id, qr_token)}"})
            expires = (datetime.now(timezone.utc) + timedelta(seconds=PENDING_PAYMENT_TTL_SECONDS)).isoformat(timespec="seconds")
            if existing:
                db.execute("UPDATE registrations SET status='pending_payment', expires_at=?, updated_at=? WHERE id=?", (expires, now, reg_id))
            else:
                db.execute(
                    "INSERT INTO registrations(id,student_user_id,workshop_id,status,qr_token,expires_at,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                    (reg_id, user["id"], workshop_id, "pending_payment", qr_token, expires, now, now),
                )
            payment_id = make_id("pay")
            db.execute(
                "INSERT INTO payments(id,registration_id,idempotency_key,amount_cents,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                (payment_id, reg_id, idempotency_key, workshop["price_cents"], "pending", now, now),
            )
            db.commit()
        result = self.process_payment(payment_id)
        status = 201 if result.get("registration", {}).get("status") == "confirmed" else 202
        self.send_json(status, result)

    def process_payment(self, payment_id: str) -> dict:
        allowed, state = payment_breaker.before_call()
        if not allowed:
            with connect() as db:
                db.execute("UPDATE payments SET status='circuit_open', error=?, updated_at=? WHERE id=?", ("payment circuit is open", utcnow(), payment_id))
                db.commit()
                payment = db.execute("SELECT * FROM payments WHERE id=?", (payment_id,)).fetchone()
            return {"payment": dict(payment), "payment_circuit": payment_breaker.snapshot(), "message": "Cổng thanh toán đang tạm ngưng. Hệ thống vẫn giữ chỗ cho bạn đến khi hết hạn."}
        with connect() as db:
            payment = db.execute("SELECT * FROM payments WHERE id=?", (payment_id,)).fetchone()
        try:
            response = payment_gateway.charge(payment_id, payment["amount_cents"], payment["idempotency_key"])
            payment_breaker.after_success()
            with connect() as db:
                db.execute("BEGIN IMMEDIATE")
                db.execute(
                    "UPDATE payments SET status='succeeded', gateway_ref=?, error=NULL, updated_at=? WHERE id=?",
                    (response["gateway_ref"], utcnow(), payment_id),
                )
                db.execute("UPDATE registrations SET status='confirmed', expires_at=NULL, updated_at=? WHERE id=?", (utcnow(), payment["registration_id"]))
                reg = db.execute("SELECT * FROM registrations WHERE id=?", (payment["registration_id"],)).fetchone()
                workshop = db.execute("SELECT title FROM workshops WHERE id=?", (reg["workshop_id"],)).fetchone()
                NotificationService.send(db, reg["student_user_id"], "registration_confirmed", "Thanh toán thành công", f"Bạn đã đăng ký {workshop['title']}. QR token: {reg['qr_token']}")
                pay = db.execute("SELECT * FROM payments WHERE id=?", (payment_id,)).fetchone()
                db.commit()
            return {"payment": dict(pay), "registration": dict(reg), "qr_svg": f"/api/registrations/{reg['id']}/qr.svg?access={qr_access_code(reg['id'], reg['qr_token'])}"}
        except Exception as exc:
            payment_breaker.after_failure()
            status = "timeout" if isinstance(exc, TimeoutError) else "failed"
            with connect() as db:
                db.execute("UPDATE payments SET status=?, error=?, updated_at=? WHERE id=?", (status, str(exc), utcnow(), payment_id))
                db.commit()
                payment = db.execute("SELECT * FROM payments WHERE id=?", (payment_id,)).fetchone()
                reg = db.execute("SELECT * FROM registrations WHERE id=?", (payment["registration_id"],)).fetchone()
            return {"payment": dict(payment), "registration": dict(reg), "payment_circuit": payment_breaker.snapshot(), "message": "Thanh toán chưa hoàn tất. Hãy thử lại với cùng idempotency key để tránh tạo giao dịch trùng."}

    def qr_svg(self, registration_id: str, query: dict) -> None:
        with connect() as db:
            reg = db.execute("SELECT * FROM registrations WHERE id=?", (registration_id,)).fetchone()
            if not reg:
                raise ApiError(404, "registration not found")
            expected_access = qr_access_code(reg["id"], reg["qr_token"])
            access = (query.get("access") or [""])[0]
            if access != expected_access:
                user = self.auth_user(("student", "organizer", "checkin"))
                if user["role"] == "student" and reg["student_user_id"] != user["id"]:
                    raise ApiError(403, "forbidden")
        token = reg["qr_token"]
        digest = hashlib.sha256(token.encode()).hexdigest()
        cells = []
        for y in range(21):
            for x in range(21):
                finder = (x < 7 and y < 7) or (x > 13 and y < 7) or (x < 7 and y > 13)
                bit = int(digest[((x + y * 21) % len(digest))], 16) % 2 == 0
                if finder or bit:
                    cells.append(f'<rect x="{x * 8}" y="{y * 8}" width="8" height="8"/>')
        svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="240" height="270" viewBox="0 0 240 270">
<rect width="240" height="270" fill="white"/>
<g transform="translate(36 12)" fill="#111827">{''.join(cells)}</g>
<text x="120" y="205" text-anchor="middle" font-family="monospace" font-size="10" fill="#111827">{html.escape(token)}</text>
<text x="120" y="228" text-anchor="middle" font-family="Arial" font-size="11" fill="#4b5563">UniHub Workshop Check-in Payload</text>
</svg>"""
        self.send_text(200, svg, "image/svg+xml")

    def my_registrations(self) -> None:
        user = self.auth_user(("student",))
        with connect() as db:
            rows = db.execute(
                """
                SELECT r.*, w.title, w.starts_at, w.price_cents, rm.name AS room_name
                FROM registrations r JOIN workshops w ON w.id=r.workshop_id JOIN rooms rm ON rm.id=w.room_id
                WHERE r.student_user_id=? ORDER BY r.created_at DESC
                """,
                (user["id"],),
            ).fetchall()
        registrations = []
        for row in rows:
            item = dict(row)
            item["qr_access"] = qr_access_code(item["id"], item["qr_token"])
            registrations.append(item)
        self.send_json(200, {"registrations": registrations})

    def my_notifications(self) -> None:
        user = self.auth_user()
        with connect() as db:
            rows = db.execute("SELECT * FROM notifications WHERE user_id=? ORDER BY created_at DESC LIMIT 50", (user["id"],)).fetchall()
        self.send_json(200, {"notifications": [dict(r) for r in rows]})

    def sync_checkins(self) -> None:
        user = self.auth_user(("checkin",))
        self.rate_limit(user, "checkin")
        body = read_json(self)
        events = body.get("events") or []
        results = []
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            for event in events:
                device_event_id = event.get("device_event_id") or make_id("dev")
                token = (event.get("qr_token") or "").strip()
                scanned_at = event.get("scanned_at") or utcnow()
                duplicate = db.execute("SELECT * FROM checkins WHERE device_event_id=?", (device_event_id,)).fetchone()
                if duplicate:
                    results.append({"device_event_id": device_event_id, "status": "duplicate"})
                    continue
                reg = db.execute("SELECT * FROM registrations WHERE qr_token=? AND status='confirmed'", (token,)).fetchone()
                if not reg:
                    results.append({"device_event_id": device_event_id, "status": "rejected", "reason": "QR không hợp lệ hoặc chưa thanh toán"})
                    continue
                existing = db.execute("SELECT * FROM checkins WHERE registration_id=?", (reg["id"],)).fetchone()
                if existing:
                    results.append({"device_event_id": device_event_id, "status": "duplicate_registration"})
                    continue
                db.execute(
                    "INSERT INTO checkins(id,registration_id,workshop_id,student_user_id,scanner_user_id,device_event_id,scanned_at,status,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                    (make_id("chk"), reg["id"], reg["workshop_id"], reg["student_user_id"], user["id"], device_event_id, scanned_at, "accepted", utcnow()),
                )
                results.append({"device_event_id": device_event_id, "status": "accepted"})
            db.commit()
        self.send_json(200, {"results": results})

    def admin_list_workshops(self) -> None:
        self.auth_user(("organizer",))
        with connect() as db:
            rows = db.execute("SELECT w.*, r.name AS room_name FROM workshops w JOIN rooms r ON r.id=w.room_id ORDER BY starts_at").fetchall()
            rooms = db.execute("SELECT * FROM rooms ORDER BY name").fetchall()
        self.send_json(200, {"workshops": [dict(r) for r in rows], "rooms": [dict(r) for r in rooms]})

    def admin_create_workshop(self) -> None:
        self.auth_user(("organizer",))
        body = read_json(self)
        wid = body.get("id") or make_id("ws")
        now = utcnow()
        with connect() as db:
            db.execute(
                """
                INSERT INTO workshops(id,title,speaker,description,summary,starts_at,ends_at,room_id,capacity,price_cents,status,created_at,updated_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    wid,
                    body["title"],
                    body.get("speaker", ""),
                    body.get("description", ""),
                    body.get("summary", ""),
                    body["starts_at"],
                    body["ends_at"],
                    body["room_id"],
                    int(body.get("capacity", 40)),
                    int(body.get("price_cents", 0)),
                    body.get("status", "draft"),
                    now,
                    now,
                ),
            )
            db.commit()
        self.send_json(201, {"id": wid})

    def admin_update_workshop(self, workshop_id: str) -> None:
        self.auth_user(("organizer",))
        body = read_json(self)
        allowed = {"title", "speaker", "description", "summary", "starts_at", "ends_at", "room_id", "capacity", "price_cents", "status"}
        fields = [k for k in body.keys() if k in allowed]
        if not fields:
            raise ApiError(400, "no editable fields")
        sql = ", ".join([f"{k}=?" for k in fields] + ["updated_at=?"])
        values = [body[k] for k in fields] + [utcnow(), workshop_id]
        with connect() as db:
            db.execute(f"UPDATE workshops SET {sql} WHERE id=?", values)
            db.commit()
        self.send_json(200, {"ok": True})

    def admin_cancel_workshop(self, workshop_id: str) -> None:
        self.auth_user(("organizer",))
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE workshops SET status='cancelled', updated_at=? WHERE id=?", (utcnow(), workshop_id))
            regs = db.execute("SELECT * FROM registrations WHERE workshop_id=? AND status IN ('confirmed','pending_payment')", (workshop_id,)).fetchall()
            db.execute("UPDATE registrations SET status='cancelled', updated_at=? WHERE workshop_id=?", (utcnow(), workshop_id))
            for reg in regs:
                workshop = db.execute("SELECT title FROM workshops WHERE id=?", (workshop_id,)).fetchone()
                title = workshop["title"] if workshop else workshop_id
                NotificationService.send(db, reg["student_user_id"], "workshop_cancelled", "Workshop bị hủy", f"Workshop {title} đã bị hủy. Ban tổ chức sẽ cập nhật lịch thay thế nếu có.")
            db.commit()
        self.send_json(200, {"cancelled_registrations": len(regs)})

    def admin_upload_pdf(self, workshop_id: str) -> None:
        self.auth_user(("organizer",))
        body = read_json(self)
        content = body.get("content_base64") or ""
        filename = body.get("filename") or "workshop.pdf"
        raw = base64.b64decode(content.split(",", 1)[-1])
        summary = SummaryModel.summarize(raw)
        with connect() as db:
            db.execute("UPDATE workshops SET summary=?, pdf_filename=?, updated_at=? WHERE id=?", (summary, filename, utcnow(), workshop_id))
            db.commit()
        self.send_json(200, {"summary": summary})

    def admin_stats(self) -> None:
        self.auth_user(("organizer",))
        with connect() as db:
            rows = db.execute(
                """
                SELECT w.id, w.title, w.capacity,
                    SUM(CASE WHEN r.status='confirmed' THEN 1 ELSE 0 END) AS confirmed,
                    SUM(CASE WHEN c.status='accepted' THEN 1 ELSE 0 END) AS checked_in
                FROM workshops w
                LEFT JOIN registrations r ON r.workshop_id=w.id
                LEFT JOIN checkins c ON c.registration_id=r.id
                GROUP BY w.id ORDER BY w.starts_at
                """
            ).fetchall()
        self.send_json(200, {"stats": [dict(r) for r in rows], "payment_circuit": payment_breaker.snapshot()})

    def admin_import_students(self) -> None:
        self.auth_user(("organizer",))
        result = import_students_csv(CSV_PATH)
        self.send_json(200 if result["status"] == "succeeded" else 400, result)

    def admin_import_jobs(self) -> None:
        self.auth_user(("organizer",))
        with connect() as db:
            rows = db.execute("SELECT * FROM import_jobs ORDER BY created_at DESC LIMIT 20").fetchall()
        self.send_json(200, {"jobs": [dict(r) for r in rows]})


def main() -> None:
    init_db()
    schedule_csv_import()
    port = int(os.environ.get("PORT", "8000"))
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"UniHub Workshop running at http://127.0.0.1:{port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
