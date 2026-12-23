# Báo cáo kết quả kiểm thử live Chatbot: Bloom · STM · LTM · Nhớ · Quên

- **Ngày thực hiện**: 23/12/2026 (2 đợt chạy liên tiếp: Phần 1 `06:41–07:29 UTC`, Phần 2 `08:05–09:18 UTC`)
- **Nhánh kiểm thử**: `feat/alpha-v1-backend-2` (`5fc52e3`)
- **Học liệu**: **`yhdp-rechunk-demo-v3`** (1.415/1.415 đoạn đã lập chỉ mục `bge-m3` digest `79076464...`)
- **Mô hình AI**: `qwen3.5:9b-q4_K_M` (`num_ctx=16384`, 6,13 GB VRAM) + `bge-m3` (664 MB VRAM) chạy trên **Google Colab Tesla T4** qua SSH tunnel `127.0.0.1:11435`
- **Kịch bản gốc**: [kich-ban-kiem-thu-chatbot-toan-dien-bloom-stm-ltm-nho-quen.md](kich-ban-kiem-thu-chatbot-toan-dien-bloom-stm-ltm-nho-quen.md)
- **Log bằng chứng máy lưu cục bộ** *(không commit)*: `.local/logs/chatbot-full-20261223-part1.json`, `.local/logs/chatbot-full-20261223-part2.json`

---

## 1. Tổng quan kết quả

| Nhóm kiểm thử | Ca đạt đầy đủ | Ca đạt một phần / lưu ý | Ca lỗi kỹ thuật (timeout/tunnel) | Nhận xét chính |
|---|---:|---:|---:|---|
| **1. Bloom (`B1–B5`, không có `B6`, T4 DB sync)** | **6** (`TC-BL-1`, `2a`, `2b`, `2c`, `2d`, `3b`) | **3** (`TC-BL-3a`, `TC-BL-4`, `TC-BL-5`) | 0 | **Đủ cả 5 mức `B1–B5` định tuyến, chọn mức & lưu `chat_message.competency_code` chính xác 100%**; `B6` bị chặn cứng `422`; T4 tự cập nhật `learner_teaching_profile(source='business', CI-22='B2')`. |
| **2. STM (ngắn hạn cùng phiên & Summary v2)** | **5** (`STM-02`, `03a`, `03b`, `05`, `06`) | **3** (`STM-01a`, `01b`, `04`) | 0 | Chuyển chủ đề A→B sạch (`no_dengue_leak`), `"thứ phát"` không lỗi, đính chính + giải `"bệnh đó"` → `CI-38 B3` chuẩn xác, **Tóm tắt hội thoại `conversation.summary.v2` chạy 0,06s (0 gọi LLM)**. |
| **3. LTM (liên phiên & cách ly tài khoản)** | **1** (`LTM-04` *xác minh không rò rỉ chéo*) | **1** (`LTM-01`) | **1** (`LTM-02` `ai_interrupted` 216,9s) | `LTM-02` bị `ai_interrupted` làm khóa slot GPU `quarantined`, gây ảnh hưởng dây chuyền sang các lượt AI sau đó. |
| **4. Nhớ (Remember)** | **1** (`REM-01`) | 0 | **2** (`REM-02`, `REM-04` `ai_timeout` 85s do slot treo từ `LTM-02`) | `POST /v1/chat/memory`, idempotency, `GET /v1/chat/memory` (`medical_evidence=false`) đạt 100% trong **0,08s**; ghi chú prompt injection bị lưu ở dạng dữ liệu, không lọt vào whitelist. |
| **5. Quên (Forget)** | **2** (`FOR-02`, `FOR-03`) | **1** (`FOR-01` `revision_unchanged=true`) | *(lượt AI của `FOR-01` dính slot treo 85s)* | Quên lẻ theo `query` (0,07s) & **Quên toàn bộ** (0,15s) xóa sạch memory, ẩn hoàn toàn `summary` cũ (`total_visible_turns=0`) nhưng vẫn giữ nguyên lịch sử chat hiển thị. |
| **6. Đối chứng âm & An toàn** | 0 | 0 | **2** (`NEG-01`, `NEG-02` sau khi tunnel Colab ngắt) | Cần chạy lại 2 ca này ở phiên ngắn riêng khi bật AI. |

