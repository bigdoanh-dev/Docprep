# Thuật toán DGNL với chính sách cố định

## 1. Phạm vi

Phiên bản chính sách: `dgnl-fixed-bloom-v1`. Nền logic là demo 3.4. Các ngưỡng cố định ở `policy.py`; không nhận cấu hình từ input.

Kết quả gồm hai hồ sơ: Quiz nghiệp vụ/Ôn → `learningProfile`; Test/Thi thử → `mockExamProfile`. Mỗi hồ sơ có `topics[]`, không phải mỗi bài thi là một hồ sơ. Một Test nhiều chủ đề được tách bằng chủ đề của từng câu. Không nhập Chat, Quiz chatbot hoặc điểm chấm AI vào bằng chứng.

## 2. Đầu vào

Input JSON schema 3.0 gồm:

| Khối | Dữ liệu quan trọng | Cách dùng |
|---|---|---|
| `learner`, `asOf`, `baselineAsOf` tùy chọn | Người học và mốc thời gian | Giới hạn snapshot, so tỷ lệ với mốc cũ |
| `bank.topics` | Danh mục chủ đề | Tạo đúng phạm vi từng hồ sơ |
| `bank.questions` | ID/phiên bản, chủ đề, Bloom, độ khó, họ/case, định dạng, đáp án | Kiểm câu và chấm đúng/sai, nhóm phụ thuộc |
| `activities` | Nguồn, người học, mode, cha, runId, thời điểm, câu đã giao | Kiểm quyền sở hữu/ngữ cảnh nguồn, chia hai hồ sơ |
| `responses` | ID/eventId/revision, câu, lựa chọn, trạng thái, thời điểm, hỗ trợ/lịch sử | Giữ bản có hiệu lực và chọn bằng chứng |
| Phần cấu trúc tùy chọn | Nội dung nhỏ, quy tắc có phiên bản, lựa chọn lý do/bước giải | Chấm bằng đáp án định trước; giữ riêng với Bloom |
| `presentation`, `reporting` tùy chọn | Tên/nội dung đọc được, điểm bài và giới hạn thời gian | Nội dung kết quả/báo cáo, không đổi thành trọng số Bloom |

Input không có `policy`. Sản phẩm `correct`, `score`, `estimatedBloomLevel`, `selected` tự khai trên phản hồi bị từ chối. Nhãn Bloom lấy ở câu gốc, không lấy từ người học gửi lên.

## 3. Luồng tính

```text
JSON
 → Kiểm hợp đồng, người học, câu đã giao và phiên bản
 → Chốt cutoff và revision có hiệu lực
 → Nhóm phụ thuộc họ/case
 → Kiểm chuỗi nguồn và chấm kết luận
 → Xác định hỗ trợ trước nộp, lịch sử đã gặp
 → Chọn câu mới tự làm
 → Chọn đại diện nhóm và tối đa 40 mẫu/chủ đề/hồ sơ
 → Chia B1–B5, tính N/M/K/R
 → Xét ngưỡng 5 câu / 2 lượt / 80%
 → Chọn mức cao nhất đáp ứng, giữ các mức chưa đạt/chưa kiểm tra
 → Chấm và tổng hợp lý do/bước giải riêng
 → Xuất hai hồ sơ, báo cáo bài làm, bằng chứng và đối chiếu
```

### Chốt snapshot và chống trùng

Chỉ lấy bản trả lời và hoạt động đã nộp trước hoặc tại `asOf`. Trong cùng response ID, lấy revision lớn nhất của những bản qua cutoff. Cùng ID/revision hoặc eventId nhưng nội dung mâu thuẫn là lỗi input. Bản gửi lại giống nhau không tạo mẫu mới.

Revision phục vụ sửa bản ghi, chưa thay thế chuỗi câu đầu → phản hồi → câu sửa của quá trình học.

### Kiểm nguồn

Truy cả chuỗi `parentActivityId`. Có nguồn chatbot/chat/chat_quiz ở bất kỳ tổ tiên nào thì loại. Nguồn nghiệp vụ chưa xác minh, cha không tồn tại hoặc có vòng thì không nhận. Đổi tên bản sao thành Quiz không đổi được nguồn chatbot.

Trong mock, cờ nguồn là dữ liệu mô phỏng. Adapter backend thật phải xác minh nguồn và người sở hữu từ hệ thống, không tin cờ do client tự gửi.

### Chấm kết luận

