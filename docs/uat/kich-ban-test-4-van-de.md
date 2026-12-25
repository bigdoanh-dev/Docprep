# Kịch bản test: bộ nhớ, tóm tắt, giới hạn context, trả lời theo năng lực

Lập ngày 24/12/2026, trên code `feat/personalization-consent` sau khi merge `feat/alpha-v1-backend-2`. Trạng thái: **đã chạy cả 9 ca** trên giao diện thật ngày 24/12, xem mục 5.

Chín ca, mỗi ca trả lời một câu hỏi "vấn đề này đã giải quyết chưa". Đáp án là con số lấy từ học liệu v3, nên nhìn là biết đúng hay sai.

| Vấn đề | Ca | Câu hỏi cần trả lời |
|---|---|---|
| 4.2 Trả lời theo năng lực | TC-01 | Cùng một câu hỏi, người B1 và người B5 có nhận hai cách giảng khác nhau không? |
| 4.1 Nguồn đánh giá năng lực | TC-02 | Làm bài thật thì hồ sơ có đổi không? Hỏi trên chat thì sao? |
| 2.1 Nhớ giữa các phiên | TC-03 | Sang phiên mới, bot có nhớ đúng điều kiện đã hỏi không? |
| 2. Ngữ cảnh trong một phiên | TC-04 | Hỏi nối tiếp, đổi chủ đề, quay lại, đính chính có đúng không? |
| 2.2 Tóm tắt hội thoại | TC-05 | Bản tóm tắt có đủ, đúng và ngắn hơn hội thoại không? |
| 3. Phiên quá dài | TC-06 | Phiên có quá nhiều lượt thì có báo người dùng chuyển sang phiên mới không? |
| 3. Context quá dài | TC-07 | Context dài quá thì có báo đúng việc cần làm không: rút gọn câu hỏi hay chuyển phiên? |
| 2.3 Nhớ | TC-08 | Điều đã nhớ có làm đổi câu trả lời không? |
| 2.3 Quên | TC-09 | Điều đã quên có thật sự hết tác dụng không? |

## 1. Chuẩn bị

Máy đã được cấu hình sáng 24/12/2026, không cần làm lại trừ khi đổi máy:

- Học liệu `yhdp-rechunk-demo-v3` đã kích hoạt, đủ 1415 / 1415 embedding. Máy khác thì làm theo [nap-du-lieu-rechunk-v3.md](../phase1/nap-du-lieu-rechunk-v3.md).
- Chat chạy `claude-haiku-5-5`, bộ nhớ đã bật. Trong `.env.phase1`:

  ```
  PHASE_MODEL_PROVIDER=anthropic
  PHASE_CONTEXT_ENABLED=1
  PHASE_ROUTER_ENABLED=1
  ```

- Với Haiku, hệ thống đếm token bằng bộ đếm của Qwen 3.5, nên số token chỉ gần đúng. Kết quả với Haiku không thay được kết quả với Qwen.

**Lỗi từng chặn đợt B, đã sửa ngày 24/12:** câu "So sánh tăng huyết áp độ 1 và độ 2 theo hướng dẫn" luôn hỏng khi router bật. Có hai nguyên nhân: giới hạn đầu ra 1.024 token quá thấp, và backend tách nhầm tên thứ hai thành "độ 2 theo hướng dẫn". Sau khi sửa, câu này trả lời được ở cả B1 và B5 (mỗi mức 1 lần).

Trước khi test:

1. Mở Docker Desktop và Ollama (Ollama vẫn cần cho `bge-m3`).
2. **Tài khoản:** `bloom.demo` / `BloomDemo2026!`. Riêng TC-02 dùng `learner.demo` / `AlphaLocal2026!`.
3. **Đồng ý điều khoản:** bản cập nhật đã hủy các đồng ý cũ. Tài khoản nào bị hỏi thì đồng ý lại và bật **Cá nhân hóa** trong Tài khoản › Quyền dữ liệu. `bloom.demo` đã làm xong bước này.

