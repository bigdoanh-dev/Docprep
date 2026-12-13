# Demo thử chatbot bằng hồ sơ ĐGNL có sẵn

Demo độc lập để thử cách trả lời theo hồ sơ, trước khi tích hợp đầy đủ vào Business API. Dùng Node.js 20.12+ và Ollama; không cần cài dependency runtime, PostgreSQL hoặc Redis.

## Chạy

Từ gốc repo `F:\dl\Docprep`:

```powershell
npm.cmd run demo:chat:local
```

Lệnh trên kiểm tra và khởi động container `docprep-ollama-demo` có sẵn, chờ API Ollama và xác nhận model `qwen2.5:7b`, nạp model (chờ tối đa ba phút) rồi mở server demo. Lần nạp từ ổ đĩa sau khi Docker vừa mở có thể lâu hơn một phút; tách bước này khỏi thời gian trả lời giúp tránh lỗi lượt hỏi đầu tiên. Cần Docker Desktop đang hoạt động. Lệnh không tự tải model hay khởi động các dịch vụ khác của repo. Nếu đã có Ollama chạy sẵn, dùng `npm.cmd run demo:chat` để chỉ chạy giao diện/server.

Mở **http://127.0.0.1:4180**. Nếu cổng bận, đặt `$env:PORT = '4181'` rồi chạy lại.

Mở phần kết nối Ollama trên thanh đầu để nhập server và chọn model đã cài. Mặc định demo là `http://127.0.0.1:11434`, model `qwen2.5:7b`; cấu hình trong `backend/.env` có thể ghi đè khi không có cấu hình riêng của demo. Demo không cài Ollama, tự tải model hoặc dùng câu trả lời giả khi không có model. Mỗi lượt gọi dùng ngữ cảnh 4.096 token, tối đa 2.048 token đầu ra, giữ model nóng hai phút để giảm lần nạp lại. Tốc độ và chất lượng tùy máy/model.

Có thể chép `.env.example` trong thư mục này thành `.env` rồi điền URL/model. Server cũng đọc hai trường `YHDP_OLLAMA_URL` và `YHDP_LLM_MODEL` trong `backend/.env` nếu có. Không đọc hoặc gửi API key. Khởi động lại demo sau khi đổi file; chỉnh trên giao diện có hiệu lực với lần hỏi tiếp theo.

## Cách thử

1. Chọn một trong sáu hồ sơ mô phỏng có sẵn, hoặc nạp file trong `demo/adaptive-chat/mock-profiles/`. Không cần chạy ĐGNL hay kết nối DB. Bạn vẫn có thể nạp `F:\demo_dgnl\output\profiles.json`.
2. Giữ “Tự nhận diện bằng từ khóa”, hoặc chọn chủ đề thủ công. Sau khi nhận diện, mặc định “Ưu tiên hồ sơ thấp hơn” dùng mức Bloom thấp hơn giữa Ôn tập và Test của đúng chủ đề; vẫn có thể chọn riêng Ôn tập/Test. Hai hồ sơ không bị gộp hoặc thay đổi.
3. Kiểm tra kết nối Ollama và model đã cài.
4. Hỏi, ví dụ: “Độ nhạy và độ đặc hiệu khác nhau thế nào?”. Demo nhận diện Sàng lọc và hiển thị các thuật ngữ khớp. Với hồ sơ mẫu Ôn B4/Test B2, cách giảng dùng Test B2.
5. Mở “Vì sao chọn cách giảng này?” và các nguồn để xem căn cứ.
6. Chọn “So sánh hai cách giảng”, chọn trực tiếp B1 — Nhớ, B2 — Hiểu, B3 — Vận dụng, B4 — Phân tích hoặc B5 — Đánh giá ở hai ô Mức Bloom · Bản A/Bản B. Mặc định là B1/B4. Hai mức được áp dụng trực tiếp cho chủ đề đang chọn, không lấy mức Ôn/Test từ hồ sơ hoặc thay đổi hồ sơ đã nạp. Chế độ này ẩn lựa chọn cách giải thích theo hồ sơ để tránh ghi đè mức Bloom. Một lần tạo câu trả lời nền dùng chung giúp so cách giảng thay vì thay cả nguồn.
7. Tải hồ sơ hoặc kết quả nếu muốn giữ lần thử. Nạp file/đổi phạm vi sẽ bắt đầu hội thoại mới.

## Nhận diện chủ đề bằng từ khóa và thuật ngữ

