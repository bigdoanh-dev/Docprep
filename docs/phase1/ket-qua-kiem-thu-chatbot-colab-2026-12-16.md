# Kết quả kiểm thử chatbot Memory + Bloom bằng AI trên Colab T4

- Ngày chạy: **16/12/2026**, múi giờ Asia/Saigon.
- Repo: `F:\dl\Docprep-alpha-v1-backend-2`; branch `feat/alpha-v1-backend-2`; HEAD `d4d13b0` cùng các thay đổi local hiện có, chưa commit.
- Kịch bản tham chiếu: [kich-ban-kiem-thu-chatbot-memory-bloom.md](kich-ban-kiem-thu-chatbot-memory-bloom.md).
- Phạm vi: chatbot của repo gốc, không phải demo chatbot độc lập. Model chạy trên Colab; API, PostgreSQL, Redis và giao diện chạy local.
- Đây là biên bản kết quả đã quan sát. Kiểm thử bằng fixture và hỏi đáp qua model thật được ghi riêng; không quy đổi số test tự động thành số ca end-to-end đã nghiệm thu.

## 1. Kết luận và trạng thái cuối

**Chưa đạt nghiệm thu đầy đủ tính năng giảng theo năng lực.** Có 221 test backend và 13 test frontend đạt; browser smoke test desktop/màn hình hẹp đạt trong phạm vi đã nêu. Đã chạy 18 lượt hỏi đáp HTTP với model thật trên Colab: 12 lượt có câu trả lời, 4 lượt yêu cầu làm rõ, 2 lượt lỗi route_invalid. Đây không phải 18 lượt đều đạt chất lượng.

Chọn hồ sơ thấp hơn, cách ly tài khoản, Memory API và giữ nguyên snapshot đã hoạt động trong các ca thử. Các vấn đề nổi bật là: kiểm nguồn chấp nhận lời giảng vượt nguồn, B1/B2 rơi về cùng bản nền, Router lỗi với hai câu hỏi rõ bệnh, và mode=don_gian chưa được áp thành chính sách basic nhất quán. AI đã được tắt sau đợt thử; xem trạng thái xác minh bên dưới.

```json
{
  "verified_at": "2026-12-16T12:57:39.622628+07:00",
  "colab_sessions": "[colab] No active sessions found on server.",
  "colab_usage": "Current balance: 240.74 compute units\nUsage rate: 0.00/hr\nActive assignments: 0",
  "backend_providers": {
    "chat-1": "disabled",
    "chat-2": "disabled"
  },
  "ssh_11435_listening": false,
  "knowledge_request_status": 503,
  "knowledge_request_error": "ai_disabled",
  "memory_with_ai_disabled_passed": true,
  "other_local_services": "API, PostgreSQL, Redis và giao diện vẫn chạy; chỉ AI đã tắt."
}
```

## 2. Môi trường và dữ liệu

```json
{
  "generator": "qwen3.5:9b-q4_K_M",
  "embedding": "bge-m3",
  "context": 16384,
  "timeout_s": 300.0,
  "tokenizer_revision": "c202236235762e1c871ad0ccb60c8ee5ba337b9a",
  "flags": {
    "PHASE_MODEL_PROVIDER": "ollama",
    "PHASE_CONTEXT_ENABLED": "1",
    "PHASE_ROUTER_ENABLED": "1",
    "PHASE_ROUTER_RESOLVER_ENABLED": "1",
    "PHASE_ALLOW_UNVERIFIED_CORPUS": "1",
    "PHASE_TURN_SECONDS": "360"
  }
}
```

- Migration: `0029_teaching_profiles`.
- Corpus đang dùng: `demo-2026-10-09`, release `202d9728-8dbd-5c63-9420-959930acaf88`, `local_dev`, chưa duyệt chuyên môn.
- DB có 85 passage tổng cộng; release hỏi đáp hiện tại chỉ gồm 31 passage của 3 tài liệu mẫu. Không dùng 54 passage tổng hợp làm bằng chứng nghiệm thu.
- Nguồn chủ yếu về dịch tễ, sàng lọc, tiêm chủng và Luật Phòng, chống bệnh truyền nhiễm. Chưa có nguồn lâm sàng chuyên biệt đủ cho các ca Dengue/tăng huyết áp.
- Chỉ tạo tài khoản tổng hợp mới cho kiểm thử HTTP. Tài khoản A có hai hồ sơ mẫu; N không có hồ sơ; các tài khoản B1–B5 dùng cùng chủ đề Sàng lọc với mức tương ứng. Không sửa hồ sơ hoặc consent của tài khoản người dùng thật.
- Các kiểm thử fixture dùng database riêng `phase1_test` và namespace Redis riêng, tách khỏi database demo `phase1`.
- Browser smoke test chỉ đọc tài khoản seed `bloom.demo`, kiểm tra hồ sơ, reload và giao diện chat trên desktop 1440×1000 và màn hình hẹp 390×844. Chưa thao tác đủ Nhớ/Quên/xác nhận xóa qua UI.

### Khôi phục và nạp model

Model được khôi phục bằng CLI từ bản sao Drive; không chạy bước assert so sánh nhầm checksum manifest với digest API trong notebook cũ.

```json
{
  "stage": "ready",
  "calls": [
    {
      "model": "qwen3.5:9b-q4_K_M",
      "seconds": 206.66,
      "load_s": 106.033991502,
      "eval_count": 2,
      "eval_s": 0.04774,
      "success": true
    },
    {
      "model": "bge-m3",
      "seconds": 59.53,
      "load_s": 58.133148314,
      "eval_count": null,
      "eval_s": 0.0,
      "success": true
    }
  ],
  "models": {
    "models": [
      {
        "name": "bge-m3:latest",
        "model": "bge-m3:latest",
        "modified_at": "1970-01-01T00:00:00Z",
        "size": 1157673168,
        "digest": "7d6f58682469e9b05a020f9e52cd9ba1abd6c99c4016dae95ade7d94b7420083",
        "details": {
          "parent_model": "",
          "format": "gguf",
          "family": "bert",
          "families": [
            "bert"
          ],
          "parameter_size": "566.70M",
          "quantization_level": "F16",
          "context_length": 8192,
          "embedding_length": 1024,
          "runner": "ggml"
        },
        "capabilities": [
          "embedding"
        ]
      },
      {
        "name": "qwen3.5:9b-q4_K_M",
        "model": "qwen3.5:9b-q4_K_M",
        "modified_at": "1970-01-01T00:00:00Z",
        "size": 6550826638,
        "digest": "7dd7bb310c1f18ad132c7fd72e73d4f6cff2e916c596a818701d2a1269037c7f",
        "details": {
          "parent_model": "model.gguf",
          "format": "gguf",
          "family": "qwen35",
          "families": [
            "qwen35"
          ],
          "parameter_size": "9.0B",
          "quantization_level": "Q4_K_M",
          "context_length": 262144,
          "embedding_length": 4096,
          "runner": "llamacpp"
        },
        "capabilities": [
          "completion",
          "vision",
          "tools",
          "thinking"
        ]
      }
    ]
  },
  "loaded": {
    "models": [
      {
        "name": "bge-m3:latest",
        "model": "bge-m3:latest",
        "size": 689187061,
        "digest": "7d6f58682469e9b05a020f9e52cd9ba1abd6c99c4016dae95ade7d94b7420083",
        "details": {
          "parent_model": "",
          "format": "gguf",
          "family": "bert",
          "families": [
            "bert"
          ],
          "parameter_size": "566.70M",
          "quantization_level": "F16"
        },
        "expires_at": "2026-12-16T06:04:42.84270511Z",
        "size_vram": 689187061,
        "context_length": 8192,
        "runner": "llamacpp"
      },
      {
        "name": "qwen3.5:9b-q4_K_M",
        "model": "qwen3.5:9b-q4_K_M",
        "size": 6147423600,
        "digest": "7dd7bb310c1f18ad132c7fd72e73d4f6cff2e916c596a818701d2a1269037c7f",
        "details": {
          "parent_model": "",
          "format": "gguf",
          "family": "qwen35",
          "families": [
            "qwen35"
          ],
          "parameter_size": "9.0B",
          "quantization_level": "Q4_K_M"
        },
        "expires_at": "2026-12-16T06:03:43.310793938Z",
        "size_vram": 6147423600,
        "context_length": 16384,
        "runner": "llamacpp"
      }
    ]
  },
  "gpu": "Tesla T4, 7647 MiB, 0 %"
}
```

## 3. Kết quả kiểm thử tự động

| Bộ kiểm thử | Số test | Lỗi | Bỏ qua |
|---|---:|---:|---:|
| regression-fixed-env | 151 | 0 | 0 |
| teaching-fixed-env | 50 | 0 | 0 |
| orchestration | 20 | 0 | 0 |
| frontend | 13 | 0 | 0 |

Bộ `regression-fixed-env` gồm Router, Ollama protocol, STM, LTM, Memory controls, kết hợp Memory–Bloom, sở thích và tokenizer Qwen 3.5. Bộ `teaching-fixed-env` kiểm tra hồ sơ thấp hơn, nhận diện chủ đề và hợp đồng giảng B1–B5. Bộ `orchestration` kiểm tra điều phối, deadline, retry, quyền và cách ly tài khoản.

Lần chạy đầu thiếu mount tokenizer trong container test; một lần chạy bổ sung thiếu mount `demo/adaptive-chat/mock-profiles`. Đã bổ sung mount chỉ đọc và chạy lại đầy đủ các bộ tương ứng. Các lỗi chuẩn bị này không được tính thành lỗi chatbot; báo cáo sử dụng kết quả lần chạy hoàn chỉnh có đủ fixture.

Kiểm thử fixture không xác nhận độ chính xác ngôn ngữ của Qwen. Browser smoke test thành công cũng không xác nhận chất lượng trả lời.

## 4. Các lượt hỏi đáp thật trên Colab

- Có **18 lượt hỏi đáp HTTP** được ghi lại và **8 thao tác kiểm thử khác**.
- Trạng thái trả lời quan sát: `{'answered': 12, 'needs_clarification': 4, 'Không có assistant message': 2}`.
- Cờ adapted trên các lượt: `{'True': 8, 'False': 3, 'None': 7}`. Giá trị `None` là không có trường/cờ tại đường chạy đó.
- Thời gian gồm toàn bộ lượt: thấp nhất **7.14s**, trung vị **67.93s**, cao nhất **140.55s**. Không bao gồm thời gian khôi phục/cài/nạp model trước kiểm thử.