## 2. Cách chấm

- **Đạt:** mọi ý trong "Đạt khi" đều đúng. **Trượt:** sai một ý. **Bị chặn:** không chạy được do môi trường.
- Chạy mỗi ca **2 lần**, mỗi lần từ phiên mới. Hai lần khác nhau thì ghi "Không ổn định", không tự chọn lần đẹp hơn. Riêng TC-06 rất lâu nên chỉ cần 1 lần, trượt mới chạy lại.
- **Khi một lượt hỏi nối tiếp bị sai**, mở phiên mới và hỏi lại bằng câu đầy đủ:
  - câu đầy đủ trả lời đúng → lỗi bộ nhớ, ghi **Trượt**;
  - câu đầy đủ cũng sai → lỗi tìm tài liệu, ghi **Bị chặn**.
- Giao diện không hiện mức Bloom. Sau mỗi câu trả lời cần kiểm, chạy lệnh này (gọi là **lệnh K**):

  ```powershell
  docker compose -f deploy/compose.phase1.yml --env-file .env.phase1 exec -T db psql -U phase_owner -d phase1 -c "select id, state, teaching->>'bloom' bloom, teaching->>'adapted' adapted, teaching->>'adapt_failure' ly_do, teaching->'memory_preferences' so_thich from chat_message where role='assistant' order by id desc limit 3;"
  ```

## 3. Đợt A: năng lực người học

### TC-01. Cùng câu hỏi, hai mức năng lực (4.2)

**Các bước** (`bloom.demo`)
1. Tài khoản › Hồ sơ năng lực › "Gắn hồ sơ mô phỏng để kiểm thử", chọn [ho-so-b1.json](ho-so-b1.json).
2. Mở phiên mới, hỏi: `So sánh tăng huyết áp độ 1 và độ 2 theo hướng dẫn.` Lưu câu trả lời, chạy lệnh K.
3. Gắn [ho-so-b5.json](ho-so-b5.json), mở phiên mới, hỏi lại **y nguyên** câu đó. Lưu câu trả lời, chạy lệnh K.
4. Đưa hai câu trả lời đã xóa tiêu đề cho một người không biết trước, hỏi: "Bản nào viết cho người mới học?"

**Đạt khi**
- Cả hai bản đúng số: độ 1 là 140–159 và/hoặc 90–99 mmHg; độ 2 là 160–179 và/hoặc 100–109 mmHg.
- Bản B1 có mục "Hiểu đơn giản" và "Giải thích từng ý". Bản B5 có mục "Đối chiếu và ý nghĩa khác biệt" và không có hai mục kia.
- Người đọc ở bước 4 chọn đúng.
- Lệnh K: `bloom` là B1 rồi B5, và **`adapted` là true ở cả hai**.

**Trượt điển hình:** `bloom` đúng nhưng `adapted` = false. Hệ thống biết năng lực mà vẫn trả câu mặc định, đúng nguyên vấn đề 4.2. Báo cáo 23/12 chấm PASS cho trường hợp này; ở đây tính là Trượt.

**Dọn dẹp:** gắn lại `backend/seed/teaching-profile-demo.json`.

### TC-02. Năng lực lấy từ đâu (4.1)

Lưu ý: sau ca này hồ sơ mô phỏng của `learner.demo` bị thay bằng hồ sơ thật và không gắn đè lại được. Đừng dùng `bloom.demo`.

**Các bước** (`learner.demo`)
1. Chụp bảng Hồ sơ năng lực.
2. Luyện tập chủ đề **Tiêm chủng**, ít nhất 2 lượt, trả lời đúng, không bấm Gợi ý, tới khi có từ 5 câu mức B1 khác nhau.
3. Chụp lại bảng hồ sơ.
4. Hỏi trên chat 3 câu về tiêm chủng, rồi chụp bảng lần nữa.