Chỉ chấm câu `approved`, định dạng `single_choice`, đáp án và lựa chọn đều hợp lệ, bản `submitted`, nguồn hợp lệ, không chấm AI. Chọn đúng ID đáp án → `correct`, khác → `incorrect`. Không chấm/lỗi/bỏ trống/chưa hiển thị được giữ trạng thái riêng.

### Điều kiện hỗ trợ

Trong cùng hoạt động và nhóm phụ thuộc, xét sự kiện trước hoặc đúng lúc nộp:

```text
có solution → đã xem lời giải
không có solution nhưng có hint → có hỗ trợ
không có hai loại trên, log complete → tự làm được ghi nhận
còn lại → chưa rõ
```

Accessibility không tự là gợi ý đáp án. Hint sau câu trả lời không làm mất giá trị trước đó.

### Đã gặp và đại diện

Họ câu và case được nối bằng Union–Find. Lịch sử nhóm dùng chung giữa Quiz/Ôn/Test. Đã gặp nhóm hoặc có `priorExposure: known` thì là lặp. Chưa thấy nhóm và có lịch sử complete/none_known mới được phân loại mới; thiếu nhật ký thì chưa rõ.

Chỉ bản chấm được + tự làm + mới là ứng viên. Với nhóm nguồn hợp lệ, trạng thái khác `not_presented` đánh dấu đã tiếp xúc theo quy tắc hiện tại; cần ghi rõ giới hạn này khi dữ liệu thực có lỗi tải/lưu.

Giữ đại diện đủ điều kiện sớm nhất của mỗi nhóm, rồi lấy tối đa 40 đại diện gần nhất cho từng chủ đề/hồ sơ. Không lấy lần đúng nhất thay lần sai đầu. 40 là cửa sổ toàn chủ đề, không phải 40 cho mỗi mức.

## 4. Định tính và định lượng

Chủ đề, nhãn Bloom, độ khó, nguồn, điều kiện hỗ trợ và mới/lặp là định tính có cấu trúc. Bộ tính dùng chúng để kiểm, chia nhóm và chọn bằng chứng; không tự gán trọng số thưởng/phạt.

Lựa chọn lý do/bước giải cũng là phân loại có cấu trúc, được so với đáp án định trước. Văn bản tự do chưa có bộ chấm không được tự chuyển thành điểm bằng LLM.

Sau các bước này, số mẫu/đúng/lượt, tỷ lệ và điểm thành phần là định lượng. Mốc thời gian giúp sắp thứ tự/cutoff; số phút hoặc khoảng nghỉ không tự tạo mức Bloom.

## 5. Công thức tại từng mức

Với một người học, chủ đề, hồ sơ và mức b:

```text
N_b = số mẫu được chọn có Bloom b
M_b = số correct trong N_b
K_b = số runId khác nhau trong N_b
R_b = M_b / N_b nếu N_b > 0; ngược lại null

đáp ứng(b) = N_b ≥ 5 và K_b ≥ 2 và R_b ≥ 0,8
```

Chọn mức cao nhất đáp ứng. Nếu không có mức nào đáp ứng, trả null và nguyên nhân: chưa đạt ngưỡng khi đủ mẫu, thiếu mẫu/lượt, thiếu nhãn hoặc chưa có dữ liệu. Không lấy tỷ lệ toàn chủ đề chia năm khoảng, không lấy trung bình mã B1–B5, không tự gán mức thấp hơn khi chưa kiểm tra mức đó.

Ví dụ 5/6 đúng ở B2 qua hai lượt → B2 đáp ứng. B3 chỉ đúng 3/6 → chưa đạt B3. Nếu B4/B5 cũng chưa đạt, tổng kết B2 dựa vào quan sát B2 thực sự có.

Đáp ứng B5 không tự chứng minh mọi mức thấp hơn đã đạt; các mức mâu thuẫn vẫn giữ. `nextTarget` là mức ngay sau mức tổng kết, không phải mức đã đạt. B5 không tạo B6.

## 6. Lý do và bước giải

Quy tắc `exact-choice-v1` liên kết đúng mã/phiên bản/chủ đề, phải approved. Lý do: chọn đúng toàn bộ tập thì được điểm tối đa, chọn sai/thiếu khi có lựa chọn thì 0; không trả lời thì null. Mỗi bước giải đúng nhận maxPoints, sai 0, thiếu null.

