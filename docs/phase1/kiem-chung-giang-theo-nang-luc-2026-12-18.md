# Kiểm chứng cải tiến giảng theo năng lực — 18/12/2026

## Kết luận

Đã sửa cơ chế đóng gói nội dung, diễn đạt theo yêu cầu, kiểm chứng và sửa từng ý. Bản mã cuối đạt **395/395 kiểm thử tự động**. Tuy nhiên, **chưa thể coi chatbot đã giảng theo năng lực một cách ổn định**: trong sáu ca model thật, chỉ B3/B4 qua cổng tự động; bốn ca dùng bản nền. Đọc trực tiếp hai bản được chấp nhận vẫn phát hiện nội dung cần xem lại so với nguồn.

Không dùng tỷ lệ test code đạt hoặc cờ `adapted=true` để kết luận chất lượng chuyên môn hay sư phạm đã đạt.

Bản trước khi sửa đã được đẩy lên BE2 (`feat/alpha-v1-backend-2`) ở commit `81db416`. Các sửa tiếp theo được giữ ở local, chưa đẩy lần hai. Phiên bản diễn đạt hiện tại là `grounded-teaching-v3`. Xem [mô tả triển khai](cai-tien-giang-theo-nang-luc-2026-12-17.md) và [kết quả ngày 17/12](kiem-chung-cai-tien-giang-theo-nang-luc-2026-12-17.md).

## 1. Các phần đã sửa

| Phần | Thay đổi và mục đích |
|---|---|
| Hợp đồng checker | Đủ đúng chỉ số, đúng kiểu và giá trị; từ chối khóa trùng. Sai định dạng được thử lại tại đúng checker, không biến thành lỗi “thiếu answer”. |
| Tách hai công việc | `CHECK_SYSTEM` kiểm phát biểu so với nguồn; `REVIEW_SYSTEM` đánh giá độ đủ câu hỏi và cách giảng trong một ngữ cảnh model khác. Verdict sư phạm không ghi đè lỗi nguồn. |
| Gói nội dung | Giữ ý nền với nguồn gốc và mã trích đoạn gợi ý; giữ nguồn hỗ trợ đã truy xuất, được phép dùng và cùng chủ đề. Đây chưa phải bộ thẻ kiến thức đã kiểm định cho từng thuật ngữ. |
| Yêu cầu giải nghĩa | Với mẫu rõ ràng “giải thích cả A và B”, thêm hai ô `terms` theo ID yêu cầu, áp dụng B1–B5. Chặn thiếu/thừa ô và chép nguyên cùng một lời giải vào hai ô. |
| Gắn đúng khái niệm | Tên thuật ngữ được nối với lời giải trước khi kiểm nguồn, để không kiểm một định nghĩa riêng lẻ rồi hiển thị dưới tên khác. |
| Sửa từng ý | Bản vá chỉ được thay các ID được chỉ định. Giữ các ý đã đạt, kiểm lại độ đủ toàn bản. Phản hồi chỉ rõ yêu cầu còn thiếu và gom nhiều lỗi của cùng một ý. |
| Tránh bám bản nháp lỗi | Giữ bản nháp trên server; model nhận nguồn, lỗi và phần đã đạt, không nhận lại toàn bộ lời nháp bị loại. |
| Phủ định | Sửa một số trường hợp nhận nhầm “không phải là lựa chọn tốt nhất” thành khẳng định cao nhất; giữ các đối chứng khẳng định và chuyển vế. |
| Mã nội bộ | Bỏ chú thích đúng khuôn `(theo r1)` với mã có trong bảng nguồn. Mã còn lọt vào lời văn được ghi `reference_leak`; không hiểu chữ số trong mã đó là dữ kiện chuyên môn. Ý vẫn bị loại vì rò mã. |
| Chẩn đoán | `adapt_trace` ghi bước, loại checker, mã lỗi và ID ý; không chép nội dung chat/nguồn vào trace. |

Không đổi thuật toán tính Bloom, hồ sơ đo được, ưu tiên hồ sơ thấp hơn hoặc quy tắc ưu tiên yêu cầu hiện tại so với Memory. Không sửa demo JavaScript hay áp giới hạn độ dài của demo vào backend Python.

## 2. Kiểm thử code

Lượt hồi quy cuối: **395 bài đạt, 0 lỗi, 0 bỏ qua**, 156,83 giây. Các nhóm bao gồm:

- Hợp đồng B1–B5, các ô giải nghĩa bắt buộc, từ chối ID lạ/lời giải trùng, bản vá chỉ sửa đúng ô.
- Checker sai JSON/schema, thiếu chỉ số hoặc khóa trùng; thử lại riêng checker nguồn hoặc checker sư phạm.
- Lỗi số, mức khẳng định và lỗi nghĩa độc lập được gom trước lượt sửa.
- Chặn dữ kiện ngoài trích đoạn, tăng mức khẳng định, rò mã nội bộ; vẫn giữ các ý tốt.
- Pipeline, ghép Memory với cách giảng, lựa chọn hồ sơ, Router và phân tích đầu ra có cấu trúc.

Bằng chứng local: `.local/logs/bloom-final-20261218-regression.log` và XML cùng tên. Bộ đơn vị chuyên về kiểm chứng có 48 ca, nằm trong tổng 395; không cộng hai số thành một tổng mới.

Các kỳ vọng giả lập cũ đã được điều chỉnh cho hai lượt checker riêng và các ô `terms`. Tiêu chí nguồn và sư phạm không bị đổi thành tự động đạt để làm xanh kiểm thử.

## 3. Lượt thử model thật

Chạy `qwen3.5:9b-q4_K_M` qua Ollama trên Colab T4, context 16384. Digest model khớp với lượt ngày 17/12. Giữ nguyên tham số lấy mẫu checker; không chọn cấu hình chỉ vì nó trả nhiều `yes` hơn.

Đây là **kiểm thử thành phần diễn đạt**, chạy trực tiếp `teaching_render.render()`. Không phải xác nhận đầy đủ HTTP → Router → RAG → Memory. Các dịch vụ ứng dụng vẫn dừng; model chỉ được mở cho worker kiểm thử.

Năm mức B1–B5 cùng dùng câu **“Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả.”**, cùng đoạn `dt-p13`, bảng trích đoạn và bốn ý nền cũ. Ca tiêm chủng B2 giữ câu hỏi mũi sơ sinh, đoạn `tc-p02` và hai ý nền cũ. Không sửa nguồn để làm các ca dễ đạt hơn.

| Ca | Quyết định tự động | Thời gian thành phần | Phát hiện |
|---|---|---:|---|
| Sàng lọc B1 | Dùng bản nền | 73,48 giây | Lời giải nhắc bảng `2×2` nhưng chọn r1/r2 không chứa số đó; còn có câu tăng khẳng định ở ý ghi nhớ. |
| Sàng lọc B2 | Dùng bản nền | 69,13 giây | Hai ô thuật ngữ tiếp tục chọn trích đoạn thiếu dữ kiện được sử dụng sau lượt sửa. |
| Sàng lọc B3 | Áp dụng bản giảng | 64,85 giây | Có giải nghĩa hai thuật ngữ; đọc tay còn phát hiện mở rộng ngoài nguồn. |
| Sàng lọc B4 | Áp dụng bản giảng | 73,42 giây | Có giải nghĩa từng thuật ngữ và đối chiếu theo đối tượng/sai số; vẫn cần xem lại cách diễn đạt quan hệ như nhân quả. |
| Sàng lọc B5 | Dùng bản nền | 63,20 giây | Lỗi gắn dữ kiện của bảng với trích đoạn không chứa dữ kiện đó vẫn còn sau sửa. |
| Tiêm chủng B2 | Dùng bản nền | 43,08 giây | Bản vá kể quá trình sửa r1/r2 thay vì giảng trực tiếp; vẫn có cụm tăng mức khẳng định. |

Thời gian là của thành phần, gồm sinh/sửa và kiểm tra, không phải độ trễ toàn bộ chatbot. Không dùng sáu ca này để suy ra tỷ lệ lỗi chung.

Bằng chứng: `.local/logs/bloom-terms-20261218-probe.json` và log cùng tên. Các đợt trung gian được giữ riêng; thời gian của worker bị tạm dừng để đối chiếu không được dùng làm số đo tốc độ.

### Đọc trực tiếp nội dung

B4 đã chuyển từ chỉ nhắc tên sang nói rõ hiện tượng: xét nghiệm không phát hiện người thực sự có bệnh; hoặc báo có bệnh ở người thực sự không mắc bệnh. Đây là tiến bộ về mức độ đáp ứng câu hỏi. Tuy nhiên, các câu như “Điều này xảy ra khi độ nhạy … thấp” cần đối chiếu lại cách diễn đạt với nguồn; nguồn mẫu chủ yếu mô tả mối liên hệ giữa độ nhạy/đặc hiệu và sai số, không trình bày cơ chế nhân quả.

B3 có thêm “tránh gây lo lắng không cần thiết hoặc điều trị sai cho người khỏe mạnh”. Các trích đoạn đang dùng không nêu nội dung đó. Vì vậy, **B3 qua cổng tự động vẫn chưa đạt yêu cầu bám nguồn khi đọc tay**. Đây là trường hợp checker có thể chấp nhận nhầm, cần giữ làm đối chứng âm cho các lần cải tiến sau.

