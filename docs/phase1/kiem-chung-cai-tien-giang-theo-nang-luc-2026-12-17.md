# Kiểm chứng bản sửa giảng theo năng lực — 17/12/2026

## Phạm vi mã nguồn

Đã đẩy bản trước khi sửa lên BE2 tại `81db416`. Bản sửa tiếp theo nằm ở local, mô tả tại [cải tiến giảng theo năng lực](cai-tien-giang-theo-nang-luc-2026-12-17.md).

Các thay đổi tập trung vào hợp đồng kiểm chứng, phản hồi sửa theo từng ý, đối chiếu từng phần câu hỏi, giữ nguồn hỗ trợ đúng chủ đề và xử lý phủ định. Không thay thuật toán tính Bloom, ưu tiên hồ sơ thấp hơn hoặc giới hạn riêng của demo JavaScript.

## Kiểm thử tự động

**381 bài đạt, không có bài lỗi hoặc bỏ qua**, ở lượt hồi quy cuối chạy tuần tự trong container kiểm thử, 157,16 giây. Bộ kiểm thử gồm:

- `tests/test_adaptive_teaching.py`, `test_teaching_verification.py`, `test_personalize.py`, `test_adaptation.py`, `test_compose.py`, `test_postcheck.py`, `test_pipeline.py`.
- `tests_phase1/test_ollama.py`, `test_adaptive_teaching.py`, `test_memory_teaching_merge.py`, `test_router.py`, `test_router_request_integrity.py`, `test_parse_structured.py`.
- `tests_merge/test_memory_teaching_preferences.py`.

Bằng chứng local: `.local/logs/bloom-improvements-20261217-final-regression.log` và XML cùng tên. Kiểm tra độc lập 34 ca trong `test_teaching_verification.py` cũng đạt; số này nằm trong bộ 381, không cộng thành 415.

Các tình huống quan trọng đã kiểm:

| Tình huống | Kỳ vọng đã được kiểm bằng code |
|---|---|
| Checker trả JSON hợp lệ nhưng sai schema, thiếu chỉ số hoặc khóa trùng | Thử lại đúng bước check; không viết lại bản giảng vì lỗi định dạng; lỗi kéo dài được ghi `checker_format`. |
| Một ý vừa dùng số ngoài trích đoạn vừa tăng mức khẳng định | Phản hồi sửa chứa đồng thời hai lỗi; không dùng verdict `yes` để bỏ qua chặn bằng code. |
| Ý khác có lỗi nghĩa độc lập | Phát hiện trước khi dùng hết lượt sửa; các ý đã đạt được giữ lại. |
| Model sửa phần không được yêu cầu hoặc trả thiếu ID bản vá | Từ chối bản vá; không ghi đè phần đã đạt. |
| Câu hỏi yêu cầu giải thích cả hai thuật ngữ nhưng mới đáp ứng một | Báo rõ thuật ngữ còn thiếu trong phản hồi sửa; không coi chỉ nhắc tên là giải thích. |
| Nguồn hỗ trợ giải thích chưa được bản nền trích dẫn | Giữ nguồn nếu đã truy xuất, được phép dùng và thuộc đúng chủ đề; loại đoạn khác chủ đề. |
| Câu phủ định “không phải là lựa chọn tốt nhất” và câu khẳng định tương ứng | Không nhận nhầm phủ định là khẳng định cao nhất; giữ chặn với các đối chứng khẳng định, chuyển vế và phủ định kép đã kiểm. |
| B1–B5, yêu cầu cách giảng, hồ sơ và Memory | Giữ hợp đồng theo nhiệm vụ, lựa chọn hồ sơ và ưu tiên yêu cầu của lượt hiện tại. |

Các lượt thử trước không được dùng thay kết quả hồi quy cuối. Một lượt mở rộng bị hủy do hai tiến trình cùng dùng DB kiểm thử; đã dừng tiến trình và chạy lại tuần tự. DB đó tách biệt dữ liệu dự án. Các kỳ vọng kiểm số lần gọi cũ cũng đã được cập nhật theo việc kiểm các ý còn lại trước khi sửa; không hạ tiêu chí kiểm nội dung để làm bài kiểm thử đạt.

## Thiết kế đối chiếu model thật

Model: `qwen3.5:9b-q4_K_M` qua Ollama trên Colab T4, context 16384. Chạy trực tiếp `teaching_render.render()`; backend chatbot giữ `disabled` trong lúc kiểm tra thành phần này. Đây không phải lượt xác nhận toàn bộ HTTP → Router → RAG → Memory.

