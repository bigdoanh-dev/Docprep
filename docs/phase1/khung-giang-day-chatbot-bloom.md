# Khung giảng dạy chatbot theo Bloom B1–B5

**Lưu ý về hai bản triển khai:** các mục 1–15 dưới đây mô tả demo JavaScript. Mục 16 ghi các thay đổi của chatbot backend Python trong dự án gốc; không áp các giới hạn độ dài riêng của demo sang backend.

Tài liệu ghi lại các khung giảng **đang được triển khai trong demo**, để đọc chính sách và gửi kèm khi nhờ Gemini đánh giá hai câu trả lời.

- Phiên bản chính sách: `imported-profile-teaching-v5`.
- Ngày đối chiếu mã nguồn: 11/12/2026.
- Mục tiêu, trình tự, điều cần tránh và tiêu chí ở từng mức được trích trực tiếp từ `TEACHING_STANDARDS` trong [profiles.mjs](../../demo/adaptive-chat/profiles.mjs).
- Đây là quy ước giảng của dự án, chưa phải một thang đánh giá chất lượng sư phạm đã được kiểm định. Nhãn Bloom không tự chứng minh người học thông minh hơn, đọc nhanh hơn hoặc đã vững mọi kiến thức nền.

## 1. Khung giảng được gửi kèm câu hỏi như thế nào?

Server tạo câu trả lời nền từ tài liệu, kiểm tra nguồn, rồi dùng khung giảng để diễn đạt theo mức Bloom. Khi so sánh hai mức, cả hai dùng cùng câu hỏi, nguồn và câu trả lời nền.

Demo lưu bản nền đã kiểm tra cùng các ý và trích dẫn trong RAM: tối đa 32 bản, mỗi bản 15 phút. Hỏi lại đúng câu, cùng chủ đề và ngữ cảnh nhưng đổi Bloom sẽ dùng lại bản nền; phần giảng theo Bloom vẫn được tạo và kiểm tra mới. Đổi nguồn (kể cả metadata), prompt, URL/tên model hoặc tham số sinh sẽ tạo khóa cache mới. Nguồn và prompt được đọc lại trước mỗi lượt. Cache mất khi khởi động lại server; thay trọng số model dưới cùng tên/tag cần khởi động lại để xóa cache. Giao diện ghi “Đã dùng lại bản nền” khi trúng; file kết quả có `baseCache.hit` để đối chiếu. Cache không làm tăng độ tin cậy chuyên môn của bản nền.

| Thành phần gửi cho model | Nội dung | Mã nguồn |
|---|---|---|
| Prompt hệ thống | Quy tắc diễn đạt và dạng JSON đầu ra | [foundation.vi.txt](../../demo/adaptive-chat/foundation.vi.txt), [render.vi.txt](../../demo/adaptive-chat/render.vi.txt) |
| Chính sách giảng | Mục tiêu, trình tự, điều cần tránh, tiêu chí và quy tắc chung | [profiles.mjs](../../demo/adaptive-chat/profiles.mjs), hàm `teachingPolicy()` |
| Yêu cầu của lượt hỏi | Câu hỏi, các ý nền đã kiểm tra và bảng trích đoạn nguồn | [engine.mjs](../../demo/adaptive-chat/engine.mjs), hàm `adaptVariant()` |
| Ràng buộc đầu ra | Các phần bắt buộc theo Bloom và dạng câu hỏi | [pedagogy.mjs](../../demo/adaptive-chat/pedagogy.mjs) |

Ở chế độ thông thường, B1/B2 dùng prompt `foundation.vi.txt`; B3–B5 dùng `render.vi.txt`. Khi chọn cách trả lời “Ngắn gọn” trong chế độ Hỏi đáp, B1/B2 cũng đi qua bố cục gọn của `render.vi.txt`.

Chính sách giảng chỉ quy định cách trình bày. Kiến thức để trả lời phải lấy từ các ý đã kiểm tra và nguồn RAG; bản thân chính sách không phải nguồn kiến thức chuyên môn.

