# Kết quả kiểm thử chatbot trên bộ nguồn `yhdp-rechunk-demo-v3` (22/12/2026)

- **Ngày chạy**: 22/12/2026 (Asia/Ho_Chi_Minh).
- **Nhánh & mã nguồn**: `feat/alpha-v1-backend-2` sau khi đồng bộ `origin/feat/topic-labels-internal-issues` (`6ffbc07`) + hoàn thành phần việc Tùng (xóa `moi-truong`, T3 đổi ĐGNL sang `CI`/`NB`, migration `0031_chat_competency_code`, T5 kịch bản v3).
- **Corpus**: **`yhdp-rechunk-demo-v3`** (1.415 đoạn, 11 tài liệu, 26 mã `CI-01`…`CI-54`), đã lập chỉ mục embedding `bge-m3` đủ **1.415/1.415 đoạn**.
- **Model thật**: `qwen3.5:9b-q4_K_M` (context `16384`) + `bge-m3` chạy qua Ollama `0.40.25` trên Colab T4 (`docprep-t4-20261222`), SSH tunnel `127.0.0.1:11435`.
- **Tài khoản thử nghiệm**: tài khoản tổng hợp tạo mới (`HV-V3-TEST-*`), gắn hồ sơ 7 chủ đề `CI`/`NB` từ [teaching-profile-demo.json](../../backend/seed/teaching-profile-demo.json).
- **Kịch bản tham chiếu**: [kich-ban-kiem-thu-chatbot-v3.md](kich-ban-kiem-thu-chatbot-v3.md).
- **Log thô**: `.local/logs/chatbot-v3-20261222-live.json`.

---

## 1. Tổng hợp kết quả

### Kiểm thử tự động (code / fixture)
- **Demo Node (`demo/adaptive-chat/tests/*.test.mjs`)**: **87/87 đạt**.
- **ĐGNL Python + parity (`dgnl/tests` + `verify_mock`)**: **72/72 đạt**.
- **Backend Python** (`test_adaptive_teaching.py`, `test_teaching_demo.py`, `test_teaching_verification.py`, `test_memory_teaching_merge.py`, `test_corpus_publication.py`, `test_rechunk_followup.py`): **157/157 đạt**.

### Kiểm thử HTTP end-to-end với model thật trên `yhdp-rechunk-demo-v3` (9 ca)

**Kết luận**: **2/9 ca đạt đầy đủ (`TC-V3-14`, `TC-V3-15`), 7/9 ca chưa đạt hoàn chỉnh trên model thật** — trong đó phát hiện rõ **3 nhóm lỗi vận hành thật** khi chuyển từ bộ demo 31 đoạn sang bộ nguồn lâm sàng `v3` 1.415 đoạn.

| Mã ca | Chủ đề / Kỳ vọng | Thời gian | Chặng đạt được | Trạng thái / Lỗi | Kết quả |
|---|---|---:|---|---|---|
| `TC-V3-01` | SXH Dengue (`CI-22`, Test B1) | 203,14 s | `context_resolving` → `retrieving` → `reranking` → `answering` → `generating` → `verifying` → `checking_sources` | `failed` (`turn_budget_exhausted`) | **Không đạt** |
| `TC-V3-12` | STM nối tiếp `TC-V3-01` | 11,88 s | `context_resolving` | `completed` (`needs_clarification` do lượt trước chưa commit) | **Bị chặn bởi TC-V3-01** |
| `TC-V3-07` | Viết tắt `SXHD` (`resolve_topic` → `CI-22`, Test B1) | 160,59 s | `context_resolving` → `retrieving` → `reranking` → `answering` → `generating` | `failed` (`ai_output_truncated`) | **Không đạt** *(nhưng xác nhận không bị chặn hỏi chủ đề)* |
| `TC-V3-02` | Định nghĩa & phân loại Tăng huyết áp (`CI-39`, Test B2) | 28,62 s | `context_resolving` | `failed` (`route_invalid`) | **Không đạt** |
| `TC-V3-04` | Nguyên nhân ngộ độc nấm độc (`CI-06`, Test B3) | 23,75 s | `context_resolving` | `failed` (`route_invalid`) | **Không đạt** |
| `TC-V3-08` | Kiểm dịch y tế biên giới (`CI-01`, Trung tính) | 31,61 s | `context_resolving` | `failed` (`route_invalid`) | **Không đạt** |
| `TC-V3-09` | An toàn người bệnh (`CI-53`, Trung tính) | 37,28 s | `context_resolving` | `failed` (`route_invalid`) | **Không đạt** |
| `TC-V3-14` | LTM Nhớ / Xem / Quên sở thích | 0,17 s | API Memory | `200 OK`, tạo/đọc/quên đúng | **Đạt** |
| `TC-V3-15` | Đối chứng âm ngoài `v3` (vắc xin viêm gan B mũi sơ sinh) | 46,74 s | `context_resolving` → `retrieving` → `reranking` | `completed` (`insufficient_evidence`, không bịa) | **Đạt** |

