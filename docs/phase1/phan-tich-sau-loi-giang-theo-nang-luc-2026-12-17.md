# Kiểm tra sâu cơ chế giảng theo năng lực — 17/12/2026

**Kết luận:** phần chọn hồ sơ đã đi đúng đường; phần diễn đạt/kiểm chứng có nhiều nguyên nhân độc lập làm rơi về bản nền. Đã tái hiện trực tiếp việc bản giảng có answer nhưng checker trả JSON sai cấu trúc, dẫn đến thông báo “thiếu phần answer”. Đồng thời có bản giảng chọn sai nguồn và tự thêm khẳng định không được nguồn hỗ trợ.

Không thể sửa bằng cách bỏ kiểm chứng hoặc coi mọi verdict thiếu là yes. Lượt này chỉ kiểm tra và thử cấu hình trong bộ chạy chẩn đoán; chưa sửa mã sản phẩm. Backend chatbot giữ disabled trong suốt đợt; model Colab kiểm tra riêng đã tắt khi kết thúc.

## 1. Phạm vi và bằng chứng

- Dự án local `Docprep-alpha-v1-backend-2`, nhánh `feat/alpha-v1-backend-2`.
- Đối chiếu [báo cáo HTTP trước đó](ket-qua-kiem-thu-chatbot-colab-2026-12-17.md) và bản ghi model call của 18 câu có Bloom xác định.
- Chạy trực tiếp hàm `teaching_render.render()` hiện tại với Qwen 3.5 9B Q4_K_M, context 16384 trên T4. Không chạy Router/RAG/HTTP ở các ca mới này.
- Năm mức B1–B5 cùng dùng nguyên câu so sánh, cùng passage dt-p13 và cùng bốn ý nền được tái dựng từ câu trả lời/citation của lượt cũ. Ca tiêm chủng B2 dùng tc-p02 và hai ý nền cũ.
- Ghi JSON thô, schema/tham số gửi model, kết quả ở từng gate và cả hai lần sinh/sửa. Prompt có dữ liệu nguồn demo và câu hỏi tổng hợp; không có token đăng nhập.
- Không dùng verdict của chính model làm kết luận duy nhất về chất lượng. Các thử cấu hình ở phần 5 chưa chứng minh luồng chat cuối cùng đã hoạt động sau sửa.

## 2. Chọn Bloom và bố cục có hoạt động không?

Ở lượt HTTP trước, tiêm chủng Ôn tập B4/Test B2 được chọn Test B2. Không có hồ sơ thì Bloom trung tính; yêu cầu “từ cơ bản” giữ mức đo B2 nhưng đổi cách giảng. Các hồ sơ không bị ghi lại. Logic nằm ở `select_policy()`, `TeachingPolicy.instruction()` và `contract()`.

Bố cục còn phụ thuộc nhiệm vụ câu hỏi: B3 với câu so sánh không bị ép thành bài tính; B4 và B5 cùng câu so sánh có thể cùng dùng comparison. Vì vậy không yêu cầu mọi câu B5 đều dài hơn hoặc luôn có phán quyết. Khác biệt cần được đánh giá bằng cách hỗ trợ và lập luận.

Các lỗi cuối cùng của 18 lượt trước:

```json
{
  "source_number": 10,
  "assertion_strength": 5,
  "answer_after_check": 3
}
```
Đây là lỗi cuối cùng sau tối đa hai lần diễn đạt, không phải phân loại toàn bộ nguyên nhân của từng lần thử. Một lần trước đó có thể thất bại vì lý do khác. Không có bản nháp/checker JSON thô của lượt HTTP cũ để gán chắc nguyên nhân cho từng lần gọi; phép thử mới tái hiện trực tiếp cơ chế gây cùng thông báo.

## 3. Lỗi checker làm mất bản giảng

Ca B4 mới có answer gồm ba ý và comparison gồm một ý; kiểm cấu trúc ban đầu qua. Có tổng cộng chín kết luận cần trả: bốn ý của bản giảng, bốn ý kiểm độ bao phủ bản nền và một kết luận về yêu cầu giảng.

Checker đã trả:

```json
[
  {
    "expected": 9,
    "verdicts_field": "NoneType",
    "ids_returned": [],
    "raw": "{\"i\":0,\"verdict\":\"yes\",\"i\":1,\"verdict\":\"yes\",\"i\":2,\"verdict\":\"yes\",\"i\":3,\"verdict\":\"yes\",\"i\":4,\"verdict\":\"yes\",\"i\":5,\"verdict\":\"yes\",\"i\":6,\"verdict\":\"yes\",\"i\":7,\"verdict\":\"yes\",\"i\":8,\"verdict\":\"partial\"}",
    "seconds": 6.611
  },
  {
    "expected": 9,
    "verdicts_field": "NoneType",
    "ids_returned": [],
    "raw": "{\"i\": 0, \"verdict\": \"yes\"}",
    "seconds": 1.908
  }
]
```
Một phản hồi lặp khóa i/verdict ngay trên object gốc; phản hồi khác chỉ có một i/verdict, thiếu trường verdicts. JSON vẫn parse được thành dict nên `_ask_model()` không nhận là lỗi JSON. `_entailed()` không tìm được verdicts, gán mọi kết quả thành False. Các ý bị loại; `_structure()` kiểm phần còn lại rồi báo thiếu answer.

Vì vậy thông báo này không chứng minh model không sinh answer. Nó che lỗi hợp đồng checker và khiến lần sửa sau gọi render lại dù vấn đề nằm ở phản hồi check. Bản nháp B4 trong phép thử còn có dấu hiệu chưa đủ chất lượng; sửa schema chỉ giúp đánh giá đúng vấn đề, không tự biến nó thành đáp án đạt.

## 4. Lỗi nguồn và nội dung là những vấn đề riêng

### Số 24 và mã nguồn

Trong tc-p02, r1 chứa “24 giờ đầu sau sinh”; r2 nói lợi ích tiêm sớm và không có 24. Bản B2 viết lại số 24 trong explain nhưng chỉ dẫn r2. Hai lần render tái hiện cùng lỗi. Chọn r1 hoặc kết hợp r1/r2 qua kiểm số ở probe; vẫn cần kiểm nghĩa toàn bộ câu.

Không nên bỏ kiểm số trên trích đoạn để cho câu này qua. Cần sửa cách ràng buộc từng ý với nguồn và cách sửa đúng phần bị lỗi.

### Mức khẳng định và chất lượng giảng

B1 mới thêm cụm “giúp đảm bảo rằng hầu hết những người bệnh đều được tìm thấy”; nguồn chỉ nêu test độ nhạy cao ít bỏ sót người bệnh. Gate phát hiện mức assurance và loại; lần sửa vẫn giữ cụm này. Đây là lỗi thực tế ở bản giảng theo quy tắc đã đặt.

B4 còn viết “dù có thể gây nhiều dương tính giả” và “dù có thể bỏ sót một số ít bệnh nhân” khi đối chiếu hai chỉ số. Các trích đoạn đang dẫn không nêu quan hệ đánh đổi đó. Bản thô và nguồn được giữ lại để đối chiếu; không xem câu nhiều thuật ngữ là phân tích đạt.

Probe riêng cũng tái hiện lỗi nhận nhầm phủ định: “không phải là lựa chọn tốt nhất” vẫn bị gán best. Điều này xác nhận bộ lọc từ ngữ có lỗi loại nhầm, nhưng không cho phép kết luận mọi lỗi mức khẳng định trong 18 lượt cũ đều là loại nhầm.

## 5. Kết quả tái hiện và thử cấu hình

| Ca cố định | Giây | Bản giảng được nhận | Lỗi cuối |
|---|---:|---|---|
| screen-B4 | 42.46 | False | Thiếu nội dung đã kiểm tra ở phần answer |
| vaccine-B2 | 34.76 | False | Phần explain chọn r2 nhưng dùng số 24 không có trong trích đoạn đó. Chọn thêm mã thực sự hỗ trợ số và đối tượng này, hoặc sửa lời đúng nguồn |
| screen-B1 | 57.67 | False | Phần explain tăng mức khẳng định vượt trích đoạn nguồn. |
| screen-B2 | 73.52 | False | Thiếu nội dung đã kiểm tra ở phần answer |
| screen-B3 | 49.8 | False | Thiếu nội dung đã kiểm tra ở phần answer |
| screen-B5 | 52.72 | False | Thiếu nội dung đã kiểm tra ở phần answer |

### Đối chiếu checker

Ba mệnh đề thử gồm đúng nguồn, đổi 24 thành 48 trái nguồn, rồi đúng nguồn. Kỳ vọng `[true, false, true]`. Thử schema bắt buộc đủ khóa và tham số riêng biệt; không ép verdict thành yes.

| Phép thử | Kết quả đọc được | Kỳ vọng |
|---|---|---|
| current | [True, False, True] | [True, False, True] |
| schema-only | [True, False, True] | [True, False, True] |
| sampling-only | [True, False, True] | [True, False, True] |
| schema-and-sampling | [True, False, True] | [True, False, True] |
| B4-check-schema-only | {'verdicts': {'0': 'yes', '1': 'yes', '2': 'yes', '3': 'yes', '4': 'yes', '5': 'yes', '6': 'yes', '7': 'yes', '8': 'partial'}} | Chấm lại đúng cùng bản nháp B4, không đổi nội dung |
| B4-check-sampling-only | {'i': 8, 'verdict': 'yes'} | Chấm lại đúng cùng bản nháp B4, không đổi nội dung |
| B4-check-schema-and-sampling | {'verdicts': {'0': 'yes', '1': 'yes', '2': 'yes', '3': 'yes', '4': 'yes', '5': 'yes', '6': 'yes', '7': 'yes', '8': 'yes'}} | Chấm lại đúng cùng bản nháp B4, không đổi nội dung |