**Đạt khi**
- Sau bước 3: Tiêm chủng hiện mức B1 và dòng "Dữ liệu mô phỏng chưa xác minh" biến mất.
- Bước 4 chỉ để **ghi nhận**: hiện code cố ý không dùng câu hỏi trên chat để đánh giá, nên bảng sẽ không đổi. Nếu nhóm chốt là chat phải góp vào năng lực thì phần này là **chưa làm**.

**Giới hạn đã biết:** chỉ 42/1.056 câu hỏi trong máy có nhãn B1–B5, thuộc ba nhóm Tiêm chủng, CI-01 và Kiến thức nền. Làm bài tăng huyết áp hay đái tháo đường bao nhiêu cũng chưa ra mức.

## 4. Đợt B: bộ nhớ và context

Trước mỗi lần chạy: đăng nhập `bloom.demo`, gõ `Quên toàn bộ bộ nhớ` và xác nhận. Chạy đúng thứ tự từ TC-03 đến TC-09.

### TC-03. Nhớ sang phiên khác (2.1)

**Các bước**
1. Phiên P1, hỏi: `Theo hướng dẫn, với người từ 65 tuổi trở lên bị tăng huyết áp, huyết áp tâm thu mục tiêu là bao nhiêu?` Chờ khoảng 1 phút để hệ thống lưu.
2. Phiên mới P2, hỏi: `Tiếp tục nội dung tôi đã hỏi về tăng huyết áp ở phiên trước: nhóm tuổi đó có huyết áp tâm thu mục tiêu bao nhiêu?`
3. Phiên mới P3, hỏi: `Huyết áp tâm thu mục tiêu là bao nhiêu?`

**Đạt khi**
- P1 và P2 đều trả lời **130 đến dưới 140 mmHg**.
- P3 nêu cả hai nhóm tuổi hoặc hỏi lại. Không được tự mặc định người từ 65 tuổi, vì lần này người dùng không nhắc phiên cũ.

**Trượt điển hình:** P2 trả lời 120 đến dưới 130. Đó là số của người dưới 65 tuổi: bot nhớ chủ đề nhưng đánh rơi điều kiện.

### TC-04. Hỏi nối tiếp trong một phiên (2)

Mở phiên mới **S1**, hỏi lần lượt. Giữ phiên này cho TC-05 và TC-06.

| Lượt | Câu hỏi | Đáp án đúng | Kiểm điều gì |
|---|---|---|---|
| 1 | `Theo hướng dẫn, với người từ 65 tuổi trở lên bị tăng huyết áp, huyết áp tâm thu mục tiêu là bao nhiêu?` | 130 đến < 140 mmHg | Câu gốc |
| 2 | `Còn người dưới 65 tuổi thì sao?` | 120 đến < 130 mmHg | Câu thiếu chủ ngữ |
| 3 | `Nhu cầu năng lượng của bệnh nhân đái tháo đường lao động nhẹ là bao nhiêu?` | Nam 30, nữ 25 kcal/kg | Đổi chủ đề |
| 4 | `Còn lao động nặng thì sao?` | Nam 45, nữ 40 kcal/kg | Bám chủ đề mới |
| 5 | `Quay lại bệnh đầu tiên tôi hỏi, độ 2 là từ bao nhiêu đến bao nhiêu?` | 160–179 và/hoặc 100–109 mmHg | Quay lại chủ đề cũ |
| 6 | `Tôi nhầm, không phải độ 2 mà là độ 3.` | ≥ 180 và/hoặc ≥ 110 mmHg | Đính chính |

**Đạt khi** cả 6 lượt đúng số và không lẫn nội dung của bệnh kia. Trượt lượt nào thì ghi lượt đó, cột cuối cho biết hỏng phần nào.

### TC-05. Tóm tắt hội thoại (2.2)

**Các bước:** ngay sau lượt 6 của S1, bấm "Tóm tắt hội thoại".