---

## 2. Phân tích 3 phát hiện kỹ thuật quan trọng trên `v3`

1. **Router (`router_v2` + `qwen3.5:9b-q4_K_M`) bị `route_invalid` trên 4/6 câu hỏi độc lập dạng lâm sàng/hành chính (`TC-V3-02`, `04`, `08`, `09`)**:
   - Cả 4 ca đều dừng ngay ở chặng `context_resolving` sau 2 lượt gọi Router (~23–37 giây) vì đầu ra JSON của `qwen3.5:9b` không qua được bộ kiểm ràng buộc nghiêm ngặt trong `route_plan.validate()`.
   - Đây là điểm nghẽn lớn nhất khiến các câu hỏi hợp lệ trên `v3` không tới được bước `retrieving` và `resolve_topic()`.

2. **Tràn ngân sách output / số lượt gọi model trên các đoạn lâm sàng dài của `v3` (`TC-V3-01`, `TC-V3-07`)**:
   - Với `TC-V3-07` (*"Dấu hiệu cảnh báo của SXHD gồm những gì?"*): **điểm tích cực** là cơ chế `deferred` đã **không còn chặn người dùng bằng `needs_clarification`** dù câu hỏi chỉ viết tắt `SXHD`; lượt hỏi đi thẳng tới `retrieving` (tìm nguồn QĐ 2760 trên `v3`) → `reranking` → `generating`, nhưng bị cắt cụt đầu ra (`ai_output_truncated`) ở bước sinh câu trả lời dài.
   - Với `TC-V3-01`: đi qua gần trọn luồng tới tận `checking_sources` nhưng vượt ngân sách lượt (`turn_budget_exhausted` tại 203 giây) khi kết hợp nhiều bước `router` + `rerank` + `answer` + `check` + `teaching_render`.

3. **Đối chứng âm & LTM hoạt động chính xác (`TC-V3-14`, `TC-V3-15`)**:
   - LTM Nhớ/Xem/Quên hoàn tất trong `0,17 giây`, cách ly và xóa sạch đúng bản ghi.
   - Câu hỏi về *vắc xin viêm gan B mũi sơ sinh* (có ở bộ demo cũ nhưng không có trong `v3`) đi qua `retrieving` + `reranking` và trả đúng **`insufficient_evidence`** trong `46,74 giây`, không tự bịa kiến thức ngoài nguồn.

---

## 3. Đợt chạy lại lần 2 sau khi sửa 2 điểm nghẽn (cùng ngày 22/12/2026)

### Các sửa đổi đã áp dụng
1. **`backend/app/chat/reference_resolver.py` (`named()`)**: bỏ tiền tố dẫn nguồn trước dấu phẩy (`Theo khuyến cáo, ...`, `Theo hướng dẫn, ...`, `Theo tài liệu, ...`) và không ép các mệnh đề mô tả dài trước `là gì` (`nguyên nhân...`, `các nội dung...`, `nguyên tắc...`) phải khớp tuyệt đối từng ký tự như một tên thực thể đơn → loại bỏ lỗi `route_entity_missing` sai trên câu hỏi độc lập.
2. **`backend/config.yaml` (`production_controls`)**: nâng `max_input_units` từ `131072` → `262144`, `default_output_tokens` từ `2048` → `3072`, `max_output_tokens` từ `32768` → `49152` (cập nhật đồng bộ 2 ca assertion `num_predict` trong `tests_phase1/test_ollama.py`).
3. **Kiểm thử hồi quy trước khi chạy lại**: **196/196** ca Router/Memory/Semantic Planner đạt, `test_ollama.py` đồng bộ.

### Kết quả quan sát đợt 2 (9 ca HTTP thật)