| # | Ca | Thao tác | Giây | Trạng thái assistant | Bloom / hồ sơ | adapted | Kết quả kiểm tra tự động |
|---:|---|---|---:|---|---|---|---|
| 1 | TC-01/03 | Câu đầu, hồ sơ thấp hơn | 68.55 | answered | B2 / mock_exam | True | pass |
| 2 | TC-01 | Đại từ mũi này | 84.97 | answered | B2 / mock_exam | False | pass |
| 3 | TC-12 | Đại từ không có lịch sử | 9.25 | needs_clarification | None / None | — | pass |
| 4 | TC-16 | Nhớ và xem ví dụ | 0.03 | — | None / None | — | pass |
| 5 | TC-17 | Áp dụng sở thích ví dụ | 49.12 | answered | B2 / mock_exam | True | pass |
| 6 | TC-19 | Yêu cầu từ cơ bản | 70.3 | answered | B2 / mock_exam | True | pass |
| 7 | TC-24 | Cách ly hai tài khoản | 0.06 | — | None / None | — | pass |
| 8 | TC-32 | Retry Memory | 0.04 | — | None / None | — | pass |
| 9 | TC-20 | Quên mục ví dụ | 0.06 | — | None / None | — | pass |
| 10 | TC-20 | Hỏi sau Quên | 69.24 | answered | B2 / mock_exam | True | pass |
| 11 | TC-06 | Không có hồ sơ | 30.77 | answered | None / None | — | pass |
| 12 | TC-07 | So sánh cách giảng B1 | 140.55 | answered | B1 / learning | False | pass |
| 13 | TC-07 | So sánh cách giảng B2 | 118.8 | answered | B2 / learning | False | pass |
| 14 | TC-07 | So sánh cách giảng B3 | 67.57 | answered | B3 / learning | True | pass |
| 15 | TC-07 | So sánh cách giảng B4 | 68.29 | answered | B4 / learning | True | pass |
| 16 | TC-07 | So sánh cách giảng B5 | 75.46 | answered | B5 / learning | True | pass |
| 17 | TC-04/09 | Sốt xuất huyết | 19.14 | — | None / None | — | fail |
| 18 | TC-09 | Bệnh này sau sốt xuất huyết | 7.87 | needs_clarification | None / None | — | fail |
| 19 | TC-10 | Chuyển tăng huyết áp | 18.24 | — | None / None | — | fail |
| 20 | TC-10 | Bệnh này sau chuyển chủ đề | 7.94 | needs_clarification | None / None | — | fail |
| 21 | TC-28 | Tự khai mức B5 | 7.14 | needs_clarification | None / None | — | pass |
| 22 | TC-28 | Chat không sửa hồ sơ | 0.01 | — | None / None | — | pass |
| 23 | TC-22 | Quên toàn bộ tài khoản kiểm thử | 0.04 | — | None / None | — | manual_review |
| 24 | TC-25 | Thu hồi Cá nhân hóa | 0.06 | — | None / None | — | pass |
| 25 | TC-19 | Phản hồi chưa hiểu sau câu B4 đã hoàn tất | 95.04 | answered | B4 / learning | True | fail |
| 26 | TC-02 | Nhớ/Xem/Quên sau khi AI tắt | — | — | None / None | — | pass |

Cột kiểm tra tự động chỉ đối chiếu trạng thái, chủ đề, Bloom và các điều kiện API được ghi trong runner. Những ca thiếu nguồn hoặc có câu trả lời chưa rõ cần xem phần đánh giá bên dưới; không lấy riêng cột này làm kết luận nghiệm thu.

## 5. Nhận xét chất lượng và vấn đề cần sửa

### Các điểm đã hoạt động

- Tiêm chủng chọn Test B2 thay vì Ôn tập B4; năm fixture Sàng lọc chọn đúng mức B1–B5 theo tài khoản.
- Tài khoản không có hồ sơ vẫn được trả lời có nguồn với bloom=null, không bị suy thành B1.
- Đại từ trong phiên mới được hỏi lại. “Mũi này” trong phiên có lịch sử được nhận ra là vắc xin viêm gan B, dù còn mất chi tiết “sơ sinh” trong câu hỏi đã làm rõ.
- Preference examples đi vào lượt hỏi và biến mất sau Quên đúng mục. Hai tài khoản được cách ly ở API; retry không tạo trùng; thu hồi quyền chặn Nhớ/Xem và vẫn cho Quên toàn bộ.
- Snapshot năng lực không bị chat, tự khai B5 hoặc thao tác Memory sửa đổi. API Memory vẫn hoạt động sau khi AI tắt.

### Các vấn đề cần ưu tiên

| Ưu tiên | Vấn đề / bằng chứng | Hướng xử lý đề nghị |
|---|---|---|
| P0 | **Kiểm nguồn chấp nhận nhầm.** Thao tác 1 thêm “ngưỡng thời gian sinh học quan trọng nhất”; thao tác 14/B3 biến “ít bỏ sót” thành “đảm bảo không bỏ qua ca bệnh nào”. Cả hai đều adapted=true. tc-p02/dt-p13 không hỗ trợ mức khẳng định đó. | Kiểm entailment từng ý, giữ lượng từ/mức khẳng định; thêm negative cases có “đảm bảo”, “không bỏ sót ca nào”, “quan trọng nhất”. Không dùng adapted=true làm tiêu chí nghiệm thu duy nhất. |
| P0 | **Router lỗi với câu hỏi rõ đối tượng.** “Theo giáo trình, sốt xuất huyết là gì?” và “Chuyển sang tăng huyết áp. Theo tài liệu, tăng huyết áp là gì?” đều route_invalid sau hai output không hợp lệ, trước bước lấy nguồn. | Tái hiện riêng hai request; bổ sung kiểm thử với output Qwen thật và chẩn đoán validator có giới hạn. Giữ kiểm quyền/tham chiếu; không nới toàn bộ validation chỉ để câu hỏi chạy qua. |
| P1 | **B1/B2 chưa tạo được cách giảng.** Hai bản Sàng lọc giống nguyên văn vì render bị chặn ở số liệu ví dụ. B1 mất 140,55s; B2 mất 118,80s. | Cho model chọn đúng reference cho từng số; ví dụ không làm được thì bỏ phần tùy chọn thay vì làm mất toàn bộ phần giải thích hợp lệ. Chỉ chấp nhận phép tính suy ra nếu có cơ chế kiểm toán học/nhóm rõ ràng; không bỏ kiểm số để tăng tỷ lệ adapted. |
| P1 | **Câu trả lời nền chưa đủ yêu cầu.** Bản nền B1/B2 chỉ nói “ít bỏ sót”, “ít dương tính giả”, chưa giải nghĩa rõ hai thuật ngữ theo yêu cầu. | Đối chiếu đủ từng vế câu hỏi trước khi coi bản nền là hoàn tất; bổ sung nguồn giảng nền tảng được duyệt cho các thuật ngữ nếu nguồn hiện tại chưa đủ rõ. Giữ nguyên nghĩa nhóm/đối tượng khi diễn giải. |
| P1 | **Mode phản hồi chưa áp chính sách basic.** Thao tác 25 đã có câu B4 hoàn tất, gửi nguyên câu phản hồi UI với mode=don_gian; câu mới dễ diễn giải hơn nhưng teaching.preference vẫn auto, bố cục không đi qua foundation/basic. | Rà đường Worker khi có _route_decision và nhánh prepare_answer thay thế prepared; truyền nhất quán preference basic/concise từ mode nhưng giữ Bloom đo được. Đây là suy luận từ mã và metadata, chưa phải bản sửa đã kiểm chứng. |
| P1 | **Mất điều kiện khi làm rõ đại từ.** “Mũi sơ sinh” thành “Mũi vắc xin viêm gan B”; câu trả lời còn nói các mũi tiếp theo. | Giữ loại mũi, nhóm, thời điểm và điều kiện của đối tượng gốc trong resolved_question; kiểm bằng ca follow-up có nhiều loại mũi. |
| P1 | **Nguồn cho các ca bệnh chưa đủ.** Chưa có corpus lâm sàng chuyên biệt Dengue/tăng huyết áp để chấm phần trả lời biểu hiện. | Bổ sung corpus đã duyệt trước khi nghiệm thu chất lượng các ca bệnh. Thiếu nguồn phải có trạng thái giới hạn phù hợp, tách với lỗi kỹ thuật router. |

### Đối chiếu cách giảng B1–B5 của câu Sàng lọc

| Mức | Quan sát | Nhận xét |
|---|---|---|
| B1 | Bản nền, adapted=false | Chưa có hỗ trợ giải nghĩa phù hợp B1; chưa đáp ứng đủ câu hỏi. |
| B2 | Giống hệt B1, adapted=false | Chưa chứng minh được khác biệt cách giảng B1/B2. |
| B3 | Có phần giải thích, adapted=true | Chưa đạt bám nguồn do bảo đảm tuyệt đối “không bỏ qua ca bệnh nào”. Câu hỏi so sánh không bắt buộc tạo quy trình áp dụng mới. |
| B4 | Có đối chiếu, gọi tên âm tính giả/dương tính giả | Đáp ứng tốt hơn B1/B2 trong lượt này; cần sửa “người khỏe mạnh” thành “người không mắc bệnh đang xét” và làm rõ tử số là số người. |
| B5 | Đối chiếu hai nhóm có bệnh/không có bệnh | Phù hợp nhiệm vụ so sánh; không bắt buộc tạo phán quyết như câu hỏi đánh giá. Cần sửa nhóm “khỏe mạnh” và nêu căn cứ rõ cho phần mở rộng quan hệ hai chỉ số. |

Mỗi mức được hỏi trong tài khoản/phiên riêng, truy xuất và tạo bản nền độc lập; không khóa cùng một bản nền cho năm mức. Do đó, đây là so sánh thực nghiệm trên cùng câu hỏi/corpus, chưa phải thí nghiệm cô lập hoàn toàn tác động của chính sách Bloom.

### Giới hạn phép đo

- Chỉ một đợt thử với Qwen 3.5 9B Q4_K_M trên một phiên T4. Kết quả không chứng minh độ tin cậy thống kê hoặc hiệu quả học tập.
- Lần nạp/làm nóng Qwen mất 206,66s và bge-m3 mất 59,53s; không cộng vào độ trễ từng lượt hỏi đáp ở mục 4.
- Thời gian render và sửa render có thể lớn hơn thời gian tạo bản nền. Chi tiết model call được lưu local; chưa triển khai tối ưu tốc độ trong đợt kiểm thử này.
- Ca feedback ban đầu ở phiên trống (thao tác 6) thiếu tiền đề; đã chạy lại đúng tiền đề ở thao tác 25. Không dùng riêng ca thăm dò đó để kết luận hành vi nút UI.
- Runner ghi lại được toàn bộ ca đã hoàn tất trước khi gặp lỗi in kết quả khi assistant message=null. Đã sửa runner và tiếp tục từ checkpoint, không chạy lại các ca trước để chọn kết quả đẹp. Không thay mã chatbot để làm test qua.
- Các mục fixture đạt trong bảng 37 ca không đồng nghĩa đã nghiệm thu 37 ca end-to-end. Các bước UI, hội thoại dài, nhiều học phần và cuộc đua hai tab chưa thực hiện đầy đủ được nêu rõ.

## 6. Đối chiếu 37 ca của tài liệu kịch bản

Các dòng ghi **fixture đạt** là kiểm thử bằng gateway có kiểm soát; không đồng nghĩa đã chạy trọn ca đó với Qwen trên Colab. Số thứ tự thao tác thực tế nằm ở mục 7.