Preset model và cấu hình gửi đi được lưu trong artifact; model có presence_penalty 1.5. Mã gateway hiện chỉ ghi đè penalty cho render/router, chưa ghi đè cho check. Kết quả các biến thể cần được đọc cùng phán đoán đúng/sai, không chỉ khả năng sinh JSON.

### Diễn giải phép đối chiếu

Cả bốn cấu hình chấm đúng bộ ba đơn giản `[true, false, true]`. Với đúng gói B4 chín mục: schema-only trả đủ các khóa 0–8 và chấm chất lượng ở mục 8 là partial; sampling-only vẫn trả object lặp i/verdict sai cấu trúc; schema-and-sampling trả đủ khóa nhưng chấm cả chín mục yes. Schema sửa được hợp đồng trong phép thử; thay tham số đơn thuần không giải quyết lỗi cấu trúc này.

Cùng một bản nháp nhưng kết luận chất lượng đổi partial → yes khi đổi cấu hình; hơn nữa bản nháp có nhận định không nằm trong nguồn như đã đối chiếu ở phần 4. Do đó không chọn cấu hình chỉ vì nhiều yes hơn. Mỗi biến thể mới chạy một lần trên gói này, chưa đủ để ước lượng độ chính xác ổn định hay xác nhận phương án nào tốt nhất.

### Cấu hình kiểm bản nền hiện tại

Đọc lại cấu hình backend sau đợt kiểm: `postcheck.tier2_enabled=false`, `evidence_coverage_enabled=false`, `grounded_generation_enabled=false`. Ở đường đang dùng, tier 1 kiểm mã nguồn, trích đoạn có thật và số liệu; nó không chứng minh đầy đủ từng mệnh đề đúng nghĩa theo nguồn. Vì vậy thông báo “bản nền đã kiểm tra nguồn” và claims_checked không phải bằng chứng đã qua kiểm ngữ nghĩa/sư phạm. Đây là giới hạn cấu hình hiện tại, không phải lỗi riêng của việc chọn Bloom.

## 6. Thứ tự sửa đề xuất

1. **Hợp đồng checker:** schema buộc đủ ID; kiểm số lượng, kiểu ID, ID trùng và giá trị verdict. JSON sai hợp đồng phải là lỗi checker_format, không biến thành câu không được nguồn hỗ trợ. Thử lại riêng check trong ngân sách hiện có.
2. **Giữ đúng bằng chứng:** sửa đúng unit/reference sai, như r2 thiếu 24; kiểm lại số, đối tượng và nghĩa sau khi sửa. Không thêm mã nguồn chỉ vì trùng một con số.
3. **Mức khẳng định:** chỉ rõ cụm gây lỗi và mức nguồn cho phép khi yêu cầu sửa. Bổ sung ca phủ định, nhiều mệnh đề và khẳng định thật để tránh loại nhầm hoặc bỏ lọt.
4. **Độ đủ ý và sư phạm:** kiểm riêng từng yêu cầu của câu hỏi, đặc biệt thuật ngữ người học yêu cầu giải nghĩa. Không chấp nhận suy luận/đánh đổi không có nguồn để tạo vẻ nâng cao.
5. **Theo dõi từng lần thử:** lưu loại lỗi, section và số lượng kết quả check; phân biệt nguồn, JSON, bao phủ và chất lượng. Dữ liệu thô chỉ dùng trong chẩn đoán được phép, không ghi lịch sử người học vào log sản phẩm.
6. **Nghiệm thu lại:** cùng câu hỏi/nguồn/bản nền, đối chiếu B1–B5 và yêu cầu ghi đè LTM. Kiểm văn bản thực tế; metadata đúng hoặc adapted=true chưa đủ. Sau đó mới chạy lại luồng HTTP/STM/LTM đầy đủ.

## 7. Mã liên quan

- [teaching.py](../../backend/app/chat/teaching.py): chọn hồ sơ và chính sách.
- [teaching_render.py](../../backend/app/chat/teaching_render.py): references, _proof, _strengths, _entailed, _structure và render.
- [ollama_gateway.py](../../backend/app/ollama_gateway.py): schema/tham số riêng theo task; check hiện dùng format json chung.
- [pipeline.py](../../backend/app/chat/pipeline.py): _ask_model và cơ chế dùng bản nền khi giảng không qua.
- [test_adaptive_teaching.py](../../backend/tests/test_adaptive_teaching.py): nhiều kiểm thử dùng checker giả trả đủ yes, nên qua test không đảm bảo model thật tuân schema.

## 8. Trạng thái tắt cuối cùng

```json
{
  "verified_at": "2026-12-17T17:14:14.306230+07:00",
  "backend_providers": {
    "chat-1": "disabled",
    "chat-2": "disabled"
  },
  "colab_sessions": "[colab] No active sessions found on server.",
  "ssh_11435_listening": false,
  "knowledge_request_status": 503,
  "knowledge_request_error": "ai_disabled",
  "memory_with_ai_disabled_passed": true,
  "profiles_unchanged": true,
  "open_model_calls": [],
  "pass": true
}
```

## 9. Bằng chứng chi tiết từng ca

### screen-B4

Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả.

**Các gate:**
```json
[
  {
    "gate": "structure",
    "sections": {
      "answer": 3,
      "comparison": 1
    },
    "accepted": true
  },
  {
    "gate": "entailed",
    "verdict_count_expected": 9,
    "accepted": [
      false,
      false,
      false,
      false,
      false,
      false,
      false,
      false,
      false
    ]
  },
  {
    "gate": "structure",
    "sections": {},
    "accepted": false,
    "reason": "Thiếu nội dung đã kiểm tra ở phần answer"
  },
  {
    "gate": "structure",
    "sections": {
      "answer": 3,
      "comparison": 1
    },
    "accepted": true
  },
  {
    "gate": "entailed",
    "verdict_count_expected": 9,
    "accepted": [
      false,
      false,
      false,
      false,
      false,
      false,
      false,
      false,
      false
    ]
  },
  {
    "gate": "structure",
    "sections": {},
    "accepted": false,
    "reason": "Thiếu nội dung đã kiểm tra ở phần answer"
  }
]
```

**Lần gọi 1: render · 16.798 giây · 426 token ra**

```json
{
  "sentences": {
    "answer": [
      {
        "evidence": [
          {
            "reference": "r1"
          }
        ],
        "text": "Độ nhạy là khả năng của một xét nghiệm phát hiện đúng những người thực sự mắc bệnh, được tính bằng tỷ lệ dương tính thật chia cho tổng số người có bệnh."
      },
      {
        "evidence": [
          {
            "reference": "r2"
          }
        ],
        "text": "Độ đặc hiệu là khả năng của một xét nghiệm xác định đúng những người không mắc bệnh, được tính bằng tỷ lệ âm tính thật chia cho tổng số người không có bệnh."
      },
      {
        "evidence": [
          {
            "reference": "r3"
          }
        ],
        "text": "Khi độ nhạy cao, xét nghiệm sẽ ít bỏ sót người bệnh; khi độ đặc hiệu cao, xét nghiệm sẽ ít gây ra kết quả dương tính giả."
      }
    ],
    "comparison": [
      {
        "evidence": [
          {
            "reference": "r1"
          },
          {
            "reference": "r2"
          },
          {
            "reference": "r3"
          }
        ],
        "text": "Sự khác biệt cốt lõi nằm ở đối tượng mục tiêu và hậu quả sai số: độ nhạy tập trung vào việc tìm ra bệnh nhân (tránh bỏ sót), trong khi độ đặc hiệu tập trung vào việc loại trừ người khỏe mạnh (tránh dương tính giả). Một test có độ nhạy cao ưu tiên không bỏ sót ai, dù có thể gây nhiều dương tính giả; ngược lại, test có độ đặc hiệu cao ưu tiên không báo sai người khỏe mạnh là bệnh, dù có thể bỏ sót một số ít bệnh nhân."
      }
    ]
  }
}
```

**Lần gọi 2: check · 6.611 giây · 83 token ra**

```json
{"i":0,"verdict":"yes","i":1,"verdict":"yes","i":2,"verdict":"yes","i":3,"verdict":"yes","i":4,"verdict":"yes","i":5,"verdict":"yes","i":6,"verdict":"yes","i":7,"verdict":"yes","i":8,"verdict":"partial"}
```

**Lần gọi 3: render · 17.048 giây · 426 token ra**

```json
{
  "sentences": {
    "answer": [
      {
        "evidence": [
          {
            "reference": "r1"
          }
        ],
        "text": "Độ nhạy là khả năng của một xét nghiệm phát hiện đúng những người thực sự mắc bệnh, được tính bằng tỷ lệ dương tính thật chia cho tổng số người có bệnh."
      },
      {
        "evidence": [
          {
            "reference": "r2"
          }
        ],
        "text": "Độ đặc hiệu là khả năng của một xét nghiệm xác định đúng những người không mắc bệnh, được tính bằng tỷ lệ âm tính thật chia cho tổng số người không có bệnh."
      },
      {
        "evidence": [
          {
            "reference": "r3"
          }
        ],
        "text": "Khi độ nhạy cao, xét nghiệm sẽ ít bỏ sót người bệnh; khi độ đặc hiệu cao, xét nghiệm sẽ ít gây ra kết quả dương tính giả."
      }
    ],
    "comparison": [
      {
        "evidence": [
          {
            "reference": "r1"
          },
          {
            "reference": "r2"
          },
          {
            "reference": "r3"
          }
        ],
        "text": "Sự khác biệt cốt lõi nằm ở đối tượng mục tiêu và hậu quả sai số: độ nhạy tập trung vào việc tìm ra bệnh nhân (tránh bỏ sót), trong khi độ đặc hiệu tập trung vào việc loại trừ người khỏe mạnh (tránh dương tính giả). Một test có độ nhạy cao ưu tiên không bỏ sót ai, dù có thể gây nhiều dương tính giả; ngược lại, test có độ đặc hiệu cao ưu tiên không báo sai người khỏe mạnh là bệnh, dù có thể bỏ sót một số ít bệnh nhân."
      }
    ]
  }
}
```

