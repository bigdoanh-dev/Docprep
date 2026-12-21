# Cải tiến kiểm chứng lời giảng theo năng lực — 17/12/2026

## Phạm vi và mốc mã nguồn

Đã đẩy bản trước khi cải tiến lên `feat/alpha-v1-backend-2`, commit `81db416` (`Integrate competency teaching with memory and record Colab validation`). Những thay đổi mô tả dưới đây thuộc lượt cải tiến tiếp theo của backend Python. Chính sách, thuật toán đánh giá năng lực và giới hạn riêng trong demo JavaScript không bị thay đổi.

Phạm vi thực thi là bước diễn đạt B1–B5 (`teaching_render`) sau câu trả lời nền trong `pipeline.generate`. Nhánh sinh câu trả lời `grounded_generation` riêng vẫn nhận chính sách giảng nhưng không đi qua hợp đồng section này; nhánh đó tiếp tục trả `adapted=null`. Tên phiên bản `grounded-teaching-v2` chỉ hợp đồng diễn đạt có đối chiếu nguồn, không phải cờ bật nhánh `grounded_generation`.

Căn cứ sửa là [phân tích lỗi model thực tế](phan-tich-sau-loi-giang-theo-nang-luc-2026-12-17.md): checker từng trả JSON sai hợp đồng; renderer gắn số vào trích đoạn không chứa số đó; một số câu phủ định bị bộ dò mức khẳng định nhận nhầm. Việc có đủ tiêu đề B1–B5 chưa chứng minh câu trả lời phù hợp người học.

## Luồng sau cải tiến

1. Giữ bước nhận diện chủ đề, lấy hồ sơ năng lực đúng chủ đề, ưu tiên hồ sơ thấp hơn và kết hợp sở thích Memory hiện có. Yêu cầu của lượt hiện tại vẫn ưu tiên hơn sở thích đã lưu.
2. Đóng gói câu hỏi và các ý nền cùng nguồn gốc trước khi diễn đạt: từng ý nền có ID, nội dung, ID đoạn nguồn và các mã trích đoạn có thể phù hợp. Giữ cả đoạn đã truy xuất thuộc đúng chủ đề để hỗ trợ giải nghĩa, dù đoạn đó chưa được bản nền trích dẫn.
3. Sinh lời giảng theo hợp đồng B1–B5 và nhiệm vụ của câu hỏi. Không tự đổi câu định nghĩa thành bài đánh giá. Không lấy mức Bloom làm lý do cắt phần khó người học đã hỏi.
4. Kiểm tra mã nguồn, số liệu, mức khẳng định và cấu trúc bằng code. Kiểm tiếp bằng model: từng ý có được nguồn hỗ trợ không, các ý nền còn đủ không, từng phần câu hỏi đã được trả lời chưa, và cách giải thích có thực hiện yêu cầu giảng không.
5. Nếu một ý lỗi, yêu cầu model trả bản vá đúng ID của ý đó. Ghép bằng code; từ chối bản vá thiếu/thừa ID hoặc sửa phần không được yêu cầu. Kiểm lại ý thay đổi và độ đầy đủ của toàn câu trả lời.
6. Nếu bộ kiểm chứng sai định dạng, thử lại đúng bước kiểm chứng một lần. Nếu vẫn lỗi, ghi `checker_format` và dùng cơ chế dự phòng hiện có. Không biến lỗi định dạng thành kết luận nội dung sai hoặc lỗi “thiếu answer”.

## Hợp đồng bộ kiểm chứng

Cập nhật ngày 18/12/2026: kiểm nguồn và đánh giá cách giảng chạy trong hai ngữ cảnh model riêng. `CHECK_SYSTEM` chỉ kiểm các phát biểu so với nguồn; `REVIEW_SYSTEM` chỉ đánh giá phần câu hỏi đã được đáp ứng và thao tác giảng. Kết quả được ghép theo thứ tự trên server; đánh giá sư phạm đạt không thể ghi đè một ý bị kiểm nguồn loại. Mỗi loại có một lần thử lại khi sai định dạng và trace có `kind=source/teaching`. Cách này thêm một lượt check cho mỗi lần đánh giá toàn bản, cần tính vào ngân sách lượt hiện có.