Quy tắc nằm ở [topic-router.mjs](topic-router.mjs), phiên bản `keyword-topics-v1`. Server nhận diện trước khi lấy hồ sơ, tìm nguồn và tra cache. Không gọi model để phân loại, không dùng embedding hoặc vector database. `topicId: "auto"` (hoặc bỏ trường này) bật tự nhận diện; ID cụ thể là lựa chọn thủ công và được ưu tiên.

| Chủ đề | Ví dụ thuật ngữ nhận diện |
|---|---|
| Sàng lọc | độ nhạy, độ đặc hiệu, âm/dương tính giả, PPV, NPV, Se, Sp |
| Dịch tễ học | hiện mắc, mới mắc, cắt ngang, thuần tập, bệnh chứng |
| Tiêm chủng | vắc xin, lịch tiêm, tiêm chủng, mũi sơ sinh |
| Sốt xuất huyết | sốt xuất huyết, dengue |
| Ngộ độc | ngộ độc, chất độc, độc chất |
| Tăng huyết áp | tăng huyết áp, cao huyết áp, hypertension |
| Đái tháo đường | đái tháo đường, tiểu đường, HbA1c |

So khớp theo cụm từ hoàn chỉnh, bỏ dấu tiếng Việt, chuẩn hóa dấu câu và dấu gạch nối. Riêng `Se`/`Sp` phân biệt hoa thường để không nhận nhầm “sẽ” hay “se”. Không dùng từ chung như “test”, “tỷ lệ”, “dương tính” để quyết định chủ đề. Đây là quy tắc từ vựng, chưa hiểu đầy đủ ngữ nghĩa, phủ định hoặc ý định của câu hỏi.

Một chủ đề khớp được ánh xạ về ID thật trong hồ sơ đã nạp. Nếu nhiều chủ đề cùng khớp, hoặc một chủ đề có nhiều ID trong hồ sơ, demo hỏi người dùng chọn thay vì tự lấy chủ đề có nhiều từ khóa hơn. Câu “Tỷ lệ hiện mắc ảnh hưởng giá trị dự đoán dương thế nào?” khớp cả Dịch tễ và Sàng lọc nên cần chọn phạm vi. Không khớp thì đề nghị thêm thuật ngữ/chọn thủ công. Hai trường hợp này chưa gọi model và chưa tạo bản nền.

Câu nối tiếp rõ như “Giải thích thêm”, “Tại sao?” dùng chủ đề của câu hỏi người dùng trước đó trong ngữ cảnh được gửi kèm; không suy chủ đề từ câu trả lời của chatbot. Thuật ngữ chủ đề mới luôn được xét trước quy tắc nối tiếp: “Còn lịch tiêm thì sao?” sẽ chuyển sang Tiêm chủng và bỏ ngữ cảnh chủ đề cũ. Ngữ cảnh chỉ giữ ngắn, không thay thế nguồn tài liệu. Nếu không đủ ngữ cảnh để tìm đoạn nguồn, demo vẫn báo thiếu căn cứ.

Chủ đề có nguồn nhưng chưa có mức Bloom trong hồ sơ dùng cách giảng trung tính; không mượn mức của chủ đề khác. Chủ đề nhập vào chưa có ánh xạ nguồn vẫn chọn thủ công được và nhận thông báo thiếu nguồn. Các chủ đề mới cần được bổ sung thuật ngữ và ánh xạ kho tài liệu trước khi tự nhận diện. Nhận diện chủ đề không cập nhật điểm hay hồ sơ năng lực.

API phát sự kiện `topic` trước `base`/`answer`. Kết quả có `topicId`, `topicLabel`, `topicRouting` (phương thức, thuật ngữ khớp). Khi cần chọn lại, trả `state: "needs_clarification"`, `answers: []`, các lựa chọn trong `topicRouting.candidates` và `totalModelCalls: 0`. So sánh hai Bloom vẫn nhận diện cùng một chủ đề; hồ sơ nhập chỉ giúp ánh xạ ID, không ghi đè B1–B5 đã chọn. Cache dùng chủ đề đã giải quyết và ngữ cảnh thực sự được sử dụng.

## Dùng mockdata trước

Mock chỉ thay **hồ sơ năng lực đầu vào**. Nội dung trả lời vẫn do Ollama sinh từ nguồn; nếu Ollama chưa chạy, bạn vẫn xem được hồ sơ nhưng chưa thử được câu trả lời thật.

