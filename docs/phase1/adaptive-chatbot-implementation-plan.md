# Kế hoạch xây dựng chatbot trả lời theo năng lực người học

Ngày lập: **08/12/2026**. Trạng thái: **kế hoạch đề xuất để triển khai**, chưa phải tính năng đã hoàn thành.

**Cập nhật 12/12/2026:** đã tích hợp phần chọn khung giảng B1–B5 theo snapshot vào chatbot Python/React gốc: Business lưu hai hồ sơ nhập, Chat nhận diện chủ đề bằng từ khóa, ưu tiên hồ sơ có mức dùng được thấp hơn và kiểm tra bản giảng sau đáp án nền. Có giao diện nạp JSON ở dev/test, lưu quyết định cùng lịch sử và hỗ trợ cả worker Phase 1. Đây là tích hợp cách giảng từ hồ sơ có sẵn; các mục tính lại ĐGNL, kiểm định đo lường và phát hành snapshot tự động bên dưới vẫn là kế hoạch. Không tính Bloom mới từ chat hoặc tự chuyển dữ liệu trả lời cũ thành hai hồ sơ.

### Sử dụng phần tích hợp hiện có

1. Áp dụng migration `0022` bằng `python -m app.cli migrate` trong `backend/`, sau đó áp dụng lại `deploy/grants.sql` bằng tài khoản migration owner và khởi động lại/rebuild Business, Chat, frontend theo cách đang triển khai repo. Với bản Docker Phase 1, dùng quy trình migrate/rebuild của `deploy/compose.phase1.yml`; không cần server Node demo để chatbot gốc chạy tính năng này.
2. Đăng nhập người học, bật **Cá nhân hóa** trong **Tài khoản**. Chat tự đọc snapshot gắn với tài khoản đang đăng nhập trong `learner_teaching_profile`; không có phần chọn/nạp hồ sơ trong Hỏi đáp. Trang **Profile → Hồ sơ năng lực** hiển thị hai hồ sơ và mức chatbot ưu tiên; trong dev/test có mục gắn JSON mô phỏng vào chính tài khoản đó. Chưa có snapshot thì giảng trung tính. Pipeline tự xuất bản hai hồ sơ từ các bài làm thật vẫn chờ adapter nghiệp vụ.
3. Chủ đề mặc định được nhận diện bằng từ khóa; backend mặc định ưu tiên hồ sơ thấp hơn của chủ đề đó. Ví dụ snapshot có Sàng lọc với Test B2 và Ôn B4: hỏi “Độ nhạy và độ đặc hiệu khác nhau thế nào?” → Sàng lọc → Test B2. Không gửi lựa chọn hồ sơ/chủ đề thủ công trong lượt hỏi thông thường. Mở **Lưu ý về câu trả lời** để xem lý do chọn mức và thông báo nếu phải dùng bản nền.
4. Câu khớp nhiều chủ đề được hỏi lại; nút lựa chọn gửi `topic_id` cùng câu hỏi gốc. Câu nối tiếp giữ chủ đề từ lịch sử do server sở hữu. Thuật ngữ chủ đề mới được ưu tiên hơn kế thừa chủ đề cũ. Khi chưa có snapshot hoặc chưa bật cá nhân hóa, câu chưa nhận diện vẫn đi qua RAG gốc với cách giảng trung tính; không giới hạn toàn bộ kho tài liệu gốc vào tám chủ đề demo.

API Business: `GET /v1/me/teaching-profile`, `PUT /v1/me/teaching-profile` với body `{"profiles": <JSON đã có>}`, và `DELETE` cùng đường dẫn để bỏ bản nhập. PUT/DELETE chỉ mở ở dev/test; luôn ghi nguồn `imported_demo`, không nhận learner ID hoặc ghi đè snapshot nguồn `business`. Bản nhập bị bỏ qua trong production. Khi Business có bộ xuất bản snapshot thật, gọi repository với đầu ra chuẩn hóa và nguồn `business`; đây chưa phải pipeline tính hồ sơ tự động. Chat chỉ có quyền SELECT bảng `learner_teaching_profile`.