Giữ cố định các đầu vào đã lưu ở lượt trước:

- B1–B5 cùng câu: **“Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả.”** Cùng đoạn `dt-p13`, cùng bốn ý nền và bảng trích đoạn.
- Một ca B2: **“Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?”** Cùng đoạn `tc-p02` và hai ý nền.
- Kiểm tra đối chứng gồm câu đúng, câu đổi 24 thành 48, câu gán nội dung sang vắc xin khác và câu đổi nhóm đang xét. Schema đủ chỉ số không được coi là bằng chứng các phán đoán đều đúng.

Ghi JSON thô, schema, tham số, thời gian, trace và SHA-256 của các module diễn đạt/kiểm chứng. Chỉ dùng dữ liệu nguồn mẫu và câu hỏi tổng hợp. Không thay nguồn để làm các bản so sánh dễ đạt hơn; nội dung nguồn mẫu chưa được coi là tài liệu đã thẩm định chuyên môn.

Một đợt thử trung gian bị mất kết nối SSH. Các ca kết thúc bằng `model_error` trong đợt đó không được tính thành lỗi sư phạm hoặc dùng làm số đo tốc độ. Đã xác nhận tắt AI sau đợt đó; lượt cuối dùng phiên độc lập và giữ kết nối SSH bằng keepalive.

## Kết quả model thật

**0/6 ca được áp dụng cách giảng; cả sáu dùng cơ chế dự phòng về bản nền.** Đây là kết quả trước khi tách hai loại checker ở lượt tiếp tục ngày 18/12, không phải kết quả của bản sửa sau đó.

| Ca | Thời gian thành phần | Lý do cuối |
|---|---:|---|
| Sàng lọc B1 | 52,83 giây | Checker chấm thiếu yêu cầu câu hỏi. |
| Sàng lọc B2 | 58,00 giây | Checker chấm chưa đạt yêu cầu giảng. |
| Sàng lọc B3 | 53,16 giây | Checker chấm thiếu yêu cầu câu hỏi. |
| Sàng lọc B4 | 35,95 giây | Checker chấm thiếu yêu cầu câu hỏi. |
| Sàng lọc B5 | 45,11 giây | Checker chấm chưa đạt yêu cầu giảng. |
| Tiêm chủng B2 | 35,21 giây | Chặn số `1/2` bị đọc từ mã nội bộ `r1/r2` lọt vào lời văn; còn có lỗi tăng mức khẳng định ở ý khác. |

Đối chứng kiểm nguồn trả đúng vector `[true,false,true,false,false]`: nhận câu đúng và loại các câu đổi số, đổi vắc xin, đổi nhóm. Trong lượt cuối không có lỗi `checker_format`. Bằng chứng: `.local/logs/bloom-final-20261217-probe.json`, log và workflow cùng tiền tố.

Đọc trực tiếp bản vá B4 cho thấy câu đã giải nghĩa cả hai hiện tượng: “bỏ sót người bệnh (tức là không phát hiện ra những người thực sự mắc bệnh)” và “dương tính giả (tức là báo sai rằng người không có bệnh lại mắc bệnh)”. Checker vẫn chấm các mục này `partial`. Đây là dấu hiệu loại nhầm; không được dùng riêng verdict đó để kết luận bản vá chưa giải thích thuật ngữ.

Ca tiêm chủng có nguyên văn “24 giờ đầu tiên (theo r1)” và “(theo r2)”. Bộ dò số đã hiểu chữ số trong mã nguồn thành số liệu chuyên môn. Đồng thời, ý ghi nhớ vẫn có “đảm bảo … tốt nhất”; lỗi tăng khẳng định này cần tiếp tục bị chặn, kể cả sau khi bỏ mã nội bộ khỏi phần hiển thị.

Các phát hiện này là căn cứ cho lượt sửa tiếp theo: tách ngữ cảnh kiểm nguồn và đánh giá sư phạm, xử lý mã tham chiếu nội bộ có khuôn dạng xác định. Không đổi mọi `partial` thành `yes` hoặc bỏ chặn mức khẳng định.

## Trạng thái khi kết thúc

Workflow đã tắt AI tại hai backend, yêu cầu dừng phiên Colab và đóng SSH khi kết thúc ngày 17/12; kiểm tra HTTP khi AI tắt đạt. Khi tiếp tục ngày 18/12, các dịch vụ ứng dụng đã ở trạng thái dừng. Lượt kiểm thử tiếp theo được ghi riêng, không ghi đè bằng chứng cũ.