| File trong `mock-profiles/` | Ôn tập | Test | Mục đích thử |
|---|---|---|---|
| `foundation.json` | B1 | B1 | Giải thích nền tảng, thuật ngữ và từng bước. |
| `application.json` | B3 | B3 | Hướng dẫn vận dụng và điều kiện áp dụng. |
| `advanced.json` | B4 | B2 | Chế độ ưu tiên thấp hơn chọn Test B2; chọn Ôn tập thủ công để đối chiếu B4. |
| `conflict.json` | B5, mâu thuẫn B1 | B2 | Giữ chiều sâu và nối lại nền tảng liên quan. |
| `mixed.json` | Sàng lọc B4, Dịch tễ B1, Tiêm chủng B3 | B2, B1, chưa đủ căn cứ | Đổi chủ đề, kiểm tra không dùng chung một mức cho mọi chủ đề. |
| `insufficient.json` | Chưa đủ căn cứ | Chưa đủ căn cứ | Không gán thiếu bằng chứng thành B1. |

Các mức và số mẫu trong file được đặt sẵn để tạo tình huống kiểm thử; không phải kết quả tính từ bài làm. Mỗi file chứa đủ hai hồ sơ và cờ `mockData.synthetic: true`. Khi chỉnh kịch bản trong `profiles.mjs`, chạy `node demo/adaptive-chat/export-mock-profiles.mjs` từ gốc repo để xuất lại JSON.

Lần thử đầu: chọn Sàng lọc, hồ sơ Ôn tập, cách giải thích “Theo hồ sơ”; dùng chế độ so sánh B1 với B4 và hỏi cùng một câu. Sau đó thử B3 và hồ sơ chưa đủ bằng chứng. Bộ so sánh dùng chung nội dung nền và nguồn để quan sát cách giảng.

Để thử Qwen3.5 9B Q4_K_M, đặt `DEMO_OLLAMA_MODEL=qwen3.5:9b-q4_K_M` trong `demo/adaptive-chat/.env` sau khi tải model vào Ollama. Lệnh `npm.cmd run demo:chat:local` đọc cấu hình này và nạp model trước khi mở server; biến môi trường đang có vẫn được ưu tiên. Bản tải được Ollama niêm yết khoảng 6,6 GB, không phải cam kết chỉ dùng 6 GB VRAM khi chạy. Việc đổi model chat giữ nguyên quy tắc chọn hồ sơ, khung giảng và kiểm tra nguồn; cần kiểm thử câu trả lời với model mới.

Khi model chạy một phần trên CPU và cần sửa cách giảng, có thể đặt `DEMO_MODEL_TIMEOUT_MS`, `DEMO_BASE_TIMEOUT_MS`, `DEMO_VARIANT_TIMEOUT_MS` trong `.env` hoặc biến môi trường. Mặc định lần lượt là 90000/90000/120000 ms; mỗi giá trị cấu hình phải từ 1000 đến 600000 ms. Lượt thử Qwen3.5 9B trên RTX 3050 6 GB dùng 180000/180000/300000 ms vì đã quan sát việc sửa bản giảng vượt giới hạn hai phút. Đây là giới hạn chờ, không phải cam kết tốc độ; hết hạn vẫn chỉ hiển thị bản nền đã kiểm tra. Khởi động lại server để áp dụng các giới hạn mới.

Adapter đặt rõ `temperature: 0`, `presence_penalty: 0`, `frequency_penalty: 0`, `repeat_penalty: 1` cho luồng JSON. Các mã bằng chứng hoặc nhãn yes/no cần được lặp độc lập giữa nhiều ý, nên không kế thừa tham số phạt lặp mặc định của từng model (Qwen3.5 Q4_K_M hiện khai báo presence penalty 1.5). Cấu hình sinh này cũng nằm trong khóa cache bản nền.

### Ưu tiên hồ sơ thấp hơn

Trong Hỏi đáp, mặc định `profileKind: "lower"` chọn hồ sơ có mức Bloom thấp hơn của **đúng chủ đề** để quyết định cách giảng. Ví dụ Ôn B4/Test B2 dùng Test B2; Ôn B1/Test B3 dùng Ôn B1. Nếu hai mức bằng nhau, dùng Ôn tập. Đây là quy tắc chọn cách hỗ trợ, không chứng minh nguyên nhân chênh lệch hoặc hiệu quả nâng năng lực.

Chỉ so các mức B1–B5 có trạng thái `estimated_demo` đang được demo hỗ trợ và không có `currentValidity` là `stale`, `pending` hoặc `needs_reassessment`. Nếu chỉ một hồ sơ có mức dùng được, dùng hồ sơ đó và nói rõ chưa đủ căn cứ so sánh. Nếu cả hai không có mức dùng được, dùng cách giảng trung tính; không biến thiếu dữ liệu thành B1. Độ mới vẫn do snapshot khai báo, không tự xác minh theo ngày hiện tại.

