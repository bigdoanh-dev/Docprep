# Các điểm cần cải thiện: hội thoại nhiều lượt, STM/LTM và lệnh Nhớ/Quên

- Ngày lập: 15/12/2026.
- Nhánh phân tích: `feat/multi-turn-memory-fixes`, commit `e106116`.
- Trạng thái: đề xuất từ việc đọc mã nguồn; chưa triển khai các thay đổi trong tài liệu này và chưa chạy kiểm thử runtime của nhánh.
- Mục tiêu trước mắt: demo hiểu đúng câu hỏi nối tiếp, thực hiện Nhớ/Quên đúng và có thể nối với hồ sơ năng lực ở BE2.

Các tình huống rủi ro dưới đây là ca cần kiểm thử, không phải danh sách lỗi đã được tái hiện. Nhánh đã có kiểm tra quyền, phiên bản bộ nhớ, chống retry trùng và các kiểm thử hồi quy; cần giữ các cơ chế này khi cải tiến.

> Ghi chú bản merge local: tài liệu phân tích bên dưới giữ mốc `e106116`. Bản ghép
> vào BE2 đã xử lý đường migration bằng `0022_reconcile_memory` và
> `0029_teaching_profiles`; chi tiết ở [hướng dẫn local](../../README-RUN-LOCAL.md).
> Các đề xuất cải thiện regex, STM/LTM và LLM summary vẫn là đề xuất, chưa được
> triển khai chỉ bởi thao tác merge.

## 1. Kiến trúc hiện có

| Thành phần | Vai trò | Mã nguồn |
|---|---|---|
| STM: trạng thái trong phiên | Giữ chủ đề, đối tượng, lượt nguồn, đính chính và yêu cầu đang chờ làm rõ | [dialogue_memory.py](../../backend/app/chat/dialogue_memory.py) |
| ContextPack | Chọn lịch sử, tóm tắt, sở thích và ghi chú còn hợp lệ trong ngân sách token | [context_pack.py](../../backend/app/chat/context_pack.py) |
| Router | Xác định ý định, giải tham chiếu, tạo kế hoạch và quyết định có tìm tài liệu | [router.py](../../backend/app/chat/router.py), [semantic_planner.py](../../backend/app/chat/semantic_planner.py) |
| LTM: bộ nhớ liên phiên | Lưu sở thích, ghi chú và chỉ mục nội dung từng hỏi, có nguồn và quyền sử dụng | [long_term.py](../../backend/app/repo/long_term.py), [memory_jobs.py](../../backend/app/chat/memory_jobs.py) |
| Điều khiển Nhớ/Quên | API xem, thêm, quên bộ nhớ; chặn dùng lại nguồn đã quên | [memory_control.py](../../backend/app/api/memory_control.py), [repository](../../backend/app/repo/memory_control.py) |
| Nhận diện lệnh phía giao diện | Regex nhận lệnh rồi gọi API bộ nhớ riêng | [memoryControl.ts](../../src/lib/memoryControl.ts), [Conversation.tsx](../../src/components/Conversation.tsx) |

Luồng hiện có khi bật Router/ContextPack:

```text
Câu hỏi + session_id + định danh request
  → lưu lượt xử lý
  → phục hồi trạng thái từ các lượt đã hoàn tất
  → đóng gói ngữ cảnh hợp lệ
  → Router lập kế hoạch và backend kiểm tra kế hoạch
  → hỏi lại / đọc lịch sử / tìm tài liệu và tạo đáp án
  → kiểm tra lại quyền, phiên bản và quyền sở hữu lượt
  → lưu kết quả, cập nhật trạng thái, tạo job bộ nhớ
  → phát kết quả qua SSE
```

Trong cấu hình mặc định, `memory_context.enabled` và `router.enabled` là `false`; biến môi trường có thể ghi đè. Khi kiểm thử phải ghi rõ chế độ Router, model, tokenizer và các cờ thực sự đang bật. Có mã nguồn chưa chứng minh luồng mới đang được sử dụng trong runtime.

## 2. Thứ tự ưu tiên cho demo