Lệnh `python -m app.cli seed-teaching-demo` (dev/test) tạo tài khoản synthetic riêng `bloom.demo` với fixture xuất từ engine Python ĐGNL, nguồn `imported_demo`, đồng ý dịch vụ/cá nhân hóa để demo. Seed chạy lại giữ nguyên các thay đổi của tài khoản. Xem mật khẩu local và lệnh Docker trong [hướng dẫn chạy](../../README-RUN-LOCAL.md#3-đăng-nhập). Không tạo hoặc sửa hồ sơ của tài khoản khác. Fixture được đối chiếu với engine trong `tests/test_teaching_demo.py`.

Hồ sơ demo và bộ nhận diện hiện có tám chủ đề: Sàng lọc, Dịch tễ học, Sức khỏe môi trường, Tiêm chủng, Sốt xuất huyết, Ngộ độc, Tăng huyết áp và Đái tháo đường. Hai hồ sơ đều có đủ tám mục. Script `backend/seed/export_teaching_demo.py` mở rộng mẫu sự kiện mô phỏng từ `dgnl/mock/hai-ho-so-bloom-ro-rang.json` rồi chạy engine ĐGNL để xuất fixture; không chỉnh thuật toán hay mock gốc. Với tài khoản demo đã tồn tại, dùng `seed-teaching-demo --add-missing-topics` để chỉ thêm mục thiếu vào snapshot `imported_demo`; giữ mức đã chỉnh, mật khẩu và consent, không ghi đè nguồn `business`. Chủ đề nhận diện được không đồng nghĩa đã có nguồn RAG: seed hiện chưa có nội dung Sức khỏe môi trường, nên không lấy tài liệu chủ đề khác để lấp chỗ trống.

API gửi câu hỏi thêm hai trường tùy chọn: `topic_id` (`auto` hoặc ID chủ đề trong bộ ánh xạ/hồ sơ), `profile_kind` (`lower` mặc định, `learning`, `mock_exam`). Không gửi toàn bộ hồ sơ trong từng tin nhắn. Metadata chọn khung và kết quả kiểm giảng được lưu ở `chat_message.teaching`; thông báo chọn hồ sơ/fallback được trả trong `notice` và giữ khi tải lại lịch sử, kể cả bản kết quả bền vững của worker.

Mã xử lý: `backend/app/chat/teaching.py` (chuẩn hóa, định tuyến, chọn hồ sơ), `teaching_render.py` (khung đầu ra và kiểm tra), `pipeline.py` (nối với đáp án có nguồn), `api/teaching_profiles.py` và `repo/teaching_profiles.py` (nạp/đọc snapshot), `src/features/auth/CompetencyProfile.tsx` (Profile), `backend/seed/teaching_demo.py` (demo riêng). API nạp mô phỏng dev/test được gọi từ trang Profile, không được giao diện chat gọi. Các chuẩn giảng và thuật ngữ dùng chung bản xuất `backend/config/adaptive-teaching.json`; sửa demo rồi chạy `node demo/adaptive-chat/export-teaching-rules.mjs` để đồng bộ. Lệnh có `--check` kiểm tra bản xuất chưa bị lệch.

Mặc định `adaptive_teaching.enabled: true` thay cách chọn hồ sơ cũ trong chat thường. Thiếu dữ liệu giữ trung tính; không suy Bloom từ Elo hoặc nhãn sáu mức chưa duyệt. Đặt cờ này thành false chỉ để chạy các thí nghiệm luồng cũ trong `personalize.py`. Công tắc `personalization.enabled` và đồng ý cá nhân hóa vẫn được tôn trọng.

Phần RAG/provider/điều phối tài nguyên của repo gốc được giữ nguyên; nhận diện chủ đề mới không gọi thêm model hay embedding. Sau tạo đáp án nền, chỉ dùng nguồn thực sự được trích dẫn để giảng. Metadata nguồn phải khớp chủ đề trước khi dùng mức trong hồ sơ; chưa chắc ánh xạ thì giữ trung tính. B1/B2 có các phần giải nghĩa, minh họa nguồn nếu có và ghi nhớ; B3–B5 dùng bố cục theo nhiệm vụ. Kiểm trích đoạn, số liệu, bố cục và kiểm ngược độ đủ ý; sửa tối đa một lần rồi giữ bản nền nếu chưa đạt. Các kiểm tra cấu trúc không chứng minh hiệu quả học tập. Cache nền RAM của demo Node chưa được chuyển vào worker Python trong đợt này; cache/replay sẵn có của repo không thay thế kiểm tra cách giảng.

Giới hạn riêng của demo local không áp dụng cho bản tích hợp Python: không ép 45/70 từ mỗi ý, 230 ký tự phần giải nghĩa/ghi nhớ, tối đa hai ý mỗi phần hoặc 12 ý trả lời B1/B2; không loại ví dụ chỉ vì dài hơn 800 ký tự; không chặn quá ba mã bằng chứng mỗi ý và không chia câu nguồn chỉ để dưới 250 ký tự. Độ dài và số ý tùy nội dung cần giải thích; “Ngắn gọn” là yêu cầu diễn đạt, không phải trần số từ. Giữ bố cục Bloom, số ý tối thiểu, một ý ghi nhớ, các bước ví dụ, chống lặp, kiểm nguồn/số liệu/độ đủ ý và fallback. Các giới hạn vốn có của repo gốc — hàng đợi, lượt đồng thời, context, timeout, ngân sách prompt — vẫn giữ nguyên. Không sửa các file hoặc cấu hình trong `demo/adaptive-chat/`.

Kiểm chứng tích hợp: nhóm migration/schema, thuật toán mới, pipeline, chính sách cũ khi tắt cờ mới, hỏi lại chủ đề, đăng nhập và hợp đồng API đạt 454 test (103 ca được bộ test đánh dấu bỏ qua). Nhóm worker/Ollama/runtime đạt 65 test, còn ca `tests_phase1/test_ollama.py::test_index_and_hybrid_chat_are_durable_scoped_and_hash_pinned` trả `insufficient_evidence` thay vì `answered`; đã tái hiện đúng lỗi này khi thay cả pipeline/worker bằng bản `HEAD` trước tích hợp. Không coi đây là kiểm thử RAG đã đạt. Browser regression hiện kiểm tra không còn khung hồ sơ, lượt hỏi dùng mặc định backend và vẫn gửi đúng chủ đề khi trả lời yêu cầu làm rõ trên desktop/mobile. Các bài tích hợp dùng model có kiểm soát hoặc HTTP transport giả, chưa đánh giá chất lượng câu sinh thật bằng Qwen3.5 trong chatbot gốc.

Mục tiêu: chatbot dùng hồ sơ ĐGNL theo đúng chủ đề để chọn độ sâu, lượng kiến thức nền và cách hướng dẫn. Người đã có bằng chứng vững nhận câu trả lời cô đọng, đi vào phân tích; người có bằng chứng thiếu nền tảng nhận giải thích cơ bản, chi tiết và từng bước. Thiếu bằng chứng được giữ là chưa biết. Yêu cầu trực tiếp về cách giải thích có ưu tiên trong lượt hiện tại.

## 1. Căn cứ và phạm vi

Hai nơi thực hiện:

| Nơi | Vai trò |
|---|---|
| `F:\demo_dgnl` | Bộ tính Node.js tham chiếu, dữ liệu mô phỏng và các sửa đổi quy tắc trước khi chuyển sang backend |
| `F:\dl\Docprep` | Business API/FastAPI, PostgreSQL, Chat Orchestrator, pipeline tài liệu và giao diện người học |

Tài liệu đầu vào là ba file thuật toán người dùng cung cấp trong `F:\demo_dgnl\docs`. Cả ba đều dẫn sang `Cai_tien_danh_gia_4_0.md`; lấy hành vi 4.0 cùng mã nguồn làm mốc hiện hành. Các đoạn mô tả 3.3/3.4 là lịch sử. File ngữ cảnh `NGU_CANH_DU_AN_CHO_CHATBOT.md` cung cấp các nguyên tắc nghiệp vụ.

Trong lượt đánh giá trước khi viết kế hoạch, bộ demo chạy đạt 230 test và 21/21 tình huống hiện hành tạo được hai hồ sơ. Các kiểm tra bổ sung đã tái hiện ba giới hạn ở mục 3. Các con số này chỉ là baseline phần mềm, chưa chứng minh hiệu lực đo lường hoặc hiệu quả học tập.

Đợt viết kế hoạch này chỉ thêm tài liệu tại Docprep. Việc sửa demo, migration, backend, frontend và gọi model nằm trong các gói triển khai dưới đây.

## 2. Các nguyên tắc phải giữ

- Business chấm và tổng hợp bằng thuật toán/quy tắc. LLM diễn đạt câu trả lời từ tài liệu và chỉ dẫn cách giảng.
- Hai hồ sơ: `learningProfile` và `mockExamProfile`; từng hồ sơ chia theo chủ đề và có chi tiết B1–B5. Không gộp thành một điểm chung.
- Quiz nghiệp vụ/Ôn tập và Test hợp lệ là nguồn đánh giá. Chat, tự đánh giá “đã hiểu” và câu hỏi do chatbot tạo không làm tăng/giảm Bloom.
- Đề xuất từ Chat dẫn tới câu hỏi ngân hàng đã duyệt vẫn đi qua nghiệp vụ đánh giá bình thường; giữ đúng nguồn gốc từng câu.
- Bloom câu và độ khó độc lập. Nhãn B6 hoặc ba dải Bloom cũ chưa có ánh xạ được duyệt được giữ ngoài phép tổng kết B1–B5.
- Không bắt mọi câu trắc nghiệm phải có lời giải. Chỉ kiểm lý do/bước giải khi nhiệm vụ thực sự thu các phần đó và có tiêu chí đã duyệt.
- Đúng và sai hợp lệ cùng có thể góp N. Không chọn mẫu theo đúng/sai; không đếm lại câu lặp hoặc bằng chứng đã tổng hợp.
- Ngưỡng xuất phát 5 mẫu/2 lượt/80%, cửa sổ 40, độ mới 90 ngày và mốc trì hoãn 7 ngày là tham số thử nghiệm có phiên bản.
- Không tự chuyển `insufficient_evidence`, dữ liệu cũ hoặc thiếu ánh xạ thành “năng lực thấp”. Mức cao và lỗi nền tảng được giữ cùng cảnh báo.
- Cá nhân hóa giữ các ý trả lời cần thiết, thuật ngữ, điều kiện và số liệu. Độ ngắn/dài không thay tính đúng và đầy đủ của câu trả lời.

## 3. Các phần cần sửa và cách giải quyết

### 3.1. P0 — Nhiệm vụ thiếu phần bắt buộc chiếm cửa sổ Bloom

Hiện `calculate()` chọn cửa sổ trước khi `attachStructuredEvidence()` xác định `bloomOutcome`. Ca đã kiểm tra: 6 nhiệm vụ đầy đủ và 50 nhiệm vụ thiếu phần bắt buộc ở B3 tạo cửa sổ 40, nhưng chỉ còn 2 nhiệm vụ chấm được; 4 nhiệm vụ đầy đủ bị loại.

Luồng sửa:

1. Chốt revision, nguồn, nhóm phụ thuộc, lịch sử tiếp xúc và điều kiện hỗ trợ.
2. Chấm kết luận và phần bắt buộc của từng nhiệm vụ, chưa gán việc được chọn vào cửa sổ.
3. Giữ đại diện đầu hợp lệ theo lịch sử; không lấy lần sửa sau phản hồi làm lần mới.
4. Tạo tập đủ điều kiện cửa sổ Bloom: mới, tự làm, nguồn hợp lệ và `bloomOutcome` là `correct` hoặc `incorrect`.
5. Chọn theo mức/lượt/nội dung/độ mới từ tập này; đúng và sai có cùng điều kiện lựa chọn.
6. Tổng hợp phần thiếu/chưa duyệt ở nhánh riêng. Cập nhật `includedInProfile` sau chọn mẫu để không giữ cờ cũ.

Phân biệt cửa sổ xét Bloom với thống kê kết luận đúng/sai và hoàn thành nhiệm vụ. Nếu giữ cửa sổ mô tả riêng, phải công bố mẫu số và tham chiếu từng tập; không ngầm thay ý nghĩa `metrics` cũ. `unverifiedTaskCount` phải có phạm vi rõ, ví dụ toàn bộ ứng viên mới/tự làm còn hạn, tránh chỉ đếm những bản tình cờ còn trong cửa sổ.

**Nghiệm thu:** ca 6 đầy đủ + 50 thiếu vẫn có đủ 6 nhiệm vụ chấm được ở cửa sổ Bloom khi còn hạn và đủ dung lượng; 50 bản thiếu vẫn truy được. Đảo đáp án đúng/sai không thay tập được chọn nếu điều kiện chấm được không đổi. Sai ở phần bắt buộc vẫn vào N; phần thiếu không tự thành sai. Tăng phiên bản phương pháp và cập nhật ví dụ/tài liệu.

Tệp dự kiến sửa ở demo: `src/profile-engine.mjs`, `src/structured-evidence.mjs`, `src/evidence-selection.mjs`, `src/question-bloom.mjs`, các test và tài liệu 4.0 liên quan.

### 3.2. P0 — Phân biệt mã lượt với dịp đo đủ điều kiện

Hiện K đếm `runId`. Hai mã khác nhau trong cùng 20 phút có thể đủ K = 2. Đây là giới hạn định nghĩa, không phải bằng chứng đã đo ổn định qua hai dịp độc lập.

Đề xuất thêm `measurementOccasionId` và `occasionPolicyVersion`, do server tạo theo phiên đánh giá nguồn. Mở lại, đổi thiết bị, retry, chia bước hoặc tách hoạt động trong cùng một lần làm tiếp tục dùng cùng dịp đo. Hai hoạt động cùng buổi chưa được tự nhận độc lập chỉ vì khác ID. Dịp riêng cần được thiết kế và ghi nhận như phiên đánh giá riêng; không đặt điều kiện mọi dịp đều cách nhau 7 ngày.

Giữ `rawRunCount` để đối chiếu. K dùng cho chính sách mới đếm dịp đủ điều kiện; dữ liệu cũ chưa xác minh dịp đo giữ trạng thái chưa rõ và lý do thiếu K. Đây là thay đổi ngữ nghĩa có phiên bản, phải tính lại và giải thích ảnh hưởng, không thay lặng lẽ K của kết quả lịch sử.

**Nghiệm thu:** chia một phiên thành nhiều activity không tăng K; resume/retry không tăng K; hai dịp được xác minh đếm đúng. Hai mã trong ca 20 phút không đủ chứng minh hai dịp nếu cùng phiên nguồn. Thiếu thông tin lịch sử không bị bù bằng phỏng đoán từ thời gian.

### 3.3. P1 — Phân biệt khoảng trả lời và khoảng không tiếp xúc

Hiện `topicInsights()` chỉ trừ thời điểm bản trả lời liên kết. Ca đã kiểm tra: trả lời ngày 1, ôn và xem lời giải ngày 8, kiểm tra tương đương ngày 9 vẫn nhận `gapDays = 8`.

Thêm nhật ký tiếp xúc có nguồn, phiên bản câu/nội dung và thời điểm server nhận. Tách ít nhất:

- `retrievalGapSeconds`: từ lần trả lời trước được liên kết.
- `exposureGapSeconds`: từ lần tiếp xúc liên quan gần nhất đã biết trước nhiệm vụ hiện tại.
- `exposureCoverageStatus`: phạm vi và mức đầy đủ của lịch sử quan sát được.

Lời giải, phản hồi lộ đáp án, đọc lại nội dung liên quan và nhiệm vụ tương đương có liên kết là các mốc cần xét theo quy tắc được khai báo. Không tuyên bố biết hoạt động ngoài ứng dụng. Chỉ gọi là kiểm tra sau khoảng không tiếp xúc khi đủ lịch sử trong phạm vi được công bố và đủ ngưỡng của chính sách. Nếu thiếu, chỉ mô tả khoảng giữa hai lần trả lời. Không trộn luyện lại cùng câu với nhiệm vụ mới tương đương thành một tỷ lệ duy trì duy nhất không phân nhóm.

**Nghiệm thu:** ca ngày 1/8/9 xuất khoảng trả lời 8 ngày và khoảng từ tiếp xúc 1 ngày; không được diễn giải là duy trì 8 ngày không tiếp xúc. Thiếu mốc trả null/lý do. Không tăng N thêm vì cùng bản vừa góp Bloom vừa mô tả duy trì. Snapshot cũ không sử dụng sự kiện được ghi nhận sau cutoff.

MVP có thể chưa dùng tín hiệu duy trì để chọn cách giảng. Khi đó phải giới hạn lời giải thích theo các mốc đã biết; vẫn triển khai sửa này ở nhánh dữ liệu trước khi mở khuyến nghị về duy trì.

## 4. Kiến trúc tích hợp đề xuất

```mermaid
flowchart TD
    A[Quiz / Ôn / Test nghiệp vụ] --> B[Sự kiện và bài làm có phiên bản]
    B --> C[Bộ tính ĐGNL trong Business]
    C --> D[Snapshot Ôn và Test theo chủ đề]
    Q[Câu hỏi hiện tại và ngữ cảnh hoạt động] --> R[Truy xuất tài liệu và ánh xạ nội dung]
    R --> S[Tầng A: tạo và kiểm tra câu trả lời từ nguồn]
    D --> P[Quy tắc chọn cách giảng trong Chat]
    R --> P
    S --> T[Tầng B: diễn đạt theo chỉ dẫn]
    P --> T
    T --> U[Kiểm tra, lưu và hiển thị]
```

Chọn **chuyển bộ tính thuần sang Python trong Business API**, dùng demo Node.js đã sửa làm bản tham chiếu và bộ kết quả mong đợi. Không thêm dịch vụ Node.js cho từng lượt chat. Không gọi model trong bước tính hồ sơ.

Chat đọc snapshot qua repository/view có quyền SELECT. Business sở hữu dữ liệu đánh giá và việc xuất bản snapshot. Model chỉ nhận chỉ dẫn giảng và nội dung cần thiết; không nhận mã định danh, toàn bộ nhật ký hay số liệu thô của người học.

Các thống kê trong `backend/app/services/assessment.py` hiện phục vụ phân loại/báo cáo cũ. Tạo module hồ sơ mới, kiểm tra các nơi sử dụng trước khi thay; không ghi đè hợp đồng báo cáo hiện có. Elo đang phục vụ chức năng khác phải được kiểm tra phụ thuộc; luồng cá nhân hóa mới không lấy Elo làm Bloom hoặc căn cứ tự động kết luận thiếu kiến thức nền.

## 5. Hợp đồng dữ liệu và trách nhiệm lưu trữ

### 5.1. Ngân hàng câu và ánh xạ

- Lưu đúng phiên bản câu, đáp án, chủ đề, B1–B5, độ khó, nội dung nhỏ, nhóm phụ thuộc/tương đương và tiêu chí tùy chọn.
- Lập bảng ánh xạ có phiên bản giữa `competency_code`, chủ đề ĐGNL và nội dung nhỏ. Dùng metadata câu khi hội thoại được mở từ quiz; dùng đoạn nguồn đã chọn cuối cùng cùng phạm vi câu hỏi khi chat thông thường.
- Không gộp mọi chủ đề xuất hiện trong kết quả tìm kiếm thành một hồ sơ. Câu hỏi nhiều chủ đề dùng chỉ dẫn từng phần; chủ đề B thiếu dữ liệu không được kế thừa mức từ A.
- Thiếu ánh xạ hoặc nhãn chưa được duyệt giữ phần chưa phân loại. Nhãn máy được phân biệt provenance và chính sách chấp nhận; không tự coi là nhãn chuyên gia.

### 5.2. Dữ liệu gốc và nhật ký

Các bảng/tên dưới đây là **đề xuất**, chốt chi tiết migration sau rà schema:

| Khối | Dữ liệu cần giữ |
|---|---|
| Phiên/dịp đánh giá | Người học, loại nguồn, quan hệ phiên nguồn, dịp đo, điều kiện và phiên bản chính sách |
| Bản nộp/đính chính | Lựa chọn thô, câu/phiên bản, `occurredAt`, `receivedAt`, thứ tự và tham chiếu bản thay thế |
| Nhật ký hỗ trợ/tiếp xúc | Mốc gợi ý, phản hồi, lộ đáp án, xem nội dung; phạm vi câu/nội dung; trạng thái giao và độ đầy đủ log |
| `assessment_profile_snapshot` | Hai hồ sơ, `asOf`, `computedAt`, revision dữ liệu, phiên bản phương pháp/chính sách/ngân hàng/ánh xạ, fingerprint |
| `assessment_profile_invalidation` | Phạm vi cần tính lại, nguyên nhân và trạng thái xử lý |

Tận dụng ID và bảng bài làm hiện có khi đủ nghĩa. Server xác minh nguồn, người học, phiên và thời gian nhận; không nhận các cờ “tự làm”, “mới”, “đã duyệt” hoặc Bloom kết luận do trình duyệt tự xác nhận.

Đặc biệt, endpoint hint thuộc Chat: cần ghi nhận sự kiện hỗ trợ ở cả worker Phase 1 và luồng Alpha nếu còn dùng. Chat được ghi sự kiện giao hỗ trợ vào bảng sự kiện do Chat sở hữu, Business đọc để dựng điều kiện bằng chứng; Chat không được cập nhật điểm hoặc hồ sơ. Phân biệt đã yêu cầu, đã tạo và đã phát hành nội dung hỗ trợ. Khi chưa xác định giao được hay chưa, giữ điều kiện chưa rõ; lỗi sinh hint không tạo giả một lần đã nhận gợi ý. Ghi nhận điều kiện hỗ trợ không phụ thuộc việc người học bật cá nhân hóa.

Điểm nhận bài phải bảo toàn lần nộp đầu và phản hồi trước/sau; đính chính dữ liệu khác với một lượt học mới. Phải dựng lại được snapshot theo cả thời điểm xảy ra và thời điểm thông tin có sẵn. Sửa đáp án, nhãn, quy tắc, sự kiện muộn hoặc xóa dữ liệu kích hoạt tính lại đúng phạm vi.

### 5.3. Snapshot và cập nhật

Đầu ra tối thiểu mỗi chủ đề: mức tổng kết và trạng thái; chi tiết B1–B5/N/M/K/R; phần chưa đủ dữ liệu; căn cứ; chất lượng bằng chứng; độ phủ; mâu thuẫn; độ mới; mục tiêu tiếp theo; phiên bản áp dụng.

Giữ khung snapshot `schemaVersion: 3.0` khi mở rộng tương thích; thay nghĩa tính toán qua `methodVersion`/`policyVersion`. Nếu đổi hợp đồng không tương thích thì tăng schema riêng và có adapter. JSON snapshot được đối chiếu giữa Node.js và Python; không cần ép các payload API snake_case cũ đổi tên đồng loạt.

Cập nhật sau commit bài nộp hoặc sự kiện ảnh hưởng bằng một bản ghi invalidation trong cùng transaction. Một job trong Business tính lại phạm vi người học × hồ sơ × chủ đề; khi đối chiếu cần đọc phiên bản hai phía tương thích. Trước hết tính lại toàn bộ phạm vi bị ảnh hưởng; tối ưu incremental chỉ sau khi có số đo. Job idempotent; kiểm revision trước khi publish để bản tính chậm không ghi đè bản mới. Chat không tính lại đồng bộ trong request và không giữ connection DB trong lúc gọi model.

Hết hạn 90 ngày cũng phải được phát hiện khi đọc snapshot hoặc qua job làm mới; không giữ một mức “hiện hành” mãi chỉ vì không có bài nộp mới. Snapshot đang cần tính lại hoặc quá hạn dùng câu trả lời trung tính; lịch sử có thể được mô tả rõ là lịch sử.

## 6. Chính sách chọn cách giảng

Tạo `TeachingPolicy` là quyết định cho một lượt, không phải hồ sơ năng lực thứ ba. Quy tắc thực thi bằng code có phiên bản; LLM nhận chỉ dẫn đã quyết định.

### 6.1. Chọn hồ sơ và thứ tự ưu tiên

1. Kiểm quyền và consent cá nhân hóa; nếu không có, dùng câu trả lời theo yêu cầu hiện tại và tài liệu.
2. Xác định chủ đề/nội dung có căn cứ. Giữ câu trả lời trung tính nếu chưa xác định được; chỉ hỏi lại khi cần để hiểu yêu cầu.
3. Mặc định hỏi để học dùng Ôn; hội thoại mở từ xem lại Test dùng Test. Ngữ cảnh do backend xác minh. Không dùng gia sư trong bài thi đang chạy.
4. Không sao chép Test vào Ôn khi thiếu Ôn. Có thể nêu căn cứ Test riêng nếu người học chủ động chọn xem kết quả Test.
5. Ưu tiên yêu cầu trực tiếp về ngắn, chi tiết hoặc giải thích từ đầu; sau đó dùng bằng chứng đúng nội dung, chất lượng/độ mới/mâu thuẫn và cuối cùng mức tổng kết.

### 6.2. Bảng hành vi xuất phát

| Điều kiện tại nội dung đang hỏi | Cách giảng |
|---|---|
| Có bằng chứng thiếu nền tảng ở mức đã đủ điều kiện | Trả lời trực tiếp, giải thích thuật ngữ cần dùng, chia ý và bước; bổ sung nền liên quan từ nguồn |
| Hồ sơ B2 — Hiểu, bằng chứng đúng phạm vi | Nêu ý chính, giải thích ý nghĩa/lý do và điểm phân biệt; dùng minh họa nguồn ngắn, không giảng lại mọi dữ kiện như B1 |
| Hồ sơ B3 — Vận dụng, bằng chứng đúng phạm vi | Khi câu hỏi cần áp dụng: dữ kiện/điều kiện, các bước và lý do, kết quả/cách diễn giải, lỗi dễ nhầm có căn cứ |
| Hồ sơ B4 — Phân tích, bằng chứng đúng phạm vi | Phân tách theo tiêu chí, đối chiếu cùng cơ sở, giải thích quan hệ/khác biệt, giả định và giới hạn suy luận từ nguồn |
| Hồ sơ B5 — Đánh giá, bằng chứng đúng phạm vi | Khi câu hỏi cần đánh giá: nối tiêu chí với bằng chứng, xem xét ưu nhược điểm/đánh đổi, đưa kết luận có điều kiện; thiếu căn cứ thì nêu chưa thể kết luận |
| Mức cao đáp ứng nhưng nền tảng mâu thuẫn | Giữ độ sâu cần thiết; nhắc đúng điểm nền cần xác minh, không đổi toàn bộ thành bài nhập môn |
| Thiếu mẫu, thiếu lượt, chưa kiểm tra, chưa có ánh xạ hoặc snapshot không hiện hành | Trả lời rõ ràng, có giải thích thiết yếu; không tự gán mức thấp/cao |

Đây là chính sách thử nghiệm, không suy sở thích đọc hoặc khả năng đọc từ Bloom. `confidence = limited` hạn chế mức khẳng định về người học; không tự buộc dùng một bài giảng cơ bản. Chỉ có `conclusion_only` vẫn có giá trị trong phạm vi đã quan sát; không tự bắt người học viết lý do để được trả lời nâng cao.

Mức hồ sơ chỉ điều chỉnh cách giảng cho đúng câu hỏi, không tự biến câu hỏi định nghĩa thành bài phân tích hoặc đánh giá. Mục tiêu ôn tiếp theo cần được khai báo riêng, không suy tự động rằng người ở B3 phải được giảng ở B4. Mọi lý do, tiêu chí, điều kiện và kết luận bổ sung đều cần nguồn hỗ trợ. Yêu cầu ngắn/chi tiết đổi mức triển khai ở đúng chiến lược; yêu cầu giải thích từ cơ bản có thể chọn cách B1 cho lượt hiện tại mà không sửa mức Bloom trong hồ sơ.

Trong demo độc lập, bản `imported-profile-teaching-v5` tách `strategy` cho B2 (`understanding`), B3 (`application`), B4 (`analysis`) và B5 (`evaluation`), đồng thời giữ nhóm `depth` cũ để tương thích. `TEACHING_STANDARDS` trong `profiles.mjs` lưu mục tiêu, trình tự, điều cần tránh và tiêu chí tự đối chiếu; prompt được tạo từ cùng cấu trúc này. B2 có bố cục và ví dụ gọn riêng. B3–B5 dùng schema section theo dấu hiệu yêu cầu trong câu hỏi: áp dụng cần bước làm/diễn giải; so sánh cần đối chiếu; đánh giá cần tiêu chí/kết luận có điều kiện. Mọi mức chọn mã trích đoạn do server cấp; từng ý được kiểm với chính trích đoạn đã chọn, kể cả số Unicode, không dựa vào một con số tình cờ có ở nơi khác trong đoạn nguồn. Kiểm phần bắt buộc sau khi loại ý thiếu căn cứ, kiểm giữ đủ ý gốc theo hai chiều và chỉ đánh dấu thành công khi đạt. Kiểm ngược B3–B5 gộp vào lượt kiểm diễn đạt; nếu có ý bị loại thì kiểm lại độ đủ ý trên nội dung thật sự được giữ, không dựa vào ý đã loại.

Đây là kiểm cấu trúc và hỗ trợ kiểm nguồn, không phải chứng minh chất lượng sư phạm. Metadata `pedagogy.kind = structure-only` không được diễn giải thành người học đã hiểu hay câu trả lời đạt chuẩn chuyên gia. Phân loại yêu cầu bằng dấu hiệu từ ngữ còn giới hạn ở câu nhiều ý/ngoài mẫu. Trước khi nghiệm thu, cần chấm câu trả lời thật theo tính đúng nguồn, đủ ý, đúng thao tác nhận thức, dễ hiểu và đúng phạm vi kết luận; không coi nhãn section hoặc model tự chấm là bằng chứng duy nhất. Chưa triển khai thay đổi này vào backend chatbot chính.

Các trường đề xuất của `TeachingPolicy`: `profile_kind`, `profile_version`, `topic_policies`, `explanation_depth`, `foundation_support`, `reasoning_structure`, `preferred_length`, `conflict_handling`, `evidence_limits`, `policy_version`, `reason_codes`. Không đưa nguyên đối tượng snapshot vào prompt.

Nếu nhắc lỗi trước đây, dùng dữ kiện “bạn từng chọn phương án...” và nội dung đúng từ nguồn; không khẳng định đã biết nguyên nhân hiểu nhầm của người học.

## 7. Thay đổi pipeline Chat và giao diện

### 7.1. Backend Chat

- Thay `_rungs()`/`profile()` hiện gom `item_response` bằng việc đọc snapshot B1–B5. Bỏ suy nhãn từ ba band cũ và bỏ chọn frontier theo điều kiện mọi mức quan sát phía dưới đều đạt.
- Chọn policy sau khi có tập tài liệu cuối cùng, tránh tính hai lần ở lượt keyword rồi hybrid. Pin phiên bản hồ sơ và ánh xạ cho lượt; lưu metadata truy vết khi trả kết quả.
- Áp dụng cho chat thường, chat mở từ quiz, giải thích sau trả lời và các mode hỏi tiếp phù hợp. Hint trước đáp án có mục tiêu riêng, không để cá nhân hóa làm lộ đáp án.
- Giữ tầng A trả lời dựa trên nguồn và tầng B diễn đạt. Nếu tầng B lỗi, dùng lại câu trả lời tầng A đã qua kiểm tra.
- Bổ sung đường lấy kiến thức tiên quyết từ hồ sơ/mapping có căn cứ; thiếu bằng chứng nền không được coi là nền yếu. Không tiếp tục dùng Elo làm căn cứ mặc định của policy mới.
- Kiểm lại consent trước model call có dữ liệu cá nhân hóa và trước công bố. Khi consent bị rút giữa lượt, không xuất bản bản cá nhân hóa; chỉ dùng bản nền nếu còn quyền dịch vụ, hoặc dừng theo trạng thái tài khoản.
- Lưu `profile_version`, `teaching_policy_version`, phạm vi chủ đề/hồ sơ, kết quả áp dụng và lý do fallback. Theo dõi tổng thời gian/token các model call trong lượt, không chỉ lần tạo đáp án.

### 7.2. Kiểm tra nguồn và ngữ cảnh hội thoại

Tier 1 hiện kiểm đoạn trích và sự xuất hiện con số; không được mô tả nó là xác minh đầy đủ ý nghĩa. Kế hoạch cần thêm kiểm tra ý nghĩa tầng A và các câu bổ sung bằng cấu hình checker/provider được kiểm thử. Không chỉ bật `tier2_enabled`: startup hiện có guard từ chối cấu hình đó cho provider thật, phải cập nhật cấu hình vai trò và kiểm thử cùng nhau.

Khi checker không khả dụng, không phát hành câu mới chưa kiểm như thể đã xác minh. Có thể trả bản nền đã được kiểm trước đó và còn đúng phạm vi; nếu không có, kết thúc với thông báo kiểm tra chưa hoàn tất. Giữ lỗi kỹ thuật tách khỏi kết luận kho tài liệu thiếu câu trả lời.

Reranker lỗi không được âm thầm bỏ cổng đủ bằng chứng. Thêm gate dự phòng có phép đo riêng hoặc kết thúc trạng thái dịch vụ phù hợp; không áp ngưỡng lexical coverage trực tiếp lên điểm RRF. Lưu lý do fallback để đánh giá.

Hỏi tiếp lấy câu trả lời/câu hỏi liên quan gần nhất và các nguồn còn hợp lệ trong ngân sách prompt. Không đưa toàn bộ lịch sử vào mọi lượt. Ví dụ “trường hợp thứ hai thì sao?” phải có ngữ cảnh hoặc được hỏi rõ; feedback “chưa hiểu” chỉ đổi cách giảng.

### 7.3. Giao diện

- Giữ nút ngắn gọn, đơn giản hơn và chi tiết hơn; yêu cầu áp dụng ngay trong lượt và không cập nhật Bloom.
- Khi cần giải thích căn cứ cá nhân hóa, dùng mô tả trung tính như “Điều chỉnh theo kết quả ôn tập ở chủ đề này”. Không hiển thị nhãn người học “kém”.
- Thông tin chi tiết có thể mở để xem hồ sơ, thời điểm và phần chưa đủ căn cứ; không chen cấu hình kỹ thuật vào luồng hỏi đáp.
- Thêm trường phản hồi API dưới dạng optional; cập nhật schema/OpenAPI/TypeScript, lịch sử chat và SSE snapshot đồng thời. Tránh trường chỉ có lúc stream nhưng mất khi tải lại.

## 8. Các gói triển khai và điều kiện hoàn thành

| Gói | Công việc | Phụ thuộc | Điều kiện hoàn thành |
|---|---|---|---|
| A — Hợp đồng và baseline | Chốt mapping, dịp đo, phạm vi nguồn, phiên bản chính sách và fixture mong đợi | Không | Hợp đồng và các ca biên có kết quả rõ, phân biệt dữ liệu mới/cũ |
| B — Sửa demo ĐGNL | Sửa cửa sổ; thêm dịp đo; tách mốc tiếp xúc/duy trì; sửa tài liệu | A | Test cũ còn phù hợp đạt; ba ca đã phát hiện và các biên snapshot đạt |
| C — Dữ liệu server | Migration, metadata câu, nhật ký, dịp đo, invalidation và quyền | A; ngữ nghĩa B | Nộp/feedback/hint được ghi đúng; nguồn client không tự xác nhận; retry không nhân bản |
| D — Bộ tính Python | Chuyển hàm thuần, dựng snapshot, job và API/view đọc | B, C | Cùng fixture cho cùng quyết định/căn cứ giữa Node.js và Python |
| E — Policy và Chat | Thay cơ chế Bloom cũ, kết nối tầng B, ngữ cảnh và kiểm tra nguồn | D | Một câu hỏi có cách giảng phù hợp từng hồ sơ; không làm sai nguồn hoặc thay kết quả ĐGNL |
| F — Giao diện và quan sát | Các nút điều chỉnh, lịch sử, lý do áp dụng/fallback, số đo | E | Stream/reload/resume giữ cùng kết quả; người học điều chỉnh được cách giảng |
| G — Đánh giá và mở thử nghiệm | Chạy đối chiếu, chấm chất lượng, bật cờ theo nhóm, chuẩn bị quay lui | B–F | Có báo cáo riêng cho tính đúng phần mềm, chất lượng câu trả lời và giới hạn kiểm định |

Chuỗi chính: **A → B → C/D → E → F → G**. Sau A có thể chuẩn bị schema C trong khi hoàn thiện B; D chỉ chốt theo ngữ nghĩa B đã kiểm thử. Đây là kế hoạch phụ thuộc công việc, chưa phải lịch ngày cam kết.

MVP gồm sửa cửa sổ, dịp đo đáng tin, snapshot hai hồ sơ, mapping một tập chủ đề được chọn và policy cho chat/quiz/explain. Mở rộng dần các chủ đề sau khi có mapping và dữ liệu phù hợp. Tín hiệu duy trì chỉ mở sau sửa 3.3. Điều kiện thi/thời gian vẫn có thể giữ mô tả khi chưa đủ dữ liệu; không dùng chúng như điểm cộng/trừ Bloom.

## 9. Danh sách tệp và module dự kiến

| Vị trí | Thay đổi dự kiến |
|---|---|
| Demo: `src/profile-engine.mjs`, `structured-evidence.mjs`, `evidence-selection.mjs`, `question-bloom.mjs` | Sửa thứ tự chấm/chọn, phạm vi mẫu số và đếm dịp đo |
| Demo: `src/learning-insights.mjs`, `assessment-policy.mjs` | Mốc tiếp xúc, trì hoãn và phiên bản phương pháp |
| Demo: `tests/`, `mock/v3/`, `docs/` | Ca hồi quy, dữ liệu và ví dụ theo phương pháp mới |
| Docprep: `backend/app/engine/competency_profile/` (mới) | Bộ tính thuần B1–B5, chọn mẫu, tổng kết và đối chiếu |
| Docprep: `backend/app/services/competency_profiles.py`, `repo/competency_profiles.py`, `schemas/competency_profiles.py` (mới) | Dựng input tin cậy, lưu/đọc snapshot, hợp đồng |
| Docprep: `backend/app/services/responses.py`, `units.py`, `practice.py`, `exams.py` | Ghi sự kiện và invalidation cùng transaction nghiệp vụ |
| Docprep: `backend/app/services/hints.py`, `chat/worker.py`, `api/turns.py` | Dấu vết giao hỗ trợ, ngữ cảnh và pin hồ sơ |
| Docprep: `backend/app/chat/personalize.py`, `adapt.py`, `pipeline.py`, `compose.py` | Policy mới, các luồng giải thích và fallback |
| Docprep: `backend/app/chat/postcheck.py`, `rerank.py`, gateway/config liên quan | Kiểm tra nghĩa tầng A và đường dự phòng truy xuất |
| Docprep: `backend/app/prompts/render_v3.txt` (mới), `config.yaml` | Prompt và phiên bản chính sách cá nhân hóa |
| Docprep: migration mới sau head lúc triển khai; `deploy/grants.sql` | Bảng/constraint/index/view và quyền đúng chủ thể |
| Docprep: `schemas/chat.py`, `repo/chat.py`, `src/lib/api.ts`, `chatTurn.ts`, `components/Conversation.tsx`, `ChatTurn.tsx` | Metadata kết quả, đọc lại lịch sử và điều chỉnh cách giảng |
| Docprep: `backend/tests/`, `backend/tests_phase1/`, `tests/`, OpenAPI và tài liệu | Đối chiếu, API/quyền, giao diện và hướng dẫn |

API đọc đề xuất do Business sở hữu: `GET /v1/competency-profiles` cho người học đã xác thực; tham số `profile_kind`/`topic_id` được kiểm hợp lệ. Trả metadata phiên bản và trạng thái freshness/pending; không nhận `learner_id` tùy ý từ client. Chat đọc cùng snapshot bằng quyền repository/view, không gọi HTTP vòng qua frontend. Không mở endpoint cho người học tải JSON chứa đáp án/ngân hàng rồi tự xác nhận năng lực.

## 10. Kế hoạch kiểm thử và nghiệm thu

### 10.1. Thuật toán và tương thích

- Lưu fixture baseline và kết quả mong đợi trước đổi; giải thích mọi thay đổi do phương pháp mới.
- Đối chiếu các quyết định rời rạc, tập evidence ID, N/M/K, lý do loại, mức và mâu thuẫn chính xác giữa Node/Python. Tỷ lệ/Wilson dùng sai số số học được khai báo; bỏ timestamp tính toán thực khỏi phép so.
- Chuẩn hóa thứ tự ID, múi giờ, tie-break, revision và phép làm tròn; không dựa vào locale mặc định của từng runtime.
- Kiểm thiếu một mẫu/lượt, biên 80%, N = 0, không nhãn, phần bắt buộc sai/thiếu, cửa sổ đầy, cutoff 90 ngày và snapshot dựng lại.
- Kiểm cùng input/policy cho cùng kết quả; đổi thứ tự input không đổi quyết định khi đã có thứ tự sự kiện xác định; replay không tăng mẫu; hỗ trợ sau nộp không sửa ngược lần trước.

### 10.2. Dữ liệu và tích hợp

- Sai → phản hồi/lời giải → đúng phải giữ cả hai lần; lần sau không thay lần đầu thành tự làm.
- Hint được yêu cầu/tạo/giao/lỗi; đính chính xóa mảng hint; event đến muộn; đồng hồ lệch và thiếu log.
- Học A tốt, B thiếu dữ liệu; Test nhiều chủ đề; cùng họ dùng ở Ôn rồi Test; cùng câu sau khoảng nghỉ.
- Kiểm quyền chéo người học; Chat không ghi snapshot/điểm; Business không gọi model; rút consent, xóa tài khoản, bắt đầu thi và hủy lượt.
- Job cũ không ghi đè revision mới; không nhân bản khi nhiều Business instances chạy; đọc giữa lúc tính lại trả trạng thái xác định.
- Legacy thiếu nhật ký/metadata giữ chưa biết. Backfill không tự tạo mẫu mới hoặc ngày thực hiện mới.

### 10.3. Chất lượng câu trả lời

Giữ cùng câu hỏi và bộ nguồn, thay hồ sơ để so bản không cá nhân hóa với bản cá nhân hóa. Bộ ca phải có B1–B5, thiếu dữ liệu, dữ liệu cũ, mâu thuẫn, nhiều chủ đề và yêu cầu diễn đạt trực tiếp. Có ca theo từng nội dung nhỏ, không chỉ tổng kết chủ đề.

Tiêu chí: trả lời đúng và đủ; giữ điều kiện/số liệu; nguồn thực sự hỗ trợ; độ sâu phù hợp; phần nền có ích; không gán năng lực chưa biết; người có căn cứ cao vẫn được giải thích cơ bản khi yêu cầu. Test model giả kiểm hợp đồng/fallback; đánh giá model thật dùng nguồn và người học thử nghiệm phù hợp. Nhãn và nội dung dùng nghiệm thu cần được rà soát; chấm tự động không thay hoàn toàn người đọc chuyên môn.

Trước mở thử nghiệm, đặt rubric và ngưỡng chấp nhận cụ thể trên bộ ca đã thống nhất. Mọi ca sai số liệu/đổi nghĩa trọng yếu trong bộ nghiệm thu phải được xử lý. Không báo đạt chất lượng chỉ từ độ dài câu trả lời hoặc điểm rubric của model. Theo dõi tỷ lệ áp dụng/fallback, lỗi checker, độ trễ và chi phí thực; không đặt SLO thiếu baseline.

Kiểm tra giao diện cho cả desktop/mobile; phân biệt xem lại lịch sử với lượt mới; SSE mất kết nối/khôi phục/hủy; metadata cá nhân hóa còn sau reload. Các kiểm thử này không thay phép kiểm chứng kết quả học bằng nhiệm vụ độc lập về sau.

## 11. Mở thử nghiệm, quay lui và điều kiện còn phụ thuộc

1. Migrate bổ sung dữ liệu, mặc định tắt cá nhân hóa từ snapshot mới.
2. Tính hồ sơ song song trên dữ liệu thử và đối chiếu, chưa đổi câu trả lời người học.
3. Bật policy mới cho nhóm thử nghiệm có dữ liệu/mapping phù hợp; ghi phiên bản và lý do quyết định.
4. Xem kết quả về nội dung, độ dễ hiểu, fallback và vận hành; sửa trước khi mở rộng.
5. Quay lui bằng tắt cờ policy mới và dùng pipeline câu trả lời nền. Không khôi phục cơ chế suy Bloom cũ như thể tương đương. Giữ các bản ghi nguồn và snapshot có phiên bản để tái lập; migration dữ liệu không bị xóa khi tắt tính năng.

Nguồn lực/đầu vào cần chuẩn bị: người rà ngân hàng và mapping; tập câu mới/tương đương đủ cho từng chủ đề; quyết định thiết kế dịp đo; model/checker và môi trường thử; dữ liệu học thử có quyền sử dụng. Khi đầu vào chưa đủ, vẫn hoàn thành code/hợp đồng/test bằng fixture, nhưng ghi đúng phần chưa kiểm chứng trên dữ liệu thật.

Không tự ước lượng số mẫu mới từ số câu khác ID. Với chính sách xuất phát, muốn xét cả năm mức trong cả hai hồ sơ cần cơ hội thu ít nhất 5 nhiệm vụ hợp lệ tại mỗi mức/phía và đủ dịp đo; các nhóm từng gặp trong Ôn không tự thành câu mới ở Test. Đây là yêu cầu thiết kế ngân hàng và hoạt động đánh giá.

## 12. Tiêu chí hoàn thành tính năng

- [ ] Ba giới hạn chọn mẫu/dịp đo/khoảng tiếp xúc có quy tắc và test tương ứng; phạm vi trì hoãn chỉ mở khi đã đủ điều kiện.
- [ ] Backend tự chấm từ dữ liệu tin cậy, xuất hai hồ sơ theo chủ đề; Python khớp bản tham chiếu đã sửa.
- [ ] Snapshot có phiên bản, freshness, sự kiện gốc và cơ chế tính lại tái lập được.
- [ ] Chat chọn đúng hồ sơ và nội dung, không lấy kết quả A điền B hoặc lấy thiếu dữ liệu làm thấp.
- [ ] Quy tắc cách giảng có thể kiểm thử và giải thích, áp dụng ở các luồng đã công bố.
- [ ] Trả lời nâng cao và cơ bản đều giữ kiến thức cốt lõi; yêu cầu diễn đạt trực tiếp có hiệu lực.
- [ ] Kiểm tra nguồn, fallback, consent, điều kiện thi, SSE và lịch sử không bị suy giảm.
- [ ] Người học không bị gắn nhãn chung giỏi/kém; phản hồi Chat không tự đổi Bloom.
- [ ] Có báo cáo nghiệm thu phần mềm và chất lượng câu trả lời, ghi rõ phần chưa kiểm định về đo lường và kết quả học.
- [ ] Có cờ bật/tắt, hướng dẫn vận hành và đường quay lui đã kiểm tra.

Tài liệu này không tuyên bố các ngưỡng thử nghiệm đã trở thành tiêu chuẩn đo năng lực. Việc tích hợp có thể hoàn thành theo phạm vi phần mềm nêu trên trong khi quá trình hiệu chỉnh và kiểm chứng giáo dục tiếp tục được thực hiện riêng.