Mã tham chiếu chỉ đặt trong `evidence`. Khi model vẫn viết chú thích nội bộ đúng khuôn `(theo r1)`, server bỏ chú thích nếu mã đó tồn tại trong bảng nguồn trước khi đối chiếu số và hiển thị. Nếu mã vẫn xuất hiện trong lời văn hoặc lời kể về quá trình sửa trích dẫn, code báo `reference_leak` và yêu cầu giảng lại trực tiếp cho người học. Không coi chữ số trong một mã nội bộ đã xác định là số liệu chuyên môn; ý vẫn bị loại vì rò mã, chứ không tự được chấp nhận. Số liệu thật và mã không tồn tại vẫn phải đối chiếu. Lỗi tăng mức khẳng định vẫn phải được sửa riêng.

[teaching_check.py](../../backend/app/chat/teaching_check.py) tạo một dòng khai báo số lượng mục cần kiểm tra do server quản lý. Với Ollama, gateway gửi JSON Schema yêu cầu đủ từng chỉ số trong `verdicts`:

```json
{"verdicts":{"0":"yes","1":"partial","2":"no"}}
```

Thiếu mục, thừa mục, chỉ số trùng, giá trị ngoài `yes/partial/no` hoặc khóa JSON bị lặp đều là lỗi định dạng. Danh sách kết quả kiểu cũ chỉ được chấp nhận khi đủ đúng các chỉ số, không trùng và đúng kiểu dữ liệu. `partial` không được coi là đạt.

Thay đổi schema chỉ áp dụng cho lượt kiểm chứng có hợp đồng giảng này. Lượt `check` thông thường vẫn giữ cơ chế trước đó. Giữ nguyên tham số lấy mẫu của checker; phép thử trước cho thấy đổi tham số có thể thay đổi phán đoán, chưa chứng minh chính xác hơn.

## Sửa đúng phần lỗi

[teaching_repair.py](../../backend/app/chat/teaching_repair.py) dùng các ID như `answer.0`, `explain.1` để chỉ định phần được sửa. Ví dụ:

```json
{"patches":{"explain.1":{"evidence":[{"reference":"r1"}],"text":"Nội dung đã sửa theo nguồn."}}}
```

Lỗi số liệu cho biết phần nào, đang trích mã nào và con số nào chưa được trích đoạn hỗ trợ. Lỗi tăng mức khẳng định chỉ rõ cụm cần đối chiếu. Bộ dò phân biệt câu phủ định như “không phải là lựa chọn tốt nhất” với câu khẳng định “là lựa chọn tốt nhất”; kiểm tra ý nghĩa bằng model vẫn cần thiết.

Một ý có thể đồng thời sai mã chứa số và tăng mức khẳng định. Code gom cả hai lỗi thay vì dừng ở lỗi đầu tiên. Các ý còn hợp lệ về cấu trúc/nguồn được kiểm nghĩa ngay trước lượt sửa, để lỗi xác định bằng code không che lỗi độc lập ở phần khác. Nếu bản vá cuối vẫn vướng kiểm tra bằng code, dùng cơ chế dự phòng ngay; không gọi model thêm để cố chấp nhận bản đó.

Phản hồi sửa có danh sách ý nền còn thiếu và từng yêu cầu câu hỏi chưa đạt, gồm `focus` khi tách được thuật ngữ. Không chỉ gửi thông báo chung “chưa trả lời đủ”. Bản nháp lỗi được giữ trên server; yêu cầu sửa gửi các ý đã đạt, nguồn và lỗi cần giải quyết, không lặp toàn bộ lời nháp bị loại. Cách này hạn chế việc model bám nguyên câu sai rồi chỉ đổi mã trích dẫn. Việc giữ nguyên phần đã đạt vẫn được đảm bảo bằng bộ ghép bản vá trên server.

Kết quả kiểm từng ý được tái sử dụng chỉ trong cùng một lần diễn đạt, khi ID, nguyên văn nội dung và nguồn hỗ trợ đều không đổi. Đây không phải cache toàn cục. Sau bản vá, vẫn kiểm độ đủ ý nền, từng yêu cầu câu hỏi và chất lượng toàn câu trả lời.