**Lần gọi 4: check · 1.908 giây · 14 token ra**

```json
{"i": 0, "verdict": "yes"}
```

**Bảng nguồn:**
```json
{
  "r0": {
    "passage_id": "dt-p13",
    "quote": "Giá trị của một test sàng lọc được đánh giá bằng cách so sánh với chuẩn vàng trong bảng 2×2: a là dương tính thật, b là dương tính giả, c là âm tính giả, d là âm tính thật."
  },
  "r1": {
    "passage_id": "dt-p13",
    "quote": "Độ nhạy là khả năng của test phát hiện đúng người có bệnh, bằng số dương tính thật chia cho tổng số người có bệnh: a ÷ (a + c)."
  },
  "r2": {
    "passage_id": "dt-p13",
    "quote": "Độ đặc hiệu là khả năng của test xác định đúng người không có bệnh, bằng số âm tính thật chia cho tổng số người không có bệnh: d ÷ (b + d)."
  },
  "r3": {
    "passage_id": "dt-p13",
    "quote": "Test có độ nhạy cao ít bỏ sót người bệnh nên phù hợp cho sàng lọc ban đầu; test có độ đặc hiệu cao ít gây dương tính giả nên phù hợp để khẳng định chẩn đoán."
  },
  "r4": {
    "passage_id": "dt-p13",
    "quote": "Ví dụ với số liệu giả định: trong 200 người có bệnh, test dương tính ở 180 người, độ nhạy là 180 ÷ 200 = 90%."
  }
}
```

### vaccine-B2

Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?

**Các gate:**
```json
[
  {
    "gate": "proof",
    "section": "explain",
    "unit": {
      "evidence": [
        {
          "reference": "r2"
        }
      ],
      "text": "Thời điểm tiêm trong vòng 24 giờ đầu là quan trọng vì hiệu quả phòng bệnh sẽ giảm dần nếu tiêm muộn; do đó, nguyên tắc là cần tiêm càng sớm càng tốt ngay sau khi trẻ ra đời để ngăn chặn sự lây nhiễm từ mẹ sang con.",
      "section": "explain",
      "source": "Tiêm mũi sơ sinh sớm giúp phòng lây truyền vi rút viêm gan B từ mẹ sang con; hiệu quả phòng bệnh giảm dần nếu tiêm muộn, vì vậy cần tiêm càng sớm càng tốt sau khi trẻ ra đời.",
      "passage_ids": [
        "tc-p02"
      ]
    },
    "reason": "Phần explain chọn r2 nhưng dùng số 24 không có trong trích đoạn đó. Chọn thêm mã thực sự hỗ trợ số và đối tượng này, hoặc sửa lời đúng nguồn"
  },
  {
    "gate": "proof",
    "section": "explain",
    "unit": {
      "evidence": [
        {
          "reference": "r2"
        }
      ],
      "text": "Thời điểm tiêm trong vòng 24 giờ đầu là quan trọng vì hiệu quả phòng bệnh sẽ giảm dần nếu tiêm muộn; do đó, nguyên tắc là cần tiêm càng sớm càng tốt ngay sau khi trẻ ra đời để ngăn chặn sự lây nhiễm từ mẹ sang con.",
      "section": "explain",
      "source": "Tiêm mũi sơ sinh sớm giúp phòng lây truyền vi rút viêm gan B từ mẹ sang con; hiệu quả phòng bệnh giảm dần nếu tiêm muộn, vì vậy cần tiêm càng sớm càng tốt sau khi trẻ ra đời.",
      "passage_ids": [
        "tc-p02"
      ]
    },
    "reason": "Phần explain chọn r2 nhưng dùng số 24 không có trong trích đoạn đó. Chọn thêm mã thực sự hỗ trợ số và đối tượng này, hoặc sửa lời đúng nguồn"
  }
]
```

**Lần gọi 1: render · 16.936 giây · 411 token ra**

```json
{
    "lesson": {
        "answer": [
            {
                "evidence": [
                    {
                    "reference": "r1"
                    }
                ],
                "text": "Vắc xin viêm gan B mũi sơ sinh được tiêm trong vòng 24 giờ đầu sau sinh."
            },
            {
                "evidence": [
                    {
                    "reference": "r2"
                    }
                ],
                "text": "Việc tiêm vắc xin này sớm giúp phòng lây truyền vi rút viêm gan B từ mẹ sang con."
            }
        ],
        "explain": [
            {
                "evidence": [
                    {
                    "reference": "r2"
                    }
                ],
                "text": "Thời điểm tiêm trong vòng 24 giờ đầu là quan trọng vì hiệu quả phòng bệnh sẽ giảm dần nếu tiêm muộn; do đó, nguyên tắc là cần tiêm càng sớm càng tốt ngay sau khi trẻ ra đời để ngăn chặn sự lây nhiễm từ mẹ sang con."
            },
            {
                "evidence": [
                    {
                    "reference": "r4"
                    }
                ],
                "text": "Sau mũi sơ sinh, các mũi vắc xin viêm gan B tiếp theo không được tiêm riêng lẻ mà được kết hợp trong vắc xin phối hợp DPT-VGB-Hib, tuân theo lịch trình Tiêm chủng mở rộng."
            }
        ],
        "example": [],
        "takeaway": [
            {
                "evidence": [
                    {
                    "reference": "r2"
                    }
                ],
                "text": "Việc tiêm vắc xin viêm gan B mũi đầu tiên càng sớm sau khi sinh càng mang lại hiệu quả phòng bệnh cao nhất trong việc ngăn chặn lây truyền virus từ mẹ sang con."
            }
        ]
    }
}
```

**Lần gọi 2: render · 17.774 giây · 411 token ra**

```json
{
  "lesson": {
    "answer": [
      {
        "evidence": [
          {
            "reference": "r1"
          }
        ],
        "text": "Vắc xin viêm gan B mũi sơ sinh được tiêm trong vòng 24 giờ đầu sau sinh."
      },
      {
        "evidence": [
          {
            "reference": "r2"
          }
        ],
        "text": "Việc tiêm vắc xin này sớm giúp phòng lây truyền vi rút viêm gan B từ mẹ sang con."
      }
    ],
    "explain": [
      {
        "evidence": [
          {
            "reference": "r2"
          }
        ],
        "text": "Thời điểm tiêm trong vòng 24 giờ đầu là quan trọng vì hiệu quả phòng bệnh sẽ giảm dần nếu tiêm muộn; do đó, nguyên tắc là cần tiêm càng sớm càng tốt ngay sau khi trẻ ra đời để ngăn chặn sự lây nhiễm từ mẹ sang con."
      },
      {
        "evidence": [
          {
            "reference": "r4"
          }
        ],
        "text": "Sau mũi sơ sinh, các mũi vắc xin viêm gan B tiếp theo không được tiêm riêng lẻ mà được kết hợp trong vắc xin phối hợp DPT-VGB-Hib, tuân theo lịch trình Tiêm chủng mở rộng."
      }
    ],
    "example": [],
    "takeaway": [
      {
        "evidence": [
          {
            "reference": "r2"
          }
        ],
        "text": "Việc tiêm vắc xin viêm gan B mũi đầu tiên càng sớm sau khi sinh càng mang lại hiệu quả phòng bệnh cao nhất trong việc ngăn chặn lây truyền virus từ mẹ sang con."
      }
    ]
  }
}
```

**Bảng nguồn:**
```json
{
  "r0": {
    "passage_id": "tc-p02",
    "quote": "Trẻ sơ sinh được tiêm hai loại vắc xin."
  },
  "r1": {
    "passage_id": "tc-p02",
    "quote": "Vắc xin viêm gan B mũi sơ sinh được tiêm trong vòng 24 giờ đầu sau sinh."
  },
  "r2": {
    "passage_id": "tc-p02",
    "quote": "Tiêm mũi sơ sinh sớm giúp phòng lây truyền vi rút viêm gan B từ mẹ sang con; hiệu quả phòng bệnh giảm dần nếu tiêm muộn, vì vậy cần tiêm càng sớm càng tốt sau khi trẻ ra đời."
  },
  "r3": {
    "passage_id": "tc-p02",
    "quote": "Vắc xin BCG phòng bệnh lao được tiêm một mũi duy nhất, càng sớm càng tốt và trong vòng 1 tháng sau sinh."
  },
  "r4": {
    "passage_id": "tc-p02",
    "quote": "Các mũi vắc xin viêm gan B tiếp theo được tiêm trong vắc xin phối hợp DPT-VGB-Hib theo lịch Tiêm chủng mở rộng."
  }
}
```

### screen-B1

Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả.