B1 có lời giải thuật ngữ nhưng vẫn đưa bảng và ký hiệu, chọn sai trích đoạn và có câu “không bỏ sót ai”. Không thể khẳng định vấn đề B1 dễ hiểu đã được giải quyết hoàn toàn.

## 4. Đối chứng checker

- Kiểm nguồn nhận đúng vector `[true,false,true,false,false]`: hai phát biểu đúng được nhận; câu đổi 24 thành 48, đổi vắc xin và đổi nhóm bị loại.
- Với một bản B4 được đọc tay là đã giải nghĩa đủ hai thuật ngữ, hai lần chấm cùng đầu vào lần lượt trả `[true,false,false,false]` và `[true,true,true,true]`. Checker còn loại nhầm và chưa ổn định.
- Với bản chỉ có định nghĩa hai chỉ số và bỏ qua hai thuật ngữ được hỏi, cả hai lần đều loại các mục còn thiếu và chất lượng toàn bản. Mục so sánh được ghi nhận riêng; không ép mọi mục thành `no`.

Những đối chứng này không đủ để chứng nhận checker chính xác nói chung. Đặc biệt, đối chứng nguồn đơn giản đạt không loại trừ việc bỏ lọt phần mở rộng trong một câu dài như B3.

## 5. Sửa cuối về rò mã và phát lại đầu ra

Sau lượt live v3, chặn trình bày được làm rõ thêm: câu kể “trích đoạn r2 …” bị phân loại là `reference_leak`, thay vì báo số `1/2` như dữ kiện y học. Bản vá cũng được nhắc giảng trực tiếp, không kể quá trình sửa nguồn.

Đã phát lại toàn bộ sáu chuỗi đầu ra thực tế qua mã cuối, **không gọi model mới**. Cả 6/6 giữ nguyên quyết định áp dụng/dự phòng; ca tiêm chủng được phân loại đúng là rò mã cùng các lỗi tăng khẳng định, và không được tự chấp nhận. SHA-256 trong bản ghi phát lại khớp mã cuối.

Bằng chứng: `.local/logs/bloom-final-20261218-replay.json`. Đây là kiểm tra hồi quy trên đầu ra đã ghi, không phải sáu ca live mới. Hành vi sinh mới với câu nhắc sửa cuối chưa được dùng để tuyên bố tỷ lệ đạt tốt hơn.

## 6. Trạng thái kết thúc

Đã xác nhận trong `.local/logs/bloom-final-20261218-shutdown.json`:

- Phiên Colab kiểm thử đã dừng; không còn phiên Colab hoạt động được CLI liệt kê.
- Cổng chuyển tiếp `127.0.0.1:11435` đóng; `PHASE_MODEL_PROVIDER=disabled`.
- Các dịch vụ ứng dụng giữ trạng thái dừng như khi tiếp tục công việc. PostgreSQL/Redis được mở cho kiểm thử rồi dừng lại, không xóa dữ liệu.
- Mười hồ sơ mô phỏng được đối chiếu vẫn nguyên trạng; không có model call HTTP liên quan đang mở.

## 7. Việc còn cần làm để tăng chất lượng thực tế

1. Chuẩn bị gói kiến thức ở mức từng thuật ngữ, với các phát biểu nhỏ và trích đoạn hỗ trợ chính xác; gói hiện tại mới giữ nguồn gốc ý nền và các nguồn hỗ trợ. Cần giảm việc model vừa suy diễn định nghĩa, vừa chọn mã nguồn, vừa chọn cách giảng trong một lần.
2. Bổ sung tập đánh giá có nhãn đọc tay cho việc giải nghĩa đủ/thiếu, thêm nhân quả và thêm hệ quả ngoài nguồn. Phân biệt loại nhầm với chấp nhận nhầm; không chỉ đếm `adapted`.
3. Đánh giá bộ kiểm nghĩa độc lập hoặc mô hình kiểm chứng phù hợp hơn trước khi nới bất kỳ điều kiện nào. Đặc biệt cần bắt được phần mở rộng không có nguồn trong B3 và lỗi chọn r1/r2 thay vì r0 cho bảng `2×2`.
4. Chạy lại qua HTTP với hồ sơ thật, STM/LTM và ngữ cảnh nhiều lượt sau khi chất lượng thành phần đạt yêu cầu. Các kiểm thử API giả lập đã qua chưa thay cho xác nhận này.

Các mục trên là giới hạn còn lại, chưa được trình bày như công việc đã hoàn thành.