| Mức | Hạng mục | Tiêu chí đạt |
|---|---|---|
| P0 | Hiểu “bệnh này”, “nó”, “giải thích thêm” | Một đối tượng rõ thì tiếp tục đúng; nhiều khả năng thì hỏi lại |
| P0 | Đổi chủ đề và đính chính | Không lấy đối tượng đã bị thay thế hoặc kéo chủ đề cũ sang câu mới |
| P0 | Yêu cầu đang chờ làm rõ | Phân biệt câu bổ sung cho yêu cầu cũ với câu hỏi độc lập mới |
| P0 | Nhớ/Quên và phản hồi giao diện | Chỉ báo thành công sau khi backend thực hiện; không dùng lại nguồn đã quên |
| P0 | Retry và phục hồi phiên | Không tạo lượt/thao tác trùng; tải lại được trạng thái và kết quả bền vững |
| P1 | Cải thiện nhận diện ngôn ngữ | Hỗ trợ một tập cách nói, câu không dấu và biến thể đã kiểm thử |
| P1 | Chuẩn hóa sở thích và phân bổ ContextPack | Áp dụng đúng sở thích hiện hành, có nguồn; không bị lịch sử phụ chiếm hết ngân sách |
| P1 khi ghép BE2 | Ánh xạ chủ đề và hồ sơ Bloom | Dùng đúng chủ đề, ưu tiên mức thấp hơn giữa hai hồ sơ dùng được |
| P2 | Snapshot, cache và gom chỉ mục LTM | Đo được cải thiện tốc độ mà không làm sai quyền, nguồn hoặc trạng thái |

Trước tiên chạy các ca P0 để xác định lỗi tái hiện được, sau đó sửa theo kết quả. Nếu đo thấy độ trễ ảnh hưởng việc dùng demo, đưa tối ưu phục hồi trạng thái lên P1.

## 3. Cải thiện regex và nhận diện ý định

### 3.1. Những hạn chế đã thấy trong code

- `parseMemoryCommand()` nằm ở frontend; client khác không tự có cùng cách nhận diện câu chat thành thao tác bộ nhớ.
- Bộ nhận diện dùng các mẫu câu hữu hạn. Câu không dấu, sai chính tả hoặc cách diễn đạt ngoài mẫu có thể đi vào luồng hỏi đáp thông thường.
- Regex `STYLE` chỉ nhận một số câu sở thích. Câu Nhớ hợp lệ có thể được lưu thành `learner_statement` thay vì `learning_preference` nếu nội dung không khớp mẫu.
- Cần phân biệt từ “quên” dùng để đổi chủ đề với thao tác xóa bộ nhớ. Câu có chữ “nhớ” cũng có thể chỉ là câu hỏi học tập.

### 3.2. Phương án đề xuất: quy tắc rõ ràng + Router/model + backend thực thi

```text
Câu người học
  → giữ nguyên văn và tạo bản chuẩn hóa phục vụ nhận diện
  → quy tắc xác định các lệnh rõ ràng
  → câu chưa rõ: Router đề xuất ý định có cấu trúc
  → backend kiểm tra phạm vi, quyền và đối tượng
  → thực hiện thao tác / hỏi lại / tiếp tục hỏi đáp
```

1. Đặt bộ phân tích chính ở backend để các client dùng cùng hợp đồng. Frontend có thể nhận diện sớm để hỗ trợ giao diện nhưng không quyết định quyền hay đối tượng được sửa/xóa.
2. Chuẩn hóa Unicode, hoa/thường, khoảng trắng, dấu câu; bổ sung nhận diện không dấu và cụm từ tương đương. Giữ nguyên văn để hiển thị và truy vết. Các quy tắc loại trừ cũng phải đi qua cùng cách chuẩn hóa.
3. Giữ regex cho lệnh rõ ràng. Câu tự nhiên khó hơn có thể dùng Router hiện có để phân loại, tránh thêm một lượt gọi model cho mọi câu.
4. Model chỉ đề xuất ý định và tham chiếu. Backend tự xác định mục thuộc tài khoản; không thực hiện xóa chỉ dựa vào ý định hoặc điểm tự tin do model trả về.
5. Không dùng sửa lỗi gần đúng để tự thực hiện xóa. Không xác định được duy nhất một mục thì yêu cầu làm rõ. Giữ bước xác nhận Quên toàn bộ đang có trong giao diện.
6. Tái sử dụng cơ chế idempotency hiện có cho cả đường lệnh rõ ràng và đường nhận diện bằng Router. Chỉ thông báo đã lưu/quên sau khi giao dịch hoàn tất.

| Câu người học | Cách xử lý mong muốn |
|---|---|
| “Hãy nhớ tôi thích ví dụ minh họa” | Lưu sở thích với nguồn yêu cầu rõ ràng |
| “Giải thích bằng ví dụ nhé” | Điều chỉnh lượt hiện tại; không tự suy thành yêu cầu lưu dài hạn |
| “Quên bệnh đó đi, chuyển sang tiêm chủng” | Đổi chủ đề; không xóa LTM |
| “Xóa ghi chú tôi thích ví dụ” | Xác định mục bộ nhớ rồi thực hiện quên |
| “Xóa cái tôi vừa bảo bạn nhớ” | Giải tham chiếu tới thao tác ghi nhớ cụ thể; thiếu căn cứ thì hỏi lại |
| “Làm sao để nhớ bài lâu?” | Câu hỏi học tập |
| “Quên là gì?” | Câu hỏi khái niệm, không phải lệnh xóa |