**Các gate:**
```json
[
  {
    "gate": "proof",
    "section": "explain",
    "unit": {
      "evidence": [
        {
          "reference": "r1"
        },
        {
          "reference": "r3"
        }
      ],
      "text": "Khi nói đến 'bỏ sót người bệnh', điều này xảy ra khi xét nghiệm không phát hiện ra bệnh ở những người thực sự mắc bệnh. Độ nhạy cao đồng nghĩa với việc tỷ lệ bỏ sót này rất thấp, giúp đảm bảo rằng hầu hết những người bệnh đều được tìm thấy trong bước sàng lọc đầu tiên.",
      "section": "explain",
      "source": "Độ nhạy là khả năng của test phát hiện đúng người có bệnh, bằng số dương tính thật chia cho tổng số người có bệnh: a ÷ (a + c).\nTest có độ nhạy cao ít bỏ sót người bệnh nên phù hợp cho sàng lọc ban đầu; test có độ đặc hiệu cao ít gây dương tính giả nên phù hợp để khẳng định chẩn đoán.",
      "passage_ids": [
        "dt-p13"
      ]
    },
    "reason": "Phần explain tăng mức khẳng định vượt trích đoạn nguồn."
  },
  {
    "gate": "proof",
    "section": "explain",
    "unit": {
      "evidence": [
        {
          "reference": "r1"
        },
        {
          "reference": "r3"
        }
      ],
      "text": "Khái niệm 'bỏ sót người bệnh' xảy ra khi xét nghiệm không phát hiện ra bệnh ở những người thực sự mắc bệnh; độ nhạy cao đồng nghĩa với việc tỷ lệ bỏ sót này rất thấp, giúp đảm bảo rằng hầu hết những người bệnh đều được tìm thấy trong bước sàng lọc đầu tiên.",
      "section": "explain",
      "source": "Độ nhạy là khả năng của test phát hiện đúng người có bệnh, bằng số dương tính thật chia cho tổng số người có bệnh: a ÷ (a + c).\nTest có độ nhạy cao ít bỏ sót người bệnh nên phù hợp cho sàng lọc ban đầu; test có độ đặc hiệu cao ít gây dương tính giả nên phù hợp để khẳng định chẩn đoán.",
      "passage_ids": [
        "dt-p13"
      ]
    },
    "reason": "Phần explain tăng mức khẳng định vượt trích đoạn nguồn."
  }
]
```

**Lần gọi 1: render · 28.405 giây · 686 token ra**

```json
{
  "lesson": {
    "answer": [
      {
        "evidence": [
          {
            "reference": "r1"
          }
        ],
        "text": "Độ nhạy là khả năng của một xét nghiệm phát hiện đúng những người thực sự mắc bệnh, được tính bằng cách chia số người dương tính thật cho tổng số người có bệnh."
      },
      {
        "evidence": [
          {
            "reference": "r2"
          }
        ],
        "text": "Độ đặc hiệu là khả năng của một xét nghiệm xác định đúng những người không mắc bệnh, được tính bằng cách chia số người âm tính thật cho tổng số người không có bệnh."
      },
      {
        "evidence": [
          {
            "reference": "r3"
          }
        ],
        "text": "Sự khác biệt chính nằm ở mục đích sử dụng: xét nghiệm có độ nhạy cao giúp giảm thiểu việc bỏ sót người bệnh, trong khi xét nghiệm có độ đặc hiệu cao giúp giảm thiểu việc báo sai là có bệnh (dương tính giả)."
      },
      {
        "evidence": [
          {
            "reference": "r3"
          }
        ],
        "text": "Do đó, xét nghiệm độ nhạy cao phù hợp để sàng lọc ban đầu nhằm tìm ra càng nhiều người bệnh càng tốt, còn xét nghiệm độ đặc hiệu cao phù hợp để khẳng định chẩn đoán nhằm tránh gây hoang mang cho người không bệnh."
      }
    ],
    "explain": [
      {
        "evidence": [
          {
            "reference": "r1"
          },
          {
            "reference": "r3"
          }
        ],
        "text": "Khi nói đến 'bỏ sót người bệnh', điều này xảy ra khi xét nghiệm không phát hiện ra bệnh ở những người thực sự mắc bệnh. Độ nhạy cao đồng nghĩa với việc tỷ lệ bỏ sót này rất thấp, giúp đảm bảo rằng hầu hết những người bệnh đều được tìm thấy trong bước sàng lọc đầu tiên."
      },
      {
        "evidence": [
          {
            "reference": "r2"
          },
          {
            "reference": "r3"
          }
        ],
        "text": "Ngược lại, 'dương tính giả' là tình trạng xét nghiệm báo có bệnh ở những người thực tế không mắc bệnh. Độ đặc hiệu cao giúp hạn chế tình trạng này, đảm bảo rằng kết quả dương tính chỉ xuất hiện ở những người thực sự bị bệnh, tránh gây lo lắng không cần thiết cho người khỏe mạnh."
      }
    ],
    "example": [
      ],
      "takeaway": [
        {
          "evidence": [
            {
              "reference": "r3"
            }
          ],
          "text": "Hãy nhớ rằng: Độ nhạy cao giúp 'không bỏ sót' người bệnh, còn độ đặc hiệu cao giúp 'không báo sai' người khỏe mạnh."
        }
      ]
    }
  }
```

**Lần gọi 2: render · 29.224 giây · 680 token ra**

```json
{
  "lesson": {
    "answer": [
      {
        "evidence": [
          {
            "reference": "r1"
          }
        ],
        "text": "Độ nhạy là khả năng của một xét nghiệm phát hiện đúng những người thực sự mắc bệnh, được tính bằng cách chia số người dương tính thật cho tổng số người có bệnh."
      },
      {
        "evidence": [
          {
            "reference": "r2"
          }
        ],
        "text": "Độ đặc hiệu là khả năng của một xét nghiệm xác định đúng những người không mắc bệnh, được tính bằng cách chia số người âm tính thật cho tổng số người không có bệnh."
      },
      {
        "evidence": [
          {
            "reference": "r3"
          }
        ],
        "text": "Sự khác biệt chính nằm ở mục đích sử dụng: xét nghiệm có độ nhạy cao giúp giảm thiểu việc bỏ sót người bệnh, trong khi xét nghiệm có độ đặc hiệu cao giúp giảm thiểu việc báo sai là có bệnh (dương tính giả)."
      },
      {
        "evidence": [
          {
            "reference": "r3"
          }
        ],
        "text": "Do đó, xét nghiệm độ nhạy cao phù hợp để sàng lọc ban đầu nhằm tìm ra càng nhiều người bệnh càng tốt, còn xét nghiệm độ đặc hiệu cao phù hợp để khẳng định chẩn đoán nhằm tránh gây hoang mang cho người không bệnh."
      }
    ],
    "explain": [
      {
        "evidence": [
          {
            "reference": "r1"
          },
          {
            "reference": "r3"
          }
        ],
        "text": "Khái niệm 'bỏ sót người bệnh' xảy ra khi xét nghiệm không phát hiện ra bệnh ở những người thực sự mắc bệnh; độ nhạy cao đồng nghĩa với việc tỷ lệ bỏ sót này rất thấp, giúp đảm bảo rằng hầu hết những người bệnh đều được tìm thấy trong bước sàng lọc đầu tiên."
      },
      {
        "evidence": [
          {
            "reference": "r2"
          },
          {
            "reference": "r3"
          }
        ],
        "text": "Ngược lại, 'dương tính giả' là tình trạng xét nghiệm báo có bệnh ở những người thực tế không mắc bệnh; độ đặc hiệu cao giúp hạn chế tình trạng này, đảm bảo rằng kết quả dương tính chỉ xuất hiện ở những người thực sự bị bệnh, tránh gây lo lắng không cần thiết cho người khỏe mạnh."
      }
    ],
    "example": [],
    "takeaway": [
      {
        "evidence": [
          {
            "reference": "r3"
          }
        ],
        "text": "Hãy nhớ rằng: Độ nhạy cao giúp 'không bỏ sót' người bệnh, còn độ đặc hiệu cao giúp 'không báo sai' người khỏe mạnh."
      }
    ]
  }
}
```

**Bảng nguồn:**
```json
{
  "r0": {
    "passage_id": "dt-p13",
    "quote": "Giá trị của một test sàng lọc được đánh giá bằng cách so sánh với chuẩn vàng trong bảng 2×2: a là dương tính thật, b là dương tính giả, c là âm tính giả, d là âm tính thật."
  },
  "r1": {
    "passage_id": "dt-p13",
    "quote": "Độ nhạy là khả năng của test phát hiện đúng người có bệnh, bằng số dương tính thật chia cho tổng số người có bệnh: a ÷ (a + c)."
  },
  "r2": {
    "passage_id": "dt-p13",
    "quote": "Độ đặc hiệu là khả năng của test xác định đúng người không có bệnh, bằng số âm tính thật chia cho tổng số người không có bệnh: d ÷ (b + d)."
  },
  "r3": {
    "passage_id": "dt-p13",
    "quote": "Test có độ nhạy cao ít bỏ sót người bệnh nên phù hợp cho sàng lọc ban đầu; test có độ đặc hiệu cao ít gây dương tính giả nên phù hợp để khẳng định chẩn đoán."
  },
  "r4": {
    "passage_id": "dt-p13",
    "quote": "Ví dụ với số liệu giả định: trong 200 người có bệnh, test dương tính ở 180 người, độ nhạy là 180 ÷ 200 = 90%."
  }
}
```

### screen-B2

Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả.

