# Đặc tả: Nhập dữ liệu CSV sinh viên

## Mô tả

Hệ thống cũ không có API, chỉ export CSV ban đêm. UniHub đọc file CSV định kỳ để tạo/cập nhật sinh viên.

## Luồng chính

1. Importer đọc `data/students.csv`.
2. Kiểm tra header bắt buộc: `student_code,email,full_name,faculty,status`.
3. Duyệt từng dòng, validate mã sinh viên, email, tên.
4. Upsert vào `students`.
5. Upsert user role `student` tương ứng.
6. Ghi log `import_jobs`.

## Kịch bản lỗi

- File thiếu header: job `failed`, app vẫn chạy.
- Dòng thiếu email/tên: skip dòng, tăng `skipped_rows`.
- Dữ liệu trùng mã sinh viên: update record cũ.
- Sinh viên inactive: user bị set inactive, không login mới.

## Ràng buộc

- Import không được xóa dữ liệu registration cũ.
- Import không được làm gián đoạn API đang phục vụ.
- Cần log số dòng import/skip/error.

## Tiêu chí chấp nhận

- Chạy import nhiều lần không tạo user trùng.
- File lỗi được ghi nhận trong import jobs.
- Sinh viên mới trong CSV đăng nhập được bằng mật khẩu mặc định demo.