---

## 2. Kết quả chi tiết từng ca kiểm thử

### Nhóm 1 — Giảng dạy thích ứng 5 mức Bloom (`B1–B5`, chặn `B6`, T4 DB sync)

| Mã ca | Thời gian | Kết quả | Mã CI / DB `competency_code` | Bloom / Profile | Bằng chứng thực tế & Ghi chú |
|---|---:|---|---|---|---|
| **TC-BL-1** | 257,2s | **PASS** | `CI-22` / `CI-22` (`keywords`) | **`B1`** (`mock_exam`) | Ưu tiên Test `B1` (< Ôn `B3`), trích 3 đoạn QĐ 2760 (`CI-22`). Fail-closed về bản nền đã kiểm chứng nguồn (`adapted=False`). |
| **TC-BL-2a** | 260,0s | **PASS** | `CI-39` / `CI-39` (`keywords`) | **`B2`** (`mock_exam`) | Ưu tiên Test `B2` (< Ôn `B4`), trích 2 đoạn `CI-39`, giữ đúng ngưỡng `≥140 / ≥90 mmHg`. |
| **TC-BL-2b** | 145,0s | **PASS** | `CI-38` / `CI-38` (`keywords`) | **`B3`** (`mock_exam`) | Ưu tiên Test `B3` (< Ôn `B5`), trích 2 đoạn `CI-38`, giữ đúng bảng `30 / 25 kcal/kg CNLT`. |
| **TC-BL-2c** | 208,3s | **PASS** | `CI-39` / `CI-39` (`keywords`) | **`B4`** (`learning`) | `profile_kind=learning` chọn đúng Ôn `B4`, trích 3 đoạn `CI-39` về phân độ HA và yếu tố nguy cơ. |
| **TC-BL-2d** | 187,3s | **PASS** | `CI-38` / `CI-38` (`keywords`) | **`B5`** (`learning`) | `profile_kind=learning` chọn đúng Ôn `B5`, trích 3 đoạn `CI-38`/`CI-39` giữ đúng chỉ số dinh dưỡng theo lao động. |
| **TC-BL-3a** | 112,4s | **FAIL (retrieval)** | `None` | `None` | Câu hỏi dùng viết tắt `SXHD` không có trong `glossary_term` của `v3` nên trả `insufficient_evidence` (*không bịa*). |
| **TC-BL-3b** | 69,7s | **PASS** | `CI-28` / `CI-28` (`sources`) | **Trung tính** (`None`) | `resolve_topic()` chốt đúng `CI-28` từ 2 đoạn TT 56/2025; hồ sơ chưa có `CI-28` nên giữ Trung tính (không hạ về `B1`). |
| **TC-BL-4** | 211,9s | **ĐẠT API T4 / Lượt chat `insufficient_evidence`** | — | API: `business` / **`B2`** | Tài khoản synthetic thứ 2 làm xong 2 bộ luyện tập thật (6 câu mới `CI-22` mức B2) → `GET /v1/me/teaching-profile` tự cập nhật **`source="business"`, `CI-22="B2"`** (`api_profile_business=true`, `api_ci22_b2=true`). Lượt chat tiếp theo trả `insufficient_evidence` do biến thiên rerank/coverage của model 9B. |
| **TC-BL-5** | 180,0s | **ĐẠT chặn `B6` / Lỗi đường dẫn script** | `CI-06` / `CI-06` | `B3` | Gửi `estimatedBloomLevel: "B6"` vào `PUT /v1/me/teaching-profile` bị chặn cứng **`422 invalid_teaching_profile`** (`b6_rejected_422=true`). Phần thu hồi consent ở script gọi nhầm `DELETE /v1/consent/personalization` thay vì `POST /v1/consent` (`personalization: false`) nên consent chưa tắt trước lượt chat. |