**Các gate:**
```json
[
  {
    "gate": "structure",
    "sections": {
      "answer": 3,
      "explain": 2,
      "takeaway": 1
    },
    "accepted": true
  },
  {
    "gate": "entailed",
    "verdict_count_expected": 11,
    "accepted": [
      false,
      false,
      false,
      false,
      false,
      false,
      false,
      false,
      false,
      false,
      false
    ]
  },
  {
    "gate": "structure",
    "sections": {},
    "accepted": false,
    "reason": "Thiếu nội dung đã kiểm tra ở phần answer"
  },
  {
    "gate": "structure",
    "sections": {
      "answer": 3,
      "explain": 2,
      "takeaway": 1
    },
    "accepted": true
  },
  {
    "gate": "entailed",
    "verdict_count_expected": 11,
    "accepted": [
      false,
      false,
      false,
      false,
      false,
      false,
      false,
      false,
      false,
      false,
      false
    ]
  },
  {
    "gate": "structure",
    "sections": {},
    "accepted": false,
    "reason": "Thiếu nội dung đã kiểm tra ở phần answer"
  }
]
```

**Lần gọi 1: render · 32.055 giây · 747 token ra**

```json
{
  "lesson": {
    "answer": [
      {
        "evidence": [
          {
            "reference": "r1"
          },
          {
            "reference": "r2"
          }
        ],
        "text": "Độ nhạy và độ đặc hiệu khác nhau ở đối tượng mục tiêu mà chúng đánh giá: độ nhạy đo khả năng phát hiện đúng người thực sự mắc bệnh (tỷ lệ dương tính thật trên tổng số người bệnh), trong khi độ đặc hiệu đo khả năng xác định đúng người không mắc bệnh (tỷ lệ âm tính thật trên tổng số người không bệnh)."
      },
      {
        "evidence": [
          {
            "reference": "r3"
          }
        ],
        "text": "Sự khác biệt này dẫn đến hệ quả ngược nhau: một test có độ nhạy cao sẽ hạn chế tối đa việc bỏ sót người bệnh (giảm âm tính giả), còn một test có độ đặc hiệu cao sẽ hạn chế tối đa việc báo sai người lành là bệnh (giảm dương tính giả)."
      },
      {
        "evidence": [
          {
            "reference": "r3"
          }
        ],
        "text": "Do đó, độ nhạy cao phù hợp cho sàng lọc ban đầu để không bỏ sót ai, còn độ đặc hiệu cao phù hợp để khẳng định chẩn đoán nhằm tránh gây hoang mang cho người không bệnh."
      }
    ],
    "explain": [
      {
        "evidence": [
          {
            "reference": "r1"
          },
          {
            "reference": "r3"
          }
        ],
        "text": "Về mặt ý nghĩa, 'bỏ sót người bệnh' (âm tính giả) xảy ra khi test không nhận ra bệnh nhân thực sự. Độ nhạy cao đồng nghĩa với việc test này 'nhạy cảm' với sự hiện diện của bệnh, nên nó quét qua nhóm người bệnh để tìm ra hầu hết các trường hợp dương tính thật, chỉ để lại rất ít trường hợp âm tính giả. Ngược lại, 'dương tính giả' xảy ra khi test báo bệnh cho người khỏe mạnh. Độ đặc hiệu cao nghĩa là test rất 'chính xác' trong việc phân biệt người bệnh và người không bệnh, nên nó từ chối báo dương tính cho những người không có bệnh, giúp giảm thiểu dương tính giả."
      },
      {
        "evidence": [
          {
            "reference": "r3"
          }
        ],
        "text": "Sự đánh đổi giữa hai khái niệm này nằm ở mục đích sử dụng: nếu ưu tiên không bỏ sót (độ nhạy), ta chấp nhận có thể có nhiều dương tính giả cần kiểm tra lại; nếu ưu tiên không báo sai (độ đặc hiệu), ta chấp nhận có thể bỏ sót một số ít trường hợp bệnh cần sàng lọc lại."
      }
    ],
    "example": [
      ],
      "takeaway": [
        {
          "evidence": [
            {
              "reference": "r3"
            }
          ],
          "text": "Tóm lại, độ nhạy và độ đặc hiệu là hai thước đo bổ trợ cho nhau: độ nhạy bảo vệ khỏi việc bỏ sót bệnh nhân, còn độ đặc hiệu bảo vệ khỏi việc chẩn đoán sai cho người khỏe mạnh."
        }
      ]
    }
  }
```

**Lần gọi 2: check · 6.148 giây · 11 token ra**

```json
{"i":0,"verdict":"yes"}
```

**Lần gọi 3: render · 33.314 giây · 747 token ra**

```json
{
  "lesson": {
    "answer": [
      {
        "evidence": [
          {
            "reference": "r1"
          },
          {
            "reference": "r2"
          }
        ],
        "text": "Độ nhạy và độ đặc hiệu khác nhau ở đối tượng mục tiêu mà chúng đánh giá: độ nhạy đo khả năng phát hiện đúng người thực sự mắc bệnh (tỷ lệ dương tính thật trên tổng số người bệnh), trong khi độ đặc hiệu đo khả năng xác định đúng người không mắc bệnh (tỷ lệ âm tính thật trên tổng số người không bệnh)."
      },
      {
        "evidence": [
          {
            "reference": "r3"
          }
        ],
        "text": "Sự khác biệt này dẫn đến hệ quả ngược nhau: một test có độ nhạy cao sẽ hạn chế tối đa việc bỏ sót người bệnh (giảm âm tính giả), còn một test có độ đặc hiệu cao sẽ hạn chế tối đa việc báo sai người lành là bệnh (giảm dương tính giả)."
      },
      {
        "evidence": [
          {
            "reference": "r3"
          }
        ],
        "text": "Do đó, độ nhạy cao phù hợp cho sàng lọc ban đầu để không bỏ sót ai, còn độ đặc hiệu cao phù hợp để khẳng định chẩn đoán nhằm tránh gây hoang mang cho người không bệnh."
      }
    ],
    "explain": [
      {
        "evidence": [
          {
            "reference": "r1"
          },
          {
            "reference": "r3"
          }
        ],
        "text": "Về mặt ý nghĩa, 'bỏ sót người bệnh' (âm tính giả) xảy ra khi test không nhận ra bệnh nhân thực sự. Độ nhạy cao đồng nghĩa với việc test này 'nhạy cảm' với sự hiện diện của bệnh, nên nó quét qua nhóm người bệnh để tìm ra hầu hết các trường hợp dương tính thật, chỉ để lại rất ít trường hợp âm tính giả. Ngược lại, 'dương tính giả' xảy ra khi test báo bệnh cho người khỏe mạnh. Độ đặc hiệu cao nghĩa là test rất 'chính xác' trong việc phân biệt người bệnh và người không bệnh, nên nó từ chối báo dương tính cho những người không có bệnh, giúp giảm thiểu dương tính giả."
      },
      {
        "evidence": [
          {
            "reference": "r3"
          }
        ],
        "text": "Sự đánh đổi giữa hai khái niệm này nằm ở mục đích sử dụng: nếu ưu tiên không bỏ sót (độ nhạy), ta chấp nhận có thể có nhiều dương tính giả cần kiểm tra lại; nếu ưu tiên không báo sai (độ đặc hiệu), ta chấp nhận có thể bỏ sót một số ít trường hợp bệnh cần sàng lọc lại."
      }
    ],
    "example": [
      ],
      "takeaway": [
        {
          "evidence": [
            {
              "reference": "r3"
            }
          ],
          "text": "Tóm lại, độ nhạy và độ đặc hiệu là hai thước đo bổ trợ cho nhau: độ nhạy bảo vệ khỏi việc bỏ sót bệnh nhân, còn độ đặc hiệu bảo vệ khỏi việc chẩn đoán sai cho người khỏe mạnh."
        }
      ]
    }
  }
```

**Lần gọi 4: check · 1.906 giây · 12 token ra**

```json
{"i":10,"verdict":"no"}
```

**Bảng nguồn:**
```json
{
  "r0": {
    "passage_id": "dt-p13",
    "quote": "Giá trị của một test sàng lọc được đánh giá bằng cách so sánh với chuẩn vàng trong bảng 2×2: a là dương tính thật, b là dương tính giả, c là âm tính giả, d là âm tính thật."
  },
  "r1": {
    "passage_id": "dt-p13",
    "quote": "Độ nhạy là khả năng của test phát hiện đúng người có bệnh, bằng số dương tính thật chia cho tổng số người có bệnh: a ÷ (a + c)."
  },
  "r2": {
    "passage_id": "dt-p13",
    "quote": "Độ đặc hiệu là khả năng của test xác định đúng người không có bệnh, bằng số âm tính thật chia cho tổng số người không có bệnh: d ÷ (b + d)."
  },
  "r3": {
    "passage_id": "dt-p13",
    "quote": "Test có độ nhạy cao ít bỏ sót người bệnh nên phù hợp cho sàng lọc ban đầu; test có độ đặc hiệu cao ít gây dương tính giả nên phù hợp để khẳng định chẩn đoán."
  },
  "r4": {
    "passage_id": "dt-p13",
    "quote": "Ví dụ với số liệu giả định: trong 200 người có bệnh, test dương tính ở 180 người, độ nhạy là 180 ÷ 200 = 90%."
  }
}
```

### screen-B3

Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả.