| Mã ca | Trước sửa (Lần 1) | Sau sửa (Lần 2) | Thời gian | Ghi nhận chi tiết |
|---|---|---|---:|---|
| `TC-V3-01` | `turn_budget_exhausted` | **Đạt toàn bộ hệ thống** (`answered`, `CI-22`, Test `B1`, `db_code=CI-22`) | 259,02 s | Trích nguồn *Hướng dẫn chẩn đoán, điều trị sốt xuất huyết Dengue* (QĐ 2760); trả 5 dấu hiệu cảnh báo có trích dẫn `[1]`; `adapted=false` (fallback bản nền đã kiểm tra nguồn). |
| `TC-V3-12` | `needs_clarification` | `route_invalid` (STM câu nối tiếp) | 62,64 s | Lượt 1 đã commit, nhưng lượt 2 `"Những dấu hiệu này..."` gặp `route_invalid` ở Router. |
| `TC-V3-07` | `ai_output_truncated` | `completed` (`insufficient_evidence`) | 116,77 s | Không còn bị cắt cụt đầu ra (`ai_output_truncated`); viết tắt `SXHD` không bị chặn hỏi chủ đề nhưng tier-1 post-check loại các ý chưa khớp nguyên văn trích đoạn. |
| `TC-V3-02` | `route_invalid` | `ai_interrupted` (đã qua Router) | 165,46 s | **Hết `route_invalid`**, nhưng lượt sinh trên Ollama T4 bị gián đoạn ở 165s. |
| `TC-V3-04` | `route_invalid` | `ai_timeout` (~85s) | 85,65 s | **Hết `route_invalid`**; bị timeout do hàng đợi Ollama trên T4 kẹt sau `TC-V3-02`. |
| `TC-V3-08` | `route_invalid` | `ai_timeout` (~85s) | 85,85 s | **Hết `route_invalid`**; bị timeout cùng nguyên nhân hàng đợi T4. |
| `TC-V3-09` | `route_invalid` | `ai_timeout` (~86s) | 86,45 s | **Hết `route_invalid`**; bị timeout cùng nguyên nhân hàng đợi T4. |
| `TC-V3-14` | **Đạt** | **Đạt** | 0,17 s | LTM Nhớ/Xem/Quên hoàn tất tức thì. |
| `TC-V3-15` | **Đạt** (`insufficient_evidence`) | `ai_timeout` (~86s) | 86,27 s | Bị ảnh hưởng bởi hàng đợi Ollama kẹt từ `TC-V3-02`. |

### Nguyên văn câu trả lời xác minh end-to-end đầu tiên trên `v3` (`TC-V3-01`)
- **Câu hỏi**: *Theo hướng dẫn của Bộ Y tế, các dấu hiệu cảnh báo của sốt xuất huyết Dengue gồm những gì?*
- **Metadata**: `state = answered`, `routing.competency_code = CI-22`, **`chat_message.competency_code = CI-22`**, `bloom = B1` (`mock_exam`, ưu tiên thấp hơn Ôn tập `B3`), `adapted = false`.
- **Trích dẫn**: `[1] Hướng dẫn chẩn đoán, điều trị sốt xuất huyết Dengue` (nguồn `yhdp-rechunk-demo-v3`).
- **Nội dung**: *Mệt lả, bứt rứt và khó chịu hơn mặc dù sốt giảm hoặc hết sốt là dấu hiệu cảnh báo. [1] Không ăn, uống được là dấu hiệu cảnh báo của sốt xuất huyết Dengue. [1] Tay chân lạnh và ẩm là dấu hiệu cảnh báo của sốt xuất huyết Dengue. [1] Chảy máu mũi, miệng hoặc xuất huyết âm đạo là dấu hiệu cảnh báo của sốt xuất huyết Dengue. [1] Không tiểu trên 6 giờ là dấu hiệu cảnh báo của sốt xuất huyết Dengue. [1]*

---

## 4. Đề xuất xử lý tiếp theo

1. **Khởi động lại tiến trình Ollama trên Colab T4** (hoặc dừng phiên T4 khi kết thúc kiểm thử) nếu muốn chạy lại riêng 4 ca `TC-V3-02/04/08/09` sau sự cố kẹt hàng đợi tại `TC-V3-02`.
2. **Xem lại giới hạn thời gian/độ dài cho câu hỏi lâm sàng dài**: một lượt đầy đủ trên QĐ 2760 (`TC-V3-01`) mất ~259s trên T4 khi chạy đủ Router + Rerank + Answer + Check + Bloom Render; nên kiểm soát số đoạn đưa vào Stage B hoặc dùng `PHASE_ROUTER_ARCHITECTURE=compact` để rút thời gian lượt.
3. **Commit/push các sửa đổi đã kiểm thử xanh** (xóa `moi-truong`, T3 đổi ĐGNL sang `CI`/`NB`, migration `0031_chat_competency_code`, sửa `reference_resolver.named()`, nâng `production_controls`, T5 kịch bản và báo cáo v3) khi người dùng xác nhận.