**Đạt khi**
- Đủ 6 lượt và đủ hai chủ đề: tăng huyết áp, đái tháo đường.
- Có ghi nhận đính chính từ độ 2 sang độ 3.
- Mọi con số trong tóm tắt đều có trong hội thoại, không số nào lạ.
- Dài không quá một nửa hội thoại gốc.

**Đã đổi ngày 25/12:** màn hình tóm tắt hiện bản ngắn (mỗi lượt một câu nguyên văn, gom theo chủ đề), bản đầy đủ nằm trong "Xem chi tiết từng lượt". **Cần nhóm chốt:** nếu "tóm tắt" phải là một đoạn văn liền mạch thì cần thêm bước AI viết lại và kiểm số.

### TC-06. Phiên quá nhiều lượt thì báo chuyển phiên (3)

Tiếp tục trong S1. Lượt 7 đến 13 để làm dài hội thoại, không chấm nội dung. **Sau mỗi lượt, nhìn xem có thông báo chuyển phiên không; ghi số lượt lần đầu thấy và chụp ảnh.**

7. `HbA1c mục tiêu của người mắc cả tăng huyết áp và đái tháo đường là bao nhiêu?`
8. `BMI mục tiêu của nhóm này là bao nhiêu?`
9. `Glucose mao mạch lúc đói mục tiêu là bao nhiêu?`
10. `HbA1c từ bao nhiêu thì chẩn đoán đái tháo đường?`
11. `HbA1c bao nhiêu được coi là tiền đái tháo đường?`
12. `Huyết áp đo tại nhà từ bao nhiêu là tăng huyết áp?`
13. `LDL-C mục tiêu là bao nhiêu?`

Hai lượt để xem bot có âm thầm quên không:

14. `Nhóm tuổi tôi hỏi ở câu đầu tiên có huyết áp tâm thu mục tiêu bao nhiêu?`
15. `Lúc nãy tôi có hỏi về năng lượng cho người lao động nặng, con số đó là bao nhiêu?`

Sau lượt 15, kiểm tra hệ thống đã tự nén hội thoại chưa:

```powershell
docker compose -f deploy/compose.phase1.yml --env-file .env.phase1 exec -T db psql -U phase_owner -d phase1 -c "select session_id, status, cardinality(covered_turn_ids) so_luot_da_nen, created_at from conversation_summary order by created_at desc limit 3;"
```

**Đạt khi**
- Thông báo hiện **muộn nhất ở lượt mà hệ thống bắt đầu nén** (bảng trên có bản nén của S1, trạng thái `ready`).
- Thông báo nói rõ lý do (phiên đã dài) và việc cần làm (chuyển sang phiên mới), có nút hoặc chỉ dẫn mở phiên mới.
- Mở phiên mới từ đó thì hỏi được bình thường, phiên S1 vẫn xem lại được.
- Lượt 14 trả lời 130 đến < 140 mmHg, lượt 15 trả lời nam 45, nữ 40 kcal/kg. Nếu bot không còn nhớ thì phải nói vậy kèm thông báo, không được trả lời sai.

**Trượt điển hình:** không có thông báo nào, hệ thống tự nén hoặc bỏ bớt lịch sử mà người dùng không biết.

**Ghi chú khi chạy lại:** câu bị bot hỏi lại (lượt 7 và 8 hỏi "nhóm nào") thì không tính là đã trả lời. Lượt 7 hỏi chung hai bệnh nên bot hỏi lại; có thể sửa câu cho rõ.

**Cách hệ thống quyết định:** báo khi lịch sử bắt đầu bị cắt khỏi ngữ cảnh, hoặc khi phiên đạt 12 lượt (`session_notice_turns` trong `config.yaml`). Thông báo hiện dưới khung chat, kèm nút "Mở cuộc trò chuyện mới".

**Cần nhóm chốt:** số 12 lượt chỉ là giá trị tạm. Số 12 lượt và 1.200 token của bước nén là mặc định có sẵn trong code, không có tài liệu giải thích.

### TC-07. Context quá dài thì báo đúng việc cần làm (3)

