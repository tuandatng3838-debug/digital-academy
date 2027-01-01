# Digital Academy – Kịch bản demo v0.1

## Mục tiêu

Một mã nguồn, hai hệ thống độc lập: **Office nội bộ** cho cán bộ và **LMS Internet** cho giảng viên/học viên. Bản này là nguyên mẫu để đánh giá đề tài, chưa phải sản phẩm triển khai thật. Dùng dữ liệu giả lập, không nhập dữ liệu cá nhân hoặc tài liệu nghiệp vụ thật.

## Chuẩn bị (Linux x86_64, Python 3.12 và Node 22+)

1. Xem [hướng dẫn kỹ thuật](../demo/RUNBOOK.md). Trên máy phát triển có Internet, chạy `bash scripts/setup-demo.sh`; hoặc sử dụng gói cài offline đã xây từ mã nguồn này.
2. Để demo AI Office thật: `bash scripts/setup-local-ai.sh`, rồi `bash scripts/start-local-ai.sh` trong terminal riêng. Tải khoảng 1,8 GiB lần đầu; kiểm tra hash trước khi sử dụng.
3. Tạo mật khẩu **giả lập** tối thiểu 10 ký tự trong terminal riêng, không lưu vào Git. Khởi chạy `bash scripts/start-demo.sh office` (đặt `ACADEMY_OFFICE_AI_MODE=local` nếu AI local đang chạy) và `bash scripts/start-demo.sh lms`.
4. Mở **Office** `http://127.0.0.1:18081/` và **LMS** `http://127.0.0.2:18082/`. Hai địa chỉ host khác nhau để cookie không bị gửi chéo. Cùng máy chỉ phục vụ demo, chưa phải cách ly vật lý.

## Luồng 1 – Cán bộ Office

- Đăng nhập `staff1`, chọn `staff2` tạo nhóm trò chuyện; gửi nội dung nhắc công việc. Cán bộ hai nhận cập nhật realtime.
- Chọn “Tạo việc với AI” ở tin nhắn. Qwen3 local tạo bản nháp; sửa nội dung hoặc thời hạn nếu cần. Chỉ sau bấm xác nhận mới xuất hiện công việc. Không thực thi tự động từ mô hình.
- Tạo lịch họp chung cho đơn vị và nhắc việc. Kiểm tra lịch và thông báo. Đánh dấu công việc hoàn tất.
- Đăng nhập `admin`: xem danh bạ, nhập Excel giả lập, xem trước rồi xác nhận; cấp mã kích hoạt dùng một lần, khóa/mở khóa tài khoản. Quản trị không mặc nhiên đọc nhóm chat riêng.

## Luồng 2 – LMS

- `teacher1`: chọn lớp mẫu, đăng tài liệu và bài tập, hạn nộp hiện trên lịch.
- `student1`: xem bài, nộp bài, nhận phản hồi/điểm từ giảng viên; không được đăng bài tập với vai trò học viên.
- Đăng nhập LMS độc lập với Office, chat cùng lớp, đính kèm tệp thử nghiệm.
- Copilot LMS mặc định fixture. Có adapter DeepSeek Flash theo lựa chọn, chỉ bật sau thiết lập secret và xác nhận gửi câu mẫu giả lập. Chưa thực nghiệm API có tính phí.

## Bằng chứng kiểm tra

- 23/23 kiểm thử backend và PostgreSQL thực tế đạt, gồm quyền, cách ly cơ sở dữ liệu, phục hồi Office/LMS, xử lý xác nhận AI và nộp bài đồng thời.
- Frontend build đạt; Chromium thật xác minh cùng trình duyệt không gửi cookie chéo, realtime WebSocket, cache PWA không chứa API, Office chat/task và LMS nộp/phản hồi.
- Qwen3 local đã inference thật và xác nhận công việc qua giao diện.
- 0 phát hiện đã biết tại thời điểm audit dependency (không phải chứng nhận an toàn).

## Giới hạn

Phần bắt buộc trước triển khai thật: kiểm chứng mạng LAN/Internet tách biệt trên hạ tầng đích, TLS/reverse proxy, PWA/push trên thiết bị thật, live DeepSeek có secret và dữ liệu được phê duyệt. Xem [checklist 52 ticket](../tickets/PROTOTYPE-CHECKLIST.md) và [kiểm thử hoãn](../checkpoints/DEFERRED-TESTS.md). Không tuyên bố sẵn sàng production.