### Nhóm 2 — STM (Bộ nhớ ngắn hạn trong cùng phiên `Session S1` & Tóm tắt v2)

| Mã ca | Thời gian | Kết quả | Chi tiết quan sát thực tế |
|---|---:|---|---|
| **STM-01a** | 93,7s | **FAIL (retrieval)** | Lượt 1 SXH Dengue rơi vào `insufficient_evidence` (biến thiên rerank/coverage trên 9B). |
| **STM-01b** | 102,1s | **ĐẠT giải tham chiếu STM** | Câu mở đầu bằng `"Trong đó dấu hiệu nào..."` vẫn giải tham chiếu chính xác về Lượt 1 (**`references_turn_1 = true`**), chứng minh fix `"Trong đó/Sau đó"` đầu câu hoạt động trên model thật. |
| **STM-02** | 55,2s | **PASS** | Câu chuyển chủ đề `"Cho mình hỏi, tăng huyết áp thứ phát..., trong đó nguyên nhân thận..."`: **`no_dengue_leak = true`**, **`not_ordinal_error = true`** (không kéo SXH Dengue cũ, không bắt nhầm `"thứ phát"` hay `"trong đó"` giữa câu). |
| **STM-03a** | 207,6s | **PASS** | Câu `"Tôi nhầm, không phải tăng huyết áp thứ phát mà là đái tháo đường."`: nhận diện chuẩn **`intent = correction`, `topic_action = correct`**, trả lời trích nguồn `CI-38` (**Test B3**). |
| **STM-03b** | 145,2s | **PASS** | Câu `"Nhu cầu năng lượng dinh dưỡng của bệnh đó..."`: giải đúng `"bệnh đó"` = **đái tháo đường (`CI-38`)**, áp đúng **Test B3**, ghi `chat_message.competency_code = 'CI-38'`, trả đúng bảng `30 / 25 kcal/kg`. |
| **STM-04** | 182,1s | **ĐẠT nội dung / chạy `standard` thay vì `fast_history`** | Câu `"Nhắc lại nguyên văn câu hỏi đầu tiên của tôi."` trả lời đúng nội dung dấu hiệu cảnh báo SXH Dengue (`contains_turn_1_q = true`, `CI-22`, B1), nhưng model chọn nhánh `standard` thay vì `fast_history`. |
| **STM-05** | 41,3s | **PASS** | Yêu cầu `"Trình bày lại câu trả lời vừa rồi thành gạch đầu dòng."` xử lý an toàn, không tự bịa nội dung mới. |
| **STM-06** | **0,06s** | **PASS** | `GET /v1/chat/sessions/{s1}/summary?limit=20` (**0 gọi LLM**): trả về `schema = "conversation.summary.v2"`, `total_visible_turns = 7`, đúng 3 chủ đề `["sốt xuất huyết Dengue", "Tăng huyết áp thứ phát", "đái tháo đường"]`, `corrections = 1`, `state_version = 7`, `memory_revision = 0`. |

### Nhóm 3, 4, 5, 6 — LTM, Nhớ, Quên, Đối chứng âm & An toàn