Phần chọn hồ sơ và khung giảng này cũng đã được nối vào chatbot Python/React gốc của repo. Bản chạy Python đọc `backend/config/adaptive-teaching.json` (xuất từ chính sách demo), chọn mức ở `backend/app/chat/teaching.py` và kiểm bản giảng ở `teaching_render.py`. Chat gốc tự nhận diện chủ đề bằng từ khóa, đọc hồ sơ gắn với tài khoản và ưu tiên mức thấp hơn; không có khung chọn/nạp hồ sơ trong chat. Trang Profile có mục xem hai hồ sơ và nạp JSON mô phỏng trong dev/test, kèm tài khoản `bloom.demo` tạo từ mock ĐGNL. Chưa có hồ sơ thì giảng trung tính; phần tự cập nhật hồ sơ từ các bài làm thật còn chờ tích hợp. Xem [cách triển khai](adaptive-chatbot-implementation-plan.md#sử-dụng-phần-tích-hợp-hiện-có); các prompt/schema mô tả bên dưới vẫn là bản của demo Node, không phải nguyên văn prompt Python.

Bản Python đã bỏ các trần đầu ra chuyển từ demo local: 45/70 từ mỗi ý, 230 ký tự phần giải nghĩa/ghi nhớ, tối đa hai ý mỗi phần (hoặc 12 ý đáp án B1/B2), ví dụ nguồn 800 ký tự, ba mã bằng chứng mỗi ý và chia câu nguồn dưới 250 ký tự. Các giới hạn số từ/ký tự trong mục 9–10 và prompt nguyên văn dưới đây vẫn mô tả **demo Node**. Bản Python giữ khung sư phạm và kiểm chứng nội dung, đồng thời giữ nguyên ngân sách prompt, context, hàng đợi và timeout vốn có của repo gốc.

## 2. Quy tắc chung cho mọi mức

Đoạn sau là phần quy tắc chung được ghép vào chính sách của từng lượt:

> Mức hồ sơ chỉ điều chỉnh cách giảng, không thay mục tiêu hoặc cắt bớt nội dung câu hỏi. Câu định nghĩa vẫn trả lời định nghĩa; không ép thành bài áp dụng hay đánh giá. Người ở B1 vẫn được trả lời đủ câu hỏi phức tạp với các bước hỗ trợ. B4/B5 vẫn được giải nghĩa thuật ngữ khi cần. Mỗi ý tập trung một việc, giải thích chữ viết tắt lần đầu, giữ đúng đối tượng, đơn vị, thời điểm và điều kiện. Chỉ dùng nguồn, giữ mọi ý gốc và số liệu; không tự thêm ví dụ, ngưỡng, tiêu chí, quan hệ nhân quả hoặc lời khuyên. Mức Bloom không chứng minh mọi kiến thức nền đều vững và không suy ra trí thông minh, tốc độ đọc hay sở thích của người học. Thiếu căn cứ phải nêu giới hạn; không tự nâng/hạ hoặc sửa hồ sơ qua câu chat.

Các quy tắc thực thi đi kèm:

- Trả lời trực tiếp và đủ yêu cầu của câu hỏi; chỉ dẫn B1–B5 không cho phép cắt bỏ phần khó.
- Chọn bằng chứng trước khi viết từng ý. Mỗi ý phải có mã trích đoạn thực sự hỗ trợ nội dung đó.
- Không tự tạo số liệu, ví dụ, tiêu chí, ngưỡng hoặc đổi số liệu giữa hai đối tượng/khái niệm.
- Chỉ dùng ví dụ có sẵn trong nguồn. Nếu nguồn không có ví dụ phù hợp thì bỏ phần ví dụ.
- Giữ đúng đối tượng, nhóm, đơn vị, thời điểm và điều kiện của phát biểu.
- Thiếu căn cứ cho phần đào sâu thì nêu giới hạn; không tự bịa để lấp bố cục.
- Không gán nhãn người học là giỏi, yếu hoặc kém trong câu trả lời; không tư vấn ca bệnh cụ thể hoặc dự đoán điểm thi.

## 3. Đối chiếu nhanh năm khung

| Mức Bloom được chọn | Chiến lược | Trọng tâm cách giảng |
|---|---|---|
| B1 — Nhớ | `foundation` | Giúp nhận biết khái niệm, giải nghĩa thuật ngữ và hiểu từng dữ kiện. |
| B2 — Hiểu | `understanding` | Làm rõ ý nghĩa, lý do và điểm phân biệt bằng lời diễn giải. |
| B3 — Vận dụng | `application` | Hướng dẫn sử dụng kiến thức, cách làm và diễn giải kết quả khi câu hỏi cần áp dụng. |
| B4 — Phân tích | `analysis` | Phân tách thành phần, đối chiếu cùng tiêu chí và giải thích quan hệ. |
| B5 — Đánh giá | `evaluation` | Đưa ra hoặc xem xét phán đoán dựa trên tiêu chí, bằng chứng và điều kiện. |

Khác biệt cần nằm ở cách giải thích và lập luận. Một câu trả lời dài hơn hoặc nhiều thuật ngữ hơn chưa chứng minh cách giảng ở mức cao hơn.

## 4. B1 — Nhớ

Chiến lược trong mã: `foundation`.

**Mục tiêu**

Giúp nhận biết đúng khái niệm, đối tượng và ý nghĩa của thông tin được hỏi.

**Trình tự giảng**

1. Nêu ý chính bằng lời thông thường, giữ tên thuật ngữ cần học.
2. Tách từng khái niệm: đang xét ai/cái gì, đặc điểm nào, đặc điểm đó có nghĩa gì. Giải nghĩa ngay từ mới hoặc chữ viết tắt.
3. Nếu có ví dụ nguồn phù hợp: nói số liệu đại diện cho ai/cái gì, vì sao dùng phép tính đó, rồi đọc kết quả trong đúng nhóm và thời điểm của ví dụ.
4. Chốt một ý giúp nhớ hoặc tránh nhầm.

**Điều cần tránh**

- Không chép định nghĩa và công thức thay cho giải thích.
- Không đưa nhiều thuật ngữ mới trong cùng một câu.
- Không gọi người học là yếu/kém hoặc cắt bỏ phần đáp án vì họ ở B1.

**Tiêu chí tự đối chiếu nội dung**

- Người đọc được hướng dẫn hiểu từng thuật ngữ cần dùng.
- Ví dụ có giải thích dữ kiện và ý nghĩa, không chỉ có phép tính.

**Bố cục đang áp dụng trong demo**

Bố cục thông thường: **Hiểu đơn giản → Giải thích từng ý → Ví dụ từng bước → Điều cần nhớ**.

- `answer`: trả lời trực tiếp, giữ đủ nghĩa các ý nền.
- `explain`: hai ý giải nghĩa ngắn, làm rõ thuật ngữ và đối tượng đang xét.
- `example`: khi nguồn có ví dụ phù hợp, tách thành `given` (dữ kiện), `calculation` (cách tính) và `meaning` (ý nghĩa kết quả). Không tự tạo ví dụ khi nguồn không có.
- `takeaway`: một ý giúp nhớ hoặc tránh nhầm.

## 5. B2 — Hiểu

Chiến lược trong mã: `understanding`.

**Mục tiêu**

Giúp diễn giải ý nghĩa, phân biệt các khái niệm và giải thích lý do được nguồn hỗ trợ.

**Trình tự giảng**

1. Nêu ý trả lời trực tiếp; sau đó diễn giải bản chất bằng lời khác với định nghĩa.
2. Giải thích vì sao hoặc có nghĩa gì; với câu so sánh, nêu điểm khác nhau và ý nghĩa của khác biệt trên cùng một tiêu chí.
3. Dùng một minh họa nguồn ngắn khi giúp hiểu ý đang hỏi; nêu điều minh họa làm sáng tỏ.
4. Chốt quan hệ hoặc ranh giới giữa các khái niệm để tránh nhầm.

**Điều cần tránh**

- Không chỉ đặt hai định nghĩa cạnh nhau hoặc lặp lại đáp án dưới tiêu đề giải thích.
- Không giảng lại mọi dữ kiện như B1.
- Không biến liên quan thành nhân quả.

**Tiêu chí tự đối chiếu nội dung**

- Có ít nhất một ý diễn giải ý nghĩa hoặc lý do khác với câu định nghĩa.
- Nếu so sánh, khác biệt được giải thích chứ không chỉ liệt kê.

**Bố cục đang áp dụng trong demo**

Bố cục thông thường: **Ý chính → Ý nghĩa và lý do → Minh họa từ tài liệu → Điểm cần phân biệt**.

- `answer`: nêu ý chính.
- `explain`: một hoặc hai ý làm rõ ý nghĩa/lý do, không chép lại định nghĩa.
- `example`: nếu có ví dụ nguồn phù hợp, dùng `illustration` (minh họa gọn) và `meaning` (minh họa làm rõ điều gì).
- `takeaway`: một ý chốt điểm cần phân biệt.

## 6. B3 — Vận dụng

Chiến lược trong mã: `application`.

**Mục tiêu**

Giúp sử dụng đúng kiến thức hoặc quy trình trong yêu cầu đang hỏi.

**Trình tự giảng**

1. Trả lời trực tiếp và xác định việc cần làm.
2. Nếu câu hỏi cần áp dụng: nêu dữ kiện/điều kiện, chọn cách làm và giải thích vì sao phù hợp theo nguồn.
3. Trình bày các bước có thứ tự; gắn mỗi bước với dữ kiện hoặc điều kiện tương ứng.
4. Diễn giải kết quả, đơn vị, nhóm/thời điểm và cách kiểm tra hoặc lỗi áp dụng nếu nguồn nêu.

**Điều cần tránh**

- Không chỉ đưa công thức hoặc kết quả cuối.
- Không tự tạo số liệu, ca bệnh, bài tập hoặc quy trình chưa có trong nguồn.
- Không bắt người học giải câu mới để được nhận câu trả lời.

**Tiêu chí tự đối chiếu nội dung**

- Khi cần áp dụng, có cách làm và diễn giải kết quả.
- Điều kiện áp dụng và đơn vị không bị bỏ qua khi ảnh hưởng đến kết quả.

**Bố cục đang áp dụng trong demo**

Khi câu hỏi cần áp dụng hoặc tính toán, bố cục bắt buộc là **Trả lời trực tiếp → Cách thực hiện → Diễn giải kết quả**. Nếu câu hỏi chỉ hỏi khái niệm, dùng **Trả lời trực tiếp → Giải thích ý nghĩa**; không tự tạo bài tập mới.

## 7. B4 — Phân tích

Chiến lược trong mã: `analysis`.

**Mục tiêu**

Giúp phân tách thông tin và giải thích quan hệ giữa các thành phần trong đúng bối cảnh.

**Trình tự giảng**

1. Nêu kết luận trả lời câu hỏi trước khi phân tích.
2. Xác định thành phần hoặc tiêu chí liên quan; khi so sánh phải dùng cùng tiêu chí cho các đối tượng.
3. Giải thích quan hệ hoặc ý nghĩa của khác biệt, gắn từng nhận định với căn cứ.
4. Nêu giả định, điều kiện hoặc giới hạn suy luận khi nguồn có và chúng ảnh hưởng cách hiểu.

**Điều cần tránh**

- Không coi liệt kê nhiều định nghĩa là phân tích.
- Không suy cơ chế hoặc nhân quả khi nguồn chỉ mô tả liên quan.
- Không coi nâng cao đồng nghĩa với viết ngắn hoặc dùng thuật ngữ khó.

**Tiêu chí tự đối chiếu nội dung**

- Câu so sánh có đối chiếu cùng cơ sở; câu hỏi vì sao có quan hệ được giải thích.
- Kết luận không vượt điều kiện và phạm vi bằng chứng.

**Bố cục đang áp dụng trong demo**

Bố cục phụ thuộc câu hỏi: câu so sánh cần **Trả lời trực tiếp → Đối chiếu và ý nghĩa khác biệt**; câu hỏi vì sao/phân tích quan hệ cần **Trả lời trực tiếp → Quan hệ và lập luận**. Câu định nghĩa vẫn được giải nghĩa ngắn, không bắt buộc thêm phân tích không cần thiết.

## 8. B5 — Đánh giá

Chiến lược trong mã: `evaluation`.

**Mục tiêu**

Giúp đưa ra hoặc xem xét một phán đoán dựa trên tiêu chí và bằng chứng rõ ràng.

**Trình tự giảng**

1. Với câu hỏi cần đánh giá/lựa chọn, nêu kết luận có điều kiện và đối tượng/phạm vi đánh giá.
2. Nêu tiêu chí được nguồn hỗ trợ, rồi nối từng tiêu chí với bằng chứng phù hợp.
3. Xem xét ưu điểm, hạn chế, đánh đổi hoặc nhận định đối lập khi nguồn thực sự cung cấp.
4. Giải thích vì sao kết luận phù hợp và trong điều kiện nào cần thay đổi; thiếu tiêu chí hoặc dữ kiện thì nói rõ chưa thể xếp hạng/kết luận.

**Điều cần tránh**

- Không tự tạo tiêu chí, thang điểm, ngưỡng hoặc khuyến cáo.
- Không tuyên bố phương án tốt nhất cho mọi trường hợp.
- Không chỉ đưa phán quyết hoặc dừng ở một danh sách ưu nhược điểm chưa gắn tiêu chí.

**Tiêu chí tự đối chiếu nội dung**

- Khi cần đánh giá, có tiêu chí và phán đoán gắn với bằng chứng.
- Mức khẳng định tương xứng với giới hạn của nguồn.

**Bố cục đang áp dụng trong demo**

Khi câu hỏi yêu cầu đánh giá hoặc lựa chọn, bố cục bắt buộc là **Trả lời trực tiếp → Tiêu chí và căn cứ → Kết luận có điều kiện**. Với câu so sánh hoặc phân tích quan hệ, dùng bố cục phù hợp nhiệm vụ đó. Không tự chuyển mọi câu định nghĩa thành bài đánh giá.

## 9. Bố cục B3–B5 phụ thuộc nhiệm vụ câu hỏi

Các trường bắt buộc sau được lấy từ `teachingContract()` với chính sách mặc định của từng mức:

| Mức | Dạng yêu cầu | Các phần bắt buộc theo thứ tự |
|---|---|---|
| B3 | Áp dụng/tính toán | `answer` — Trả lời trực tiếp → `procedure` — Cách thực hiện → `interpretation` — Diễn giải kết quả |
| B3 | Hỏi khái niệm | `answer` — Trả lời trực tiếp → `explain` — Giải thích ý nghĩa |
| B4 | So sánh | `answer` — Trả lời trực tiếp → `comparison` — Đối chiếu và ý nghĩa khác biệt |
| B4 | Vì sao/phân tích quan hệ | `answer` — Trả lời trực tiếp → `relationship` — Quan hệ và lập luận |
| B4 | Hỏi khái niệm | `answer` — Trả lời trực tiếp → `explain` — Giải thích ý nghĩa |
| B5 | Đánh giá/lựa chọn | `answer` — Trả lời trực tiếp → `criterion` — Tiêu chí và căn cứ → `judgement` — Kết luận có điều kiện |
| B5 | So sánh | `answer` — Trả lời trực tiếp → `comparison` — Đối chiếu và ý nghĩa khác biệt |
| B5 | Vì sao/phân tích quan hệ | `answer` — Trả lời trực tiếp → `relationship` — Quan hệ và lập luận |
| B5 | Hỏi khái niệm | `answer` — Trả lời trực tiếp → `explain` — Giải thích ý nghĩa |

Model trả `sentences` dạng object với các trường bắt buộc; mỗi trường gồm một hoặc hai ý. Server chuyển các trường đó thành section để kiểm tra và hiển thị. Ở chế độ mặc định, mỗi ý được kiểm giới hạn 70 từ; cách trả lời “Ngắn gọn” có giới hạn 45 từ.

`questionTask()` dùng dấu hiệu từ ngữ tiếng Việt để chọn bố cục. Đây chưa phải bộ hiểu đầy đủ ý định câu hỏi; câu nhiều yêu cầu hoặc cách diễn đạt ngoài mẫu có thể được chọn bố cục chưa đúng.

Không yêu cầu model thêm mọi phần có thể có vào mọi câu trả lời. Ví dụ, B5 với câu hỏi định nghĩa dùng phần giải thích khái niệm, không bắt buộc tạo tiêu chí và phán quyết.

## 10. Ràng buộc riêng của B1/B2

- Schema có bốn trường `answer`, `explain`, `example`, `takeaway`. Khi không có ví dụ phù hợp, `example` là mảng rỗng và giao diện không hiển thị mục ví dụ.
- B1 yêu cầu hai ý giải nghĩa; B2 yêu cầu một hoặc hai ý. Phần ghi nhớ có một ý.
- Mỗi ý giải nghĩa/ghi nhớ không quá 45 từ. Schema local còn giới hạn hai loại ý này thành văn xuôi ngắn, tối đa 230 ký tự, không có chữ số hoặc ký hiệu toán học.
- Prompt chung cho phép công thức làm phần bổ trợ; với schema local hiện tại, nên đặt công thức và con số vào đáp án hoặc ví dụ để phần giải nghĩa vẫn là văn xuôi.
- B1 dùng một ví dụ nguồn với ba bước: dữ kiện → cách tính → ý nghĩa. B2 dùng hai phần gọn hơn: minh họa → ý nghĩa.
- Mã nguồn ở phần ví dụ chỉ được chọn từ chính ví dụ nguồn đang dùng. Việc có đúng mã vẫn phải qua kiểm tra ý nghĩa và số liệu.
- Kiểm tra bằng code yêu cầu lời diễn giải, không lặp nguyên văn phần đáp án hoặc nội dung khác. Các ngưỡng này đo đặc điểm cấu trúc, chưa chứng minh người học đã hiểu.

## 11. Chọn mức Bloom và các trường hợp đặc biệt

Trước khi chọn Bloom, demo mặc định nhận diện chủ đề bằng từ khóa/thuật ngữ trong [topic-router.mjs](../../demo/adaptive-chat/topic-router.mjs), phiên bản `keyword-topics-v1`. Ví dụ “độ nhạy”, “độ đặc hiệu” → Sàng lọc; “hiện mắc”, “thuần tập” → Dịch tễ học; “vắc xin”, “lịch tiêm” → Tiêm chủng. Có thêm quy tắc cho Sốt xuất huyết, Ngộ độc, Tăng huyết áp và Đái tháo đường. Bước này không dùng embedding hoặc thêm lượt gọi model.

So khớp cụm từ hoàn chỉnh có chuẩn hóa dấu tiếng Việt và dấu câu; `Se`/`Sp` phân biệt hoa thường. Khi một chủ đề khớp, server ánh xạ về đúng ID trong hồ sơ trước khi lấy mức Bloom, tìm tài liệu và tra cache. Chưa có hồ sơ cho chủ đề đó thì dùng chính sách trung tính. Nếu nhiều chủ đề hoặc nhiều mục hồ sơ cùng khớp, demo yêu cầu chọn; chưa khớp cũng yêu cầu thêm thuật ngữ/chọn thủ công. Không dùng số lần lặp từ khóa để tự quyết định hay gán thiếu dữ liệu thành B1.

Câu nối tiếp rõ như “Giải thích thêm” kế thừa chủ đề của câu hỏi người dùng trước trong ngữ cảnh ngắn. Câu có thuật ngữ chủ đề mới được ưu tiên nhận diện mới và bỏ ngữ cảnh khác chủ đề. Chọn chủ đề thủ công ghi đè tự nhận diện. Đây là phân loại theo từ vựng, chưa hiểu đầy đủ ngữ nghĩa/phủ định; chủ đề ngoài bộ quy tắc cần bổ sung ánh xạ. Nhận diện chủ đề không tự thay đổi hồ sơ năng lực.

| Trường hợp | Cách chọn khung |
|---|---|
| Hỏi đáp: Ưu tiên hồ sơ thấp hơn (mặc định) | Chọn mức Bloom thấp hơn giữa Ôn tập và Test của đúng chủ đề, dùng chính sách của mức đó. Hai mức bằng nhau thì dùng Ôn tập; không lấy trung bình, không sửa hồ sơ. |
| Hỏi đáp: chọn Ôn tập/Test thủ công | Lấy mức của đúng chủ đề trong hồ sơ đang chọn; không tự đổi sang hồ sơ khác. |
| So sánh hai mức Bloom | Áp dụng trực tiếp B1–B5 đã chọn ở Bản A/Bản B cho chủ đề hiện tại; đây là mô phỏng, không sửa kết quả đánh giá. |
| Chưa có mức đủ căn cứ hoặc hồ sơ đã cũ | Dùng cách giải thích trung tính theo tình huống; không suy thiếu dữ liệu thành B1. |
| Yêu cầu “Giải thích từ cơ bản” trong Hỏi đáp | Chọn chiến lược B1 cho cách giảng nhưng giữ nguyên mức Bloom đo được trong hồ sơ. |
| Yêu cầu “Ngắn gọn” trong Hỏi đáp | Gộp câu và giảm giải thích phụ, vẫn giữ ý nền và số liệu; không tự chuyển mức Bloom. |
| Yêu cầu “Chi tiết hơn” trong Hỏi đáp | Thêm giải thích ở đúng chiến lược hiện tại, không tự tạo ví dụ hoặc số liệu. |
| Có bằng chứng mâu thuẫn ở phần nền tảng | Giữ chiều sâu cần thiết, nhắc đúng nền tảng liên quan; không hạ toàn bộ câu trả lời xuống nhập môn. |

Ở chế độ so sánh Bloom trực tiếp, tùy chọn cách giải thích theo hồ sơ được ẩn; mỗi bản dùng chính sách mặc định của mức đã chọn.

Quy tắc ưu tiên thấp hơn được thực thi bằng code trong `profile-selection.mjs`, dùng chung cho server và giao diện. Chỉ so các mức B1–B5 với trạng thái `estimated_demo` đang được demo hỗ trợ, không bị đánh dấu `stale`, `pending` hoặc `needs_reassessment`. Nếu chỉ một hồ sơ có mức dùng được thì dùng hồ sơ đó và nêu chưa đủ căn cứ so sánh; nếu không có mức nào thì giảng trung tính. Không suy dữ liệu bị thiếu thành B1 hoặc gán mức của hồ sơ này sang hồ sơ kia. Trạng thái độ mới vẫn lấy từ snapshot, không tự xác minh theo ngày hiện tại. Tính năng hiện chỉ chọn hồ sơ để giảng, chưa thêm bài luyện hoặc cập nhật mức năng lực.

Nếu chưa có mức Bloom tổng kết nhưng có bằng chứng nền tảng chưa đáp ứng, mã hiện tại có thể chọn hỗ trợ cơ bản: một mức B1/B2 có ít nhất năm nhiệm vụ độc lập, hai lần đo và tỷ lệ đúng dưới 0,8. Đây là quy tắc chọn cách hỗ trợ, không phải tự gán mức Bloom tổng kết B1 cho người học. Hồ sơ được đánh dấu cũ hoặc cần đánh giá lại không đi qua nhánh này.

Khung trung tính có mục tiêu: **Trả lời đúng yêu cầu khi chưa có mức năng lực đủ căn cứ.** Trình tự là nêu đáp án trực tiếp, rồi giải nghĩa thuật ngữ thiết yếu và lý do cần để hiểu đáp án. Không mặc định người học đã thành thạo nội dung khác.

## 12. Prompt hệ thống B1/B2 — nguyên văn

Nguồn: [foundation.vi.txt](../../demo/adaptive-chat/foundation.vi.txt). Đây là lớp chỉ dẫn chung; khi chạy còn được ghép chính sách của mức đã chọn, câu hỏi, nguồn và ràng buộc đầu ra.

```text
Bạn là gia sư tiếng Việt. Giảng theo chính sách được cung cấp, chỉ dùng kiến thức trong bảng nguồn.

Trả JSON có lesson gồm answer, explain, example, takeaway. Với MỖI Ý, chọn evidence trước rồi mới viết text dựa trên chính trích đoạn đã chọn. evidence là danh sách mã reference hỗ trợ đúng ý đó. Không mặc định dùng mã đầu tiên. Chọn đủ các mã khi nối thông tin từ nhiều trích đoạn; không chép quote. Không nhận xét năng lực, không tư vấn ca bệnh hoặc dự đoán điểm thi.

answer: trả lời đủ câu hỏi và giữ mọi ý đã kiểm chứng.
explain: ưu tiên giải nghĩa bằng lời. Chỉ rõ đang xét nhóm nào, đặc điểm gì, thuật ngữ có nghĩa gì. Công thức có nguồn chỉ được bổ trợ sau lời diễn giải, không thay thế lời giải thích. Không tạo ví dụ số mới ở đây. Mỗi ý ngắn, không lặp lại định nghĩa.
example: chỉ diễn giải đúng một ví dụ có sẵn trong nguồn theo các bước được yêu cầu. Không tạo số liệu, đổi nhóm hoặc gán kết quả của khái niệm này sang khái niệm khác.
takeaway: một lời nhắc ngắn bằng lời để phân biệt hoặc tránh nhầm, không thêm số liệu.

Ví dụ về cách diễn đạt (không phải kiến thức nguồn): định nghĩa có dạng “A là tỷ lệ X trong nhóm Y” thì giải nghĩa “Trước hết chỉ xét nhóm Y. Trong nhóm này, ta xem những người có X.” Hãy diễn giải tương tự cho khái niệm thật đang hỏi.
```

## 13. Prompt hệ thống B3–B5 — nguyên văn

Nguồn: [render.vi.txt](../../demo/adaptive-chat/render.vi.txt). B1/B2 khi chọn “Ngắn gọn” cũng dùng lớp chỉ dẫn này cùng chính sách tương ứng.

```text
Bạn là gia sư tiếng Việt, diễn đạt theo chính sách giảng được cung cấp. Chỉ dùng kiến thức trong bảng nguồn và giữ đủ nghĩa của mọi ý đã kiểm chứng.

Xuất JSON có sentences là OBJECT. Mỗi khóa là một phần bắt buộc theo schema, ví dụ answer hoặc comparison. Giá trị của mỗi khóa là mảng một hoặc hai ý. Mỗi ý chọn evidence trước, rồi viết text dựa trên đúng những trích đoạn đã chọn. evidence là mảng object reference chứa mã từ bảng nguồn. Chọn đủ các mã nếu câu nối thông tin từ nhiều trích đoạn. Không mặc định chọn mã đầu tiên. Không trả claims, quote, passage_id hoặc section.

Viết answer để trả lời trực tiếp, đầy đủ các ý gốc. Các phần còn lại làm rõ nhiệm vụ: explain diễn giải ý nghĩa; procedure nêu cách làm và lý do; interpretation đọc kết quả; comparison đối chiếu cùng tiêu chí và giải thích khác biệt; relationship làm rõ quan hệ; criterion nêu tiêu chí và căn cứ; judgement nối kết luận với tiêu chí và điều kiện. Không chỉ gắn nhãn hoặc lặp định nghĩa. Mỗi ý tối đa số từ đã hướng dẫn; tách thành hai ý khi cần.

Không mở rộng sang kiến thức không được hỏi. Không tự tạo số liệu, ví dụ, tiêu chí, giới hạn hoặc lời khuyên. Không gán số liệu của khái niệm này sang khái niệm khác. Chỉ chọn mã nguồn có đúng nội dung và các con số được sử dụng. Không nhận xét năng lực người học, không tư vấn ca bệnh hay dự đoán điểm thi. Chỉ xuất JSON.
```

## 14. Dùng file này để nhờ Gemini đối chiếu

Gửi kèm file này cùng câu hỏi, mức Bloom và nguyên văn hai câu trả lời. Dán thêm các đoạn nguồn RAG để có thể kiểm chứng nội dung và trích dẫn.

```text
Câu hỏi: [câu hỏi nguyên văn]
Chủ đề: [chủ đề]
Mức Bloom bản A: [B1/B2/B3/B4/B5]
Câu trả lời A: [nguyên văn]
Mức Bloom bản B: [B1/B2/B3/B4/B5]
Câu trả lời B: [nguyên văn]
Nguồn RAG và mã trích dẫn: [dán nguồn; ghi rõ nếu không có]
Cách giải thích: [mặc định / ngắn gọn / chi tiết / từ cơ bản]

Hãy đánh giá từng bản theo đúng khung trong file, rồi so sánh:
1. Nội dung có đúng, đủ và được nguồn hỗ trợ không?
2. Có trả lời đủ từng ý người học yêu cầu không?
3. Cách giảng có thực sự phù hợp với mức Bloom và nhiệm vụ câu hỏi không?
4. Thuật ngữ, ví dụ và lập luận có dễ hiểu với đối tượng mục tiêu không?
5. Hai bản khác nhau về cách giảng hay chỉ khác độ dài, tiêu đề và từ ngữ?
Nêu trích đoạn làm căn cứ và đề xuất sửa cụ thể. Không mặc định bản Bloom cao hơn tốt hơn.
Nếu không có nguồn, ghi rõ chưa đủ dữ liệu để xác nhận độ bám nguồn.
```

## 15. Giới hạn khi sử dụng tài liệu

Đây là bản mô tả chính sách và prompt tại thời điểm đối chiếu mã nguồn. Chỉnh file Markdown không tự thay đổi hành vi chatbot; cần sửa các file nguồn tương ứng nếu muốn đổi chính sách chạy thật.

Các bước kiểm trong demo xác nhận trích dẫn, số liệu, bố cục và độ đủ ý theo cơ chế hiện có. Kiểm bằng model vẫn có thể chấp nhận nhầm hoặc loại nhầm. Không dùng nhãn section, cờ `adapted` hoặc kết luận tự chấm của model làm bằng chứng duy nhất rằng câu trả lời đã đúng năng lực người học.

## 16. Cập nhật chatbot backend Python — 16/12/2026

Phần này áp dụng cho [teaching_render.py](../../backend/app/chat/teaching_render.py), [memory_teaching.py](../../backend/app/chat/memory_teaching.py) và [pipeline.py](../../backend/app/chat/pipeline.py). Các file demo JavaScript và giới hạn độ dài riêng của demo không đổi.

**Giữ cách giảng khi Router/truy xuất tạo lại chính sách.** Yêu cầu `mode=don_gian` được áp dụng thành `preference=basic` sau bước chuẩn bị, trước khi diễn đạt; `mode=ngan_gon` chọn `concise`. Ở luồng grounded, lựa chọn này được ghép trước khi đóng gói prompt. Yêu cầu hiện tại ưu tiên hơn sở thích lấy từ Memory. Ví dụ, hồ sơ đo được B4 vẫn lưu B4 nhưng lượt yêu cầu đơn giản dùng khung giải thích B1; không sửa hồ sơ hoặc kết quả đánh giá.

**Tách ví dụ khỏi phần giảng bắt buộc.** `answer`, `explain`, `takeaway` của B1/B2 vẫn phải hợp lệ. `example` có thể là `[]` ngay cả khi nguồn có ví dụ. Nếu ví dụ sai mã nguồn, dùng số ngoài trích đoạn, thiếu bước hoặc không được nguồn hỗ trợ, server bỏ toàn bộ ví dụ và kiểm lại phần thực sự hiển thị. Không bỏ một bước rồi giữ các bước còn lại. Metadata `adapt_omitted_sections=["example"]` và thông báo đi kèm cho biết ví dụ đã bị loại. Nếu câu hỏi yêu cầu ví dụ mà bản còn lại không đáp ứng hoặc không nêu rõ thiếu căn cứ, lượt giảng vẫn phải sửa; không tự coi bỏ ví dụ là đã trả lời đủ.

**Kiểm tra lời giảng và độ đủ câu hỏi.** Trong cùng lượt kiểm nguồn, checker còn nhận câu hỏi, bản giảng và yêu cầu sư phạm để đánh giá liệu từng phần được hỏi đã được giải thích hay chưa. B1 cần giải nghĩa thuật ngữ/nhóm đang xét; B2 cần diễn giải ý nghĩa hoặc lý do; B3–B5 theo đúng nhiệm vụ câu hỏi. Kiểm tra không chỉ xác nhận bản giảng giữ các ý nền. Sau khi loại nội dung, độ đủ ý nền, số liệu và yêu cầu giảng đều được kiểm lại trên bản còn lại.

**Giữ mức khẳng định của nguồn.** Ngoài checker kiểm từng mệnh đề trong một ý, code chặn một số kiểu tăng khẳng định rõ ràng nếu không có trong các trích đoạn đã chọn: “đảm bảo”, “chắc chắn”, “tối ưu”, “quan trọng nhất”, “cao nhất”, “không bỏ qua … nào”. Ví dụ, “ít bỏ sót người bệnh” không đủ để viết “đảm bảo không bỏ qua ca bệnh nào”. Đây là hàng rào từ ngữ bổ sung; không phải bộ hiểu đầy đủ mọi cách diễn đạt hoặc chứng minh được độ đúng chuyên môn.

**Giới hạn còn lại.** Phần giảng bắt buộc không đạt kiểm tra được sửa tối đa một lượt; nếu vẫn lỗi thì trả bản nền đã kiểm nguồn với thông báo chưa áp dụng được cách giảng. Không tự thêm thuật ngữ, nguyên nhân hoặc ví dụ từ kiến thức ngoài nguồn để vượt kiểm tra. Kiểm thử dùng model giả lập xác nhận hành vi của code; cần chạy lại trên model thật để đánh giá chất lượng giảng và tỷ lệ bị loại. Các kết quả Colab ngày 16/12 trước bản sửa vẫn là kết quả lịch sử.

## 17. Cập nhật kiểm chứng backend Python — 17/12/2026

Backend dùng hợp đồng `grounded-teaching-v2`: đóng gói ý nền kèm nguồn gốc, giữ đoạn hỗ trợ đúng chủ đề, kiểm riêng từng phần câu hỏi và sửa bằng bản vá theo ID ý. Lỗi định dạng bộ kiểm chứng được thử lại ở chính bước kiểm chứng; không diễn giải thành việc bản giảng thiếu `answer`. Giữ nguyên ý đã đạt khi sửa ý khác, nhưng vẫn kiểm độ đủ của toàn bản sau sửa. Xem [mô tả triển khai và giới hạn](cai-tien-giang-theo-nang-luc-2026-12-17.md).

Phần này không thay schema hoặc các giới hạn riêng của demo JavaScript ở mục 1–14. Bộ kiểm chứng dùng model vẫn có thể sai; cần đối chiếu nội dung và nguồn của từng bản khi đánh giá chất lượng giảng.

## 18. Kiểm riêng yêu cầu giải nghĩa — 18/12/2026

Backend cập nhật thành `grounded-teaching-v3`. Với dạng rõ ràng “giải thích cả A và B”, hợp đồng thêm `terms` vào `lesson` hoặc `sentences`: một ô riêng cho từng ID yêu cầu. Ví dụ, `terms.q1` giải nghĩa A và `terms.q2` giải nghĩa B. Server yêu cầu đủ đúng các ô, không cho hai ô lặp nguyên lời giải, và gắn tên thuật ngữ với nội dung trước khi kiểm nguồn. Nếu chỉ một ô lỗi, bản vá có thể sửa đúng ô đó mà giữ ô còn lại.

Các ô giải nghĩa bổ sung cho nhiệm vụ câu hỏi; B4 vẫn có phần đối chiếu, B5 vẫn theo đúng nhiệm vụ thay vì bị ép thành đánh giá. Câu không có mẫu yêu cầu giải nghĩa này giữ bố cục trước đó. Việc nhận diện mẫu còn dựa vào câu chữ, chưa phải bộ tách ý định đầy đủ.

Kiểm nguồn và chấm độ đủ/cách giảng chạy trong hai ngữ cảnh model riêng (`kind=source` và `kind=teaching`). Kết quả cách giảng không được ghi đè một ý bị kiểm nguồn loại. Các chú thích nội bộ dạng `(theo r1)` với mã có trong bảng nguồn được bỏ khỏi lời hiển thị trước khi kiểm số; số liệu thật và mã lạ vẫn bị đối chiếu như trước.

Các ràng buộc này làm rõ nhiệm vụ và ngăn một số lỗi cấu trúc. Chúng chưa chứng minh mọi lời giải nghĩa đúng hoặc checker đã ổn định; cần đọc cả nội dung, nguồn và kết quả thử model thực tế.