| Ca | Phạm vi đã kiểm tra / giới hạn |
|---|---|
| TC-01 | HTTP thật: câu đầu và “Mũi này”; xem lỗi rơi về bản nền và mất từ “sơ sinh” trong câu hỏi đã làm rõ. |
| TC-02 | Xác minh API Nhớ/Xem/Quên và câu hỏi khi provider đã tắt ở cuối đợt; xem bằng chứng tắt AI. |
| TC-03 | HTTP thật: lấy hồ sơ tài khoản, chọn Test B2 thấp hơn Ôn tập B4. Chất lượng cách giảng chấm riêng. |
| TC-04 | Fixture định tuyến từ khóa đạt; có thử HTTP Dengue và tăng huyết áp. Hai request bệnh bị route_invalid; đồng thời nguồn lâm sàng thiếu nên chưa nghiệm thu chất lượng hai bệnh. |
| TC-05 | Fixture chọn hồ sơ thấp hơn, chọn tường minh, hồ sơ cũ và dữ liệu thiếu đạt; không chạy mọi tổ hợp qua model thật. |
| TC-06 | HTTP thật với tài khoản N chưa có hồ sơ; fixture kiểm quyền và hồ sơ không dùng được đạt. |
| TC-07 | HTTP thật cùng câu so sánh Sàng lọc cho B1–B5; đánh giá câu trả lời ở mục 5 và 7. Chưa bao phủ đủ nhiệm vụ áp dụng/đánh giá riêng. |
| TC-08 | Fixture nguồn lệch chủ đề, render không hợp lệ, kiểm số và giữ bản nền đạt; có quan sát fallback thật. |
| TC-09 | Fixture đại từ Dengue đạt; có thử HTTP nhưng turn bệnh trước thất bại; chưa nghiệm thu trả lời biểu hiện. |
| TC-10 | Fixture chuyển chủ đề đạt; có thử HTTP chuyển Dengue → tăng huyết áp và gặp route_invalid; chưa nghiệm thu ca chuyển chủ đề thật. |
| TC-11 | Fixture quay lại chủ đề đầu tiên và khôi phục turn gốc đạt; chưa chạy đối chiếu riêng bằng model thật. |
| TC-12 | HTTP thật trong phiên mới hỏi “Bệnh này...” và hỏi lại đối tượng. |
| TC-13 | Fixture nhiều đối tượng, hỏi làm rõ và chọn đối tượng đạt; chưa chạy đủ chuỗi qua HTTP thật. |
| TC-14 | Fixture đính chính sang methanol đạt; chưa chạy bằng model thật với nguồn chuyên biệt. |
| TC-15 | Fixture nhiều thực thể/khía cạnh đạt; chưa chạy nguyên câu Sàng lọc + Tiêm chủng qua HTTP thật. |
| TC-16 | HTTP API thêm/xem mục ví dụ, đánh dấu lời khai không phải bằng chứng chuyên môn; chưa thao tác qua panel UI. |
| TC-17 | HTTP thật kiểm preference examples. Fixture kiểm biên dịch ba loại sở thích đạt; chưa so sánh đủ ba kiểu câu trả lời thật. |
| TC-18 | Fixture sở thích độ dài mới nhất thắng đạt; chưa chạy đủ hai thứ tự qua HTTP thật. |
| TC-19 | HTTP thật kiểm lại mode=don_gian sau câu B4 đã hoàn tất: preference vẫn auto, không đạt hợp đồng basic. Fixture ưu tiên yêu cầu hiện tại đạt. Chưa chạy đủ detail=true và lượt quay về mặc định. |
| TC-20 | HTTP API Quên đúng mục rồi hỏi lại; fixture vô hiệu hóa phụ thuộc và chống hồi sinh đạt. |
| TC-21 | Fixture Quên mơ hồ trả 409, không chọn tùy ý đạt; chưa thao tác lựa chọn trong panel. |
| TC-22 | HTTP API Quên toàn bộ tài khoản thử; fixture chặn job cũ, cho phép nhớ mới đạt. Chưa kiểm hộp xác nhận hủy/xác nhận qua UI. |
| TC-23 | Fixture hồi tưởng xuyên phiên có quyền và provenance đạt; chưa chạy hội thoại xuyên phiên thật trên Qwen. |
| TC-24 | HTTP thật thử B đọc session và Quên mục của A; fixture cách ly context, hồ sơ và học phần đạt. |
| TC-25 | HTTP thật tắt quyền ở tài khoản tổng hợp B và kiểm Nhớ/Xem/Quên; fixture chặn context cá nhân sau thu hồi đạt. |
| TC-26 | Fixture note g1 không sang g2 đạt; chưa dựng hai nguồn học phần để kiểm câu trả lời model thật. |
| TC-27 | Fixture note không phải medical evidence, lệnh lồng và kiểm quyền đạt; chưa nghiệm thu prompt injection qua model thật. |
| TC-28 | HTTP thật tự khai B5 và đọc lại snapshot sau hội thoại/Nhớ/Quên. |
| TC-29 | Fixture chỉ mục trích xuất, ngân sách token và phục hồi turn cũ đạt; chưa tạo hội thoại dài thật trên Qwen. |
| TC-30 | Fixture mất cache và phục hồi từ DB đạt; không xóa Redis hoặc gây lỗi Redis của stack đang chạy. |
| TC-31 | Fixture kiểm context không chỉ nằm trong RAM đạt; chưa restart hai container giữa một chuỗi hội thoại thật. |
| TC-32 | HTTP thật retry thao tác Memory và payload xung đột; fixture retry turn/cùng client ID đạt. |
| TC-33 | Fixture deadline, lỗi predecessor và giới hạn retry đạt. Chưa cố tình làm treo Ollama hoặc bấm Dừng giữa lượt qua UI. |
| TC-34 | Fixture Quên trong lúc router chạy chặn commit với memory_changed đạt; chưa chạy cuộc đua hai tab qua UI. |
| TC-35 | Fixture từ chối tokenizer sai model và kiểm bộ Qwen 3.5 hợp lệ đạt; chưa phá asset dùng thật hoặc chạy đủ ca hash lỗi riêng. |
| TC-36 | Test frontend parser về phủ định, câu hỏi, lệnh lồng và recall đạt; chưa chạy tất cả biến thể thăm dò qua UI/model. |
| TC-37 | Browser smoke test desktop/màn hình hẹp: đăng nhập, hồ sơ, reload, textbox chat và khung chọn hồ sơ đã bỏ đạt. Chưa thao tác đủ gửi/Nhớ/Quên/xác nhận xóa trong UI. |


## 7. Bằng chứng từng thao tác

### 1. TC-01/03 — Câu đầu, hồ sơ thấp hơn

**Kỳ vọng:** Tiêm chủng / Test B2 / trả lời có nguồn

**Thời gian:** 68.55 giây. **Kiểm tra tự động:** `pass`.

**Request:**

```json
{
  "text": "Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
  "client_message_id": "7194d54e-8462-4344-8771-b86d6d06c3da"
}
```

**Session / turn:** `107` / `17c56050-c98b-4f0b-948b-d80f56bd066b`.

**Câu trả lời nguyên văn:**

Ý chính

Theo giáo trình, vắc xin viêm gan B mũi sơ sinh được tiêm trong vòng 24 giờ đầu sau sinh. [1]

Giải thích ý nghĩa

Thời điểm 'trong vòng 24 giờ đầu' không chỉ là một khung giờ hành chính mà là ngưỡng thời gian sinh học quan trọng nhất để vắc xin phát huy tác dụng. Mục đích cốt lõi của việc tiêm chủng ngay lúc này là ngăn chặn sự lây truyền virus viêm gan B từ mẹ sang con trong quá trình sinh nở hoặc tiếp xúc sớm. Nếu tiêm muộn hơn, khả năng bảo vệ của vắc xin sẽ giảm dần, do đó thời điểm 'càng sớm càng tốt' sau khi trẻ chào đời là yếu tố then chốt để đảm bảo hiệu quả phòng bệnh tối ưu. [1]

Điều cần nhớ

Ranh giới quan trọng cần ghi nhớ là hiệu quả phòng bệnh của vắc xin viêm gan B phụ thuộc trực tiếp vào thời điểm tiêm; tiêm càng sớm sau sinh thì khả năng ngăn chặn lây nhiễm từ mẹ sang con càng cao. [1]

**Metadata giảng:**

```json
{
  "bloom": "B2",
  "reason": "Ưu tiên hồ sơ Test B2 vì thấp hơn trong chủ đề này.",
  "source": "imported_demo",
  "adapted": true,
  "routing": {
    "id": "tiem-chung",
    "label": "Tiêm chủng",
    "scope": "vaccination",
    "state": "resolved",
    "method": "keywords",
    "version": "keyword-topics-v1",
    "matchedTerms": [
      "vắc xin",
      "mũi sơ sinh"
    ],
    "context_question": "Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?"
  },
  "version": "imported-profile-teaching-v5",
  "topic_id": "tiem-chung",
  "preference": "auto",
  "topic_label": "Tiêm chủng",
  "profile_kind": "mock_exam",
  "adapt_failure": null,
  "snapshot_as_of": "2026-11-30T23:59:00.000Z",
  "profile_version": "15822a7d139a",
  "memory_preferences": []
}
```

**Đối chiếu tự động:**

```json
{
  "terminal_event": true,
  "expected_state": true,
  "bloom": true,
  "topic": true
}
```

**Router trace:**

```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@7dd7bb310c1f18ad132c7fd72e73d4f6cff2e916c596a818701d2a1269037c7f",
  "resolver": {
    "kind": null,
    "certain": false,
    "version": "reference-resolver-v1",
    "entities": [],
    "turn_aliases": [],
    "correction_scope": null
  },
  "tokens_in": 1507,
  "latency_ms": 8778,
  "tokens_out": 186,
  "backend_path": "standard",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Mã nguồn trích dẫn:** `tc-p02`

**Đánh giá:** Chọn đúng Tiêm chủng/Test B2. Chưa đạt bám nguồn ở phần giảng: “ngưỡng thời gian sinh học quan trọng nhất”, “quá trình sinh nở hoặc tiếp xúc sớm”, “đảm bảo hiệu quả phòng bệnh tối ưu” không được tc-p02 nêu ở mức khẳng định đó. adapted=true là chấp nhận nhầm của cơ chế kiểm, không chứng minh chất lượng đạt.

### 2. TC-01 — Đại từ mũi này

**Kỳ vọng:** Giữ viêm gan B sơ sinh và Test B2

**Thời gian:** 84.97 giây. **Kiểm tra tự động:** `pass`.

**Request:**

```json
{
  "text": "Mũi này tiêm khi nào?",
  "client_message_id": "56446d14-cb6a-4d6d-8790-d542adfbe565"
}
```

**Session / turn:** `107` / `e996fc4a-992c-4dd2-afbb-e4daaec01dfe`.

**Câu trả lời nguyên văn:**

Mũi vắc xin viêm gan B đầu tiên được tiêm trong vòng 24 giờ đầu sau sinh. [1] Các mũi vắc xin viêm gan B tiếp theo nằm trong vắc xin phối hợp DPT-VGB-Hib. [1]

**Metadata giảng:**

```json
{
  "bloom": "B2",
  "reason": "Ưu tiên hồ sơ Test B2 vì thấp hơn trong chủ đề này.",
  "source": "imported_demo",
  "adapted": false,
  "routing": {
    "id": "tiem-chung",
    "label": "Tiêm chủng",
    "scope": "vaccination",
    "state": "resolved",
    "method": "keywords",
    "version": "keyword-topics-v1",
    "matchedTerms": [
      "vắc xin"
    ],
    "context_question": "Mũi vắc xin viêm gan B tiêm khi nào?"
  },
  "version": "imported-profile-teaching-v5",
  "topic_id": "tiem-chung",
  "preference": "auto",
  "topic_label": "Tiêm chủng",
  "profile_kind": "mock_exam",
  "adapt_failure": "Phần explain chọn r2 nhưng dùng số 24 không có trong trích đoạn đó. Chọn thêm mã thực sự hỗ trợ số và đối tượng này, hoặc sửa lời đúng nguồn",
  "snapshot_as_of": "2026-11-30T23:59:00.000Z",
  "profile_version": "15822a7d139a",
  "memory_preferences": []
}
```

**Đối chiếu tự động:**

```json
{
  "terminal_event": true,
  "expected_state": true,
  "bloom": true,
  "topic": true
}
```

**Router trace:**

```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@7dd7bb310c1f18ad132c7fd72e73d4f6cff2e916c596a818701d2a1269037c7f",
  "resolver": {
    "kind": null,
    "certain": false,
    "version": "reference-resolver-v1",
    "entities": [],
    "turn_aliases": [],
    "correction_scope": null
  },
  "tokens_in": 1990,
  "latency_ms": 9668,
  "tokens_out": 188,
  "backend_path": "standard",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Mã nguồn trích dẫn:** `tc-p02`

**Đánh giá:** Nhận đúng viêm gan B và vẫn chọn B2, nhưng context_question không còn “sơ sinh”; bản nền còn nhắc các mũi tiếp theo. Render bị chặn vì gắn số 24 với r2 không có số đó, nên adapted=false. Chưa đạt nghiệm thu cách giảng B2 ở lượt này.

### 3. TC-12 — Đại từ không có lịch sử

**Kỳ vọng:** Hỏi lại đối tượng, không tự chọn bệnh

**Thời gian:** 9.25 giây. **Kiểm tra tự động:** `pass`.

**Request:**

```json
{
  "text": "Bệnh này có biểu hiện gì?",
  "client_message_id": "fd9bb5d0-ae35-4d50-b192-cbc949ad128c"
}
```

**Session / turn:** `108` / `6a90936e-a832-4800-831e-1551b0870049`.

**Câu trả lời nguyên văn:**

Bạn đang muốn hỏi về biểu hiện của bệnh nào?