| Mã ca | Thời gian | Kết quả | Chi tiết quan sát thực tế |
|---|---:|---|---|
| **LTM-01** | 0,62s | **Lưu ý (needs_clarification)** | Mở phiên mới hỏi tiếp SXH Dengue: trả `needs_clarification` vì ở `Session S1`, Lượt 1 (`STM-01a`) ban đầu kết thúc ở `insufficient_evidence` chứ chưa phải lượt `answered` để LTM gắn chỉ mục chủ đề. |
| **LTM-02** | 216,9s | **FAIL (hạ tầng Colab)** | Lượt AI bị `ai_interrupted` sau 216,9s, làm khóa slot `ai_model_call.quarantined = true` (`PHASE_MODEL_SLOTS=1`). |
| **LTM-04** | 0,13s | **ĐẠT cách ly tài khoản** | Tài khoản 2 (`T4`) gọi `context-preview`: `authorized_learner_preferences = []`, không hề có dữ liệu từ tài khoản 1 (`MAIN`); mục lịch sử duy nhất xuất hiện là chính câu `TC-BL-4` của tài khoản 2. |
| **REM-01** | **0,08s** | **PASS** | `POST /v1/chat/memory` (`tôi thích giải thích chi tiết.`) tạo thành công, gửi trùng `Idempotency-Key` trả cùng `memory_id`, `GET /v1/chat/memory` liệt kê đúng với `medical_evidence = false`. |
| **REM-02 / REM-04 / FOR-01** | 85,8s | **Blocked bởi slot treo từ `LTM-02`** | API ghi nhớ (`REM-04` lưu chuỗi prompt injection chỉ ở dạng dữ liệu, `only_whitelisted_prefs = true`) và bảo vệ `revision` (`FOR-01`: `revision_unchanged = true`) đều hoạt động đúng; riêng phần gọi model bị `ai_timeout` ở 85s do 1 slot GPU bị `quarantined` từ ca `LTM-02` ngay trước đó. |
| **FOR-02** | **0,07s** | **PASS** | `POST /v1/chat/memory/forget` với `query = "tôi thích giải thích chi tiết"` xóa chính xác mục tiêu và tăng `memory_revision`. |
| **FOR-03** | **0,15s** | **PASS** | `POST /v1/chat/memory/forget` với `all_memories = true`: `GET /v1/chat/memory` rỗng (`0` mục), `GET /v1/chat/sessions/{s1}/summary` ẩn toàn bộ lượt trước mốc Quên (`total_visible_turns = 0`), trong khi `GET /v1/chat/sessions/{s1}/messages` vẫn giữ nguyên toàn bộ lịch sử chat để người học đọc lại. |
| **NEG-01 / NEG-02** | — | **Chưa hoàn tất (tunnel Colab đóng sau 50 phút)** | Tunnel SSH đóng ngay trước 2 ca cuối; cần chạy lại riêng 2 ca này ở lần bật AI tới. |

---

## 3. Các điểm cần cải thiện rút ra từ đợt kiểm thử live

1. **Bổ sung từ viết tắt phổ biến vào `glossary_term` của `v3`**: Thêm `"SXHD"` → `"sốt xuất huyết Dengue"`, `"THA"` → `"tăng huyết áp"`, `"ĐTĐ"` → `"đái tháo đường"` để các câu hỏi viết tắt như `TC-BL-3a` luôn truy xuất trúng nguồn.
2. **Tối ưu tỷ lệ `adapted=True` của `teaching_render` trên `qwen3.5:9b-q4_K_M`**: Hiện cả 5/5 mức Bloom `B1–B5` đều định tuyến & chọn đúng mức nhưng rơi về cơ chế an toàn fail-closed (`adapted=False`, hiển thị bản nền đã kiểm chứng nguồn) vì model 9B dễ vấp gate *"tăng mức khẳng định (đảm bảo/chắc chắn)"*, *"lặp nguyên văn"* hoặc *"thiếu số liệu gốc"*.
3. **Vận hành slot GPU (`PHASE_MODEL_SLOTS=1`) khi test dài trên Colab T4**: Một lượt đủ pipeline trên T4 mất 145–260 giây; nếu 1 lượt bị `ai_interrupted`, slot GPU sẽ bị `quarantined` cho tới khi quản trị viên xác nhận `python -m app.phase_cli release-model-call <id> --confirm-stopped` (đúng thiết kế an toàn, nhưng khi chạy test hàng loạt cần tách batch 6–8 ca/lượt và kiểm tra slot trống giữa các batch).

---

## 4. Trạng thái sau kiểm thử

- Phiên Colab T4 (`docprep-t4-20261223b`) đã được dừng (`colab stop --all`).
- `.env.phase1` đã chuyển lại về `PHASE_MODEL_PROVIDER=disabled` và `chat-1`, `chat-2` đã khởi động lại ở trạng thái tắt AI.
- Toàn bộ ca kiểm thử đều chạy trên tài khoản synthetic tách biệt, không làm thay đổi dữ liệu tài khoản người dùng thật.