Tỷ lệ phần chi tiết = điểm đạt / điểm tối đa của các phần đã trả lời, luôn kèm số phần thiếu/được giao. Không trộn quy tắc khác phiên bản. Chỉ mẫu được chọn vào tổng hợp chủ đề; phần có hỗ trợ/lặp có thể giữ điểm để phản hồi luyện tập.

Các điểm này **chưa cộng vào ngưỡng Bloom**. Đáp án đúng nhưng lý do sai có thể vẫn góp đúng vào R_b; đầu ra giữ hai kết quả để không giấu giới hạn đó.

## 7. Hai hồ sơ và đối chiếu

Mỗi topic có `metrics`, `bloomEvidence`, `bloomEstimate`, `structuredEvidence`, `baseline`. Trong `bloomEstimate` có mức, nhãn đọc được, trạng thái, N/M/K/R từng mức, căn cứ, coverage và mục tiêu tiếp theo. Tất cả vẫn là kết quả thử nghiệm, probabilities null.

Đối chiếu Ôn/Test tại cùng chủ đề chỉ khi hai phía đủ 5 mẫu/2 lượt tổng chủ đề, biết Bloom/độ khó của mọi mẫu và chênh tỷ trọng ở mỗi nhóm không quá 0,2. Chênh tỷ lệ từ 0,15 trở lên tạo gợi ý đối chiếu theo hướng phù hợp; không kết luận nguyên nhân như mệt mỏi hoặc thiếu cố gắng.

Test còn có tối đa 10 báo cáo bài gần nhất. Điểm bài dùng mẫu số câu được giao đủ điều kiện và chính sách báo cáo, khác N câu mới tự làm của Bloom. Không cộng điểm tổng thêm lần nữa. Wall time bắt đầu→nộp chỉ là thời gian toàn bài.

Nếu có baselineAsOf, tính lại mẫu tại mốc cũ để so tỷ lệ. Hồ sơ cũ không được cộng như một bằng chứng nữa; chưa có prior Bloom, Elo hoặc tự giảm điểm theo ngày không hoạt động.

## 8. Dữ liệu chưa triển khai

Chưa có đo thời gian ôn tích cực, khoảng ôn đầy đủ theo sổ sự kiện, điểm nhớ lại sau trì hoãn, nhận diện nhầm lẫn bằng nội dung tự do hoặc kiểm định tương đương đề. Không thêm các trường đó vào input rồi mặc định chúng đã tác động công thức.

Các chỉ số cố định hiện chỉ để chạy thử. Khi đổi phương pháp cần đổi phiên bản chính sách và kiểm định trên dữ liệu phù hợp, không biến ngưỡng thử nghiệm thành chuẩn đánh giá năng lực chính thức.


## 9. Triển khai Python và FastAPI

Hàm `engine.assess_profiles()` là Python thuần, không đọc file, không gọi mạng/Node.js/LLM và không sửa input. `schemas.py` kiểm kiểu bằng Pydantic; `validation.py` kiểm tham chiếu và quy tắc nghiệp vụ. `bloom.py` tính từng mức, `structured.py` chấm lý do/bước giải.

`POST /v1/dgnl/assess` nhận snapshot schema 3.0 và trả hai hồ sơ cùng bằng chứng, báo cáo, đối chiếu và chẩn đoán. Endpoint đồng bộ được FastAPI chạy trong thread pool; các request độc lập, không cập nhật trạng thái dùng chung hoặc DB.

Ứng dụng `dgnl.api:app` giới hạn body POST 2 MiB trước khi parse. Sai kiểu hoặc liên kết trả 422, sai Content-Type trả 415, vượt giới hạn trả 413. Khi dùng lại router trong app khác, cần thêm middleware và exception handler tương ứng. Phiên bản thử nghiệm chưa cung cấp xác thực hoặc lưu trữ; adapter thật phải xác minh người học và nguồn từ hệ thống.

`GET /v1/dgnl/policy` chỉ đọc chính sách; không có API đổi ngưỡng. Danh mục mock chỉ cho phép đọc 14 file đã khai báo. CLI `python -m dgnl` đọc/ghi JSON, không khởi động HTTP.

Kiểm thử hồi quy đối chiếu phép tính, trạng thái, mẫu được chọn và báo cáo của 14 mock với tham chiếu từ bản Node commit `1dd8c8f`. Bỏ qua câu chữ trình bày và mã phiên bản hồ sơ; giữ số liệu và hash quy tắc. Chạy kiểm thử Python không cần Node. Workflow DGNL FastAPI chạy riêng trên Python 3.13, không dùng DB.