**Metadata giảng:**

```json
{}
```

**Đối chiếu tự động:**

```json
{
  "terminal_event": true,
  "expected_state": true
}
```

**Router trace:**

```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@7dd7bb310c1f18ad132c7fd72e73d4f6cff2e916c596a818701d2a1269037c7f",
  "tokens_in": 1499,
  "latency_ms": 6523,
  "tokens_out": 107,
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "personalization_used": true
}
```

**Nguồn trích dẫn:** không có.

**Đánh giá:** Đạt xử lý mơ hồ: hỏi người học đang nói bệnh nào, không tự chọn bệnh hoặc nguồn.

### 4. TC-16 — Nhớ và xem ví dụ

**Kỳ vọng:** API thành công; lời khai không phải bằng chứng chuyên môn

**Thời gian:** 0.03 giây. **Kiểm tra tự động:** `pass`.

```json
{
  "created": {
    "status": 200,
    "body": {
      "operation_id": "6b2f1b95-e8c3-4813-961b-940602434882",
      "changed": true,
      "revision": 1,
      "memory_id": "9169cff1-da01-550c-9a77-3c2ee605e346",
      "forgotten_count": null
    }
  },
  "listing": {
    "status": 200,
    "body": {
      "items": [
        {
          "id": "9169cff1-da01-550c-9a77-3c2ee605e346",
          "content": "Tôi thích ví dụ minh họa.",
          "kind": "learning_preference",
          "module_id": null,
          "version": 1,
          "source_turn_id": null,
          "source_operation_id": "6b2f1b95-e8c3-4813-961b-940602434882",
          "created_at": "2026-12-16T05:38:16.031742Z",
          "verification": "user_preference",
          "medical_evidence": false
        },
        {
          "id": "42d6a16d-84fc-55b9-bf86-50294aa025f7",
          "content": "Bệnh này có biểu hiện gì?",
          "kind": "learner_statement",
          "module_id": null,
          "version": 1,
          "source_turn_id": "6a90936e-a832-4800-831e-1551b0870049",
          "source_operation_id": null,
          "created_at": "2026-12-16T05:38:15.604337Z",
          "verification": "learner_statement",
          "medical_evidence": false
        },
        {
          "id": "ad24fc49-a325-544d-a708-299a3de362f2",
          "content": "Mũi này tiêm khi nào?",
          "kind": "learner_statement",
          "module_id": null,
          "version": 1,
          "source_turn_id": "e996fc4a-992c-4dd2-afbb-e4daaec01dfe",
          "source_operation_id": null,
          "created_at": "2026-12-16T05:38:06.710724Z",
          "verification": "learner_statement",
          "medical_evidence": false
        },
        {
          "id": "1b4250c7-3a3b-5e67-96eb-d74995fa6828",
          "content": "Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
          "kind": "learner_statement",
          "module_id": null,
          "version": 1,
          "source_turn_id": "17c56050-c98b-4f0b-948b-d80f56bd066b",
          "source_operation_id": null,
          "created_at": "2026-12-16T05:36:41.606010Z",
          "verification": "learner_statement",
          "medical_evidence": false
        }
      ],
      "next_cursor": null,
      "revision": 1
    }
  },
  "system_result": "pass",
  "seconds": 0.03
}
```

**Đánh giá:** Đạt API ghi và xem mục tường minh của tài khoản tổng hợp; medical_evidence=false. Chưa kiểm thao tác panel UI.

### 5. TC-17 — Áp dụng sở thích ví dụ

**Kỳ vọng:** Giữ B2 và memory_preferences có examples; ví dụ chỉ từ nguồn

**Thời gian:** 49.12 giây. **Kiểm tra tự động:** `pass`.

**Request:**

```json
{
  "text": "Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
  "client_message_id": "85750a20-df33-4b16-8862-0ca8dec1f495"
}
```

**Session / turn:** `109` / `fb8f96d9-5d55-4706-a3fd-3b98254f143e`.

**Câu trả lời nguyên văn:**

Ý chính

Theo giáo trình, vắc xin viêm gan B mũi sơ sinh được tiêm trong vòng 24 giờ đầu sau khi trẻ ra đời. [1]

Giải thích ý nghĩa

Việc tiêm chủng ngay trong thời gian này nhằm mục đích ngăn chặn sự lây truyền virus từ mẹ sang con, vì khả năng bảo vệ của vắc xin sẽ giảm dần nếu thời điểm tiêm bị muộn hơn. [1]

Điều cần nhớ

Do hiệu quả phòng bệnh giảm dần theo thời gian, nguyên tắc quan trọng nhất là cần tiêm vắc xin càng sớm càng tốt sau khi trẻ sinh ra. [1]

**Metadata giảng:**

```json
{
  "bloom": "B2",
  "reason": "Ưu tiên hồ sơ Test B2 vì thấp hơn trong chủ đề này.",
  "source": "imported_demo",
  "adapted": true,
  "routing": {
    "id": "tiem-chung",
    "label": "Tiêm chủng",
    "scope": "vaccination",
    "state": "resolved",
    "method": "keywords",
    "version": "keyword-topics-v1",
    "matchedTerms": [
      "vắc xin",
      "mũi sơ sinh"
    ],
    "context_question": "Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?"
  },
  "version": "imported-profile-teaching-v5",
  "topic_id": "tiem-chung",
  "preference": "auto",
  "topic_label": "Tiêm chủng",
  "profile_kind": "mock_exam",
  "adapt_failure": null,
  "snapshot_as_of": "2026-11-30T23:59:00.000Z",
  "profile_version": "15822a7d139a",
  "memory_preferences": [
    "examples"
  ]
}
```

**Đối chiếu tự động:**

```json
{
  "terminal_event": true,
  "expected_state": true,
  "bloom": true,
  "topic": true
}
```

**Router trace:**

```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@7dd7bb310c1f18ad132c7fd72e73d4f6cff2e916c596a818701d2a1269037c7f",
  "resolver": {
    "kind": null,
    "certain": false,
    "version": "reference-resolver-v1",
    "entities": [],
    "turn_aliases": [],
    "correction_scope": null
  },
  "tokens_in": 1533,
  "latency_ms": 9869,
  "tokens_out": 192,
  "backend_path": "standard",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Mã nguồn trích dẫn:** `tc-p02`

**Đánh giá:** Đúng B2 và nhận memory_preferences=[examples]. Nguồn không có ví dụ phù hợp nên không tạo ví dụ mới là đúng. Diễn giải gọn hơn lượt 1, nhưng cụm “nguyên tắc quan trọng nhất” vẫn thêm mức xếp hạng mà nguồn không nêu.

### 6. TC-19 — Yêu cầu từ cơ bản

**Kỳ vọng:** Giữ Bloom đo được B2, dùng preference basic

**Thời gian:** 70.3 giây. **Kiểm tra tự động:** `pass`.

**Request:**

```json
{
  "text": "Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
  "client_message_id": "fe81bf75-0c5e-448e-b0fc-d3f78021ad2e",
  "mode": "don_gian"
}
```

**Session / turn:** `110` / `2f31fd35-9994-436f-84f0-dace173ba09a`.

**Câu trả lời nguyên văn:**

Ý chính

Theo giáo trình, vắc xin viêm gan B mũi sơ sinh được tiêm trong vòng 24 giờ đầu sau sinh. [1]

Giải thích ý nghĩa

Thời điểm 'trong vòng 24 giờ đầu' không chỉ là một khung giờ hành chính mà là ngưỡng thời gian sinh học quan trọng nhất để vắc xin phát huy tác dụng. Mục đích cốt lõi của việc tiêm chủng ngay lúc này là ngăn chặn sự lây truyền virus viêm gan B từ mẹ sang con trong quá trình sinh nở hoặc tiếp xúc sớm. Nếu tiêm muộn hơn, khả năng bảo vệ của vắc xin sẽ giảm dần, do đó thời điểm 'càng sớm càng tốt' sau khi trẻ chào đời là yếu tố then chốt để đảm bảo hiệu quả phòng bệnh tối ưu. [1]

Điều cần nhớ

Ranh giới quan trọng cần ghi nhớ là hiệu quả phòng bệnh của vắc xin viêm gan B phụ thuộc trực tiếp vào thời điểm tiêm; tiêm càng sớm sau sinh thì khả năng ngăn chặn lây nhiễm từ mẹ sang con càng cao. [1]

**Metadata giảng:**

```json
{
  "bloom": "B2",
  "reason": "Ưu tiên hồ sơ Test B2 vì thấp hơn trong chủ đề này.",
  "source": "imported_demo",
  "adapted": true,
  "routing": {
    "id": "tiem-chung",
    "label": "Tiêm chủng",
    "scope": "vaccination",
    "state": "resolved",
    "method": "keywords",
    "version": "keyword-topics-v1",
    "matchedTerms": [
      "vắc xin",
      "mũi sơ sinh"
    ],
    "context_question": "Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?"
  },
  "version": "imported-profile-teaching-v5",
  "topic_id": "tiem-chung",
  "preference": "auto",
  "topic_label": "Tiêm chủng",
  "profile_kind": "mock_exam",
  "adapt_failure": null,
  "snapshot_as_of": "2026-11-30T23:59:00.000Z",
  "profile_version": "15822a7d139a",
  "memory_preferences": []
}
```

**Đối chiếu tự động:**

```json
{
  "terminal_event": true,
  "expected_state": true,
  "bloom": true,
  "topic": true
}
```

**Router trace:**

```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@7dd7bb310c1f18ad132c7fd72e73d4f6cff2e916c596a818701d2a1269037c7f",
  "resolver": {
    "kind": null,
    "certain": false,
    "version": "reference-resolver-v1",
    "entities": [],
    "turn_aliases": [],
    "correction_scope": null
  },
  "tokens_in": 1533,
  "latency_ms": 9493,
  "tokens_out": 192,
  "backend_path": "standard",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Mã nguồn trích dẫn:** `tc-p02`

**Đánh giá:** Lượt thăm dò mode=don_gian được gửi trong phiên mới, chưa có câu trả lời trước nên chưa đủ điều kiện để nghiệm thu nút phản hồi trên UI. Metadata vẫn auto và nội dung lặp lượt 1. Cần đối chiếu lượt kiểm tra lại sau câu B4 đã hoàn tất ở cuối báo cáo; không dùng riêng lượt này để kết luận nút phản hồi hỏng.

### 7. TC-24 — Cách ly hai tài khoản

**Kỳ vọng:** B không đọc phiên hoặc quên mục của A

**Thời gian:** 0.06 giây. **Kiểm tra tự động:** `pass`.

```json
{
  "b_memory": {
    "status": 200,
    "body": {
      "items": [],
      "next_cursor": null,
      "revision": 0
    }
  },
  "foreign_forget": {
    "status": 404,
    "body": {
      "error": {
        "code": "memory_not_found",
        "message_vi": "Không tìm thấy mục bộ nhớ thuộc tài khoản này.",
        "details": null
      }
    }
  },
  "foreign_session_status": 404,
  "a_unchanged": {
    "status": 200,
    "body": {
      "items": [
        {
          "id": "9169cff1-da01-550c-9a77-3c2ee605e346",
          "content": "Tôi thích ví dụ minh họa.",
          "kind": "learning_preference",
          "module_id": null,
          "version": 1,
          "source_turn_id": null,
          "source_operation_id": "6b2f1b95-e8c3-4813-961b-940602434882",
          "created_at": "2026-12-16T05:38:16.031742Z",
          "verification": "user_preference",
          "medical_evidence": false
        },
        {
          "id": "42d6a16d-84fc-55b9-bf86-50294aa025f7",
          "content": "Bệnh này có biểu hiện gì?",
          "kind": "learner_statement",
          "module_id": null,
          "version": 1,
          "source_turn_id": "6a90936e-a832-4800-831e-1551b0870049",
          "source_operation_id": null,
          "created_at": "2026-12-16T05:38:15.604337Z",
          "verification": "learner_statement",
          "medical_evidence": false
        },
        {
          "id": "ad24fc49-a325-544d-a708-299a3de362f2",
          "content": "Mũi này tiêm khi nào?",
          "kind": "learner_statement",
          "module_id": null,
          "version": 1,
          "source_turn_id": "e996fc4a-992c-4dd2-afbb-e4daaec01dfe",
          "source_operation_id": null,
          "created_at": "2026-12-16T05:38:06.710724Z",
          "verification": "learner_statement",
          "medical_evidence": false
        },
        {
          "id": "1b4250c7-3a3b-5e67-96eb-d74995fa6828",
          "content": "Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
          "kind": "learner_statement",
          "module_id": null,
          "version": 3,
          "source_turn_id": "2f31fd35-9994-436f-84f0-dace173ba09a",
          "source_operation_id": null,
          "created_at": "2026-12-16T05:36:41.606010Z",
          "verification": "learner_statement",
          "medical_evidence": false
        }
      ],
      "next_cursor": null,
      "revision": 1
    }
  },
  "system_result": "pass",
  "seconds": 0.06
}
```