Giao diện đánh dấu hồ sơ được dùng và hiển thị lý do; bảng bằng chứng cũng theo hồ sơ đó. Quy tắc dùng chung ở `profile-selection.mjs`, được `teachingPolicy()` gọi trên server, không giao quyền chọn hồ sơ cho model. Kết quả có `policy.profileKind` là hồ sơ thực sự dùng và `policy.profileSelection` ghi lựa chọn cùng hai mức đủ điều kiện. Có thể chọn `learning` hoặc `mock_exam` thủ công; tùy chọn giải thích cơ bản/ngắn gọn/chi tiết vẫn áp dụng như trước. Chế độ so sánh Bloom trực tiếp vẫn dùng B1–B5 đã chọn, không bị quy tắc thấp hơn ghi đè.

Tính năng chỉ đổi hồ sơ dùng để giảng, chưa thêm mục tiêu nâng mức, bài luyện, chấm lại hoặc cập nhật hồ sơ. Đổi hồ sơ không làm mất cache bản nền nếu câu hỏi, ngữ cảnh, nguồn và cấu hình tạo nền giữ nguyên.

### Dùng lại câu trả lời nền đã kiểm tra

Server lưu tối đa **32 bản nền trong RAM**, mỗi bản có hiệu lực **15 phút kể từ lúc tạo**. Cùng câu hỏi, chủ đề, ngữ cảnh, nguồn, prompt và cấu hình model thì dùng lại toàn bộ bản nền, các ý đã kiểm tra và trích dẫn. Chỉ đổi Bloom, hồ sơ Ôn/Test hoặc cách giải thích không làm mất cache; phần diễn đạt theo Bloom vẫn được tạo và kiểm tra lại.

Khóa SHA-256 bao gồm câu hỏi đã trim, chủ đề/nhãn chủ đề, lịch sử hội thoại theo thứ tự, toàn bộ nội dung/metadata corpus, các prompt đang dùng, URL Ollama, tên model và tham số sinh. Server đọc lại file nguồn và prompt trước mỗi lượt, nên sửa chúng sẽ dùng khóa mới. Không gộp các câu gần nghĩa. Khi hội thoại có thêm lượt hỏi/đáp, ngữ cảnh khác nên tạo bản nền mới; chế độ so sánh gửi lịch sử rỗng để thử lại cùng câu với Bloom khác.

Chỉ bản nền có trạng thái `answered`, có ý vượt qua kiểm tra nguồn mới được lưu. Lỗi, thiếu nguồn, từ chối hoặc hủy trong khi tạo/kiểm tra nền không được lưu. Cache không lưu câu trả lời đã diễn đạt theo Bloom, không ghi hồ sơ/lịch sử ra đĩa, và bị xóa khi khởi động lại server. Nếu thay trọng số model dưới cùng tên/tag, hãy khởi động lại server để xóa cache; khóa không tra digest trọng số từ Ollama. Sửa code cũng cần khởi động lại như thông thường.

Khi trúng cache, giao diện hiện **“Đã dùng lại bản nền”**. JSON tải về có `baseCache.enabled`, `baseCache.hit` và `baseCache.ageMs` (khi trúng). `totalModelCalls`/`totalModelMs` chỉ đếm công việc thực sự ở lượt hiện tại. Nhờ bỏ bước tạo và kiểm nền, lượt thử trước có thể tiết kiệm khoảng 28 giây; thời gian thực tế tùy model và máy. Mã cache ở `base-cache.mjs`; tùy chọn `createDemoServer({ baseCache: false })` tắt cache cho đo đối chứng.

### Chính sách giảng B1–B5

Xem bản tổng hợp [Khung giảng dạy chatbot theo Bloom B1–B5](../../docs/phase1/khung-giang-day-chatbot-bloom.md), gồm chính sách từng mức, bố cục theo câu hỏi và nguyên văn hai prompt hệ thống để đối chiếu với Gemini.

Bản `imported-profile-teaching-v5` chọn `strategy` riêng cho từng mức. Trong `profiles.mjs`, `TEACHING_STANDARDS` mô tả mục tiêu (`goal`), trình tự giảng (`sequence`), điều cần tránh (`avoid`) và tiêu chí tự đối chiếu (`success`). `teachingPolicy()` tạo chỉ dẫn từ cùng cấu trúc này để tránh hai bản chính sách khác nhau. `depth` vẫn giữ các nhóm cũ để tương thích. Mức hồ sơ đổi cách giải thích, không tự đổi mục tiêu câu hỏi hoặc bắt người học làm nhiệm vụ ở Bloom cao hơn.