**Các gate:**
```json
[
  {
    "gate": "proof",
    "section": "explain",
    "unit": {
      "evidence": [
        {
          "reference": "r1"
        }
      ],
      "text": "Khi nói đến 'bỏ sót người bệnh', điều này xảy ra khi xét nghiệm cho kết quả âm tính nhưng thực tế người đó lại mắc bệnh (tương ứng với biến c trong bảng 2x2). Độ nhạy càng cao thì khả năng phát hiện đúng người bệnh càng lớn, từ đó giảm thiểu số lượng người bị bỏ sót.",
      "section": "explain",
      "source": "Độ nhạy là khả năng của test phát hiện đúng người có bệnh, bằng số dương tính thật chia cho tổng số người có bệnh: a ÷ (a + c).",
      "passage_ids": [
        "dt-p13"
      ]
    },
    "reason": "Phần explain chọn r1 nhưng dùng số 2 không có trong trích đoạn đó. Chọn thêm mã thực sự hỗ trợ số và đối tượng này, hoặc sửa lời đúng nguồn"
  },
  {
    "gate": "structure",
    "sections": {
      "answer": 2,
      "explain": 2
    },
    "accepted": true
  },
  {
    "gate": "entailed",
    "verdict_count_expected": 9,
    "accepted": [
      false,
      false,
      false,
      false,
      false,
      false,
      false,
      false,
      false
    ]
  },
  {
    "gate": "structure",
    "sections": {},
    "accepted": false,
    "reason": "Thiếu nội dung đã kiểm tra ở phần answer"
  }
]
```

**Lần gọi 1: render · 21.782 giây · 472 token ra**

```json
{
  "sentences": {
    "answer": [
      {
        "evidence": [
          {
            "reference": "r1"
          }
        ],
        "text": "Độ nhạy là khả năng của một xét nghiệm phát hiện đúng những người thực sự mắc bệnh, được tính bằng tỷ lệ dương tính thật chia cho tổng số người có bệnh."
      },
      {
        "evidence": [
          {
            "reference": "r2"
          }
        ],
        "text": "Độ đặc hiệu là khả năng của một xét nghiệm xác định đúng những người không mắc bệnh, được tính bằng tỷ lệ âm tính thật chia cho tổng số người không có bệnh."
      },
      {
        "evidence": [
          {
            "reference": "r3"
          }
        ],
        "text": "Sự khác biệt cốt lõi nằm ở mục đích: độ nhạy cao giúp giảm thiểu việc bỏ sót người bệnh (phù hợp sàng lọc), trong khi độ đặc hiệu cao giúp giảm thiểu dương tính giả (phù hợp khẳng định chẩn đoán)."
      }
    ],
    "explain": [
      {
        "evidence": [
          {
            "reference": "r1"
          }
        ],
        "text": "Khi nói đến 'bỏ sót người bệnh', điều này xảy ra khi xét nghiệm cho kết quả âm tính nhưng thực tế người đó lại mắc bệnh (tương ứng với biến c trong bảng 2x2). Độ nhạy càng cao thì khả năng phát hiện đúng người bệnh càng lớn, từ đó giảm thiểu số lượng người bị bỏ sót."
      },
      {
        "evidence": [
          {
            "reference": "r2"
          }
        ],
        "text": "Về 'dương tính giả', đây là tình huống xét nghiệm báo dương tính nhưng người đó thực tế không có bệnh (tương ứng với biến b). Độ đặc hiệu cao đồng nghĩa với việc xét nghiệm ít bị nhầm lẫn như vậy, giúp xác định chính xác những người khỏe mạnh."
      }
    ]
  }
}
```

**Lần gọi 2: render · 22.859 giây · 484 token ra**

```json
{
  "sentences": {
    "answer": [
      {
        "evidence": [
          {
            "reference": "r1"
          },
          {
            "reference": "r2"
          }
        ],
        "text": "Độ nhạy là khả năng của một xét nghiệm phát hiện đúng những người thực sự mắc bệnh, được tính bằng tỷ lệ dương tính thật chia cho tổng số người có bệnh. Ngược lại, độ đặc hiệu là khả năng của một xét nghiệm xác định đúng những người không mắc bệnh, được tính bằng tỷ lệ âm tính thật chia cho tổng số người không có bệnh."
      },
      {
        "evidence": [
          {
            "reference": "r3"
          }
        ],
        "text": "Sự khác biệt cốt lõi nằm ở mục đích: độ nhạy cao giúp giảm thiểu việc bỏ sót người bệnh (phù hợp sàng lọc), trong khi độ đặc hiệu cao giúp giảm thiểu dương tính giả (phù hợp khẳng định chẩn đoán)."
      }
    ],
    "explain": [
      {
        "evidence": [
          {
            "reference": "r1"
          },
          {
            "reference": "r0"
          }
        ],
        "text": "Về khía cạnh 'bỏ sót người bệnh', điều này xảy ra khi xét nghiệm cho kết quả âm tính nhưng thực tế người đó lại mắc bệnh (tương ứng với biến c trong bảng 2x2). Độ nhạy càng cao thì khả năng phát hiện đúng người bệnh càng lớn, từ đó giảm thiểu số lượng người bị bỏ sót."
      },
      {
        "evidence": [
          {
            "reference": "r2"
          },
          {
            "reference": "r0"
          }
        ],
        "text": "Về khía cạnh 'dương tính giả', đây là tình huống xét nghiệm báo dương tính nhưng người đó thực tế không có bệnh (tương ứng với biến b). Độ đặc hiệu cao đồng nghĩa với việc xét nghiệm ít bị nhầm lẫn như vậy, giúp xác định chính xác những người khỏe mạnh."
      }
    ]
  }
}
```

**Lần gọi 3: check · 5.086 giây · 14 token ra**

```json
{"i": 0, "verdict": "yes"}
```

**Bảng nguồn:**
```json
{
  "r0": {
    "passage_id": "dt-p13",
    "quote": "Giá trị của một test sàng lọc được đánh giá bằng cách so sánh với chuẩn vàng trong bảng 2×2: a là dương tính thật, b là dương tính giả, c là âm tính giả, d là âm tính thật."
  },
  "r1": {
    "passage_id": "dt-p13",
    "quote": "Độ nhạy là khả năng của test phát hiện đúng người có bệnh, bằng số dương tính thật chia cho tổng số người có bệnh: a ÷ (a + c)."
  },
  "r2": {
    "passage_id": "dt-p13",
    "quote": "Độ đặc hiệu là khả năng của test xác định đúng người không có bệnh, bằng số âm tính thật chia cho tổng số người không có bệnh: d ÷ (b + d)."
  },
  "r3": {
    "passage_id": "dt-p13",
    "quote": "Test có độ nhạy cao ít bỏ sót người bệnh nên phù hợp cho sàng lọc ban đầu; test có độ đặc hiệu cao ít gây dương tính giả nên phù hợp để khẳng định chẩn đoán."
  },
  "r4": {
    "passage_id": "dt-p13",
    "quote": "Ví dụ với số liệu giả định: trong 200 người có bệnh, test dương tính ở 180 người, độ nhạy là 180 ÷ 200 = 90%."
  }
}
```

### screen-B5

Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả.

**Các gate:**
```json
[
  {
    "gate": "structure",
    "sections": {
      "answer": 3,
      "comparison": 2
    },
    "accepted": true
  },
  {
    "gate": "entailed",
    "verdict_count_expected": 10,
    "accepted": [
      false,
      false,
      false,
      false,
      false,
      false,
      false,
      false,
      false,
      false
    ]
  },
  {
    "gate": "structure",
    "sections": {},
    "accepted": false,
    "reason": "Thiếu nội dung đã kiểm tra ở phần answer"
  },
  {
    "gate": "structure",
    "sections": {
      "answer": 3,
      "comparison": 2
    },
    "accepted": true
  },
  {
    "gate": "entailed",
    "verdict_count_expected": 10,
    "accepted": [
      false,
      false,
      false,
      false,
      false,
      false,
      false,
      false,
      false,
      false
    ]
  },
  {
    "gate": "structure",
    "sections": {},
    "accepted": false,
    "reason": "Thiếu nội dung đã kiểm tra ở phần answer"
  }
]
```

**Lần gọi 1: render · 22.649 giây · 490 token ra**

```json
{
  "sentences": {
    "answer": [
      {
        "evidence": [
          {
            "reference": "r1"
          }
        ],
        "text": "Độ nhạy là khả năng của một xét nghiệm phát hiện đúng những người thực sự mắc bệnh, được tính bằng tỷ lệ dương tính thật chia cho tổng số người có bệnh."
      },
      {
        "evidence": [
          {
            "reference": "r2"
          }
        ],
        "text": "Độ đặc hiệu là khả năng của một xét nghiệm xác định đúng những người không mắc bệnh, được tính bằng tỷ lệ âm tính thật chia cho tổng số người không có bệnh."
      },
      {
        "evidence": [
          {
            "reference": "r3"
          }
        ],
        "text": "Khi một test có độ nhạy cao, nó sẽ ít bỏ sót người bệnh; ngược lại, khi một test có độ đặc hiệu cao, nó sẽ ít gây ra kết quả dương tính giả."
      }
    ],
    "comparison": [
      {
        "evidence": [
          {
            "reference": "r1"
          },
          {
            "reference": "r2"
          }
        ],
        "text": "Sự khác biệt cốt lõi nằm ở đối tượng được đánh giá: độ nhạy tập trung vào nhóm người có bệnh để đo lường khả năng phát hiện, trong khi độ đặc hiệu tập trung vào nhóm người không có bệnh để đo lường khả năng loại trừ chính xác. Về mặt toán học, độ nhạy dựa trên tổng số người có bệnh làm mẫu phân mẫu, còn độ đặc hiệu dựa trên tổng số người không có bệnh."
      },
      {
        "evidence": [
          {
            "reference": "r3"
          }
        ],
        "text": "Hệ quả thực tiễn của sự khác biệt này là mục đích sử dụng: độ nhạy cao ưu tiên cho sàng lọc ban đầu nhằm giảm thiểu bỏ sót bệnh nhân, còn độ đặc hiệu cao ưu tiên cho khẳng định chẩn đoán nhằm giảm thiểu việc chẩn đoán sai cho người khỏe mạnh."
      }
    ]
  }
}
```