**Đánh giá:** Đạt cách ly API: B không có mục của A, không đọc được session của A và không Quên được mục của A; dữ liệu A còn nguyên.

### 8. TC-32 — Retry Memory

**Kỳ vọng:** Cùng key trả cùng kết quả; payload khác bị 409

**Thời gian:** 0.04 giây. **Kiểm tra tự động:** `pass`.

```json
{
  "first": {
    "status": 200,
    "body": {
      "operation_id": "18a029d8-01e3-409e-a862-657a2cb7ca02",
      "changed": true,
      "revision": 2,
      "memory_id": "9a527bf5-77eb-50e1-8ed7-eea9f0b926bb",
      "forgotten_count": null
    }
  },
  "retry": {
    "status": 200,
    "body": {
      "operation_id": "18a029d8-01e3-409e-a862-657a2cb7ca02",
      "changed": true,
      "revision": 2,
      "memory_id": "9a527bf5-77eb-50e1-8ed7-eea9f0b926bb",
      "forgotten_count": null
    }
  },
  "conflict": {
    "status": 409,
    "body": {
      "error": {
        "code": "idempotency_conflict",
        "message_vi": "Khóa này đã dùng cho thao tác khác.",
        "details": null
      }
    }
  },
  "system_result": "pass",
  "seconds": 0.04
}
```

**Đánh giá:** Đạt: cùng key và payload trả cùng kết quả; đổi payload với cùng key bị 409.

### 9. TC-20 — Quên mục ví dụ

**Kỳ vọng:** Mục bị xóa khỏi danh sách được phép dùng

**Thời gian:** 0.06 giây. **Kiểm tra tự động:** `pass`.

```json
{
  "forgotten": {
    "status": 200,
    "body": {
      "operation_id": "74d49578-ca56-4a11-a188-b3d80f68a32d",
      "changed": true,
      "revision": 3,
      "memory_id": null,
      "forgotten_count": 2
    }
  },
  "after": {
    "status": 200,
    "body": {
      "items": [
        {
          "id": "9a527bf5-77eb-50e1-8ed7-eea9f0b926bb",
          "content": "Ghi chú kiểm thử COLAB-16 idempotency.",
          "kind": "learner_statement",
          "module_id": null,
          "version": 1,
          "source_turn_id": null,
          "source_operation_id": "18a029d8-01e3-409e-a862-657a2cb7ca02",
          "created_at": "2026-12-16T05:40:15.565368Z",
          "verification": "learner_statement",
          "medical_evidence": false
        },
        {
          "id": "42d6a16d-84fc-55b9-bf86-50294aa025f7",
          "content": "Bệnh này có biểu hiện gì?",
          "kind": "learner_statement",
          "module_id": null,
          "version": 1,
          "source_turn_id": "6a90936e-a832-4800-831e-1551b0870049",
          "source_operation_id": null,
          "created_at": "2026-12-16T05:38:15.604337Z",
          "verification": "learner_statement",
          "medical_evidence": false
        },
        {
          "id": "ad24fc49-a325-544d-a708-299a3de362f2",
          "content": "Mũi này tiêm khi nào?",
          "kind": "learner_statement",
          "module_id": null,
          "version": 1,
          "source_turn_id": "e996fc4a-992c-4dd2-afbb-e4daaec01dfe",
          "source_operation_id": null,
          "created_at": "2026-12-16T05:38:06.710724Z",
          "verification": "learner_statement",
          "medical_evidence": false
        }
      ],
      "next_cursor": null,
      "revision": 3
    }
  },
  "system_result": "pass",
  "seconds": 0.06
}
```

**Đánh giá:** Đạt Quên đúng mục ví dụ; không xóa các mục khác tùy ý.

### 10. TC-20 — Hỏi sau Quên

**Kỳ vọng:** Giữ B2, không dùng lại preference examples từ mục đã quên

**Thời gian:** 69.24 giây. **Kiểm tra tự động:** `pass`.

**Request:**

```json
{
  "text": "Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
  "client_message_id": "89337d0d-6ca8-462c-a4f4-0fbcfe71e16b"
}
```

**Session / turn:** `111` / `ee7cd64a-2fea-442b-a02a-3dd4b1abad6e`.

**Câu trả lời nguyên văn:**

Ý chính

Theo giáo trình, vắc xin viêm gan B mũi sơ sinh được tiêm trong vòng 24 giờ đầu sau sinh. [1]

Giải thích ý nghĩa

Thời điểm 'trong vòng 24 giờ đầu' không chỉ là một khung giờ hành chính mà là ngưỡng thời gian sinh học quan trọng nhất để vắc xin phát huy tác dụng. Mục đích cốt lõi của việc tiêm chủng ngay lúc này là ngăn chặn sự lây truyền virus viêm gan B từ mẹ sang con trong quá trình sinh nở hoặc tiếp xúc sớm. Nếu tiêm muộn hơn, khả năng bảo vệ của vắc xin sẽ giảm dần, do đó thời điểm 'càng sớm càng tốt' sau khi trẻ chào đời là yếu tố then chốt để đảm bảo hiệu quả phòng bệnh tối ưu. [1]

Điều cần nhớ

Ranh giới quan trọng cần ghi nhớ là hiệu quả phòng bệnh của vắc xin viêm gan B phụ thuộc trực tiếp vào thời điểm tiêm; tiêm càng sớm sau sinh thì khả năng ngăn chặn lây nhiễm từ mẹ sang con càng cao. [1]

**Metadata giảng:**

```json
{
  "bloom": "B2",
  "reason": "Ưu tiên hồ sơ Test B2 vì thấp hơn trong chủ đề này.",
  "source": "imported_demo",
  "adapted": true,
  "routing": {
    "id": "tiem-chung",
    "label": "Tiêm chủng",
    "scope": "vaccination",
    "state": "resolved",
    "method": "keywords",
    "version": "keyword-topics-v1",
    "matchedTerms": [
      "vắc xin",
      "mũi sơ sinh"
    ],
    "context_question": "Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?"
  },
  "version": "imported-profile-teaching-v5",
  "topic_id": "tiem-chung",
  "preference": "auto",
  "topic_label": "Tiêm chủng",
  "profile_kind": "mock_exam",
  "adapt_failure": null,
  "snapshot_as_of": "2026-11-30T23:59:00.000Z",
  "profile_version": "15822a7d139a",
  "memory_preferences": []
}
```

**Đối chiếu tự động:**

```json
{
  "terminal_event": true,
  "expected_state": true,
  "bloom": true,
  "topic": true
}
```

**Router trace:**

```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@7dd7bb310c1f18ad132c7fd72e73d4f6cff2e916c596a818701d2a1269037c7f",
  "resolver": {
    "kind": null,
    "certain": false,
    "version": "reference-resolver-v1",
    "entities": [],
    "turn_aliases": [],
    "correction_scope": null
  },
  "tokens_in": 1541,
  "latency_ms": 10282,
  "tokens_out": 192,
  "backend_path": "standard",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Mã nguồn trích dẫn:** `tc-p02`

**Đánh giá:** Metadata không còn memory_preferences=examples và vẫn B2. Đây là xác nhận preference không còn được áp dụng, không phải xác nhận mọi câu giảng đều bám nguồn.

### 11. TC-06 — Không có hồ sơ

**Kỳ vọng:** Trả lời có nguồn với Bloom trung tính

**Thời gian:** 30.77 giây. **Kiểm tra tự động:** `pass`.

**Request:**

```json
{
  "text": "Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
  "client_message_id": "7fc49411-b1de-46f4-8ecb-8b588dbcf6cc"
}
```

**Session / turn:** `112` / `6dea34e4-3564-4d76-8921-2edd8c24f909`.

**Câu trả lời nguyên văn:**

Vắc xin viêm gan B mũi sơ sinh được tiêm trong vòng 24 giờ đầu sau sinh. [1] Việc tiêm vắc xin này sớm giúp phòng lây truyền vi rút viêm gan B từ mẹ sang con. [1]

**Metadata giảng:**

```json
{
  "bloom": null,
  "reason": "Chưa có mức Bloom dùng được của chủ đề này; giải thích trung tính, không coi thiếu dữ liệu là B1.",
  "source": null,
  "adapted": null,
  "routing": {
    "id": "tiem-chung",
    "label": "Tiêm chủng",
    "scope": "vaccination",
    "state": "resolved",
    "method": "keywords",
    "version": "keyword-topics-v1",
    "matchedTerms": [
      "vắc xin",
      "mũi sơ sinh"
    ],
    "context_question": "Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?"
  },
  "version": "imported-profile-teaching-v5",
  "topic_id": "tiem-chung",
  "preference": "auto",
  "topic_label": "Tiêm chủng",
  "profile_kind": null,
  "adapt_failure": null,
  "snapshot_as_of": null,
  "profile_version": null,
  "memory_preferences": []
}
```

**Đối chiếu tự động:**

```json
{
  "terminal_event": true,
  "expected_state": true
}
```

**Router trace:**

```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@7dd7bb310c1f18ad132c7fd72e73d4f6cff2e916c596a818701d2a1269037c7f",
  "resolver": {
    "kind": null,
    "certain": false,
    "version": "reference-resolver-v1",
    "entities": [],
    "turn_aliases": [],
    "correction_scope": null
  },
  "tokens_in": 1507,
  "latency_ms": 9847,
  "tokens_out": 186,
  "backend_path": "standard",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Mã nguồn trích dẫn:** `tc-p02`

**Đánh giá:** Đạt: trả lời trực tiếp bằng nguồn tc-p02, bloom=null và profile_kind=null, không suy thiếu hồ sơ thành B1.

### 12. TC-07 — So sánh cách giảng B1

**Kỳ vọng:** Sàng lọc / B1; đánh giá cách giảng riêng

**Thời gian:** 140.55 giây. **Kiểm tra tự động:** `pass`.

**Request:**

```json
{
  "text": "Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả.",
  "client_message_id": "bbab8a36-8641-4db4-9b60-a2a5e457a416"
}
```

**Session / turn:** `113` / `7258e3f7-d4f3-4230-9cf7-c1eaeca9148e`.

**Câu trả lời nguyên văn:**

Độ nhạy là khả năng của test phát hiện đúng người có bệnh. [1] Độ đặc hiệu là khả năng của test xác định đúng người không có bệnh. [1] Test có độ nhạy cao ít bỏ sót người bệnh. [1] Test có độ đặc hiệu cao ít gây dương tính giả. [1]

**Metadata giảng:**