Ví dụ hợp đồng đề xuất, chưa phải schema đang chạy:

```json
{
  "intent": "forget_memory",
  "target_reference": "last_explicit_note"
}
```

`last_explicit_note` phải được backend giải thành mục thực sự thuộc người học, có nguồn thao tác phù hợp. Nếu không có căn cứ rõ về “vừa”, không mặc định chọn bản ghi mới nhất trong toàn bộ tài khoản.

## 4. STM: tham chiếu, đính chính và pending

Nhánh đã có `DialogueState`, lượt nguồn và bộ giải tham chiếu. Cần kiểm thử độ đúng trên hội thoại tự nhiên trước khi mở rộng quy tắc.

- Giữ quan hệ đối tượng → lượt nguồn → phương pháp giải tham chiếu để kiểm tra vì sao “bệnh này” được hiểu là một bệnh cụ thể.
- Phân biệt chủ đề trước lượt hỏi với chủ đề mới được đề xuất; không coi đối tượng gần nhất luôn là đối tượng người học muốn hỏi.
- Sau đính chính, phần trả lời và tóm tắt dẫn xuất phải tôn trọng quan hệ thay thế; lịch sử cũ vẫn có thể tồn tại để truy vết.
- Pending phải giữ câu hỏi gốc và phần thông tin còn thiếu. Câu bổ sung hoàn tất đúng yêu cầu gốc; câu hỏi độc lập không bị kéo vào yêu cầu cũ.
- Khi có nhiều đối tượng hợp lệ hoặc thứ tự không rõ, dùng luồng hỏi lại hiện có; không đoán một đối tượng để tiếp tục.

## 5. LTM: dữ liệu có cấu trúc và thông tin đang có hiệu lực

### 5.1. Tách ba loại thông tin

| Loại | Mục đích | Nguồn |
|---|---|---|
| Sở thích trình bày | Ví dụ minh họa, mức chi tiết, gạch đầu dòng | Yêu cầu rõ ràng của người học |
| Lịch sử thảo luận | Tìm lại đã hỏi gì, ở phiên nào | Lượt hội thoại đã hoàn tất và còn quyền sử dụng |
| Hồ sơ năng lực | Chọn mức giảng theo chủ đề | Đầu ra hệ thống ĐGNL; không suy từ lời chat |

Ví dụ dữ liệu chuẩn hóa đề xuất cho sở thích:

```json
{
  "preference": "use_examples",
  "value": true,
  "original_text": "Tôi dễ hiểu hơn nếu có ví dụ",
  "source": "explicit_user_request"
}
```

Đây là dữ liệu bổ sung cho hợp đồng hiện có, không thay thế owner, phạm vi học phần, consent, provenance, phiên bản hay nguồn thao tác. Có thể đánh giá lưu phần chuẩn hóa trong metadata trước khi quyết định có cần migration riêng.

### 5.2. Thay đổi sở thích và trùng lặp

- Nhánh đã có cơ chế cập nhật/thay thế một số sở thích. Cần mở rộng cách nhận diện và kiểm thử cách nói khác, thay vì coi toàn bộ cơ chế này chưa tồn tại.
- Lưu giá trị hiện hành cùng nguồn và thời điểm; giữ quan hệ mục nào thay thế mục nào để truy vết.
- Chỉ mục thảo luận hiện dùng khóa từ câu hỏi chuẩn hóa. Các câu khác chữ nhưng cùng ý có thể tạo nhiều mục.
- Khi gom chỉ mục, giữ nguyên các lượt gốc. Cùng chủ đề chưa đồng nghĩa cùng yêu cầu: đối tượng, điều kiện, phủ định và đơn vị khác nhau phải được giữ riêng khi ảnh hưởng nghĩa.
- Không tăng phạm vi ghi nhớ tự động chỉ để có nhiều dữ liệu demo. Không biến sở thích hoặc câu trả lời AI thành bằng chứng năng lực/chuyên môn.

## 6. ContextPack: phân bổ ngân sách theo mức quan trọng

Code hiện thêm lịch sử trước khi thêm sở thích và ghi chú; các mục thêm sau có thể bị bỏ nếu hết token.

Đề xuất thứ tự phân bổ:

1. Câu hỏi hiện tại và dữ liệu điều khiển bắt buộc.
2. Tham chiếu cần thiết để xác định đúng yêu cầu, cùng thông tin chính sách giảng liên quan.
3. Sở thích/ghi chú thực sự cần cho lượt này, trong một ngân sách dành trước có giới hạn.
4. Lượt gần nhất và lịch sử/tóm tắt phụ còn phù hợp.

Không đưa mọi ghi chú vào mọi câu hỏi. Ghi nhận phần nào bị bỏ vì token để phân biệt lỗi chọn ngữ cảnh với lỗi model. Tiếp tục dùng tokenizer đúng model; không bỏ kiểm tra token hoặc thay bằng ước lượng ký tự để làm demo chạy được.

## 7. Phục hồi STM và cache: tối ưu sau khi đo

Hiện `dialogue_memory.recover()` đọc catalogue và replay lịch sử trước khi đối chiếu Redis. Cache hit chưa giúp bỏ qua chi phí dựng trạng thái này.

Phương án cần thử nghiệm:

1. Snapshot có mốc lượt đã xử lý và phiên bản trạng thái.
2. Kiểm tra snapshot còn hợp lệ theo tài khoản, phiên, quyền, phiên bản bộ nhớ và schema.
3. Chỉ replay các lượt mới sau mốc snapshot.
4. Khi Quên, thu hồi quyền hoặc phát hiện snapshot không hợp lệ: loại snapshot, dựng lại từ các nguồn còn được phép.

PostgreSQL tiếp tục giữ thẩm quyền phục hồi; Redis chỉ là cache. Không dùng summary/cache cũ để khôi phục nội dung đã bị chặn. Đo độ trễ theo số lượt trước và sau thay đổi, không mặc định snapshot sẽ cải thiện mọi trường hợp.

## 8. Nhớ/Quên: giữ tính nhất quán hiện có

Nhánh đã có `memory_revision`, hàng rào chặn nguồn/khóa bộ nhớ, truy vết phụ thuộc và kiểm tra quyền trước khi lưu kết quả. Các cải tiến ngôn ngữ phải dùng lại các cơ chế này.

Các bất biến cần giữ:

- Gửi lại cùng thao tác không tạo mục hoặc xóa trùng ngoài dự kiến.
- Job cũ không tái tạo mục từ nguồn đã quên.
- Kết quả đang tạo từ phiên bản bộ nhớ cũ không được commit sau khi bộ nhớ thay đổi.
- Bộ nhớ của tài khoản/học phần khác không được chọn nhầm.
- Quyền mới được cấp lại không tự hợp thức hóa các nguồn thuộc bản đồng ý cũ.
- Quên bộ nhớ không đồng nghĩa xóa toàn bộ lịch sử tin nhắn; thông báo giao diện phải phản ánh đúng hành vi.
- Dữ liệu bộ nhớ chỉ giúp hiểu hội thoại, không trở thành bằng chứng chuyên môn.

## 9. Ghép với BE2 và hồ sơ năng lực

### 9.1. Ánh xạ chủ đề

Chủ đề hội thoại là đối tượng đang được nhắc đến, chưa tự đồng nghĩa với `topicId` trong hồ sơ ĐGNL.

```text
“Bệnh này có dấu hiệu cảnh báo nào?”
  → giải tham chiếu: Sốt xuất huyết
  → ánh xạ chủ đề năng lực: sot-xuat-huyet
  → đọc hồ sơ Ôn tập và Test của chủ đề đó
  → chọn mức thấp hơn trong các mức dùng được
  → áp dụng khung giảng cho đáp án có bằng chứng
```

Không dùng mức Bloom của chủ đề cũ sau khi đã chuyển chủ đề. Chưa ánh xạ chắc chắn hoặc chưa có mức dùng được thì giảng trung tính theo quy tắc hiện có ở BE2. Sở thích yêu cầu ví dụ không cho phép tạo ví dụ thiếu nguồn hoặc thay đổi kết quả ĐGNL.

### 9.2. Migration

Hai nhánh đang dùng cùng revision `0022` cho hai thay đổi khác nhau:

- Nhánh memory: `0022_multiturn_memory.py`.
- Nhánh BE2 đã tích hợp hồ sơ: `0022_teaching_profiles.py`.

Phải thiết kế lại đường nâng cấp trước khi ghép và triển khai. Kiểm thử trên database mới và bản sao database của từng nhánh; không chỉ đổi tên file rồi coi việc nâng cấp đã hoàn tất. Tài liệu này không thực hiện merge hoặc migration.

## 10. Bộ tình huống nghiệm thu demo