**Lần gọi 2: check · 4.897 giây · 11 token ra**

```json
{"i":0,"verdict":"yes"}
```

**Lần gọi 3: render · 23.156 giây · 490 token ra**

```json
{
  "sentences": {
    "answer": [
      {
        "evidence": [
          {
            "reference": "r1"
          }
        ],
        "text": "Độ nhạy là khả năng của một xét nghiệm phát hiện đúng những người thực sự mắc bệnh, được tính bằng tỷ lệ dương tính thật chia cho tổng số người có bệnh."
      },
      {
        "evidence": [
          {
            "reference": "r2"
          }
        ],
        "text": "Độ đặc hiệu là khả năng của một xét nghiệm xác định đúng những người không mắc bệnh, được tính bằng tỷ lệ âm tính thật chia cho tổng số người không có bệnh."
      },
      {
        "evidence": [
          {
            "reference": "r3"
          }
        ],
        "text": "Khi một test có độ nhạy cao, nó sẽ ít bỏ sót người bệnh; ngược lại, khi một test có độ đặc hiệu cao, nó sẽ ít gây ra kết quả dương tính giả."
      }
    ],
    "comparison": [
      {
        "evidence": [
          {
            "reference": "r1"
          },
          {
            "reference": "r2"
          }
        ],
        "text": "Sự khác biệt cốt lõi nằm ở đối tượng được đánh giá: độ nhạy tập trung vào nhóm người có bệnh để đo lường khả năng phát hiện, trong khi độ đặc hiệu tập trung vào nhóm người không có bệnh để đo lường khả năng loại trừ chính xác. Về mặt toán học, độ nhạy dựa trên tổng số người có bệnh làm mẫu phân mẫu, còn độ đặc hiệu dựa trên tổng số người không có bệnh."
      },
      {
        "evidence": [
          {
            "reference": "r3"
          }
        ],
        "text": "Hệ quả thực tiễn của sự khác biệt này là mục đích sử dụng: độ nhạy cao ưu tiên cho sàng lọc ban đầu nhằm giảm thiểu bỏ sót bệnh nhân, còn độ đặc hiệu cao ưu tiên cho khẳng định chẩn đoán nhằm giảm thiểu việc chẩn đoán sai cho người khỏe mạnh."
      }
    ]
  }
}
```

**Lần gọi 4: check · 1.906 giây · 14 token ra**

```json
{"i": 0, "verdict": "yes"}
```

**Bảng nguồn:**
```json
{
  "r0": {
    "passage_id": "dt-p13",
    "quote": "Giá trị của một test sàng lọc được đánh giá bằng cách so sánh với chuẩn vàng trong bảng 2×2: a là dương tính thật, b là dương tính giả, c là âm tính giả, d là âm tính thật."
  },
  "r1": {
    "passage_id": "dt-p13",
    "quote": "Độ nhạy là khả năng của test phát hiện đúng người có bệnh, bằng số dương tính thật chia cho tổng số người có bệnh: a ÷ (a + c)."
  },
  "r2": {
    "passage_id": "dt-p13",
    "quote": "Độ đặc hiệu là khả năng của test xác định đúng người không có bệnh, bằng số âm tính thật chia cho tổng số người không có bệnh: d ÷ (b + d)."
  },
  "r3": {
    "passage_id": "dt-p13",
    "quote": "Test có độ nhạy cao ít bỏ sót người bệnh nên phù hợp cho sàng lọc ban đầu; test có độ đặc hiệu cao ít gây dương tính giả nên phù hợp để khẳng định chẩn đoán."
  },
  "r4": {
    "passage_id": "dt-p13",
    "quote": "Ví dụ với số liệu giả định: trong 200 người có bệnh, test dương tính ở 180 người, độ nhạy là 180 ÷ 200 = 90%."
  }
}
```

## 10. Artifact tái kiểm

- `.local/logs/bloom-deep-20261217-probe.json`: toàn bộ prompt, raw JSON, tham số, gate và các phép đối chiếu checker trên dữ liệu tổng hợp.
- `.local/logs/bloom-deep-20261217-offline.json`: probe bộ lọc, mã nguồn số 24 và các dạng phản hồi checker.
- `.local/logs/bloom-deep-20261217-workflow.json`: phiên T4 riêng, các bước khởi động và finally dừng model.
- `.local/logs/bloom-deep-20261217-shutdown.json`: xác minh backend disabled, không phiên Colab, cổng đóng và HTTP ai_disabled.
- `.local/bloom-deep-probe-20261217.py`: bộ chạy trực tiếp renderer; các biến thể schema/sampling chỉ nằm ở subclass trong bộ chạy.

### Kết quả checker thô của các biến thể