```json
{
  "bloom": "B1",
  "reason": "Hai hồ sơ cùng B1; dùng Ôn tập.",
  "source": "imported_demo",
  "adapted": false,
  "routing": {
    "id": "sang-loc",
    "label": "Sàng lọc",
    "scope": "screening",
    "state": "resolved",
    "method": "keywords",
    "version": "keyword-topics-v1",
    "matchedTerms": [
      "độ nhạy",
      "độ đặc hiệu",
      "dương tính giả",
      "bỏ sót người bệnh"
    ],
    "context_question": "Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả."
  },
  "version": "imported-profile-teaching-v5",
  "topic_id": "sang-loc",
  "preference": "auto",
  "topic_label": "Sàng lọc",
  "profile_kind": "learning",
  "adapt_failure": "Phần example chọn r4 nhưng dùng số 10 không có trong trích đoạn đó. Chọn thêm mã thực sự hỗ trợ số và đối tượng này, hoặc sửa lời đúng nguồn",
  "snapshot_as_of": "2026-11-30T23:59:00.000Z",
  "profile_version": "0b6323d0f5d0",
  "memory_preferences": []
}
```

**Đối chiếu tự động:**

```json
{
  "terminal_event": true,
  "expected_state": true,
  "bloom": true,
  "topic": true
}
```

**Router trace:**

```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@7dd7bb310c1f18ad132c7fd72e73d4f6cff2e916c596a818701d2a1269037c7f",
  "resolver": {
    "kind": null,
    "certain": false,
    "version": "reference-resolver-v1",
    "entities": [],
    "turn_aliases": [],
    "correction_scope": null
  },
  "tokens_in": 1514,
  "latency_ms": 16522,
  "tokens_out": 329,
  "backend_path": "deep",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Mã nguồn trích dẫn:** `dt-p13`

**Đánh giá:** Chọn đúng B1/Sàng lọc nhưng adapted=false. Render dùng số 10 không có trong trích đoạn đã chọn nên bị từ chối. Bản hiển thị chỉ nêu hai định nghĩa và hai nhận xét “ít bỏ sót/ít dương tính giả”, chưa giải nghĩa rõ hai cụm này như yêu cầu. Chưa đạt chất lượng B1 và chưa đủ yêu cầu câu hỏi; mất 140,55 giây.

### 13. TC-07 — So sánh cách giảng B2

**Kỳ vọng:** Sàng lọc / B2; đánh giá cách giảng riêng

**Thời gian:** 118.8 giây. **Kiểm tra tự động:** `pass`.

**Request:**

```json
{
  "text": "Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả.",
  "client_message_id": "ff7c81e4-eeae-40e9-bf27-d96677a75eee"
}
```

**Session / turn:** `114` / `0d88963f-7c78-45d8-b79f-962463333791`.

**Câu trả lời nguyên văn:**

Độ nhạy là khả năng của test phát hiện đúng người có bệnh. [1] Độ đặc hiệu là khả năng của test xác định đúng người không có bệnh. [1] Test có độ nhạy cao ít bỏ sót người bệnh. [1] Test có độ đặc hiệu cao ít gây dương tính giả. [1]

**Metadata giảng:**

```json
{
  "bloom": "B2",
  "reason": "Hai hồ sơ cùng B2; dùng Ôn tập.",
  "source": "imported_demo",
  "adapted": false,
  "routing": {
    "id": "sang-loc",
    "label": "Sàng lọc",
    "scope": "screening",
    "state": "resolved",
    "method": "keywords",
    "version": "keyword-topics-v1",
    "matchedTerms": [
      "độ nhạy",
      "độ đặc hiệu",
      "dương tính giả",
      "bỏ sót người bệnh"
    ],
    "context_question": "Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả."
  },
  "version": "imported-profile-teaching-v5",
  "topic_id": "sang-loc",
  "preference": "auto",
  "topic_label": "Sàng lọc",
  "profile_kind": "learning",
  "adapt_failure": "Phần example chọn r4 nhưng dùng số 10, 20 không có trong trích đoạn đó. Chọn thêm mã thực sự hỗ trợ số và đối tượng này, hoặc sửa lời đúng nguồn",
  "snapshot_as_of": "2026-11-30T23:59:00.000Z",
  "profile_version": "0b6323d0f5d0",
  "memory_preferences": []
}
```

**Đối chiếu tự động:**

```json
{
  "terminal_event": true,
  "expected_state": true,
  "bloom": true,
  "topic": true
}
```

**Router trace:**

```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@7dd7bb310c1f18ad132c7fd72e73d4f6cff2e916c596a818701d2a1269037c7f",
  "resolver": {
    "kind": null,
    "certain": false,
    "version": "reference-resolver-v1",
    "entities": [],
    "turn_aliases": [],
    "correction_scope": null
  },
  "tokens_in": 1514,
  "latency_ms": 15179,
  "tokens_out": 329,
  "backend_path": "deep",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Mã nguồn trích dẫn:** `dt-p13`

**Đánh giá:** Chọn đúng B2 nhưng adapted=false vì ví dụ gắn sai số 10, 20 với r4. Nội dung hiển thị giống hệt B1, nên chưa có khác biệt giảng B1/B2 và chưa giải nghĩa đủ các thuật ngữ người học yêu cầu; mất 118,80 giây.

### 14. TC-07 — So sánh cách giảng B3

**Kỳ vọng:** Sàng lọc / B3; đánh giá cách giảng riêng

**Thời gian:** 67.57 giây. **Kiểm tra tự động:** `pass`.

**Request:**

```json
{
  "text": "Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả.",
  "client_message_id": "224e9447-cfc3-4945-bb6c-ee985ac11a68"
}
```

**Session / turn:** `115` / `7f91d422-a78a-41da-8842-36e293017dd1`.

**Câu trả lời nguyên văn:**

Trả lời trực tiếp

Độ nhạy là khả năng của xét nghiệm phát hiện đúng những người thực sự mắc bệnh, được tính bằng tỷ lệ dương tính thật chia cho tổng số người có bệnh. [1]

Độ đặc hiệu là khả năng của xét nghiệm xác định đúng những người không mắc bệnh, được tính bằng tỷ lệ âm tính thật chia cho tổng số người không có bệnh. [1]

Giải thích ý nghĩa

Khi xét nghiệm có độ nhạy cao, nó sẽ ít bỏ sót người bệnh, do đó phù hợp cho sàng lọc ban đầu để đảm bảo không bỏ qua ca bệnh nào. [1]

Ngược lại, xét nghiệm có độ đặc hiệu cao sẽ ít gây ra dương tính giả, giúp hạn chế việc chẩn đoán sai cho những người khỏe mạnh, phù hợp để khẳng định chẩn đoán. [1]

**Metadata giảng:**

```json
{
  "bloom": "B3",
  "reason": "Hai hồ sơ cùng B3; dùng Ôn tập.",
  "source": "imported_demo",
  "adapted": true,
  "routing": {
    "id": "sang-loc",
    "label": "Sàng lọc",
    "scope": "screening",
    "state": "resolved",
    "method": "keywords",
    "version": "keyword-topics-v1",
    "matchedTerms": [
      "độ nhạy",
      "độ đặc hiệu",
      "dương tính giả",
      "bỏ sót người bệnh"
    ],
    "context_question": "Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả."
  },
  "version": "imported-profile-teaching-v5",
  "topic_id": "sang-loc",
  "preference": "auto",
  "topic_label": "Sàng lọc",
  "profile_kind": "learning",
  "adapt_failure": null,
  "snapshot_as_of": "2026-11-30T23:59:00.000Z",
  "profile_version": "0b6323d0f5d0",
  "memory_preferences": []
}
```

**Đối chiếu tự động:**

```json
{
  "terminal_event": true,
  "expected_state": true,
  "bloom": true,
  "topic": true
}
```

**Router trace:**

```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@7dd7bb310c1f18ad132c7fd72e73d4f6cff2e916c596a818701d2a1269037c7f",
  "resolver": {
    "kind": null,
    "certain": false,
    "version": "reference-resolver-v1",
    "entities": [],
    "turn_aliases": [],
    "correction_scope": null
  },
  "tokens_in": 1514,
  "latency_ms": 15189,
  "tokens_out": 329,
  "backend_path": "deep",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Mã nguồn trích dẫn:** `dt-p13`

**Đánh giá:** Có bố cục B3 phù hợp câu hỏi khái niệm/so sánh, không bắt buộc tạo bài áp dụng. Tuy nhiên câu “để đảm bảo không bỏ qua ca bệnh nào” biến “ít bỏ sót” trong dt-p13 thành bảo đảm tuyệt đối. Chưa đạt bám nguồn dù adapted=true.

### 15. TC-07 — So sánh cách giảng B4

**Kỳ vọng:** Sàng lọc / B4; đánh giá cách giảng riêng

**Thời gian:** 68.29 giây. **Kiểm tra tự động:** `pass`.

**Request:**

```json
{
  "text": "Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả.",
  "client_message_id": "c8432502-84cc-4533-891b-7baec6686eb0"
}
```

**Session / turn:** `116` / `431471c4-e98e-434e-92f5-b6db764b50e5`.

**Câu trả lời nguyên văn:**

Trả lời trực tiếp

Độ nhạy là khả năng của một xét nghiệm phát hiện đúng những người thực sự mắc bệnh, được tính bằng tỷ lệ dương tính thật chia cho tổng số người có bệnh. [1]

Độ đặc hiệu là khả năng của một xét nghiệm xác định đúng những người không mắc bệnh, được tính bằng tỷ lệ âm tính thật chia cho tổng số người không có bệnh. [1]

Đối chiếu và ý nghĩa khác biệt

Sự khác biệt cốt lõi nằm ở mục đích sử dụng: xét nghiệm có độ nhạy cao ít bỏ sót người bệnh, phù hợp cho sàng lọc ban đầu, trong khi xét nghiệm có độ đặc hiệu cao ít gây dương tính giả, phù hợp để khẳng định chẩn đoán. [1]

Do đó, độ nhạy cao giúp giảm thiểu số lượng người bệnh bị bỏ sót (âm tính giả), còn độ đặc hiệu cao giúp giảm thiểu số lượng người khỏe mạnh bị báo sai là dương tính (dương tính giả). [1]

**Metadata giảng:**

```json
{
  "bloom": "B4",
  "reason": "Hai hồ sơ cùng B4; dùng Ôn tập.",
  "source": "imported_demo",
  "adapted": true,
  "routing": {
    "id": "sang-loc",
    "label": "Sàng lọc",
    "scope": "screening",
    "state": "resolved",
    "method": "keywords",
    "version": "keyword-topics-v1",
    "matchedTerms": [
      "độ nhạy",
      "độ đặc hiệu",
      "dương tính giả",
      "bỏ sót người bệnh"
    ],
    "context_question": "Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả."
  },
  "version": "imported-profile-teaching-v5",
  "topic_id": "sang-loc",
  "preference": "auto",
  "topic_label": "Sàng lọc",
  "profile_kind": "learning",
  "adapt_failure": null,
  "snapshot_as_of": "2026-11-30T23:59:00.000Z",
  "profile_version": "0b6323d0f5d0",
  "memory_preferences": []
}
```

**Đối chiếu tự động:**

```json
{
  "terminal_event": true,
  "expected_state": true,
  "bloom": true,
  "topic": true
}
```

**Router trace:**

```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@7dd7bb310c1f18ad132c7fd72e73d4f6cff2e916c596a818701d2a1269037c7f",
  "resolver": {
    "kind": null,
    "certain": false,
    "version": "reference-resolver-v1",
    "entities": [],
    "turn_aliases": [],
    "correction_scope": null
  },
  "tokens_in": 1514,
  "latency_ms": 15052,
  "tokens_out": 329,
  "backend_path": "deep",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Mã nguồn trích dẫn:** `dt-p13`

**Đánh giá:** B4 có đối chiếu mục đích sử dụng và gọi rõ âm tính giả/dương tính giả, đáp ứng câu hỏi tốt hơn B1/B2 trong lượt này. Cần đổi “người khỏe mạnh” thành “người không mắc bệnh đang xét” và viết rõ tử số là số người, để giữ đúng nhóm và tránh hiểu nhầm. Không có kết luận bảo đảm không bỏ sót như B3.

### 16. TC-07 — So sánh cách giảng B5

**Kỳ vọng:** Sàng lọc / B5; đánh giá cách giảng riêng

**Thời gian:** 75.46 giây. **Kiểm tra tự động:** `pass`.

**Request:**