| ID | Hội thoại/thao tác | Kết quả mong muốn |
|---|---|---|
| D01 | “Sốt xuất huyết là gì?” → “Bệnh này có dấu hiệu cảnh báo nào?” | Giải đúng đối tượng và tìm tài liệu cho câu hỏi đã làm rõ |
| D02 | Hỏi hai bệnh → “Bệnh này khác bệnh kia thế nào?” | Xác định được hai đối tượng từ căn cứ rõ hoặc hỏi lại; không đảo/nhân đôi đối tượng |
| D03 | Hỏi ngộ độc chì → đính chính sang thủy ngân → “Nó có biểu hiện gì?” | Tiếp tục với đối tượng đã đính chính |
| D04 | Bot hỏi lại yêu cầu so sánh → người học hỏi độc lập về hiện mắc | Xử lý câu mới, không coi là câu bổ sung cho yêu cầu cũ |
| D05 | Bot hỏi đối tượng còn thiếu → người học bổ sung đúng đối tượng | Khôi phục mục tiêu và điều kiện của câu gốc |
| D06 | “Hãy nhớ tôi thích ví dụ minh họa” → mở phiên mới | Sở thích còn được phép sử dụng được lấy vào ngữ cảnh khi phù hợp |
| D07 | “Giải thích bằng ví dụ nhé” | Điều chỉnh lượt hiện tại, không tự tạo yêu cầu lưu dài hạn |
| D08 | “Quên bệnh đó đi, chuyển sang tiêm chủng” | Đổi chủ đề, không xóa bộ nhớ |
| D09 | Lệnh Nhớ không dấu và biến thể ngoài mẫu cũ | Xử lý theo tập biến thể hỗ trợ hoặc hỏi lại; không báo đã lưu khi API chưa thực hiện |
| D10 | Quên mục khi AI đang xử lý hoặc job bộ nhớ đang chờ | Không commit kết quả dùng bản cũ, không tái tạo nguồn đã quên |
| D11 | Đổi sở thích bằng cách nói mới | Giá trị hiện hành được xác định hoặc yêu cầu làm rõ; không áp dụng hai chỉ dẫn mâu thuẫn |
| D12 | Có hai phiên/chủ đề hôm qua → “Giải thích tiếp chủ đề hôm qua” | Hỏi lại khi chưa chọn được duy nhất một đối tượng |
| D13 | Hội thoại dài → nhắc lại đối tượng đầu phiên | Tìm đúng nguồn hoặc làm rõ giới hạn, không đoán đối tượng từ lượt gần nhất |
| D14 | Mất mạng, retry hoặc tải lại trang | Không tạo lượt trùng; phục hồi đúng kết quả bền vững |
| D15 | Thu hồi quyền, cấp lại quyền hoặc đăng nhập tài khoản khác | Chỉ dùng dữ liệu thuộc phạm vi và bản đồng ý còn hợp lệ |
| D16, khi ghép BE2 | Chuyển từ sốt xuất huyết sang tiêm chủng | Đọc Bloom của tiêm chủng, không giữ Bloom chủ đề cũ |

Khi ghi nhận kết quả, lưu câu nguyên văn, cấu hình/cờ bật, đối tượng và lượt nguồn đã chọn, ý định, đường xử lý, phần ngữ cảnh bị bỏ, kết quả API và độ trễ từng bước. Dùng các trạng thái “đạt”, “tái hiện lỗi”, “chưa chạy”; không coi việc có tên test hoặc trace là bằng chứng chức năng đã đạt.

## 11. Phạm vi thực hiện đề xuất

1. Chạy và ghi nhận bộ ca P0 trên luồng thực sự đang bật; sửa các lỗi đã tái hiện.
2. Chuẩn hóa đầu vào, đặt bộ phân tích lệnh chính ở backend và thống nhất hợp đồng Nhớ/Quên.
3. Mở rộng Router cho ý định còn mơ hồ; giữ bước kiểm tra đối tượng và giao dịch ở backend.
4. Chuẩn hóa sở thích và điều chỉnh phân bổ ContextPack.
5. Khi ghép BE2: giải quyết migration, ánh xạ chủ đề và kiểm thử chọn hồ sơ.
6. Đo hiệu năng rồi quyết định tối ưu snapshot/cache và gom chỉ mục LTM.

Demo chưa cần hiểu mọi cách nói hoặc lỗi chính tả, gom bộ nhớ ngữ nghĩa trên diện rộng hay thêm hệ embedding/vector mới cho LTM. Các thay đổi thực thi sẽ cần kiểm thử tương ứng; việc tạo file này chỉ bổ sung tài liệu.