```json
[
  {
    "name": "current",
    "gates": [],
    "accepted": [
      true,
      false,
      true
    ],
    "expected": [
      true,
      false,
      true
    ],
    "calls": [
      {
        "task": "check",
        "prompt_version": "check-v1",
        "wire_options": {
          "temperature": 0.2,
          "num_ctx": 16384,
          "num_predict": 2048
        },
        "wire_format": "json",
        "raw": "{\"verdicts\":[{\"i\":0,\"verdict\":\"yes\"},{\"i\":1,\"verdict\":\"no\"},{\"i\":2,\"verdict\":\"yes\"}]}",
        "tokens_in": 465,
        "tokens_out": 34,
        "model": "qwen3.5:9b-q4_K_M@56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
        "timings": {
          "load_ms": 1.052204,
          "prompt_eval_ms": 579.582,
          "generation_ms": 1326.155
        },
        "seconds": 3.129
      }
    ]
  },
  {
    "name": "schema-only",
    "gates": [],
    "accepted": [
      true,
      false,
      true
    ],
    "expected": [
      true,
      false,
      true
    ],
    "calls": [
      {
        "task": "check",
        "prompt_version": "check-v1",
        "wire_options": {
          "temperature": 0.2,
          "num_ctx": 16384,
          "num_predict": 2048
        },
        "wire_format": {
          "type": "object",
          "properties": {
            "verdicts": {
              "type": "object",
              "properties": {
                "0": {
                  "type": "string",
                  "enum": [
                    "yes",
                    "partial",
                    "no"
                  ]
                },
                "1": {
                  "type": "string",
                  "enum": [
                    "yes",
                    "partial",
                    "no"
                  ]
                },
                "2": {
                  "type": "string",
                  "enum": [
                    "yes",
                    "partial",
                    "no"
                  ]
                }
              },
              "required": [
                "0",
                "1",
                "2"
              ],
              "additionalProperties": false
            }
          },
          "required": [
            "verdicts"
          ],
          "additionalProperties": false
        },
        "raw": "{\"verdicts\":{\"0\":\"yes\",\"1\":\"no\",\"2\":\"yes\"}}",
        "tokens_in": 465,
        "tokens_out": 18,
        "model": "qwen3.5:9b-q4_K_M@56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
        "timings": {
          "load_ms": 1.297282,
          "prompt_eval_ms": 80.641,
          "generation_ms": 759.798
        },
        "seconds": 2.044
      }
    ]
  },
  {
    "name": "sampling-only",
    "gates": [],
    "accepted": [
      true,
      false,
      true
    ],
    "expected": [
      true,
      false,
      true
    ],
    "calls": [
      {
        "task": "check",
        "prompt_version": "check-v1",
        "wire_options": {
          "temperature": 0,
          "num_ctx": 16384,
          "num_predict": 2048,
          "presence_penalty": 0,
          "frequency_penalty": 0,
          "repeat_penalty": 1
        },
        "wire_format": "json",
        "raw": "{\"verdicts\":[{\"i\":0,\"verdict\":\"yes\"},{\"i\":1,\"verdict\":\"no\"},{\"i\":2,\"verdict\":\"yes\"}]}",
        "tokens_in": 465,
        "tokens_out": 34,
        "model": "qwen3.5:9b-q4_K_M@56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
        "timings": {
          "load_ms": 1.273075,
          "prompt_eval_ms": 73.816,
          "generation_ms": 1342.975
        },
        "seconds": 2.568
      }
    ]
  },
  {
    "name": "schema-and-sampling",
    "gates": [],
    "accepted": [
      true,
      false,
      true
    ],
    "expected": [
      true,
      false,
      true
    ],
    "calls": [
      {
        "task": "check",
        "prompt_version": "check-v1",
        "wire_options": {
          "temperature": 0,
          "num_ctx": 16384,
          "num_predict": 2048,
          "presence_penalty": 0,
          "frequency_penalty": 0,
          "repeat_penalty": 1
        },
        "wire_format": {
          "type": "object",
          "properties": {
            "verdicts": {
              "type": "object",
              "properties": {
                "0": {
                  "type": "string",
                  "enum": [
                    "yes",
                    "partial",
                    "no"
                  ]
                },
                "1": {
                  "type": "string",
                  "enum": [
                    "yes",
                    "partial",
                    "no"
                  ]
                },
                "2": {
                  "type": "string",
                  "enum": [
                    "yes",
                    "partial",
                    "no"
                  ]
                }
              },
              "required": [
                "0",
                "1",
                "2"
              ],
              "additionalProperties": false
            }
          },
          "required": [
            "verdicts"
          ],
          "additionalProperties": false
        },
        "raw": "{\"verdicts\":{\"0\":\"yes\",\"1\":\"no\",\"2\":\"yes\"}}",
        "tokens_in": 465,
        "tokens_out": 18,
        "model": "qwen3.5:9b-q4_K_M@56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
        "timings": {
          "load_ms": 1.074005,
          "prompt_eval_ms": 84.842,
          "generation_ms": 764.519
        },
        "seconds": 2.296
      }
    ]
  },
  {
    "name": "B4-check-schema-only",
    "claims_expected": 9,
    "gates": [],
    "parsed": {
      "verdicts": {
        "0": "yes",
        "1": "yes",
        "2": "yes",
        "3": "yes",
        "4": "yes",
        "5": "yes",
        "6": "yes",
        "7": "yes",
        "8": "partial"
      }
    },
    "calls": [
      {
        "task": "check",
        "prompt_version": "check-v1",
        "wire_options": {
          "temperature": 0.2,
          "num_ctx": 16384,
          "num_predict": 2048
        },
        "wire_format": {
          "type": "object",
          "properties": {
            "verdicts": {
              "type": "object",
              "properties": {
                "0": {
                  "type": "string",
                  "enum": [
                    "yes",
                    "partial",
                    "no"
                  ]
                },
                "1": {
                  "type": "string",
                  "enum": [
                    "yes",
                    "partial",
                    "no"
                  ]
                },
                "2": {
                  "type": "string",
                  "enum": [
                    "yes",
                    "partial",
                    "no"
                  ]
                },
                "3": {
                  "type": "string",
                  "enum": [
                    "yes",
                    "partial",
                    "no"
                  ]
                },
                "4": {
                  "type": "string",
                  "enum": [
                    "yes",
                    "partial",
                    "no"
                  ]
                },
                "5": {
                  "type": "string",
                  "enum": [
                    "yes",
                    "partial",
                    "no"
                  ]
                },
                "6": {
                  "type": "string",
                  "enum": [
                    "yes",
                    "partial",
                    "no"
                  ]
                },
                "7": {
                  "type": "string",
                  "enum": [
                    "yes",
                    "partial",
                    "no"
                  ]
                },
                "8": {
                  "type": "string",
                  "enum": [
                    "yes",
                    "partial",
                    "no"
                  ]
                }
              },
              "required": [
                "0",
                "1",
                "2",
                "3",
                "4",
                "5",
                "6",
                "7",
                "8"
              ],
              "additionalProperties": false
            }
          },
          "required": [
            "verdicts"
          ],
          "additionalProperties": false
        },
        "raw": "{\"verdicts\": {\"0\": \"yes\", \"1\": \"yes\", \"2\": \"yes\", \"3\": \"yes\", \"4\": \"yes\", \"5\": \"yes\", \"6\": \"yes\", \"7\": \"yes\", \"8\": \"partial\"}}",
        "tokens_in": 2717,
        "tokens_out": 60,
        "model": "qwen3.5:9b-q4_K_M@56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
        "timings": {
          "load_ms": 1.505476,
          "prompt_eval_ms": 72.178,
          "generation_ms": 2471.847
        },
        "seconds": 3.797
      }
    ]
  },
  {
    "name": "B4-check-sampling-only",
    "claims_expected": 9,
    "gates": [],
    "parsed": {
      "i": 8,
      "verdict": "yes"
    },
    "calls": [
      {
        "task": "check",
        "prompt_version": "check-v1",
        "wire_options": {
          "temperature": 0,
          "num_ctx": 16384,
          "num_predict": 2048,
          "presence_penalty": 0,
          "frequency_penalty": 0,
          "repeat_penalty": 1
        },
        "wire_format": "json",
        "raw": "{\"i\":0,\"verdict\":\"yes\",\"i\":1,\"verdict\":\"yes\",\"i\":2,\"verdict\":\"yes\",\"i\":3,\"verdict\":\"yes\",\"i\":4,\"verdict\":\"yes\",\"i\":5,\"verdict\":\"yes\",\"i\":6,\"verdict\":\"yes\",\"i\":7,\"verdict\":\"yes\",\"i\":8,\"verdict\":\"yes\"}",
        "tokens_in": 2717,
        "tokens_out": 83,
        "model": "qwen3.5:9b-q4_K_M@56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
        "timings": {
          "load_ms": 1.511983,
          "prompt_eval_ms": 70.341,
          "generation_ms": 3360.79
        },
        "seconds": 4.774
      }
    ]
  },
  {
    "name": "B4-check-schema-and-sampling",
    "claims_expected": 9,
    "gates": [],
    "parsed": {
      "verdicts": {
        "0": "yes",
        "1": "yes",
        "2": "yes",
        "3": "yes",
        "4": "yes",
        "5": "yes",
        "6": "yes",
        "7": "yes",
        "8": "yes"
      }
    },
    "calls": [
      {
        "task": "check",
        "prompt_version": "check-v1",
        "wire_options": {
          "temperature": 0,
          "num_ctx": 16384,
          "num_predict": 2048,
          "presence_penalty": 0,
          "frequency_penalty": 0,
          "repeat_penalty": 1
        },
        "wire_format": {
          "type": "object",
          "properties": {
            "verdicts": {
              "type": "object",
              "properties": {
                "0": {
                  "type": "string",
                  "enum": [
                    "yes",
                    "partial",
                    "no"
                  ]
                },
                "1": {
                  "type": "string",
                  "enum": [
                    "yes",
                    "partial",
                    "no"
                  ]
                },
                "2": {
                  "type": "string",
                  "enum": [
                    "yes",
                    "partial",
                    "no"
                  ]
                },
                "3": {
                  "type": "string",
                  "enum": [
                    "yes",
                    "partial",
                    "no"
                  ]
                },
                "4": {
                  "type": "string",
                  "enum": [
                    "yes",
                    "partial",
                    "no"
                  ]
                },
                "5": {
                  "type": "string",
                  "enum": [
                    "yes",
                    "partial",
                    "no"
                  ]
                },
                "6": {
                  "type": "string",
                  "enum": [
                    "yes",
                    "partial",
                    "no"
                  ]
                },
                "7": {
                  "type": "string",
                  "enum": [
                    "yes",
                    "partial",
                    "no"
                  ]
                },
                "8": {
                  "type": "string",
                  "enum": [
                    "yes",
                    "partial",
                    "no"
                  ]
                }
              },
              "required": [
                "0",
                "1",
                "2",
                "3",
                "4",
                "5",
                "6",
                "7",
                "8"
              ],
              "additionalProperties": false
            }
          },
          "required": [
            "verdicts"
          ],
          "additionalProperties": false
        },
        "raw": "{\"verdicts\": {\"0\": \"yes\", \"1\": \"yes\", \"2\": \"yes\", \"3\": \"yes\", \"4\": \"yes\", \"5\": \"yes\", \"6\": \"yes\", \"7\": \"yes\", \"8\": \"yes\"}}",
        "tokens_in": 2717,
        "tokens_out": 60,
        "model": "qwen3.5:9b-q4_K_M@56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
        "timings": {
          "load_ms": 2.370891,
          "prompt_eval_ms": 93.466,
          "generation_ms": 2613.78
        },
        "seconds": 4.067
      }
    ]
  }
]
```

### Probe không cần model

```json
[
  {
    "text": "Không phải là lựa chọn tốt nhất cho mọi mục đích.",
    "strengths": [
      "best"
    ]
  },
  {
    "text": "Không thể coi test này là tốt nhất trong mọi tình huống.",
    "strengths": [
      "best"
    ]
  },
  {
    "text": "Không đảm bảo kết quả tối ưu.",
    "strengths": []
  },
  {
    "text": "Đây là lựa chọn tốt nhất.",
    "strengths": [
      "best"
    ]
  },
  {
    "checker_shape": "indexed_array",
    "data": {
      "verdicts": [
        {
          "i": 0,
          "verdict": "yes"
        },
        {
          "i": 1,
          "verdict": "yes"
        }
      ]
    },
    "accepted": [
      true,
      true
    ]
  },
  {
    "checker_shape": "missing_index",
    "data": {
      "verdicts": [
        {
          "i": 0,
          "verdict": "yes"
        }
      ]
    },
    "accepted": [
      true,
      false
    ]
  },
  {
    "checker_shape": "uppercase",
    "data": {
      "verdicts": [
        {
          "i": 0,
          "verdict": "YES"
        },
        {
          "i": 1,
          "verdict": "YES"
        }
      ]
    },
    "accepted": [
      false,
      false
    ]
  },
  {
    "checker_shape": "numeric_dict",
    "data": {
      "verdicts": {
        "0": "yes",
        "1": "yes"
      }
    },
    "accepted": [
      true,
      true
    ]
  },
  {
    "numeric_evidence": [
      "r2"
    ],
    "accepted": false,
    "reason": "Phần explain chọn r2 nhưng dùng số 24 không có trong trích đoạn đó. Chọn thêm mã thực sự hỗ trợ số và đối tượng này, hoặc sửa lời đúng nguồn"
  },
  {
    "numeric_evidence": [
      "r1"
    ],
    "accepted": true
  },
  {
    "numeric_evidence": [
      "r1",
      "r2"
    ],
    "accepted": true
  }
]
```

Tạo lúc 2026-12-17T17:15:12.153738+07:00. Chưa sửa hoặc push mã sản phẩm.