Ví dụ tùy chọn lỗi sẽ bị bỏ toàn bộ. Nếu người học thực sự yêu cầu ví dụ, bản còn lại phải đáp ứng yêu cầu hoặc nói rõ giới hạn nguồn; không tự coi bỏ ví dụ là hoàn thành câu hỏi.

## Không bỏ sót phần người học hỏi

[teaching_content.py](../../backend/app/chat/teaching_content.py) ghi lại từng mệnh đề câu hỏi. Với mẫu rõ ràng “giải thích cả A và B”, tạo hai mục kiểm riêng nhưng giữ nguyên câu gốc làm ngữ cảnh. Vì vậy, trả lời A không đủ để mục B được đánh dấu đạt.

Đây là cơ chế tách yêu cầu đơn giản, chưa phải bộ hiểu ý định đầy đủ. Câu hỏi nhiều tầng, câu viết tắt hoặc cách diễn đạt ngoài mẫu vẫn cần được bổ sung vào bộ kiểm thử. Một phần không đủ nguồn có thể được trả lời bằng lời nêu giới hạn; không bắt model bịa kiến thức để lấp bố cục.

Các mã gợi ý trong gói nội dung chỉ giữ nguồn gốc và đối chiếu số, không chứng nhận đúng nghĩa. Tài liệu hỗ trợ phải thuộc các đoạn đã truy xuất và được phép dùng; không tìm thêm ngoài phạm vi quyền truy cập. Khi quá ngân sách prompt hiện có, ưu tiên giữ ý nền và nguồn của chúng, giảm đoạn hỗ trợ.

## Chẩn đoán và giới hạn

Metadata của lượt áp dụng có `adaptation_version=grounded-teaching-v3` từ cập nhật ngày 18/12 và `adapt_trace`. Bản v2 là bước trung gian ngày 17/12. Trace lưu bước, mã lỗi, ID ý và số mục; không chép câu hỏi, nội dung trả lời hay trích đoạn nguồn vào trace.

V3 bổ sung các ô `terms` cho từng thuật ngữ được hỏi rõ trong mẫu “giải thích cả A và B”. Mỗi ô có ID yêu cầu ổn định; tên thuật ngữ được nối với lời giải trước khi kiểm nguồn để tránh kiểm một định nghĩa đúng nhưng gắn sai khái niệm khi hiển thị. Code chặn thiếu/thừa ô và lời giải bị chép nguyên giữa hai ô. Hợp đồng không chứng minh hai lời giải khác chữ đã đúng nghĩa; chúng vẫn phải qua kiểm chứng và đối chiếu thực tế.

Các nhóm lỗi gồm `checker_format`, `source_number`, `source_reference`, `reference_leak`, `assertion_strength`, `unit_not_entailed`, `base_coverage`, `question_coverage`, `teaching_quality`, `repair_format`, `structure_invalid` và `prompt_budget`. Cần đọc cả trace để phân biệt lỗi đầu tiên với lỗi sau khi thử sửa.

Các bước này giảm lỗi kỹ thuật và làm việc sửa câu trả lời có căn cứ hơn. Chúng chưa bảo đảm mọi câu trả lời đúng năng lực: checker dùng model vẫn có thể chấp nhận nhầm hoặc loại nhầm. Cần đọc nội dung B1–B5 trên cùng câu hỏi, bản nền và nguồn; không dùng riêng `adapted=true`, đủ tiêu đề hoặc số lượng bài kiểm thử đạt làm bằng chứng chất lượng sư phạm.

Không có thay đổi tự tăng/hạ hồ sơ, tự ghi kết quả đánh giá, bỏ kiểm nguồn hoặc áp giới hạn độ dài riêng của demo vào backend này.

## Kiểm chứng triển khai

Kết quả cuối ở [báo cáo ngày 18/12](kiem-chung-giang-theo-nang-luc-2026-12-18.md): 395 kiểm thử code đạt, nhưng chất lượng model chưa ổn định; hai ca qua cổng tự động vẫn cần đọc tay. Báo cáo phân biệt kiểm thử thành phần, phát lại đầu ra đã ghi và kiểm thử HTTP. Colab và kết nối chuyển tiếp đã tắt; cấu hình giữ `PHASE_MODEL_PROVIDER=disabled`.