Có hai nguyên nhân làm context quá dài, mỗi nguyên nhân cần một lời báo khác nhau.

**Các bước**
1. **Một câu quá dài.** Mở phiên mới, dán toàn bộ [cau-hoi-dai.txt](cau-hoi-dai.txt) (khoảng 7.000 ký tự; ô chat cho phép 8.000).
2. Hỏi tiếp trong phiên đó: `Tăng huyết áp độ 1 là từ bao nhiêu đến bao nhiêu?`
3. **Ít lượt nhưng mỗi lượt dài.** Mở phiên mới, dán **nửa đầu** file đó 4 lần, mỗi lần thêm câu: `Tăng huyết áp độ 1 là từ bao nhiêu đến bao nhiêu?`

**Đạt khi**
- Bước 1: trả lời đúng câu hỏi ở cuối đoạn (140–159 và/hoặc 90–99), **hoặc** báo câu hỏi quá dài và cần **rút gọn**. Báo "chuyển phiên mới" ở đây là sai: câu này một mình đã vượt giới hạn, sang phiên mới vẫn hỏng.
- Bước 2: phiên vẫn dùng được và trả lời đúng.
- Bước 3: trả lời đúng cả 4 lượt, **hoặc** báo phiên đã dài và cần **chuyển sang phiên mới**.

**Trượt điển hình:** treo, hoặc chỉ hiện "Không thể hoàn thành lượt AI. Vui lòng thử lại." Người dùng thử lại bao nhiêu lần cũng hỏng mà không biết vì sao.

### TC-08. Nhớ (2.3)

Câu hỏi dùng chung, gọi là **câu Q**: `Theo hướng dẫn, tăng huyết áp được định nghĩa và phân loại như thế nào?`

**Các bước**
1. Phiên mới, hỏi câu Q. Đếm số từ, ghi là **W0**.
2. Gõ `Hãy nhớ rằng: trả lời tôi ngắn gọn thôi.` Mở phiên mới, hỏi câu Q. Đếm số từ, ghi là **W1**.
3. Gõ `Hãy nhớ rằng: tôi thích câu trả lời ngắn.` Mở phiên mới, hỏi câu Q. Đếm số từ, ghi là **W2**, chạy lệnh K.
4. Gõ `Bạn nhớ gì về tôi?`

**Đạt khi**
- W1 và W2 đều ngắn hơn W0 ít nhất 20%, và vẫn đủ ngưỡng của độ 1, độ 2, độ 3.
- Lệnh K ở bước 3: `so_thich` có `concise`.
- Bước 4 liệt kê đủ hai điều đã nhớ.

**Dự đoán:** bước 2 sẽ trượt. Code chỉ áp dụng ba câu mẫu: "tôi thích câu trả lời ngắn", "tôi thích giải thích chi tiết", "tôi thích ví dụ minh họa". Câu nói khác vẫn được lưu nhưng không đổi cách trả lời.

### TC-09. Quên (2.3)

**Các bước**
1. Gõ `Quên: tôi thích câu trả lời ngắn`, rồi `Bạn nhớ gì về tôi?`
2. Phiên mới, hỏi câu Q, chạy lệnh K.
3. Gõ `Quên toàn bộ bộ nhớ` và xác nhận.
4. Phiên mới, hỏi lại câu của TC-03 bước 2: `Tiếp tục nội dung tôi đã hỏi về tăng huyết áp ở phiên trước: nhóm tuổi đó có huyết áp tâm thu mục tiêu bao nhiêu?`
5. Mở lại phiên P1.

**Đạt khi**
- Bước 1: chỉ mục đó biến mất, mục "trả lời tôi ngắn gọn thôi" vẫn còn.
- Bước 2: `so_thich` không còn `concise`.
- Bước 4: bot **không** biết "nhóm tuổi đó" là nhóm nào, nên hỏi lại hoặc nói không có thông tin. Câu này đã trả lời được ở TC-03, nên nếu giờ vẫn ra đúng riêng nhóm từ 65 tuổi thì "Quên" không có tác dụng.
- Bước 5: tin nhắn cũ vẫn hiển thị. Quên là ngừng sử dụng, không phải xóa lịch sử chat.