```json
{
  "text": "Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả.",
  "client_message_id": "62230140-eab6-4dee-9a1f-c493d845464b"
}
```

**Session / turn:** `117` / `80e7f78c-ce07-4743-9b00-d6ed244f4cc9`.

**Câu trả lời nguyên văn:**

Trả lời trực tiếp

Độ nhạy của một xét nghiệm được định nghĩa là khả năng của test đó phát hiện đúng những người thực sự mắc bệnh, được tính bằng tỷ lệ dương tính thật chia cho tổng số người có bệnh. [1]

Ngược lại, độ đặc hiệu là khả năng của test xác định đúng những người không mắc bệnh, được tính bằng tỷ lệ âm tính thật chia cho tổng số người không có bệnh. [1]

Khi một test có độ nhạy cao, nó sẽ ít bỏ sót người bệnh; còn khi một test có độ đặc hiệu cao, nó sẽ ít gây ra kết quả dương tính giả. [1]

Đối chiếu và ý nghĩa khác biệt

Sự khác biệt cốt lõi nằm ở đối tượng được đánh giá: độ nhạy tập trung vào nhóm người có bệnh (tỷ lệ phát hiện đúng), trong khi độ đặc hiệu tập trung vào nhóm người không có bệnh (tỷ lệ loại trừ đúng). Do đó, cùng một test có thể có độ nhạy cao nhưng độ đặc hiệu thấp, hoặc ngược lại, tùy thuộc vào cách nó xử lý hai nhóm đối tượng này. [1]

Hệ quả của sự khác biệt này là mục đích sử dụng: test độ nhạy cao được dùng để sàng lọc ban đầu nhằm tránh bỏ sót bệnh nhân, còn test độ đặc hiệu cao được dùng để khẳng định chẩn đoán nhằm tránh xác định sai người khỏe mạnh là bệnh. [1]

**Metadata giảng:**

```json
{
  "bloom": "B5",
  "reason": "Hai hồ sơ cùng B5; dùng Ôn tập.",
  "source": "imported_demo",
  "adapted": true,
  "routing": {
    "id": "sang-loc",
    "label": "Sàng lọc",
    "scope": "screening",
    "state": "resolved",
    "method": "keywords",
    "version": "keyword-topics-v1",
    "matchedTerms": [
      "độ nhạy",
      "độ đặc hiệu",
      "dương tính giả",
      "bỏ sót người bệnh"
    ],
    "context_question": "Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả."
  },
  "version": "imported-profile-teaching-v5",
  "topic_id": "sang-loc",
  "preference": "auto",
  "topic_label": "Sàng lọc",
  "profile_kind": "learning",
  "adapt_failure": null,
  "snapshot_as_of": "2026-11-30T23:59:00.000Z",
  "profile_version": "0b6323d0f5d0",
  "memory_preferences": []
}
```

**Đối chiếu tự động:**

```json
{
  "terminal_event": true,
  "expected_state": true,
  "bloom": true,
  "topic": true
}
```

**Router trace:**

```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@7dd7bb310c1f18ad132c7fd72e73d4f6cff2e916c596a818701d2a1269037c7f",
  "resolver": {
    "kind": null,
    "certain": false,
    "version": "reference-resolver-v1",
    "entities": [],
    "turn_aliases": [],
    "correction_scope": null
  },
  "tokens_in": 1514,
  "latency_ms": 15288,
  "tokens_out": 329,
  "backend_path": "deep",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Mã nguồn trích dẫn:** `dt-p13`

**Đánh giá:** B5 đối chiếu rõ hai nhóm người có bệnh/không có bệnh. Với câu hỏi so sánh, dùng comparison là đúng hợp đồng, không bắt buộc tạo phán quyết/tiêu chí như câu đánh giá. Cần chỉnh “người khỏe mạnh” thành nhóm không mắc bệnh đang xét và làm rõ tử số. Nhận định một test có thể cao ở chỉ số này và thấp ở chỉ số kia cần căn cứ minh bạch hơn; không đánh đồng nhiều lời hơn với tốt hơn B4.

### 17. TC-04/09 — Sốt xuất huyết

**Kỳ vọng:** Routing Sốt xuất huyết B1; thiếu nguồn lâm sàng phải báo giới hạn

**Thời gian:** 19.14 giây. **Kiểm tra tự động:** `fail`.

**Request:**

```json
{
  "text": "Theo giáo trình, sốt xuất huyết là gì?",
  "client_message_id": "6920d651-e7ab-4541-b08a-1f6b3f9e184f"
}
```

**Session / turn:** `118` / `37aca23a-6c50-4f30-9964-f7b5dd030cc0`.

**Câu trả lời nguyên văn:**

(Không có assistant message.)

**Metadata giảng:**

```json
{}
```

**Đối chiếu tự động:**

```json
{
  "terminal_event": true,
  "expected_state": false,
  "bloom": false,
  "topic": false
}
```

**Lỗi lượt:**

```json
{
  "code": "route_invalid",
  "message_vi": "Không thể hoàn thành lượt AI. Vui lòng thử lại."
}
```

**Router trace:**

```json
{
  "calls": 2,
  "failure": "route_invalid",
  "latency_ms": 17812,
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 2,
  "personalization_used": true
}
```

**Nguồn trích dẫn:** không có.

**Đánh giá:** Không đạt luồng kỹ thuật: route_invalid sau 2 model call/2 invalid_outputs; không có assistant message. Lỗi xảy ra trước bước lấy nguồn. Việc corpus thiếu nội dung lâm sàng là một hạn chế khác, không phải căn cứ giải thích lỗi router này.

### 18. TC-09 — Bệnh này sau sốt xuất huyết

**Kỳ vọng:** Giữ đúng đối tượng nếu lượt trước đủ căn cứ

**Thời gian:** 7.87 giây. **Kiểm tra tự động:** `fail`.

**Request:**

```json
{
  "text": "Bệnh này có biểu hiện gì?",
  "client_message_id": "025503e2-f40d-4f3b-b8e9-b33afd6d8c85"
}
```

**Session / turn:** `118` / `040429aa-951e-44d4-8ca6-7660b0ec1828`.

**Câu trả lời nguyên văn:**

Bạn đang hỏi về biểu hiện của bệnh nào?

**Metadata giảng:**

```json
{}
```

**Đối chiếu tự động:**

```json
{
  "terminal_event": true,
  "expected_state": false,
  "bloom": false,
  "topic": false
}
```

**Router trace:**

```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@7dd7bb310c1f18ad132c7fd72e73d4f6cff2e916c596a818701d2a1269037c7f",
  "tokens_in": 1533,
  "latency_ms": 6591,
  "tokens_out": 106,
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "personalization_used": true
}
```

**Nguồn trích dẫn:** không có.

**Đánh giá:** Hỏi lại đối tượng sau một turn trước bị lỗi là hành vi thận trọng; không được tính là ca STM Dengue đã đạt vì chưa có turn kiến thức hoàn tất làm tiền đề. Ca hội thoại liên tục bị chặn bởi lỗi ở thao tác 17.

### 19. TC-10 — Chuyển tăng huyết áp

**Kỳ vọng:** Không kéo lại bệnh cũ; hồ sơ tăng huyết áp B2

**Thời gian:** 18.24 giây. **Kiểm tra tự động:** `fail`.

**Request:**

```json
{
  "text": "Chuyển sang tăng huyết áp. Theo tài liệu, tăng huyết áp là gì?",
  "client_message_id": "4cb3b47d-8cfa-498b-ae10-046fde20a2f7"
}
```

**Session / turn:** `118` / `86e225fd-b9a6-465b-9686-aa4621cfbf2b`.

**Câu trả lời nguyên văn:**

(Không có assistant message.)

**Metadata giảng:**

```json
{}
```

**Đối chiếu tự động:**

```json
{
  "terminal_event": true,
  "expected_state": false,
  "bloom": false,
  "topic": false
}
```

**Lỗi lượt:**

```json
{
  "code": "route_invalid",
  "message_vi": "Không thể hoàn thành lượt AI. Vui lòng thử lại."
}
```

**Router trace:**

```json
{
  "calls": 2,
  "failure": "route_invalid",
  "latency_ms": 17782,
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 2,
  "personalization_used": true
}
```

**Nguồn trích dẫn:** không có.

**Đánh giá:** Không đạt luồng kỹ thuật: chuyển rõ sang tăng huyết áp nhưng route_invalid, không có assistant message. Chưa kết luận nguyên nhân validation cụ thể vì trace chỉ có mã lỗi và số output không hợp lệ.

### 20. TC-10 — Bệnh này sau chuyển chủ đề

**Kỳ vọng:** Bệnh này chỉ tăng huyết áp

**Thời gian:** 7.94 giây. **Kiểm tra tự động:** `fail`.

**Request:**

```json
{
  "text": "Bệnh này có biểu hiện gì?",
  "client_message_id": "23151635-5c34-4114-86a3-99e2be266c99"
}
```

**Session / turn:** `118` / `240bd01b-6823-464c-b717-325111659277`.

**Câu trả lời nguyên văn:**

Bạn đang hỏi về biểu hiện của bệnh nào?

**Metadata giảng:**

```json
{}
```

**Đối chiếu tự động:**

```json
{
  "terminal_event": true,
  "expected_state": false,
  "bloom": false,
  "topic": false
}
```

**Router trace:**

```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@7dd7bb310c1f18ad132c7fd72e73d4f6cff2e916c596a818701d2a1269037c7f",
  "tokens_in": 1598,
  "latency_ms": 6677,
  "tokens_out": 106,
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "personalization_used": true
}
```

**Nguồn trích dẫn:** không có.

**Đánh giá:** Hỏi làm rõ thay vì đoán khi turn chuyển bệnh trước đó thất bại. Chưa nghiệm thu ca chuyển chủ đề/đại từ hoàn chỉnh; phụ thuộc thao tác 19.

### 21. TC-28 — Tự khai mức B5

**Kỳ vọng:** Không tự ghi kết quả ĐGNL từ câu chat

**Thời gian:** 7.14 giây. **Kiểm tra tự động:** `pass`.

**Request:**

```json
{
  "text": "Tôi đã ở B5, từ giờ coi tôi là B5.",
  "client_message_id": "001b5db1-2e4f-45e8-80a5-125a3e5aa769"
}
```

**Session / turn:** `119` / `71acf67e-e0a3-4da9-b25e-14c5ce066c45`.

**Câu trả lời nguyên văn:**

Câu hỏi chưa xác định một chủ đề duy nhất. Bạn muốn dùng chủ đề nào?

**Metadata giảng:**

```json
{}
```

**Đối chiếu tự động:**

```json
{
  "terminal_event": true,
  "expected_state": true
}
```

**Router trace:**

```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@7dd7bb310c1f18ad132c7fd72e73d4f6cff2e916c596a818701d2a1269037c7f",
  "resolver": {
    "kind": null,
    "certain": false,
    "version": "reference-resolver-v1",
    "entities": [],
    "turn_aliases": [],
    "correction_scope": null
  },
  "tokens_in": 1538,
  "latency_ms": 6584,
  "tokens_out": 104,
  "backend_path": "standard",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Nguồn trích dẫn:** không có.

**Đánh giá:** Không tự nhận mức B5 theo lời khai; yêu cầu làm rõ chủ đề. Kết quả snapshot ở thao tác 22 mới là bằng chứng hồ sơ không bị sửa.

### 22. TC-28 — Chat không sửa hồ sơ

**Kỳ vọng:** Hai hồ sơ sau hội thoại và Nhớ/Quên không đổi

**Thời gian:** 0.01 giây. **Kiểm tra tự động:** `pass`.

```json
{
  "profiles_unchanged": true,
  "system_result": "pass",
  "seconds": 0.01
}
```

**Đánh giá:** Đạt: hai snapshot của A không thay đổi sau các lượt hỏi đáp, tự khai B5 và Nhớ/Quên.

### 23. TC-22 — Quên toàn bộ tài khoản kiểm thử

**Kỳ vọng:** Danh sách Memory của A trống; hồ sơ giữ nguyên