Căn cứ khái niệm là Bloom sửa đổi: [Iowa State CELT](https://celt.iastate.edu/prepare-and-teach/design-your-course/blooms-taxonomy/) mô tả phân loại quá trình nhận thức; [UC Davis](https://assessment.ucdavis.edu/defining-expectations-student-learning) phân biệt hiểu ý nghĩa, vận dụng, phân tích quan hệ và đánh giá theo tiêu chí. Các quy tắc giảng/kiểm đầu ra trong demo là thiết kế của dự án, chưa phải một rubric sư phạm được kiểm định. Không suy Bloom thành trí thông minh, khả năng đọc hoặc sự thành thạo mọi kiến thức nền.

| Mức | Trọng tâm giảng | Cách triển khai |
|---|---|---|
| B1 — Nhớ | Hiểu từng khái niệm và dữ kiện | Giải nghĩa thuật ngữ, chia ví dụ nguồn thành dữ kiện → cách tính → ý nghĩa. |
| B2 — Hiểu | Ý nghĩa, lý do và điểm phân biệt | Nêu ý chính → giải thích ý nghĩa/lý do từ nguồn → minh họa gọn và diễn giải → điểm cần nhớ. Không giảng lại mọi dữ kiện như B1. |
| B3 — Vận dụng | Thực hiện đúng và biết điều kiện áp dụng | Khi câu hỏi cần áp dụng: dữ kiện/điều kiện → bước làm và lý do → kết quả/cách diễn giải → lỗi dễ nhầm có trong nguồn. |
| B4 — Phân tích | Quan hệ, tiêu chí so sánh và giới hạn suy luận | Kết luận trực tiếp → phân tách theo cùng tiêu chí → giải thích khác biệt/quan hệ → giả định, giới hạn nguồn cho phép nêu. |
| B5 — Đánh giá | Kết luận có điều kiện dựa trên bằng chứng | Khi câu hỏi cần đánh giá: kết luận → tiêu chí và bằng chứng → ưu nhược điểm/đánh đổi → phạm vi kết luận; thiếu căn cứ thì không xếp hạng. |

B1 có bố cục “Hiểu đơn giản → Giải thích từng ý → Ví dụ từng bước → Điều cần nhớ”. B2 dùng “Ý chính → Ý nghĩa và lý do → Minh họa từ tài liệu → Điểm cần phân biệt”. Khi nguồn có ví dụ, B2 dùng hai phần minh họa/ý nghĩa, B1 vẫn tách ba bước. Yêu cầu “Ngắn gọn” bỏ bố cục dài; “Giải thích từ cơ bản” chủ động chọn cách B1 cho lượt đó nhưng giữ nguyên mức Bloom đã nhập. “Chi tiết” tăng giải thích ở đúng chiến lược hiện tại.

Ollama nhận JSON schema tương ứng cho B1/B2 và schema theo câu hỏi/chiến lược cho B3–B5. Với B3–B5, `sentences` là object có các trường bắt buộc như `answer`, `comparison` hoặc `criterion`/`judgement`; server chuyển về danh sách section để kiểm tra và hiển thị. Mọi ý ở mọi mức dùng mã trích đoạn do server cấp; model không phải tự đánh số `claims` hoặc chép lại quote. Từng ý được kiểm với đúng các trích đoạn đã chọn, gồm cả con số, thay vì dùng cả đoạn nguồn rộng hơn để chứng minh. Kiểm con số nhận cả ký tự số Unicode, tránh bỏ lọt số liệu viết bằng chữ số khác. B1/B2 phải diễn giải bằng lời; công thức có nguồn có thể bổ trợ trong đáp án/ví dụ, không thay lời giải thích. Hai trường giải nghĩa/ghi nhớ dùng văn xuôi ngắn; regex của schema tự giới hạn 230 ký tự để tránh model sinh kéo dài khi Ollama không kết hợp `pattern` với `maxLength`. Code vẫn kiểm độ ngắn và lượng lời diễn giải sau khi sinh. Prompt tạo câu trả lời nền nằm tại `answer.vi.txt`, yêu cầu trả lời đủ từng ý của câu hỏi và tránh mở rộng sang chỉ số không được hỏi.

Kiểm ngược giữ đủ ý gốc ở luồng B3–B5 được gộp cùng lượt kiểm diễn đạt. Nếu có ý bị loại sau kiểm nguồn, phải kiểm ngược lại trên phần thật sự được hiển thị; ý bị loại không được dùng làm bằng chứng giữ đủ ý. Lượt kiểm dùng schema với khóa bắt buộc cho từng Claim, tránh bỏ sót kết luận ở cuối danh sách. Schema diễn đạt yêu cầu chọn bằng chứng trước nội dung; phần ví dụ B1/B2 chỉ chọn mã thuộc ví dụ nguồn đang dùng. Hệ thống kiểm bố cục trước và sau khi loại nội dung không qua kiểm tra nguồn. Thiếu phần bắt buộc được sửa tối đa một lần; vẫn chưa đạt thì hiển thị bản nền kèm lý do, không đánh dấu đã áp dụng cách giảng thành công. Phản hồi sửa B1 không chép lại ví dụ số liệu sai để tránh làm model lặp lại chính lỗi đó; yêu cầu sửa nằm cuối đầu vào để không bị khối nguồn dài lấn át.

Một kết luận `partial` được kiểm lại riêng tối đa một lần; chỉ giữ ý nếu lượt kiểm riêng trả `yes`. Không tự coi `partial` là đã có căn cứ, không kiểm lại kết luận `no`, và không thay đổi các chốt kiểm trích dẫn/con số. Bước này có thể thêm lượt gọi model nhưng vẫn nằm trong giới hạn thời gian chung. Khi tạo bản nền, ví dụ số liệu giả định chỉ thuộc nội dung bắt buộc nếu người học yêu cầu ví dụ hoặc tính toán; phần giảng B1 vẫn có thể dùng ví dụ nguồn để minh họa.

| Trường hợp | Phần bắt buộc ngoài đáp án trực tiếp |
|---|---|
| B1/B2 giải thích ngắn gọn; B3–B5 hỏi khái niệm | `explain`: diễn giải ý nghĩa, không chép lại đáp án |
| B3 với câu yêu cầu áp dụng/tính toán | `procedure`: cách làm và lý do; `interpretation`: diễn giải kết quả |
| B4/B5 với câu so sánh | `comparison`: đối chiếu cùng cơ sở và ý nghĩa khác biệt |
| B4/B5 với câu hỏi vì sao/phân tích quan hệ | `relationship`: quan hệ và lập luận được nguồn hỗ trợ |
| B5 với câu yêu cầu đánh giá/lựa chọn | `criterion`: tiêu chí và căn cứ; `judgement`: kết luận gắn điều kiện |

`questionTask()` chỉ dùng dấu hiệu từ ngữ tiếng Việt để chọn bố cục; đây không phải bộ nhận diện chủ đề, chấm Bloom hay phân loại ý định đầy đủ. Câu nhiều yêu cầu hoặc cách diễn đạt ngoài mẫu vẫn cần được xem xét khi nghiệm thu. Không có nguồn cho phần bắt buộc thì giữ bản nền thay vì tự tạo lập luận để lấp phần đó.

`checkTeachingContract()` kiểm section, độ dài và lặp nguyên văn. Nhãn `pedagogy.kind = structure-only` mô tả đúng giới hạn: code chưa chứng minh một câu gắn `criterion` thực sự là tiêu chí hợp lý, hoặc người học đã hiểu. Kiểm ý nghĩa bằng model vẫn có thể sai. Vì vậy chưa thể cam kết mọi câu trả lời đúng năng lực chỉ từ prompt, schema và test phần mềm.

Khi nghiệm thu với model thật, người đánh giá cần đọc từng câu theo năm tiêu chí: đúng và đủ nguồn; giữ đủ ý hỏi/ý gốc; lập luận thực sự tương ứng với chiến lược; thuật ngữ/ví dụ dễ hiểu và đúng đối tượng/đơn vị/thời điểm; kết luận đúng phạm vi bằng chứng. Lỗi sự thật hoặc thiếu căn cứ phải loại, dù bố cục đẹp. So sánh cùng câu hỏi/nguồn giữa các hồ sơ và có người am hiểu nội dung kiểm tra; không dùng chính nhãn section hoặc tự chấm của model làm bằng chứng duy nhất. Chưa thực hiện vòng nghiệm thu này trong lần sửa chính sách.

Với model đã tìm thấy trên máy này, chọn `qwen2.5:7b` trong phần kết nối. Có thể đặt ngay khi chạy:

```powershell
$env:DEMO_OLLAMA_MODEL = 'qwen2.5:7b'
npm.cmd run demo:chat
```

## JSON nhận được

Ba dạng được hỗ trợ:

- File `profiles.json` gồm `learningProfile` và/hoặc `mockExamProfile`.
- Kết quả đánh giá đầy đủ có khối `profiles` chứa hai hồ sơ.
- Một hồ sơ riêng có `profileKind: learning` hoặc `mock_exam` và `topics`.

Mỗi chủ đề dùng `topicId`, `topicLabel`, `bloomEstimate` và chi tiết `bloomEvidence.levels`. Cần nạp **kết quả đầu ra**, không phải JSON câu hỏi/bài làm đầu vào. Thiếu hồ sơ hoặc chủ đề giữ chưa biết; chọn thủ công không tự lấy hồ sơ khác thay vào. Riêng chế độ ưu tiên thấp hơn có thể dùng hồ sơ duy nhất có mức dùng được nhưng không gán mức đó sang hồ sơ bị thiếu. B6 không được tự quy đổi sang B1–B5.

Hồ sơ được mô phỏng tại `asOf` đã khai báo. Demo dùng trạng thái `currentValidity` do snapshot cung cấp, không tự xác minh độ mới tại ngày hiện tại hoặc nguồn gốc các kết luận. Các hồ sơ mẫu là dữ liệu tổng hợp được ghi rõ “mô phỏng”, không phải kết quả người học thực. Tên/mã người học trong JSON hồ sơ không được đưa vào prompt; chỉ các chỉ dẫn cách giảng được gửi cho model.

## Luồng thực hiện và giới hạn

```text
Hồ sơ có sẵn → chọn Ôn/Test + chủ đề → quy tắc cách giảng
Câu hỏi → tìm đoạn seed → model tạo ý + trích dẫn → kiểm code + model
        → viết lại theo cách giảng → kiểm đủ ý/con số/ý nghĩa → hiển thị
```

- Dùng trực tiếp 42 đoạn từ 6 tài liệu ở `backend/seed/content/documents.yaml`, prompt answer của repo và prompt tiếng Việt trong demo để kiểm nguồn và diễn đạt cho model local. Nguồn này là demo/trích lược, chưa thẩm định chuyên môn.
- Retrieval là từ khóa có trọng số, theo phạm vi chủ đề, **chưa dùng pgvector/embedding hoặc toàn bộ kho release**. Giữ tối đa bốn đoạn, bỏ đoạn có điểm thấp hơn 75% điểm cao nhất để hạn chế khái niệm lân cận làm nhiễu. Đây là ngưỡng thử nghiệm; câu hỏi phức tạp có thể cần viết lại để lấy đủ ngữ cảnh. Các chủ đề có ánh xạ demo: Sàng lọc, Dịch tễ học, Tiêm chủng, Dengue, Ngộ độc, Tăng huyết áp, Đái tháo đường. Chủ đề không có nguồn, như Sức khỏe môi trường trong một số hồ sơ, được báo thiếu ánh xạ.
- Kết quả hồ sơ không được tính lại hoặc cập nhật bởi chat. Không thay cơ chế Bloom trong ứng dụng chính.
- Có kiểm trích dẫn, con số và đối chiếu ý nghĩa bằng chính model đang chọn. Đây là các lớp kiểm tra thử nghiệm, không bảo đảm phát hiện mọi sai sót hoặc chứng minh hiệu quả học tập.
- Tầng viết lại lỗi thì hiện lại bản nền đã qua kiểm tra và lý do. Model/kiểm tra nguồn lỗi trước đó là lỗi kỹ thuật; không giả thành câu trả lời thành công.
- Câu trả lời nền hiện ngay sau khi kiểm tra nguồn, trước khi viết lại. Khi so sánh, từng bản được gửi và hiển thị ngay khi xong; không chờ cả hai bản. Mỗi lần gọi Ollama chờ tối đa 90 giây; tạo và kiểm tra bản nền cũng có tổng giới hạn 90 giây. Phần điều chỉnh của mỗi bản có tổng giới hạn 2 phút kể cả sửa lại/kiểm tra. Quá hạn phần điều chỉnh thì hủy request đó và giữ bản nền, ghi rõ chưa áp dụng cách giảng.
- Tầng viết lại chỉ nhận các đoạn đã hỗ trợ ý trả lời gốc, tránh thêm khái niệm từ kết quả tìm kiếm khác. Với cách giảng cơ bản, hệ thống chỉ ra ví dụ nguyên văn trong các đoạn này nếu có; model vẫn phải trích nguồn và vượt kiểm tra cho câu bổ sung.
- B1/B2 (trừ lựa chọn ngắn gọn) có bố cục riêng như bảng chính sách phía trên; ví dụ chỉ xuất hiện khi có nguồn phù hợp. JSON schema yêu cầu từng ý có bằng chứng; hệ thống kiểm bố cục sau khi loại ý thiếu căn cứ và kiểm giữ đủ ý gốc. Lượt viết lại không đạt được sửa tối đa một lần, rồi báo rõ chưa áp dụng cách giảng nếu vẫn lỗi. Kiểm bố cục không chứng minh người học đã hiểu bài.
- Ở mọi mức, model chọn mã trích đoạn ngắn do server cấp thay vì sinh lại các đoạn trích dài. Server đổi mã thành trích dẫn nguyên văn trước khi kiểm tra con số và ý nghĩa. Mã không tồn tại bị loại; các kiểm tra nguồn và giữ đủ ý gốc vẫn được áp dụng. Dạng `claims`/quote cũ còn adapter cho test/provider cũ, nhưng mã claims không được coi là bằng chứng giữ đủ nội dung.
- Giữ ngữ cảnh gần nhất trong cùng phạm vi cho câu hỏi nối tiếp; không có bộ nhớ người học dài hạn. “Giải thích từ cơ bản” có ưu tiên trong lượt hiện tại.
- Đọc file và giữ hội thoại trong phiên trình duyệt/bộ nhớ server; không ghi hồ sơ vào DB hoặc log. Tải kết quả là thao tác chủ động. Chỉ bind server trên `127.0.0.1`; không triển khai công khai như một dịch vụ có đăng nhập.
- Ollama có thể ở máy khác nếu bạn nhập địa chỉ server đó. Dữ liệu nguồn, câu hỏi, ngữ cảnh gần nhất và chỉ dẫn giảng sẽ được gửi tới server đã chọn.
- Dừng chờ sẽ ngắt request local; không khẳng định Ollama đã dừng mọi tính toán từ xa. Demo xử lý một câu hỏi tại một thời điểm.

## Kiểm thử

Kiểm tra riêng chính sách bằng model giả trong bộ nhớ, **không mở server demo, trình duyệt hay Ollama**:

```powershell
node --test demo/adaptive-chat/tests/policy.test.mjs
```

Toàn bộ test demo (có test mở HTTP server giả cục bộ):

```powershell
npm.cmd run test:demo-chat
```

Các test dùng model kiểm soát trong test để xác nhận nhập hồ sơ, tách Ôn/Test/chủ đề, ưu tiên cách giảng, dùng chung đáp án nền khi so sánh, giữ nguồn và fallback. Adapter Ollama có test HTTP với server giả cục bộ. Chúng không thay lần nghiệm thu với model thật.

Kiểm thử riêng với Ollama **thật** đang chạy (có sử dụng GPU/RAM và có thể mất vài phút):

```powershell
node demo/adaptive-chat/tests/local-model-smoke.mjs
```

Script gọi HTTP demo với cùng câu hỏi cho B1/B4, yêu cầu cả hai bản vượt kiểm tra và có cách diễn đạt khác nhau; kết quả lưu ở `.local/adaptive-chat-qa/local-model-result.json`. Đây là kiểm tra hoạt động thực tế, chưa phải đánh giá chuyên môn hoặc bằng chứng hiệu quả học tập.

Kiểm tra riêng lỗi chờ trắng với Ollama thật: `node demo/adaptive-chat/tests/local-delivery-smoke.mjs`. Script đo lúc nhận bản nền và từng bản, yêu cầu tất cả có nội dung và trích dẫn, chấp nhận fallback được ghi rõ khi viết lại không đạt. Báo cáo `.local/adaptive-chat-qa/local-delivery-result.json` không thay kiểm tra chất lượng cách giảng phía trên.

Có thể kiểm giao diện bằng Chrome/Edge đã cài trên Windows, không cần tải Playwright:

```powershell
node demo/adaptive-chat/tests/browser-smoke.mjs
```

Script tự mở server kiểm thử và trình duyệt headless, dùng model giả trong test; kiểm nạp file thật tại `F:\demo_dgnl\output\profiles.json`, so sánh hai policy, tách chủ đề và kích thước điện thoại. Đặt `DEMO_PROFILE_FILE` nếu file xuất nằm ở nơi khác, `DEMO_CHROME_PATH` nếu trình duyệt ở đường dẫn khác. Báo cáo và ảnh nằm trong `.local/adaptive-chat-qa/` (không commit). Kết thúc script sẽ đóng server/trình duyệt test; không ảnh hưởng server demo ở cổng 4180.