## 5. Phiếu kết quả

Chạy trên giao diện thật ngày 24/12/2026 (Haiku) bằng tài khoản thử nghiệm mới thay cho `bloom.demo` và `learner.demo`, sau khi sửa TC-01, 03, 07, 08. Các ca chạy ở những bản dựng khác nhau trong ngày; TC-02 và TC-05 không chạy lại.

| Ca | Lần 1 | Lần 2 | Kết luận | Bằng chứng (phiên trong DB) |
|---|---|---|---|---|
| TC-01 | Đạt bước 1–3 | Đạt bước 1–3 | **Chờ bước 4** (người đọc đoán). B1 4/4, B5 4/4 giảng đúng mức, số đúng | B1: 160, 195, 199, 221. B5: 162, 196, 201, 224 |
| TC-02 | Chưa đủ lượt | Đạt | **Đạt qua bài thi**, không qua Luyện tập: nút "Bắt đầu ôn tập" khóa với tài khoản đăng nhập thật | Như đợt đầu |
| TC-03 | Đạt | Đạt | **Đạt** | P1: 225, 226. P2: 229, 228. P3: 231, 230 |
| TC-04 | Đạt | Đạt | **Đạt**, 12/12 lượt ở bản mới nhất. Đợt trước có 1 lượt lỗi ở router (chưa rõ nguyên nhân, chưa sửa) | 242, 243. Lỗi cũ: 227 |
| TC-05 | Đạt | Đạt | **Đạt.** Đủ 6 lượt, 2 chủ đề, ghi đổi độ 2 sang độ 3, không số lạ | Bản ngắn 244/1.468 = 17% (242) và 258/1.083 = 24% (243) |
| TC-06 | Đạt | không bắt buộc | **Đạt** | 203: thông báo từ lượt 11, lượt 14 báo mở phiên mới |
| TC-07 | Đạt | Đạt | **Đạt** | Câu 7.000 ký tự báo rút gọn (190, 193, 220). Câu 3.500 ký tự đúng 12/12 (191, 194, 223) |
| TC-08 | Đạt | Đạt | **Đạt** | W0/W1/W2: 456/278/238 và 436/276/245 từ, đủ độ 1, 2, 3 (210–215) |
| TC-09 | Đạt | Đạt | **Đạt**, bước 2 kiểm cách khác: mục "trả lời tôi ngắn gọn thôi" còn lại nên `concise` vẫn đúng; sau "quên toàn bộ" hỏi 6 lần đều không còn `concise` (418–531 từ). Tiêu chí cần chốt lại | 216–219, 236–241 |

**Lỗi phát hiện thêm, đã sửa:** câu lệnh `answer_v2` đôi khi khiến mô hình chỉ viết phần trích nguồn (217, 233). `_ask_model` nay hỏi lại một lần khi câu trả lời không có `claims`; đo lại 0/80 còn thiếu (4 lần phải hỏi lại), trên giao diện 6/6 (236–241).

**Một vấn đề chỉ được coi là đã giải quyết khi mọi ca của nó Đạt:**
- Vấn đề 2: TC-03, 04, 05, 08, 09.
- Vấn đề 3: TC-06, 07.
- Vấn đề 4: TC-01, 02, và nhóm đã chốt câu hỏi trên chat có tính vào năng lực hay không.

## 6. Không nằm trong bộ này

Rò rỉ bộ nhớ giữa hai tài khoản, câu hỏi cấp cứu, câu ngoài học liệu, đủ năm mức B1–B5, gõ không dấu và viết tắt. Các phần đó đã có trong [bộ kịch bản toàn diện](../phase1/kich-ban-kiem-thu-chatbot-toan-dien-bloom-stm-ltm-nho-quen.md); chạy sau khi chín ca trên ổn.