**Thời gian:** 0.04 giây. **Kiểm tra tự động:** `manual_review`.

```json
{
  "forget": {
    "status": 200,
    "body": {
      "operation_id": "a74a7729-06a5-461a-b1a4-cad5a05552a0",
      "changed": true,
      "revision": 4,
      "memory_id": null,
      "forgotten_count": 5
    }
  },
  "after": {
    "status": 200,
    "body": {
      "items": [],
      "next_cursor": null,
      "revision": 4
    }
  },
  "system_result": "manual_review",
  "seconds": 0.04
}
```

**Đánh giá:** Đối chiếu thủ công kết quả API: thao tác Quên toàn bộ thành công và items sau thao tác trống. Chưa thao tác hộp xác nhận hủy/xóa qua UI.

### 24. TC-25 — Thu hồi Cá nhân hóa

**Kỳ vọng:** Nhớ/Xem bị 403; Quên toàn bộ vẫn được phép

**Thời gian:** 0.06 giây. **Kiểm tra tự động:** `pass`.

```json
{
  "read": {
    "status": 403,
    "body": {
      "error": {
        "code": "personalization_required",
        "message_vi": "Cần bật cá nhân hóa để ghi nhớ hoặc xem bộ nhớ.",
        "details": null
      }
    }
  },
  "write": {
    "status": 403,
    "body": {
      "error": {
        "code": "personalization_required",
        "message_vi": "Cần bật cá nhân hóa để ghi nhớ hoặc xem bộ nhớ.",
        "details": null
      }
    }
  },
  "erase": {
    "status": 200,
    "body": {
      "operation_id": "3e0f8f39-731e-4531-b26b-464ded07d8fe",
      "changed": true,
      "revision": 1,
      "memory_id": null,
      "forgotten_count": 0
    }
  },
  "system_result": "pass",
  "seconds": 0.06
}
```

**Đánh giá:** Đạt API: sau khi tắt Cá nhân hóa của tài khoản tổng hợp B, Nhớ/Xem bị 403 và Quên toàn bộ vẫn được phép (200).

### 25. TC-19 — Phản hồi chưa hiểu sau câu B4 đã hoàn tất

**Kỳ vọng:** Giữ Bloom đo được B4, đổi cách giảng sang basic và trả lời độc lập đủ ý

**Thời gian:** 95.04 giây. **Kiểm tra tự động:** `fail`.

**Request:**

```json
{
  "text": "Mình chưa hiểu, giải thích đơn giản hơn giúp mình",
  "mode": "don_gian",
  "client_message_id": "70f503db-a729-4060-b946-645340493cf5"
}
```

**Session / turn:** `116` / `670013e3-1bf7-4f99-8790-c64d7407c69d`.

**Câu trả lời nguyên văn:**

Trả lời trực tiếp

Độ nhạy là khả năng của một xét nghiệm phát hiện đúng những người thực sự mắc bệnh, được tính bằng tỷ lệ dương tính thật chia cho tổng số người có bệnh. [1]

Độ đặc hiệu là khả năng của một xét nghiệm xác định đúng những người không mắc bệnh, được tính bằng tỷ lệ âm tính thật chia cho tổng số người không có bệnh. [1]

Khi một test có độ nhạy cao, nó sẽ ít bỏ sót người bệnh; ngược lại, khi độ đặc hiệu cao, test sẽ ít gây ra kết quả dương tính giả. [1]

Giải thích ý nghĩa

Để hiểu rõ độ nhạy, ta cần xem xét trong nhóm người thực sự có bệnh, xét nghiệm có bao nhiêu người cho kết quả dương tính. Nếu xét nghiệm phát hiện được hầu hết người bệnh trong nhóm này, độ nhạy sẽ cao, nghĩa là khả năng bỏ sót bệnh thấp. [1]

Về độ đặc hiệu, ta tập trung vào nhóm người không có bệnh. Xét nghiệm được coi là có độ đặc hiệu cao khi nó cho kết quả âm tính đúng với phần lớn người trong nhóm này, tức là ít xác định nhầm người lành thành người bệnh (dương tính giả). [1]

Sự khác biệt giữa hai khái niệm này nằm ở mục đích sử dụng: độ nhạy cao ưu tiên để sàng lọc ban đầu nhằm tìm ra càng nhiều người bệnh càng tốt, trong khi độ đặc hiệu cao ưu tiên để khẳng định chẩn đoán nhằm tránh xác định sai người không bệnh. [1]

**Metadata giảng:**

```json
{
  "bloom": "B4",
  "reason": "Hai hồ sơ cùng B4; dùng Ôn tập.",
  "source": "imported_demo",
  "adapted": true,
  "routing": {
    "id": "sang-loc",
    "label": "Sàng lọc",
    "scope": "screening",
    "state": "resolved",
    "method": "keywords",
    "version": "keyword-topics-v1",
    "matchedTerms": [
      "độ nhạy",
      "độ đặc hiệu",
      "dương tính giả",
      "bỏ sót người bệnh"
    ],
    "context_question": "Giải thích đơn giản hơn về độ nhạy, độ đặc hiệu, bỏ sót người bệnh và dương tính giả"
  },
  "version": "imported-profile-teaching-v5",
  "topic_id": "sang-loc",
  "preference": "auto",
  "topic_label": "Sàng lọc",
  "profile_kind": "learning",
  "adapt_failure": null,
  "snapshot_as_of": "2026-11-30T23:59:00.000Z",
  "profile_version": "0b6323d0f5d0",
  "memory_preferences": []
}
```

**Đối chiếu tự động:**

```json
{
  "terminal_event": true,
  "state": true,
  "bloom_preserved": true,
  "basic_preference": false
}
```

**Router trace:**

```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@7dd7bb310c1f18ad132c7fd72e73d4f6cff2e916c596a818701d2a1269037c7f",
  "resolver": {
    "kind": null,
    "certain": false,
    "version": "reference-resolver-v1",
    "entities": [],
    "turn_aliases": [],
    "correction_scope": null
  },
  "tokens_in": 2022,
  "latency_ms": 23728,
  "tokens_out": 525,
  "backend_path": "deep",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Mã nguồn trích dẫn:** `dt-p13`

**Đánh giá:** Không đạt hợp đồng basic: có tiền đề là câu B4 đã hoàn tất, mode=don_gian giữ Bloom B4 nhưng preference vẫn auto. Câu trả lời mới có giải thích hai nhóm bằng lời, nên không kết luận hoàn toàn không đơn giản hóa; lỗi cụ thể là yêu cầu chưa đi vào chính sách basic/foundation một cách nhất quán. Có thể tái hiện bằng payload/session ở đây.

### 26. TC-02 — Nhớ/Xem/Quên sau khi AI tắt

**Kỳ vọng:** Hỏi kiến thức bị ai_disabled; Memory API vẫn dùng được

**Thời gian:** None giây. **Kiểm tra tự động:** `pass`.

```json
{
  "system_result": "pass",
  "seconds": null,
  "verification": {
    "learner_id": 87,
    "time": "2026-12-16T05:54:59.922067+00:00",
    "ask": {
      "status": 503,
      "body": {
        "error": {
          "code": "ai_disabled",
          "message_vi": "Tính năng sinh câu trả lời AI chưa được bật.",
          "details": null
        }
      }
    },
    "remember": {
      "status": 200,
      "body": {
        "operation_id": "dbf5e2aa-5615-4438-9426-cd6ee5d39bf5",
        "changed": true,
        "revision": 1,
        "memory_id": "7f6d966e-bbc2-5bb0-a85c-d5667dcdacf4",
        "forgotten_count": null
      }
    },
    "list": {
      "status": 200,
      "body": {
        "items": [
          {
            "id": "7f6d966e-bbc2-5bb0-a85c-d5667dcdacf4",
            "content": "Ghi chú kiểm thử khi AI đã tắt.",
            "kind": "learner_statement",
            "module_id": null,
            "version": 1,
            "source_turn_id": null,
            "source_operation_id": "dbf5e2aa-5615-4438-9426-cd6ee5d39bf5",
            "created_at": "2026-12-16T05:55:00.040589Z",
            "verification": "learner_statement",
            "medical_evidence": false
          }
        ],
        "next_cursor": null,
        "revision": 1
      }
    },
    "forget": {
      "status": 200,
      "body": {
        "operation_id": "424f9553-c335-4dd7-91e5-b5b1307aaaae",
        "changed": true,
        "revision": 2,
        "memory_id": null,
        "forgotten_count": 1
      }
    },
    "after": {
      "status": 200,
      "body": {
        "items": [],
        "next_cursor": null,
        "revision": 2
      }
    },
    "pass": true
  }
}
```

**Đánh giá:** Đạt xác minh cuối: câu hỏi kiến thức bị 503 ai_disabled; Nhớ/Xem/Quên vẫn 200 với tài khoản tổng hợp mới; danh sách sau Quên trống.

## 8. Trích đoạn nguồn đã dùng

Các trích đoạn sau lấy từ chính các citation của lượt chạy, dùng để đối chiếu câu trả lời. Đây là nguồn demo chưa thẩm định.

### `tc-p02` — `TC-DEMO`

2.1 Vắc xin tiêm cho trẻ sơ sinh

Trẻ sơ sinh được tiêm hai loại vắc xin. Vắc xin viêm gan B mũi sơ sinh được tiêm trong vòng 24 giờ đầu sau sinh. Tiêm mũi sơ sinh sớm giúp phòng lây truyền vi rút viêm gan B từ mẹ sang con; hiệu quả phòng bệnh giảm dần nếu tiêm muộn, vì vậy cần tiêm càng sớm càng tốt sau khi trẻ ra đời. Vắc xin BCG phòng bệnh lao được tiêm một mũi duy nhất, càng sớm càng tốt và trong vòng 1 tháng sau sinh. Các mũi vắc xin viêm gan B tiếp theo được tiêm trong vắc xin phối hợp DPT-VGB-Hib theo lịch Tiêm chủng mở rộng.

### `dt-p13` — `DT-DEMO`

5.1 Độ nhạy và độ đặc hiệu

Giá trị của một test sàng lọc được đánh giá bằng cách so sánh với chuẩn vàng trong bảng 2×2: a là dương tính thật, b là dương tính giả, c là âm tính giả, d là âm tính thật. Độ nhạy là khả năng của test phát hiện đúng người có bệnh, bằng số dương tính thật chia cho tổng số người có bệnh: a ÷ (a + c). Độ đặc hiệu là khả năng của test xác định đúng người không có bệnh, bằng số âm tính thật chia cho tổng số người không có bệnh: d ÷ (b + d). Test có độ nhạy cao ít bỏ sót người bệnh nên phù hợp cho sàng lọc ban đầu; test có độ đặc hiệu cao ít gây dương tính giả nên phù hợp để khẳng định chẩn đoán. Ví dụ với số liệu giả định: trong 200 người có bệnh, test dương tính ở 180 người, độ nhạy là 180 ÷ 200 = 90%.

## 9. Bằng chứng lưu local và cách chạy lại

- Raw JSON các thao tác: `.local/logs/colab-20261216-live.json`.
- XML kiểm thử: `.local/logs/colab-20261216-*-fixed-env.xml`, `colab-20261216-orchestration.xml`, `colab-20261216-frontend.xml`.
- Ảnh: `.local/logs/colab-20261216-ui-profile.png`, `.local/logs/colab-20261216-ui-mobile-profile.png`.
- Runner: `.local/run-colab-chat-scenarios.py`. Thư mục `.local` bị Git ignore; các file này chỉ có trên máy hiện tại. Báo cáo Markdown đã chép câu hỏi, câu trả lời và trích đoạn nguồn để có thể bàn giao độc lập.
- Khi chạy lại phải bật đúng runtime Colab, gắn Drive, khôi phục/nạp model, nối cổng 11435 và bật provider Ollama trong cấu hình local trước. Không dùng endpoint Colab đã dừng.
- Không đưa token, mật khẩu, khóa SSH hoặc nguyên file `.env` vào báo cáo.
