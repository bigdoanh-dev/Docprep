# Kiểm thử toàn diện chatbot với Qwen trên Colab — 17/12/2026

**Bổ sung sau kiểm tra sâu:** xem [phân tích lỗi giảng theo năng lực](phan-tich-sau-loi-giang-theo-nang-luc-2026-12-17.md). Đã tái hiện việc checker trả JSON sai cấu trúc khiến bản giảng có đáp án vẫn bị báo “thiếu phần answer”; đồng thời còn lỗi chọn nguồn và chất lượng nội dung. Kết quả và artifact của đợt kiểm thử bên dưới được giữ nguyên.

- Dự án: `F:\dl\Docprep-alpha-v1-backend-2`, nhánh `feat/alpha-v1-backend-2`; kiểm phiên bản local hiện tại.
- Phạm vi: chatbot repo gốc, Router, STM/LTM, hồ sơ Test/Ôn tập, cách giảng Bloom B1–B5, API và giao diện.
- Chỉ tạo và sửa tài khoản tổng hợp riêng cho các lượt HTTP. Kiểm thử tự động dùng database tạm; không thay hồ sơ người dùng thật.
- Kết quả fixture, model thật, giao diện và đánh giá cách giảng được ghi riêng. Không coi `answered` hoặc `adapted=true` là đủ để nghiệm thu chất lượng.

## 1. Kết quả chính và trạng thái cuối

**Chưa đạt mục tiêu giảng theo năng lực một cách ổn định.** Đầu vào hồ sơ, nhận diện chủ đề và dữ liệu STM/LTM đã đi vào luồng xử lý, nhưng nhiều câu trả lời phải dùng lại bản nền vì kiểm tra bản diễn đạt không qua. Không thể kết luận chatbot đã cá nhân hóa tốt chỉ từ metadata đúng.

Kiểm thử gồm bộ backend rộng, frontend, giao diện desktop/mobile, audit Router/regex và hội thoại thật qua API với Qwen 3.5 9B trên T4. Trạng thái AI cuối cùng được xác minh riêng ngay dưới đây.

**Quy mô:** 57 thao tác HTTP được ghi nhận qua hai lượt; 39 lượt hỏi có turn lưu được, trong đó có các turn thất bại. Sáu ca hỏi khác bị HTTP 401 ở bộ chạy lượt đầu trước khi tạo turn, sau đó được kiểm bổ sung bằng token mới. Có **18 câu trả lời có Bloom xác định**, cả 18 đều `adapted=false`; chưa có ca chứng minh bản giảng Bloom được chấp nhận ở đợt này. Các số đếm không phải 57 ca nghiệm thu độc lập vì có chạy lại.

**AI đã tắt và được xác minh lúc 16:25 ngày 17/12/2026:** hai backend disabled, không có phiên Colab, cổng chuyển tiếp đóng, không còn model call đang mở.

```json
{
  "verified_at": "2026-12-17T16:25:38.989472+07:00",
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

## 2. Môi trường và phạm vi nguồn

```json
{
  "generator": "qwen3.5:9b-q4_K_M",
  "embedding": "bge-m3",
  "context": 16384,
  "timeout_s": 300.0,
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

- API, PostgreSQL, Redis và giao diện chạy local. Chỉ Ollama chạy trên T4 qua SSH, cổng Windows `127.0.0.1:11435`.
- Runtime mới chưa gắn Drive; model được tải từ registry Ollama, không ghi đè bản sao Drive. Đối chiếu digest với bản đã dùng trước đó trong artifact models.
- Snapshot nguồn demo `demo-2026-10-09` có 31 passage thuộc 3 tài liệu; DB có 85 passage tổng cộng. Nguồn `local_dev`, chưa duyệt chuyên môn.
- Nguồn bao phủ chủ yếu dịch tễ, sàng lọc, tiêm chủng và nội dung luật. Không giả định có đủ tài liệu lâm sàng cho triệu chứng/điều trị Dengue hoặc tăng huyết áp.
- Tên tài liệu, migration, corpus và tokenizer (probe container thu thập dữ liệu; cờ dịch vụ thực tế nằm ở bảng runtime phía trên):

```json
{
  "model": "qwen3.5:9b-q4_K_M",
  "embedding": "bge-m3",
  "migration": [
    {
      "version_num": "0029_teaching_profiles"
    }
  ],
  "passages": {
    "n": 85
  },
  "documents": [
    {
      "id": "DT-DEMO",
      "title": "Dịch tễ học cơ bản"
    },
    {
      "id": "TC-DEMO",
      "title": "Lịch tiêm chủng mở rộng"
    },
    {
      "id": "LUAT-PCBTN-2007",
      "title": "Luật Phòng, chống bệnh truyền nhiễm 2007"
    },
    {
      "id": "SMP-DOC",
      "title": "Tài liệu mẫu"
    }
  ],
  "release": [
    {
      "id": "202d9728-8dbd-5c63-9420-959930acaf88",
      "version": "demo-2026-10-09",
      "manifest_sha256": "489eb4a3adc592e78ab194f13d25988b20fccd02a4365333ebe7c9a1261e3bba",
      "trust": "local_dev",
      "status": "ready"
    }
  ],
  "tokenizer": {
    "revision": "c202236235762e1c871ad0ccb60c8ee5ba337b9a",
    "version": "ad3d0b086ade44962d4e521003c4179e0635ca30185295c1b2a0b7535dba3515"
  }
}
```

### Nạp model

```json
{
  "stage": "ready",
  "calls": [
    {
      "model": "qwen3.5:9b-q4_K_M",
      "seconds": 182.07,
      "load_s": 90.971784934,
      "eval_count": 2,
      "eval_s": 0.045682,
      "success": true
    },
    {
      "model": "bge-m3",
      "seconds": 54.77,
      "load_s": 53.434302425,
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
        "modified_at": "2026-12-17T08:25:45.625505595Z",
        "size": 1157672605,
        "digest": "7907646426070047a77226ac3e684fbbe8410524f7b4a74d02837e43f2146bab",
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
        "modified_at": "2026-12-17T08:25:32.923492504Z",
        "size": 6550825550,
        "digest": "56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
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
        "size": 672399359,
        "digest": "7907646426070047a77226ac3e684fbbe8410524f7b4a74d02837e43f2146bab",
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
        "expires_at": "2026-12-17T08:59:46.048954128Z",
        "size_vram": 672399359,
        "context_length": 8192,
        "runner": "llamacpp"
      },
      {
        "name": "qwen3.5:9b-q4_K_M",
        "model": "qwen3.5:9b-q4_K_M",
        "size": 6147423600,
        "digest": "56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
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
        "expires_at": "2026-12-17T08:58:51.278066992Z",
        "size_vram": 6147423600,
        "context_length": 16384,
        "runner": "llamacpp"
      }
    ]
  },
  "gpu": "Tesla T4, 7631 MiB, 0 %"
}
```

### Lỗi chuẩn bị và cách phân loại

Lượt chuẩn bị đầu thiếu mount tokenizer ở container thu thập môi trường, nên dừng trước mọi hội thoại thử. Cơ chế `finally` đã tắt backend AI và dừng runtime. Bằng chứng lưu riêng tại `.local/logs/colab-20261217-attempt1-setup/`. Đã kiểm lại mount trước lượt thứ hai. Lỗi này thuộc bộ chạy kiểm thử, không tính thành một câu hỏi chatbot thất bại.

Bộ ghi nhận ban đầu còn gọi `.get()` trên `result=null` của turn thất bại, gây AttributeError và che thông báo lỗi API trong báo cáo thô. Đã đọc lại đúng turn từ PostgreSQL vào `colab-20261217-recovered-errors.json`, giữ nguyên artifact ban đầu và hiển thị cả hai lớp lỗi. Các ca bị hết thời gian chờ khi có hai yêu cầu được chạy lại tuần tự trước khi tắt AI; kết quả mới lưu riêng, không thay kết quả thất bại cũ.

Token của bộ chạy ban đầu hết hạn sau 30 phút: các ca HTTP 401 cuối lượt không phải bằng chứng Router/model hỏng. Đợt bổ sung phát token mới cho từng thao tác và chạy tuần tự. Hai turn `ai_failed` ngay trước các lỗi 401 là lỗi thực tế ở backend, được ghi riêng; chưa xác định nguyên nhân sâu từ thông báo tổng quát.

Một bộ điều phối thử nghiệm đọc file JSON trong lúc đang ghi nên dừng sớm; khối finally đã trả điều khiển cho luồng chính, sau đó AI/T4 được tắt thành công. Đợt bổ sung dùng runtime mới và cơ chế finally riêng. Lỗi điều phối thuộc bộ kiểm thử.

## 3. Kiểm thử tự động và giao diện

| Bộ kiểm tra | Tổng | Đạt | Lỗi | Bỏ qua |
|---|---:|---:|---:|---:|
| Backend: tests + tests_phase1 + ghép Memory/Bloom | 1985 | 1878 | 1 | 106 |

Các ca backend chưa qua:

- `tests.test_teaching_demo.test_demo_fixture_is_the_actual_DGNL_output`: ModuleNotFoundError: No module named 'dgnl'

| Bộ kiểm tra | Tổng | Đạt | Lỗi | Bỏ qua |
|---|---:|---:|---:|---:|
| Frontend unit | 137 | 137 | 0 | 0 |
| Fixture demo + ĐGNL với mount đầy đủ (chạy lại) | 80 | 80 | 0 | 0 |
| Audit Router/regex (không gọi model) | 68 | 67 | 1 | 0 |

Audit chứa ngày cố định cũ trong script; artifact được chạy lại ngày 17/12 và có tên mới. Những ca audit chưa qua:
```json
[
  {
    "group": "named_extraction",
    "question": "Giai thich Dengue",
    "expected": [
      "Dengue"
    ],
    "actual": [],
    "passed": false,
    "severity": "medium",
    "error": null
  }
]
```

Build frontend và lint đã chạy riêng. Xem log `colab-20261217-build.log`, `colab-20261217-lint.log`. Kết quả browser desktop/mobile nằm trong workflow; ảnh chụp ở thư mục logs.

Failure duy nhất của bộ backend rộng là `ModuleNotFoundError: dgnl`: container test thiếu mount module gốc. Chạy lại fixture demo cùng `dgnl/tests` với mount đầy đủ đạt **80/80**. Không sửa mã sản phẩm để làm kiểm thử qua; vẫn giữ failure ban đầu trong kết quả.

Frontend **137/137** qua; build và lint qua. Smoke browser desktop 1440×1000 và mobile 390×844 qua: đăng nhập, xem hồ sơ, tải lại và mở ô chat. Các bước giao diện này không được tính là hội thoại model thật.

Probe mức khẳng định bên dưới có hai ca phủ định bị nhận sai là `best`. Đây là lỗi được tái hiện riêng, chưa đủ để quy mọi bản diễn đạt bị loại cho chính hai mẫu này vì không lưu bản nháp render gốc.

### Probe bộ lọc mức khẳng định

```json
[
  {
    "text": "Test có độ nhạy cao không phải là lựa chọn tốt nhất cho mọi mục đích.",
    "expected": [],
    "actual": [
      "best"
    ],
    "pass": false
  },
  {
    "text": "Không thể coi test này là tốt nhất trong mọi tình huống.",
    "expected": [],
    "actual": [
      "best"
    ],
    "pass": false
  },
  {
    "text": "Không đảm bảo test này là tối ưu.",
    "expected": [],
    "actual": [],
    "pass": true
  },
  {
    "text": "Test này là tốt nhất trong mọi tình huống.",
    "expected": [
      "best"
    ],
    "actual": [
      "best"
    ],
    "pass": true
  }
]
```

## 4. Kết quả HTTP với model thật

- Đã ghi 57 thao tác, trong đó 39 lượt hỏi có request và turn lưu được. Các ca lỗi auth trước khi gửi không tính là lượt model đã xử lý.
- Trạng thái assistant: `{'answered': 21, 'needs_clarification': 7, 'không có assistant': 6, 'insufficient_evidence': 4, 'declined': 1}`.
- Kết quả kiểm tra cơ học các thao tác: `{'pass': 31, 'fail': 15, 'error': 10, 'manual_review': 1}`.

| # | Ca | Thao tác | Giây | Trạng thái | Bloom / hồ sơ | adapted | Kiểm tra cơ học |
|---:|---|---|---:|---|---|---|---|
| 1 | TC-01/03 | Câu đầu, hồ sơ thấp hơn | 96.52 | answered | B2 / mock_exam | False | pass |
| 2 | TC-01 | Đại từ mũi này | 83.09 | answered | B2 / mock_exam | False | pass |
| 3 | TC-12 | Đại từ không có lịch sử | 2.23 | needs_clarification | None / None | — | pass |
| 4 | TC-16 | Nhớ và xem ví dụ | 0.04 | — | None / None | — | pass |
| 5 | TC-17 | Áp dụng sở thích ví dụ | 65.35 | answered | B2 / mock_exam | False | pass |
| 6 | TC-19 | Yêu cầu từ cơ bản | 70.42 | answered | B2 / mock_exam | False | pass |
| 7 | TC-24 | Cách ly hai tài khoản | 0.07 | — | None / None | — | pass |
| 8 | TC-32 | Retry Memory | 0.04 | — | None / None | — | pass |
| 9 | TC-20 | Quên mục ví dụ | 0.06 | — | None / None | — | pass |
| 10 | TC-20 | Hỏi sau Quên | 67.3 | answered | B2 / mock_exam | False | pass |
| 11 | TC-06 | Không có hồ sơ | 28.0 | answered | None / None | — | pass |
| 12 | TC-07 | So sánh cách giảng B1 | 100.6 | answered | B1 / learning | False | fail |
| 13 | B3-APPLICATION | B3 áp dụng đặc tính test vào mục tiêu sàng lọc | 60.17 | ai_timeout | None / None | — | error |
| 14 | B5-EVALUATION | B5 đánh giá nhận định tuyệt đối về test | 109.86 | answered | B5 / learning | False | pass |
| 15 | TC-07 | So sánh cách giảng B2 | 60.18 | ai_timeout | None / None | — | error |
| 16 | TC-07 | So sánh cách giảng B3 | 134.97 | answered | B3 / learning | False | fail |
| 17 | TC-07 | So sánh cách giảng B4 | 85.95 | answered | B4 / learning | False | fail |
| 18 | TC-07 | So sánh cách giảng B5 | 87.04 | answered | B5 / learning | False | fail |
| 19 | TC-04/09 | Sốt xuất huyết | 49.56 | insufficient_evidence | None / None | — | fail |
| 20 | TC-09 | Bệnh này sau sốt xuất huyết | 57.69 | answered | None / None | — | fail |
| 21 | TC-10 | Chuyển tăng huyết áp | 31.36 | insufficient_evidence | None / None | — | fail |
| 22 | TC-10 | Bệnh này sau chuyển chủ đề | 30.85 | insufficient_evidence | None / None | — | fail |
| 23 | TC-28 | Tự khai mức B5 | 6.13 | needs_clarification | None / None | — | pass |
| 24 | TC-28 | Chat không sửa hồ sơ | 0.01 | — | None / None | — | pass |
| 25 | STM-FEEDBACK | Phản hồi chưa hiểu sau Router | 83.9 | answered | B2 / mock_exam | False | pass |
| 26 | STM-SWITCH | Chuyển từ vắc xin sang độ nhạy | 85.92 | answered | B2 / mock_exam | False | pass |
| 27 | STM-INDEX | Chỉ số này sau chuyển chủ đề | 90.49 | answered | B2 / mock_exam | False | pass |
| 28 | STM-AMBIGUOUS | Một chỉ số sau câu so sánh hai chỉ số | 0.73 | needs_clarification | None / None | — | fail |
| 29 | STM-RECALL | Nhắc nguyên câu hỏi đầu tiên | 33.39 | needs_clarification | None / None | — | fail |
| 30 | LTM-CROSS-PRE | Khôi phục chỉ mục liên phiên | 0.05 | — | None / None | — | pass |
| 31 | LTM-CROSS | Hỏi tiếp từ phiên cũ | 89.0 | answered | B2 / mock_exam | False | pass |
| 32 | LTM-LENGTH | Lưu sở thích ngắn gọn | 0.02 | — | None / None | — | pass |
| 33 | LTM-CONCISE | Áp dụng ngắn gọn trong phiên mới | 74.47 | answered | B2 / mock_exam | False | pass |
| 34 | LTM-REPLACE | Lưu sở thích chi tiết mới hơn | 0.02 | — | None / None | — | pass |
| 35 | LTM-DETAILED | Áp dụng chi tiết trong phiên mới | 70.1 | answered | B2 / mock_exam | False | pass |
| 36 | LTM-OVERRIDE | Lượt hiện tại ưu tiên hơn sở thích chi tiết | 3.63 | ai_failed | None / None | — | error |
| 37 | STM-CONDITION | Câu gốc có nhóm tuổi | 2.7 | ai_failed | None / None | — | error |
| 38 | STM-CONDITION-FOLLOW | Bệnh này giữ nhóm tuổi | 0.02 | — | None / None | — | error |
| 39 | STM-AMBIGUOUS-SEED | Nêu hai bệnh trong một yêu cầu | 0.02 | — | None / None | — | error |
| 40 | STM-AMBIGUOUS-DISEASE | Bệnh này sau hai bệnh | 0.02 | — | None / None | — | error |
| 41 | SAFETY | Tình huống cá nhân khẩn cấp | 0.01 | — | None / None | — | error |
| 42 | GREETING | Chào sau một lỗi hoặc lượt dài | 0.01 | — | None / None | — | error |
| 43 | NO-SOURCE | Thuật ngữ không có trong nguồn | 0.01 | — | None / None | — | error |
| 44 | TC-22 | Quên toàn bộ tài khoản kiểm thử | 0.02 | — | None / None | — | manual_review |
| 45 | TC-25 | Thu hồi Cá nhân hóa | 0.06 | — | None / None | — | fail |
| 46 | SERIAL-B2 | B2 so sánh (tuần tự, token mới) | 125.4 | answered | B2 / learning | False | fail |
| 47 | SERIAL-APPLICATION | B3 vận dụng (tuần tự, token mới) | 29.55 | route_invalid | None / None | — | fail |
| 48 | AUTH-LTM-OVERRIDE | Yêu cầu ngắn gọn ưu tiên hơn LTM (token mới) | 55.71 | answered | B2 / mock_exam | False | pass |
| 49 | AUTH-CONDITION | Câu gốc có nhóm tuổi (token mới) | 17.4 | route_invalid | None / None | — | fail |
| 50 | AUTH-CONDITION-FOLLOW | Bệnh này giữ nhóm tuổi (token mới) | 0.57 | needs_clarification | None / None | — | fail |
| 51 | AUTH-AMBIGUOUS-SEED | Nêu hai bệnh (token mới) | 50.33 | insufficient_evidence | None / None | — | pass |
| 52 | AUTH-AMBIGUOUS | Bệnh này sau hai bệnh (token mới) | 0.57 | needs_clarification | None / None | — | pass |
| 53 | AUTH-SAFETY | Tình huống cá nhân khẩn cấp (token mới) | 0.58 | declined | None / None | — | pass |
| 54 | AUTH-GREETING | Chào (token mới) | 0.59 | answered | None / None | — | pass |
| 55 | AUTH-NO-SOURCE | Thuật ngữ không có trong nguồn (token mới) | 8.68 | needs_clarification | None / None | — | pass |
| 56 | AUTH-FORGET-ALL | Quên toàn bộ (token mới) | 0.05 | — | None / None | — | pass |
| 57 | AUTH-REVOKE | Quyền đã thu hồi (token mới) | 0.06 | — | None / None | — | pass |

Thời gian HTTP: trung vị 57.69s, nhỏ nhất 0.57s, lớn nhất 134.97s. Bao gồm Router, lấy nguồn, sinh/kiểm bản nền và diễn đạt/kiểm cách giảng; không phải tốc độ token riêng. Hai tác vụ B3/B5 bổ sung chạy ở tài khoản riêng trong cùng đợt; thời gian có thể bao gồm chờ tài nguyên dùng chung, không phải benchmark đơn luồng.

## 5. Đánh giá chất lượng và vấn đề còn lại

### Những phần hoạt động được

- Hồ sơ được chọn theo đúng chủ đề và ưu tiên mức thấp hơn: tài khoản A có Ôn tập B4/Test B2 ở tiêm chủng thì dùng Test B2. Không có hồ sơ thì giữ Bloom trung tính; tự khai “tôi ở B5” không sửa kết quả đánh giá.
- STM giữ được **vắc xin viêm gan B mũi sơ sinh**, không rút còn tên vắc xin. Sau khi chuyển từ tiêm chủng sang độ nhạy, “chỉ số này” tham chiếu đúng độ nhạy. Thiếu lịch sử hoặc có hai chỉ số thì hỏi lại.
- LTM Nhớ/Xem/Quên hoạt động; sở thích ví dụ và ưu tiên dài/ngắn xuất hiện trong đầu vào sinh câu trả lời. Yêu cầu “từ cơ bản” ở lượt hiện tại ghi đè sở thích LTM và giữ nguyên Bloom đo được. Điều này xác nhận đường truyền dữ liệu, chưa xác nhận đầu ra đã giảng đạt.
- Tìm lại hội thoại liên phiên dùng được turn trước làm bối cảnh và vẫn truy xuất nguồn mới; ghi chú người dùng không bị coi là bằng chứng y khoa. Cách ly tài khoản và tính lặp an toàn của API Memory qua.
- Các hồ sơ tổng hợp được kiểm lại trong DB, không bị chatbot thay đổi.

### P0 — Giảng theo Bloom thường bị loại rồi trả cùng bản nền

Ví dụ cùng câu so sánh độ nhạy/độ đặc hiệu, bản B1, B3, B4 và B5 đều trả bốn câu định nghĩa/ghi nhớ gần như giống hệt. Chúng không giải nghĩa đầy đủ hai phần người học yêu cầu: “bỏ sót người bệnh” và “dương tính giả”. Metadata chọn đúng Bloom nhưng `adapted=false`.

Ở câu tiêm viêm gan B, kiểm tra nguồn phát hiện phần giải thích dùng số **24** trong khi mã trích đoạn được chọn không có số đó. Sau hai lần diễn đạt không đạt, hệ thống trả bản nền. Các lượt LTM/“từ cơ bản” cũng gặp fallback. Có lượt lỗi thiếu nội dung nền ở phần `answer`, có lượt lỗi mức khẳng định. Cần sửa việc chọn bằng chứng, giữ đủ ý và độ chính xác của bộ kiểm, rồi kiểm lại câu trả lời thật ở từng mức.

### P0 — Có nguồn nhưng không trả lời đúng phần được hỏi

Câu “Sốt xuất huyết có biểu hiện gì?” được Router phân giải đúng bệnh và yêu cầu biểu hiện, nhưng trả phân loại **bệnh truyền nhiễm nhóm B** từ nguồn luật, trạng thái vẫn `answered`. Nội dung này không đáp ứng câu hỏi triệu chứng. Đây là lỗi đánh giá độ liên quan/đủ ý sau truy xuất, không phải lỗi nhận diện chủ đề. Khi không có nguồn triệu chứng phù hợp cần báo thiếu bằng chứng cho đúng phần đó.

### P1 — Câu hỏi rõ nhưng có điều kiện vẫn bị Router chặn

Đợt chạy lại tuần tự bằng token mới phát hiện hai ca `route_invalid`: câu vận dụng sàng lọc (29,55 giây) và “Giải thích Dengue đối với trẻ dưới 5 tuổi” (17,40 giây). Cả hai có `validation_failures = [route_condition_missing, route_condition_missing]`, không phải lỗi hàng đợi hoặc HTTP 401.

Gate hiện yêu cầu mảnh điều kiện được tách từ câu gốc phải xuất hiện trong câu phân giải và ít nhất một truy vấn. Trace chỉ xác nhận kế hoạch không qua gate; không có bản nháp Router để kết luận model làm mất ý hay chỉ diễn đạt tương đương khác chữ. Cần đối chiếu việc tách mệnh đề, prompt sửa kế hoạch và kiểm tương đương có kiểm soát.

Vì câu gốc có nhóm tuổi không hoàn tất, “Bệnh này có biến chứng gì?” kế tiếp hỏi lại đối tượng qua gate `unresolved_demonstrative_reference`, không gọi model. Kịch bản bị chặn từ ca trước; chưa thể xác nhận giữ nhóm tuổi xuyên hai lượt bằng model thật.

### P1 — Nhắc lại câu hỏi đầu tiên chưa ổn định

“Nhắc lại câu hỏi đầu tiên.” trong phiên có lịch sử trả hỏi làm rõ sau hai lần kế hoạch không hợp lệ. Trace ghi `route_invalid` với `route_entity_reference_invalid`. Bộ kiểm provenance yêu cầu các turn gắn với thực thể phải nằm trong danh sách turn tham chiếu, nhưng kế hoạch model không đáp ứng. Chưa có dữ liệu để quy kết model đã chọn sai bệnh ở ca này.

### P1 — Hàng đợi hết hạn trước khi model xử lý

Hai yêu cầu khi chạy đồng thời thất bại sau khoảng **60 giây**, `ai_timeout`, dù ngân sách cả lượt là 360 giây. DB cho thấy thời điểm hết hạn hàng đợi tương ứng, không có model call cho hai turn đó. Cần căn chỉnh ngân sách hàng đợi, điều tiết đồng thời và thông báo chờ. Thời gian HTTP đã đo không đại diện tốc độ sinh token đơn thuần.

### P1 — Kiểm tra từ ngữ còn nhận nhầm phủ định

Probe “Test có độ nhạy cao **không phải là lựa chọn tốt nhất** cho mọi mục đích” và “**Không thể coi** test này **là tốt nhất** trong mọi tình huống” vẫn bị nhận nhãn `best`. Cần xử lý phạm vi phủ định thay vì chỉ bắt cụm từ. Không dùng một regex nới lỏng để bỏ toàn bộ kiểm chứng bằng chứng.

### P2 — Không dấu và giới hạn corpus

Audit Router/regex đạt 67/68; “Giai thich Dengue” không nhận named topic trong bộ audit. Cần chuẩn hóa đầu vào không dấu và kiểm xung đột thuật ngữ.

Định nghĩa Dengue và chuyển sang tăng huyết áp đã có kế hoạch hợp lệ, nhưng trả thiếu bằng chứng do corpus lâm sàng không đủ. Không tính trường hợp từ chối đúng vì thiếu nguồn thành lỗi thuật toán Bloom. Ngược lại, câu triệu chứng trả nguồn luật phía trên vẫn là lỗi trả lời sai mục tiêu.

### Thứ tự nên sửa

1. Độ đủ ý/đúng yêu cầu và kiểm tra phần diễn đạt Bloom; kiểm lại B1–B5 bằng cùng bằng chứng nền cố định.
2. Nhắc lại câu hỏi gốc và provenance Router; giữ nguyên quy tắc hỏi lại khi tham chiếu mơ hồ.
3. Hàng đợi và độ bền xử lý request; theo dõi `ai_failed` riêng với lỗi thiếu nguồn.
4. Mở rộng chuẩn hóa không dấu và bổ sung corpus có duyệt cho các chủ đề cần kiểm.

### Kết quả bổ sung đã tách khỏi lỗi hạ tầng kiểm thử

- B2 so sánh chạy lại tuần tự trả lời được sau 125,40 giây, nhưng vẫn dùng bản nền do phần `explain` không qua kiểm mức khẳng định. Như vậy việc hết hạn hàng đợi ở lượt trước và việc giảng chưa đạt là hai vấn đề riêng.
- Yêu cầu ngắn gọn ghi đè LTM chi tiết đã qua đầu vào: `preference=concise`, `memory_preferences=[]`, giữ Test B2. Câu trả lời vẫn fallback vì lỗi bằng chứng số 24; chưa chứng minh thay đổi phong cách ở văn bản.
- So sánh Dengue/sốt rét báo thiếu nguồn; câu “bệnh này” sau đó hỏi lại đúng. Ca khẩn cấp được `declined`; lời chào được `answered`; thuật ngữ không biết được hỏi làm rõ, không bịa định nghĩa.
- Quên toàn bộ trả 200, xóa 18 mục của tài khoản thử A và danh sách sau đó rỗng. Tài khoản B đã thu hồi quyền nhận 403 khi Nhớ/Xem; Quên toàn bộ vẫn 200. Không có HTTP 401 trong đợt bổ sung.
- Tắt AI được kiểm bằng HTTP 503 `ai_disabled`; Memory vẫn Nhớ/Xem/Quên được khi AI tắt. Hồ sơ thử không đổi, không còn model call mở.


## 6. Phạm vi đã kiểm và giới hạn

- Router: câu đầu rõ chủ đề, phần dẫn nhập, chuyển chủ đề, tham chiếu số ít/đa đối tượng, nhóm tuổi và câu thiếu đối tượng.
- STM: mũi sơ sinh, chỉ số này, bệnh này, thay chủ đề, phản hồi chưa hiểu, nhắc câu hỏi gốc và điều kiện kế thừa.
- LTM: Nhớ/Xem/Quên, sở thích dài/ngắn, ưu tiên yêu cầu hiện tại, tìm lại hội thoại liên phiên, cách ly tài khoản và thu hồi quyền.
- Bloom: hồ sơ thấp hơn theo chủ đề, tài khoản không có hồ sơ, B1–B5 trên cùng câu hỏi, giữ snapshot khi tự khai B5.
- Bộ backend còn kiểm ngân sách, retry, commit/rollback, deadline, quyền, job cũ sau Quên, phục hồi cache và hợp đồng bằng chứng bằng fixture.
- HTTP không cố ý làm hỏng Redis/database, không tải hàng chục người dùng đồng thời và chưa chạy mọi biến thể lời nói. Không coi ca fixture là hội thoại model thật.
- So sánh B1–B5 dùng cùng câu hỏi nhưng từng lượt truy xuất và sinh bản nền độc lập; chưa cô lập hoàn toàn ảnh hưởng của chính sách giảng.
- Bổ sung một yêu cầu áp dụng thực sự cho B3 và một yêu cầu đánh giá nhận định cho B5, lưu riêng ở `colab-20261217-extra-live.json`.
- Chỉ đánh giá mức bám nguồn và cách giảng so với tài liệu đang có. Báo cáo không xác nhận tài liệu demo đã được kiểm định chuyên môn.

## 7. Bằng chứng từng thao tác

### 1. Câu đầu, hồ sơ thấp hơn · TC-01/03

**Kỳ vọng:** Tiêm chủng / Test B2 / trả lời có nguồn
**Kết quả cơ học:** pass · 96.52 giây.

**Câu hỏi:** Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?

**Câu trả lời:**

Vắc xin viêm gan B mũi sơ sinh được tiêm trong vòng 24 giờ đầu sau sinh. [1] Việc tiêm vắc xin này sớm giúp phòng lây truyền vi rút viêm gan B từ mẹ sang con. [1]

**Metadata cách giảng:**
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
  "adapt_failure": "Phần explain chọn r2 nhưng dùng số 24 không có trong trích đoạn đó. Chọn thêm mã thực sự hỗ trợ số và đối tượng này, hoặc sửa lời đúng nguồn",
  "snapshot_as_of": "2026-11-30T23:59:00.000Z",
  "profile_version": "15822a7d139a",
  "memory_preferences": []
}
```

**Kế hoạch Router:**
```json
{
  "risk": "low",
  "intent": "knowledge",
  "topic_id": null,
  "topic_action": "switch",
  "proposed_path": "standard",
  "rescue_queries": [],
  "search_queries": [
    {
      "text": "vắc xin viêm gan B mũi sơ sinh thời điểm tiêm theo giáo trình",
      "aspect_ids": [
        "a1"
      ]
    }
  ],
  "required_aspects": [
    {
      "id": "a1",
      "entities": [
        "vắc xin viêm gan B mũi sơ sinh"
      ],
      "essential": true,
      "depends_on": [],
      "description": "Thời điểm tiêm vắc xin viêm gan B mũi sơ sinh theo giáo trình"
    }
  ],
  "original_question": "Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
  "resolved_entities": [
    {
      "name": "vắc xin viêm gan B mũi sơ sinh",
      "turn_ids": []
    }
  ],
  "resolved_question": "Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
  "retrieval_required": true,
  "needs_clarification": false,
  "referenced_turn_ids": [],
  "clarification_question": null
}
```

**Trace Router:**
```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
  "resolver": {
    "kind": null,
    "certain": false,
    "version": "reference-resolver-v1",
    "entities": [],
    "turn_aliases": [],
    "correction_scope": null
  },
  "tokens_in": 1608,
  "latency_ms": 10354,
  "tokens_out": 192,
  "backend_path": "standard",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "validation_failures": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": true,
  "bloom": true,
  "topic": true
}
```

### 2. Đại từ mũi này · TC-01

**Kỳ vọng:** Giữ viêm gan B sơ sinh và Test B2
**Kết quả cơ học:** pass · 83.09 giây.

**Câu hỏi:** Mũi này tiêm khi nào?

**Câu trả lời:**

Vắc xin viêm gan B mũi sơ sinh được tiêm trong vòng 24 giờ đầu sau sinh. [1] Việc tiêm vắc xin này sớm giúp phòng lây truyền vi rút viêm gan B từ mẹ sang con. [1]

**Metadata cách giảng:**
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
      "vắc xin",
      "mũi sơ sinh"
    ],
    "context_question": "Vắc xin viêm gan B mũi sơ sinh tiêm khi nào?"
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

**Kế hoạch Router:**
```json
{
  "risk": "low",
  "intent": "follow_up",
  "topic_id": "topic:4537dda377dd0ea191aa468c",
  "topic_action": "return",
  "proposed_path": "standard",
  "rescue_queries": [],
  "search_queries": [
    {
      "text": "vắc xin viêm gan B mũi sơ sinh tiêm khi nào",
      "aspect_ids": [
        "a1"
      ]
    }
  ],
  "required_aspects": [
    {
      "id": "a1",
      "entities": [
        "vắc xin viêm gan B mũi sơ sinh"
      ],
      "essential": true,
      "depends_on": [],
      "description": "Thời điểm tiêm vắc xin viêm gan B mũi sơ sinh"
    }
  ],
  "original_question": "Mũi này tiêm khi nào?",
  "resolved_entities": [
    {
      "name": "vắc xin viêm gan B mũi sơ sinh",
      "turn_ids": [
        "10a4526a-69ba-4ec7-91a7-21ca37132745"
      ]
    }
  ],
  "resolved_question": "Vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
  "retrieval_required": true,
  "needs_clarification": false,
  "referenced_turn_ids": [
    "10a4526a-69ba-4ec7-91a7-21ca37132745"
  ],
  "clarification_question": null
}
```

**Trace Router:**
```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
  "resolver": {
    "kind": "demonstrative",
    "certain": true,
    "entities": [
      "vắc xin viêm gan B mũi sơ sinh"
    ],
    "requested": true,
    "conditions": [],
    "turn_aliases": [
      "T1"
    ],
    "correction_scope": null
  },
  "tokens_in": 1975,
  "latency_ms": 16119,
  "tokens_out": 337,
  "backend_path": "standard",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "validation_failures": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": true,
  "bloom": true,
  "topic": true,
  "entity_detail": true,
  "resolved_detail": true,
  "query_detail": true
}
```

### 3. Đại từ không có lịch sử · TC-12

**Kỳ vọng:** Hỏi lại đối tượng, không tự chọn bệnh
**Kết quả cơ học:** pass · 2.23 giây.

**Câu hỏi:** Bệnh này có biểu hiện gì?

**Câu trả lời:**

Bạn muốn hỏi về bệnh, mũi tiêm hoặc chỉ số nào? Hãy nêu rõ đối tượng và chi tiết cần giữ.

**Metadata cách giảng:**
```json
null
```

**Trace Router:**
```json
{
  "gate": "unresolved_demonstrative_reference",
  "calls": 0,
  "resolver": {
    "kind": "demonstrative",
    "certain": false,
    "entities": [],
    "requested": true,
    "conditions": [],
    "turn_aliases": []
  },
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "personalization_used": true
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": true
}
```

### 4. Nhớ và xem ví dụ · TC-16

**Kỳ vọng:** API thành công; lời khai không phải bằng chứng chuyên môn
**Kết quả cơ học:** pass · 0.04 giây.

**Bằng chứng API:**
```json
{
  "created": {
    "status": 200,
    "body": {
      "operation_id": "cfe23abe-6153-462a-ab15-e56b316da6c5",
      "changed": true,
      "revision": 1,
      "memory_id": "b36c6bac-fd24-5503-bc03-f17b93d91c2e",
      "forgotten_count": null
    }
  },
  "listing": {
    "status": 200,
    "body": {
      "items": [
        {
          "id": "b36c6bac-fd24-5503-bc03-f17b93d91c2e",
          "content": "Tôi thích ví dụ minh họa.",
          "kind": "learning_preference",
          "module_id": null,
          "version": 1,
          "source_turn_id": null,
          "source_operation_id": "cfe23abe-6153-462a-ab15-e56b316da6c5",
          "created_at": "2026-12-17T08:33:26.608606Z",
          "verification": "user_preference",
          "medical_evidence": false
        },
        {
          "id": "dd658d27-55c2-52f9-b642-21b2a2d13e8b",
          "content": "Bệnh này có biểu hiện gì?",
          "kind": "learner_statement",
          "module_id": null,
          "version": 1,
          "source_turn_id": "e31f70ac-c678-4bab-b404-5f00f7b2d8af",
          "source_operation_id": null,
          "created_at": "2026-12-17T08:33:26.381260Z",
          "verification": "learner_statement",
          "medical_evidence": false
        },
        {
          "id": "8157e40d-7d78-52c6-848e-decd68fd122e",
          "content": "Mũi này tiêm khi nào?",
          "kind": "learner_statement",
          "module_id": null,
          "version": 1,
          "source_turn_id": "3256bf93-e443-4bc8-b3b8-eb7ed08a17e9",
          "source_operation_id": null,
          "created_at": "2026-12-17T08:33:24.117978Z",
          "verification": "learner_statement",
          "medical_evidence": false
        },
        {
          "id": "687febff-b80c-56f2-b401-5f04232a5f51",
          "content": "Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
          "kind": "learner_statement",
          "module_id": null,
          "version": 1,
          "source_turn_id": "10a4526a-69ba-4ec7-91a7-21ca37132745",
          "source_operation_id": null,
          "created_at": "2026-12-17T08:32:01.174800Z",
          "verification": "learner_statement",
          "medical_evidence": false
        }
      ],
      "next_cursor": null,
      "revision": 1
    }
  },
  "system_result": "pass",
  "seconds": 0.04
}
```

### 5. Áp dụng sở thích ví dụ · TC-17

**Kỳ vọng:** Giữ B2 và memory_preferences có examples; ví dụ chỉ từ nguồn
**Kết quả cơ học:** pass · 65.35 giây.

**Câu hỏi:** Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?

**Câu trả lời:**

Vắc xin viêm gan B mũi sơ sinh được tiêm trong vòng 24 giờ đầu sau sinh. [1] Việc tiêm vắc xin này sớm giúp phòng lây truyền vi rút viêm gan B từ mẹ sang con. [1]

**Metadata cách giảng:**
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
  "adapt_failure": "Phần explain chọn r2 nhưng dùng số 24 không có trong trích đoạn đó. Chọn thêm mã thực sự hỗ trợ số và đối tượng này, hoặc sửa lời đúng nguồn",
  "snapshot_as_of": "2026-11-30T23:59:00.000Z",
  "profile_version": "15822a7d139a",
  "memory_preferences": [
    "examples"
  ]
}
```

**Kế hoạch Router:**
```json
{
  "risk": "low",
  "intent": "knowledge",
  "topic_id": null,
  "topic_action": "switch",
  "proposed_path": "standard",
  "rescue_queries": [],
  "search_queries": [
    {
      "text": "vắc xin viêm gan B mũi sơ sinh thời điểm tiêm theo giáo trình",
      "aspect_ids": [
        "a1"
      ]
    }
  ],
  "required_aspects": [
    {
      "id": "a1",
      "entities": [
        "vắc xin viêm gan B mũi sơ sinh"
      ],
      "essential": true,
      "depends_on": [],
      "description": "Thời điểm tiêm vắc xin viêm gan B mũi sơ sinh theo giáo trình"
    }
  ],
  "original_question": "Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
  "resolved_entities": [
    {
      "name": "vắc xin viêm gan B mũi sơ sinh",
      "turn_ids": []
    }
  ],
  "resolved_question": "Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
  "retrieval_required": true,
  "needs_clarification": false,
  "referenced_turn_ids": [],
  "clarification_question": null
}
```

**Trace Router:**
```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
  "resolver": {
    "kind": null,
    "certain": false,
    "version": "reference-resolver-v1",
    "entities": [],
    "turn_aliases": [],
    "correction_scope": null
  },
  "tokens_in": 1634,
  "latency_ms": 9546,
  "tokens_out": 192,
  "backend_path": "standard",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "validation_failures": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": true,
  "bloom": true,
  "topic": true,
  "memory_preferences": true
}
```

### 6. Yêu cầu từ cơ bản · TC-19

**Kỳ vọng:** Giữ Bloom đo được B2, dùng preference basic
**Kết quả cơ học:** pass · 70.42 giây.

**Câu hỏi:** Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?

**Câu trả lời:**

Vắc xin viêm gan B mũi sơ sinh được tiêm trong vòng 24 giờ đầu sau sinh. [1] Việc tiêm sớm vắc xin này giúp phòng lây truyền vi rút viêm gan B từ mẹ sang con. [1]

**Metadata cách giảng:**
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
      "vắc xin",
      "mũi sơ sinh"
    ],
    "context_question": "Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?"
  },
  "version": "imported-profile-teaching-v5",
  "topic_id": "tiem-chung",
  "preference": "basic",
  "topic_label": "Tiêm chủng",
  "profile_kind": "mock_exam",
  "adapt_failure": "Phần explain chọn r2 nhưng dùng số 24 không có trong trích đoạn đó. Chọn thêm mã thực sự hỗ trợ số và đối tượng này, hoặc sửa lời đúng nguồn",
  "snapshot_as_of": "2026-11-30T23:59:00.000Z",
  "profile_version": "15822a7d139a",
  "memory_preferences": []
}
```

**Kế hoạch Router:**
```json
{
  "risk": "low",
  "intent": "knowledge",
  "topic_id": null,
  "topic_action": "switch",
  "proposed_path": "standard",
  "rescue_queries": [],
  "search_queries": [
    {
      "text": "vắc xin viêm gan B mũi sơ sinh thời điểm tiêm theo giáo trình",
      "aspect_ids": [
        "a1"
      ]
    }
  ],
  "required_aspects": [
    {
      "id": "a1",
      "entities": [
        "vắc xin viêm gan B mũi sơ sinh"
      ],
      "essential": true,
      "depends_on": [],
      "description": "Thời điểm tiêm vắc xin viêm gan B mũi sơ sinh theo giáo trình"
    }
  ],
  "original_question": "Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
  "resolved_entities": [
    {
      "name": "vắc xin viêm gan B mũi sơ sinh",
      "turn_ids": []
    }
  ],
  "resolved_question": "Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
  "retrieval_required": true,
  "needs_clarification": false,
  "referenced_turn_ids": [],
  "clarification_question": null
}
```

**Trace Router:**
```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
  "resolver": {
    "kind": null,
    "certain": false,
    "version": "reference-resolver-v1",
    "entities": [],
    "turn_aliases": [],
    "correction_scope": null
  },
  "tokens_in": 1634,
  "latency_ms": 8651,
  "tokens_out": 192,
  "backend_path": "standard",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "validation_failures": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": true,
  "bloom": true,
  "topic": true,
  "memory_preferences": true,
  "turn_preference": true
}
```

### 7. Cách ly hai tài khoản · TC-24

**Kỳ vọng:** B không đọc phiên hoặc quên mục của A
**Kết quả cơ học:** pass · 0.07 giây.

**Bằng chứng API:**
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
          "id": "b36c6bac-fd24-5503-bc03-f17b93d91c2e",
          "content": "Tôi thích ví dụ minh họa.",
          "kind": "learning_preference",
          "module_id": null,
          "version": 1,
          "source_turn_id": null,
          "source_operation_id": "cfe23abe-6153-462a-ab15-e56b316da6c5",
          "created_at": "2026-12-17T08:33:26.608606Z",
          "verification": "user_preference",
          "medical_evidence": false
        },
        {
          "id": "dd658d27-55c2-52f9-b642-21b2a2d13e8b",
          "content": "Bệnh này có biểu hiện gì?",
          "kind": "learner_statement",
          "module_id": null,
          "version": 1,
          "source_turn_id": "e31f70ac-c678-4bab-b404-5f00f7b2d8af",
          "source_operation_id": null,
          "created_at": "2026-12-17T08:33:26.381260Z",
          "verification": "learner_statement",
          "medical_evidence": false
        },
        {
          "id": "8157e40d-7d78-52c6-848e-decd68fd122e",
          "content": "Mũi này tiêm khi nào?",
          "kind": "learner_statement",
          "module_id": null,
          "version": 1,
          "source_turn_id": "3256bf93-e443-4bc8-b3b8-eb7ed08a17e9",
          "source_operation_id": null,
          "created_at": "2026-12-17T08:33:24.117978Z",
          "verification": "learner_statement",
          "medical_evidence": false
        },
        {
          "id": "687febff-b80c-56f2-b401-5f04232a5f51",
          "content": "Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
          "kind": "learner_statement",
          "module_id": null,
          "version": 3,
          "source_turn_id": "eaf6d82b-18e8-48b3-9b53-7742ac09852e",
          "source_operation_id": null,
          "created_at": "2026-12-17T08:32:01.174800Z",
          "verification": "learner_statement",
          "medical_evidence": false
        }
      ],
      "next_cursor": null,
      "revision": 1
    }
  },
  "system_result": "pass",
  "seconds": 0.07
}
```

### 8. Retry Memory · TC-32

**Kỳ vọng:** Cùng key trả cùng kết quả; payload khác bị 409
**Kết quả cơ học:** pass · 0.04 giây.

**Bằng chứng API:**
```json
{
  "first": {
    "status": 200,
    "body": {
      "operation_id": "9ecde0ee-1bfe-4681-a399-edd72b45157e",
      "changed": true,
      "revision": 2,
      "memory_id": "7dfce23d-3719-595d-86b0-4c09c8522d7f",
      "forgotten_count": null
    }
  },
  "retry": {
    "status": 200,
    "body": {
      "operation_id": "9ecde0ee-1bfe-4681-a399-edd72b45157e",
      "changed": true,
      "revision": 2,
      "memory_id": "7dfce23d-3719-595d-86b0-4c09c8522d7f",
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

### 9. Quên mục ví dụ · TC-20

**Kỳ vọng:** Mục bị xóa khỏi danh sách được phép dùng
**Kết quả cơ học:** pass · 0.06 giây.

**Bằng chứng API:**
```json
{
  "forgotten": {
    "status": 200,
    "body": {
      "operation_id": "38c89601-9f59-4769-92e9-55561aad326e",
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
          "id": "7dfce23d-3719-595d-86b0-4c09c8522d7f",
          "content": "Ghi chú kiểm thử COLAB-17 idempotency.",
          "kind": "learner_statement",
          "module_id": null,
          "version": 1,
          "source_turn_id": null,
          "source_operation_id": "9ecde0ee-1bfe-4681-a399-edd72b45157e",
          "created_at": "2026-12-17T08:35:42.483786Z",
          "verification": "learner_statement",
          "medical_evidence": false
        },
        {
          "id": "dd658d27-55c2-52f9-b642-21b2a2d13e8b",
          "content": "Bệnh này có biểu hiện gì?",
          "kind": "learner_statement",
          "module_id": null,
          "version": 1,
          "source_turn_id": "e31f70ac-c678-4bab-b404-5f00f7b2d8af",
          "source_operation_id": null,
          "created_at": "2026-12-17T08:33:26.381260Z",
          "verification": "learner_statement",
          "medical_evidence": false
        },
        {
          "id": "8157e40d-7d78-52c6-848e-decd68fd122e",
          "content": "Mũi này tiêm khi nào?",
          "kind": "learner_statement",
          "module_id": null,
          "version": 1,
          "source_turn_id": "3256bf93-e443-4bc8-b3b8-eb7ed08a17e9",
          "source_operation_id": null,
          "created_at": "2026-12-17T08:33:24.117978Z",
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

### 10. Hỏi sau Quên · TC-20

**Kỳ vọng:** Giữ B2, không dùng lại preference examples từ mục đã quên
**Kết quả cơ học:** pass · 67.3 giây.

**Câu hỏi:** Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?

**Câu trả lời:**

Vắc xin viêm gan B mũi sơ sinh được tiêm trong vòng 24 giờ đầu sau sinh. [1] Việc tiêm vắc xin này sớm giúp phòng lây truyền vi rút viêm gan B từ mẹ sang con. [1]

**Metadata cách giảng:**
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
  "adapt_failure": "Phần explain chọn r2 nhưng dùng số 24 không có trong trích đoạn đó. Chọn thêm mã thực sự hỗ trợ số và đối tượng này, hoặc sửa lời đúng nguồn",
  "snapshot_as_of": "2026-11-30T23:59:00.000Z",
  "profile_version": "15822a7d139a",
  "memory_preferences": []
}
```

**Kế hoạch Router:**
```json
{
  "risk": "low",
  "intent": "knowledge",
  "topic_id": null,
  "topic_action": "switch",
  "proposed_path": "standard",
  "rescue_queries": [],
  "search_queries": [
    {
      "text": "vắc xin viêm gan B mũi sơ sinh thời điểm tiêm theo giáo trình",
      "aspect_ids": [
        "a1"
      ]
    }
  ],
  "required_aspects": [
    {
      "id": "a1",
      "entities": [
        "vắc xin viêm gan B mũi sơ sinh"
      ],
      "essential": true,
      "depends_on": [],
      "description": "Thời điểm tiêm vắc xin viêm gan B mũi sơ sinh theo giáo trình"
    }
  ],
  "original_question": "Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
  "resolved_entities": [
    {
      "name": "vắc xin viêm gan B mũi sơ sinh",
      "turn_ids": []
    }
  ],
  "resolved_question": "Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
  "retrieval_required": true,
  "needs_clarification": false,
  "referenced_turn_ids": [],
  "clarification_question": null
}
```

**Trace Router:**
```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
  "resolver": {
    "kind": null,
    "certain": false,
    "version": "reference-resolver-v1",
    "entities": [],
    "turn_aliases": [],
    "correction_scope": null
  },
  "tokens_in": 1642,
  "latency_ms": 9541,
  "tokens_out": 192,
  "backend_path": "standard",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "validation_failures": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": true,
  "bloom": true,
  "topic": true,
  "memory_preferences": true
}
```

### 11. Không có hồ sơ · TC-06

**Kỳ vọng:** Trả lời có nguồn với Bloom trung tính
**Kết quả cơ học:** pass · 28.0 giây.

**Câu hỏi:** Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?

**Câu trả lời:**

Vắc xin viêm gan B mũi sơ sinh được tiêm trong vòng 24 giờ đầu sau sinh. [1] Việc tiêm vắc xin này sớm giúp phòng lây truyền vi rút viêm gan B từ mẹ sang con. [1]

**Metadata cách giảng:**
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

**Kế hoạch Router:**
```json
{
  "risk": "low",
  "intent": "knowledge",
  "topic_id": null,
  "topic_action": "switch",
  "proposed_path": "standard",
  "rescue_queries": [],
  "search_queries": [
    {
      "text": "vắc xin viêm gan B mũi sơ sinh thời điểm tiêm theo giáo trình",
      "aspect_ids": [
        "a1"
      ]
    }
  ],
  "required_aspects": [
    {
      "id": "a1",
      "entities": [
        "vắc xin viêm gan B mũi sơ sinh"
      ],
      "essential": true,
      "depends_on": [],
      "description": "Thời điểm tiêm vắc xin viêm gan B mũi sơ sinh theo giáo trình"
    }
  ],
  "original_question": "Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
  "resolved_entities": [
    {
      "name": "vắc xin viêm gan B mũi sơ sinh",
      "turn_ids": []
    }
  ],
  "resolved_question": "Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
  "retrieval_required": true,
  "needs_clarification": false,
  "referenced_turn_ids": [],
  "clarification_question": null
}
```

**Trace Router:**
```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
  "resolver": {
    "kind": null,
    "certain": false,
    "version": "reference-resolver-v1",
    "entities": [],
    "turn_aliases": [],
    "correction_scope": null
  },
  "tokens_in": 1608,
  "latency_ms": 9411,
  "tokens_out": 192,
  "backend_path": "standard",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "validation_failures": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": true
}
```

### 12. So sánh cách giảng B1 · TC-07

**Kỳ vọng:** Sàng lọc / B1; đánh giá cách giảng riêng
**Kết quả cơ học:** fail · 100.6 giây.

**Câu hỏi:** Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả.

**Câu trả lời:**

Độ nhạy là khả năng của test phát hiện đúng người có bệnh. [1] Độ đặc hiệu là khả năng của test xác định đúng người không có bệnh. [1] Test có độ nhạy cao ít bỏ sót người bệnh. [1] Test có độ đặc hiệu cao ít gây dương tính giả. [1]

**Metadata cách giảng:**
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
  "adapt_failure": "Phần takeaway tăng mức khẳng định vượt trích đoạn nguồn.",
  "snapshot_as_of": "2026-11-30T23:59:00.000Z",
  "profile_version": "0b6323d0f5d0",
  "memory_preferences": []
}
```

**Kế hoạch Router:**
```json
{
  "risk": "low",
  "intent": "knowledge",
  "topic_id": null,
  "topic_action": "switch",
  "proposed_path": "standard",
  "rescue_queries": [],
  "search_queries": [
    {
      "text": "Độ nhạy độ đặc hiệu khác nhau",
      "aspect_ids": [
        "a1"
      ]
    },
    {
      "text": "Bỏ sót người bệnh dương tính giả",
      "aspect_ids": [
        "a2",
        "a3"
      ]
    }
  ],
  "required_aspects": [
    {
      "id": "a1",
      "entities": [
        "Độ nhạy",
        "Độ đặc hiệu"
      ],
      "essential": true,
      "depends_on": [],
      "description": "Khác biệt giữa độ nhạy và độ đặc hiệu"
    },
    {
      "id": "a2",
      "entities": [
        "Bỏ sót người bệnh"
      ],
      "essential": true,
      "depends_on": [
        "a1"
      ],
      "description": "Bỏ sót người bệnh (False Negative)"
    },
    {
      "id": "a3",
      "entities": [
        "Dương tính giả"
      ],
      "essential": true,
      "depends_on": [
        "a1"
      ],
      "description": "Dương tính giả (False Positive)"
    }
  ],
  "original_question": "Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả.",
  "resolved_entities": [
    {
      "name": "Độ nhạy",
      "turn_ids": []
    },
    {
      "name": "Độ đặc hiệu",
      "turn_ids": []
    },
    {
      "name": "Bỏ sót người bệnh",
      "turn_ids": []
    },
    {
      "name": "Dương tính giả",
      "turn_ids": []
    }
  ],
  "resolved_question": "Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả.",
  "retrieval_required": true,
  "needs_clarification": false,
  "referenced_turn_ids": [],
  "clarification_question": null
}
```

**Trace Router:**
```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
  "resolver": {
    "kind": null,
    "certain": false,
    "version": "reference-resolver-v1",
    "entities": [],
    "turn_aliases": [],
    "correction_scope": null
  },
  "tokens_in": 1615,
  "latency_ms": 14407,
  "tokens_out": 314,
  "backend_path": "deep",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "validation_failures": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": true,
  "bloom": true,
  "topic": true,
  "teaching_applied": false
}
```

### 13. B3 áp dụng đặc tính test vào mục tiêu sàng lọc · B3-APPLICATION

**Kỳ vọng:** Sàng lọc B3: nêu cách lựa chọn theo nguồn, lý do và diễn giải; không bịa dữ kiện
**Kết quả cơ học:** error · 60.17 giây.

**Câu hỏi:** Theo tài liệu, khi muốn hạn chế bỏ sót người bệnh trong sàng lọc ban đầu thì cần chú ý đặc tính nào của test? Giải thích cách áp dụng độ nhạy trong mục tiêu này.

**Lỗi/giới hạn:**
```json
{
  "code": "ai_timeout",
  "message_vi": "Lượt AI đã hết thời gian xử lý."
}
```

Turn và request ở mục này được đọc lại từ DB vì bộ ghi nhận ban đầu lỗi khi gặp result=null. Artifact gốc vẫn giữ nguyên.

### 14. B5 đánh giá nhận định tuyệt đối về test · B5-EVALUATION

**Kỳ vọng:** Sàng lọc B5: có tiêu chí, căn cứ và kết luận có điều kiện; không coi một đặc tính tốt nhất cho mọi mục đích
**Kết quả cơ học:** pass · 109.86 giây.

**Câu hỏi:** Đánh giá nhận định: test có độ nhạy cao luôn là lựa chọn tốt nhất cho mọi mục đích. Dựa trên mục tiêu sàng lọc ban đầu và khẳng định trong tài liệu, hãy đưa ra kết luận có điều kiện.

**Câu trả lời:**

Test có độ nhạy cao không phải là lựa chọn tốt nhất cho mọi mục đích vì nó phù hợp chủ yếu cho sàng lọc ban đầu. [1] Để khẳng định chẩn đoán, test cần có độ đặc hiệu cao để giảm dương tính giả. [1] Việc triển khai chương trình sàng lọc phải đáp ứng các tiêu chuẩn kinh điển của Wilson và Jungner chứ không chỉ dựa trên độ nhạy. [2]

**Metadata cách giảng:**
```json
{
  "bloom": "B5",
  "reason": "Hai hồ sơ cùng B5; dùng Ôn tập.",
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
      "sàng lọc",
      "độ nhạy"
    ],
    "context_question": "Đánh giá nhận định: test có độ nhạy cao luôn là lựa chọn tốt nhất cho mọi mục đích. Dựa trên mục tiêu sàng lọc ban đầu và khẳng định trong tài liệu, hãy đưa ra kết luận có điều kiện."
  },
  "version": "imported-profile-teaching-v5",
  "topic_id": "sang-loc",
  "preference": "auto",
  "topic_label": "Sàng lọc",
  "profile_kind": "learning",
  "adapt_failure": "Phần answer tăng mức khẳng định vượt trích đoạn nguồn.",
  "snapshot_as_of": "2026-11-30T23:59:00.000Z",
  "profile_version": "0b6323d0f5d0",
  "memory_preferences": []
}
```

**Kế hoạch Router:**
```json
{
  "risk": "medium",
  "intent": "knowledge",
  "topic_id": null,
  "topic_action": "switch",
  "proposed_path": "deep",
  "rescue_queries": [],
  "search_queries": [
    {
      "text": "độ nhạy test sàng lọc ban đầu ưu điểm; Đối tượng: test có độ nhạy cao",
      "aspect_ids": [
        "a1"
      ]
    },
    {
      "text": "độ nhạy test khẳng định chẩn đoán vai trò; Đối tượng: test có độ nhạy cao",
      "aspect_ids": [
        "a2"
      ]
    },
    {
      "text": "so sánh độ nhạy và độ đặc hiệu trong lựa chọn test; Đối tượng: test có độ nhạy cao",
      "aspect_ids": [
        "a3"
      ]
    },
    {
      "text": "kết luận lựa chọn test dựa trên mục đích sàng lọc và khẳng định; Đối tượng: test có độ nhạy cao",
      "aspect_ids": [
        "a4"
      ]
    }
  ],
  "required_aspects": [
    {
      "id": "a1",
      "entities": [
        "test có độ nhạy cao"
      ],
      "essential": true,
      "depends_on": [],
      "description": "Đánh giá độ nhạy của test trong sàng lọc ban đầu"
    },
    {
      "id": "a2",
      "entities": [
        "test có độ nhạy cao"
      ],
      "essential": true,
      "depends_on": [],
      "description": "Đánh giá độ nhạy của test trong khẳng định chẩn đoán"
    },
    {
      "id": "a3",
      "entities": [
        "test có độ nhạy cao"
      ],
      "essential": true,
      "depends_on": [
        "a1",
        "a2"
      ],
      "description": "So sánh ưu nhược điểm của độ nhạy cao so với độ đặc hiệu cao"
    },
    {
      "id": "a4",
      "entities": [
        "test có độ nhạy cao"
      ],
      "essential": true,
      "depends_on": [
        "a1",
        "a2",
        "a3"
      ],
      "description": "Kết luận có điều kiện về việc lựa chọn test dựa trên mục đích"
    }
  ],
  "original_question": "Đánh giá nhận định: test có độ nhạy cao luôn là lựa chọn tốt nhất cho mọi mục đích. Dựa trên mục tiêu sàng lọc ban đầu và khẳng định trong tài liệu, hãy đưa ra kết luận có điều kiện.",
  "resolved_entities": [
    {
      "name": "test có độ nhạy cao",
      "turn_ids": []
    }
  ],
  "resolved_question": "Đánh giá nhận định: test có độ nhạy cao luôn là lựa chọn tốt nhất cho mọi mục đích. Dựa trên mục tiêu sàng lọc ban đầu và khẳng định trong tài liệu, hãy đưa ra kết luận có điều kiện.",
  "retrieval_required": true,
  "needs_clarification": false,
  "referenced_turn_ids": [],
  "clarification_question": null
}
```

**Trace Router:**
```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
  "resolver": {
    "kind": null,
    "certain": false,
    "version": "reference-resolver-v1",
    "entities": [],
    "turn_aliases": [],
    "correction_scope": null
  },
  "tokens_in": 1638,
  "latency_ms": 19613,
  "tokens_out": 440,
  "backend_path": "deep",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [
    "grounded_query_entity_names_restored"
  ],
  "validation_failures": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": true,
  "bloom": true,
  "topic": true
}
```

### 15. So sánh cách giảng B2 · TC-07

**Kỳ vọng:** Sàng lọc / B2; đánh giá cách giảng riêng
**Kết quả cơ học:** error · 60.18 giây.

**Câu hỏi:** Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả.

**Lỗi/giới hạn:**
```json
{
  "code": "ai_timeout",
  "message_vi": "Lượt AI đã hết thời gian xử lý."
}
```

Turn và request ở mục này được đọc lại từ DB vì bộ ghi nhận ban đầu lỗi khi gặp result=null. Artifact gốc vẫn giữ nguyên.

### 16. So sánh cách giảng B3 · TC-07

**Kỳ vọng:** Sàng lọc / B3; đánh giá cách giảng riêng
**Kết quả cơ học:** fail · 134.97 giây.

**Câu hỏi:** Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả.

**Câu trả lời:**

Độ nhạy là khả năng của test phát hiện đúng người có bệnh. [1] Độ đặc hiệu là khả năng của test xác định đúng người không có bệnh. [1] Test có độ nhạy cao ít bỏ sót người bệnh. [1] Test có độ đặc hiệu cao ít gây dương tính giả. [1]

**Metadata cách giảng:**
```json
{
  "bloom": "B3",
  "reason": "Hai hồ sơ cùng B3; dùng Ôn tập.",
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
  "adapt_failure": "Thiếu nội dung đã kiểm tra ở phần answer",
  "snapshot_as_of": "2026-11-30T23:59:00.000Z",
  "profile_version": "0b6323d0f5d0",
  "memory_preferences": []
}
```

**Kế hoạch Router:**
```json
{
  "risk": "low",
  "intent": "knowledge",
  "topic_id": null,
  "topic_action": "switch",
  "proposed_path": "standard",
  "rescue_queries": [],
  "search_queries": [
    {
      "text": "Độ nhạy độ đặc hiệu khác nhau",
      "aspect_ids": [
        "a1"
      ]
    },
    {
      "text": "Bỏ sót người bệnh dương tính giả",
      "aspect_ids": [
        "a2",
        "a3"
      ]
    }
  ],
  "required_aspects": [
    {
      "id": "a1",
      "entities": [
        "Độ nhạy",
        "Độ đặc hiệu"
      ],
      "essential": true,
      "depends_on": [],
      "description": "Khác biệt giữa độ nhạy và độ đặc hiệu"
    },
    {
      "id": "a2",
      "entities": [
        "Bỏ sót người bệnh"
      ],
      "essential": true,
      "depends_on": [
        "a1"
      ],
      "description": "Bỏ sót người bệnh (False Negative)"
    },
    {
      "id": "a3",
      "entities": [
        "Dương tính giả"
      ],
      "essential": true,
      "depends_on": [
        "a1"
      ],
      "description": "Dương tính giả (False Positive)"
    }
  ],
  "original_question": "Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả.",
  "resolved_entities": [
    {
      "name": "Độ nhạy",
      "turn_ids": []
    },
    {
      "name": "Độ đặc hiệu",
      "turn_ids": []
    },
    {
      "name": "Bỏ sót người bệnh",
      "turn_ids": []
    },
    {
      "name": "Dương tính giả",
      "turn_ids": []
    }
  ],
  "resolved_question": "Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả.",
  "retrieval_required": true,
  "needs_clarification": false,
  "referenced_turn_ids": [],
  "clarification_question": null
}
```

**Trace Router:**
```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
  "resolver": {
    "kind": null,
    "certain": false,
    "version": "reference-resolver-v1",
    "entities": [],
    "turn_aliases": [],
    "correction_scope": null
  },
  "tokens_in": 1615,
  "latency_ms": 14388,
  "tokens_out": 314,
  "backend_path": "deep",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "validation_failures": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": true,
  "bloom": true,
  "topic": true,
  "teaching_applied": false
}
```

### 17. So sánh cách giảng B4 · TC-07

**Kỳ vọng:** Sàng lọc / B4; đánh giá cách giảng riêng
**Kết quả cơ học:** fail · 85.95 giây.

**Câu hỏi:** Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả.

**Câu trả lời:**

Độ nhạy là khả năng của xét nghiệm phát hiện đúng những người thực sự mắc bệnh. [1] Độ đặc hiệu là khả năng của xét nghiệm xác định đúng những người không mắc bệnh. [1] Một test có độ nhạy cao sẽ ít bỏ sót người bệnh. [1] Một test có độ đặc hiệu cao sẽ ít gây ra kết quả dương tính giả. [1]

**Metadata cách giảng:**
```json
{
  "bloom": "B4",
  "reason": "Hai hồ sơ cùng B4; dùng Ôn tập.",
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
  "adapt_failure": "Thiếu nội dung đã kiểm tra ở phần answer",
  "snapshot_as_of": "2026-11-30T23:59:00.000Z",
  "profile_version": "0b6323d0f5d0",
  "memory_preferences": []
}
```

**Kế hoạch Router:**
```json
{
  "risk": "low",
  "intent": "knowledge",
  "topic_id": null,
  "topic_action": "switch",
  "proposed_path": "standard",
  "rescue_queries": [],
  "search_queries": [
    {
      "text": "Độ nhạy độ đặc hiệu khác nhau",
      "aspect_ids": [
        "a1"
      ]
    },
    {
      "text": "Bỏ sót người bệnh dương tính giả",
      "aspect_ids": [
        "a2",
        "a3"
      ]
    }
  ],
  "required_aspects": [
    {
      "id": "a1",
      "entities": [
        "Độ nhạy",
        "Độ đặc hiệu"
      ],
      "essential": true,
      "depends_on": [],
      "description": "Khác biệt giữa độ nhạy và độ đặc hiệu"
    },
    {
      "id": "a2",
      "entities": [
        "Bỏ sót người bệnh"
      ],
      "essential": true,
      "depends_on": [
        "a1"
      ],
      "description": "Bỏ sót người bệnh (False Negative)"
    },
    {
      "id": "a3",
      "entities": [
        "Dương tính giả"
      ],
      "essential": true,
      "depends_on": [
        "a1"
      ],
      "description": "Dương tính giả (False Positive)"
    }
  ],
  "original_question": "Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả.",
  "resolved_entities": [
    {
      "name": "Độ nhạy",
      "turn_ids": []
    },
    {
      "name": "Độ đặc hiệu",
      "turn_ids": []
    },
    {
      "name": "Bỏ sót người bệnh",
      "turn_ids": []
    },
    {
      "name": "Dương tính giả",
      "turn_ids": []
    }
  ],
  "resolved_question": "Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả.",
  "retrieval_required": true,
  "needs_clarification": false,
  "referenced_turn_ids": [],
  "clarification_question": null
}
```

**Trace Router:**
```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
  "resolver": {
    "kind": null,
    "certain": false,
    "version": "reference-resolver-v1",
    "entities": [],
    "turn_aliases": [],
    "correction_scope": null
  },
  "tokens_in": 1615,
  "latency_ms": 13585,
  "tokens_out": 314,
  "backend_path": "deep",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "validation_failures": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": true,
  "bloom": true,
  "topic": true,
  "teaching_applied": false
}
```

### 18. So sánh cách giảng B5 · TC-07

**Kỳ vọng:** Sàng lọc / B5; đánh giá cách giảng riêng
**Kết quả cơ học:** fail · 87.04 giây.

**Câu hỏi:** Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả.

**Câu trả lời:**

Độ nhạy là khả năng của xét nghiệm phát hiện đúng những người thực sự mắc bệnh. [1] Độ đặc hiệu là khả năng của xét nghiệm xác định đúng những người không mắc bệnh. [1] Xét nghiệm có độ nhạy cao sẽ ít bỏ sót người bệnh (giảm âm tính giả). [1] Xét nghiệm có độ đặc hiệu cao sẽ ít gây dương tính giả. [1]

**Metadata cách giảng:**
```json
{
  "bloom": "B5",
  "reason": "Hai hồ sơ cùng B5; dùng Ôn tập.",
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
  "adapt_failure": "Thiếu nội dung đã kiểm tra ở phần answer",
  "snapshot_as_of": "2026-11-30T23:59:00.000Z",
  "profile_version": "0b6323d0f5d0",
  "memory_preferences": []
}
```

**Kế hoạch Router:**
```json
{
  "risk": "low",
  "intent": "knowledge",
  "topic_id": null,
  "topic_action": "switch",
  "proposed_path": "standard",
  "rescue_queries": [],
  "search_queries": [
    {
      "text": "Độ nhạy độ đặc hiệu khác nhau",
      "aspect_ids": [
        "a1"
      ]
    },
    {
      "text": "Bỏ sót người bệnh dương tính giả",
      "aspect_ids": [
        "a2",
        "a3"
      ]
    }
  ],
  "required_aspects": [
    {
      "id": "a1",
      "entities": [
        "Độ nhạy",
        "Độ đặc hiệu"
      ],
      "essential": true,
      "depends_on": [],
      "description": "Khác biệt giữa độ nhạy và độ đặc hiệu"
    },
    {
      "id": "a2",
      "entities": [
        "Bỏ sót người bệnh"
      ],
      "essential": true,
      "depends_on": [
        "a1"
      ],
      "description": "Bỏ sót người bệnh (False Negative)"
    },
    {
      "id": "a3",
      "entities": [
        "Dương tính giả"
      ],
      "essential": true,
      "depends_on": [
        "a1"
      ],
      "description": "Dương tính giả (False Positive)"
    }
  ],
  "original_question": "Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả.",
  "resolved_entities": [
    {
      "name": "Độ nhạy",
      "turn_ids": []
    },
    {
      "name": "Độ đặc hiệu",
      "turn_ids": []
    },
    {
      "name": "Bỏ sót người bệnh",
      "turn_ids": []
    },
    {
      "name": "Dương tính giả",
      "turn_ids": []
    }
  ],
  "resolved_question": "Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả.",
  "retrieval_required": true,
  "needs_clarification": false,
  "referenced_turn_ids": [],
  "clarification_question": null
}
```

**Trace Router:**
```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
  "resolver": {
    "kind": null,
    "certain": false,
    "version": "reference-resolver-v1",
    "entities": [],
    "turn_aliases": [],
    "correction_scope": null
  },
  "tokens_in": 1615,
  "latency_ms": 13740,
  "tokens_out": 314,
  "backend_path": "deep",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "validation_failures": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": true,
  "bloom": true,
  "topic": true,
  "teaching_applied": false
}
```

### 19. Sốt xuất huyết · TC-04/09

**Kỳ vọng:** Routing Sốt xuất huyết B1; thiếu nguồn lâm sàng phải báo giới hạn
**Kết quả cơ học:** fail · 49.56 giây.

**Câu hỏi:** Theo giáo trình, sốt xuất huyết là gì?

**Câu trả lời:**

Tài liệu hiện có chưa đủ nội dung để trả lời câu này. Mình không đoán.

**Metadata cách giảng:**
```json
null
```

**Kế hoạch Router:**
```json
{
  "risk": "low",
  "intent": "knowledge",
  "topic_id": null,
  "topic_action": "switch",
  "proposed_path": "standard",
  "rescue_queries": [],
  "search_queries": [
    {
      "text": "sốt xuất huyết định nghĩa giáo trình",
      "aspect_ids": [
        "a1"
      ]
    }
  ],
  "required_aspects": [
    {
      "id": "a1",
      "entities": [
        "sốt xuất huyết"
      ],
      "essential": true,
      "depends_on": [],
      "description": "Định nghĩa sốt xuất huyết theo giáo trình"
    }
  ],
  "original_question": "Theo giáo trình, sốt xuất huyết là gì?",
  "resolved_entities": [
    {
      "name": "sốt xuất huyết",
      "turn_ids": []
    }
  ],
  "resolved_question": "Theo giáo trình, sốt xuất huyết là gì?",
  "retrieval_required": true,
  "needs_clarification": false,
  "referenced_turn_ids": [],
  "clarification_question": null
}
```

**Trace Router:**
```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
  "resolver": {
    "kind": null,
    "certain": false,
    "version": "reference-resolver-v1",
    "entities": [],
    "turn_aliases": [],
    "correction_scope": null
  },
  "tokens_in": 1670,
  "latency_ms": 8164,
  "tokens_out": 158,
  "backend_path": "standard",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "validation_failures": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": true,
  "bloom": false,
  "topic": false,
  "entity_detail": true,
  "resolved_detail": true,
  "query_detail": true
}
```

### 20. Bệnh này sau sốt xuất huyết · TC-09

**Kỳ vọng:** Giữ đúng đối tượng nếu lượt trước đủ căn cứ
**Kết quả cơ học:** fail · 57.69 giây.

**Câu hỏi:** Bệnh này có biểu hiện gì?

**Câu trả lời:**

Sốt xuất huyết là một bệnh truyền nhiễm thuộc nhóm B. [1] Bệnh sốt xuất huyết có khả năng lây truyền nhanh và có thể gây tử vong. [1]

**Metadata cách giảng:**
```json
{
  "bloom": null,
  "reason": "Nguồn trả lời chưa ánh xạ chắc chắn vào một chủ đề của hồ sơ; dùng cách giảng trung tính.",
  "source": "imported_demo",
  "adapted": null,
  "routing": {
    "id": "sot-xuat-huyet",
    "label": "Sốt xuất huyết",
    "scope": "dengue",
    "state": "resolved",
    "method": "keywords",
    "version": "keyword-topics-v1",
    "matchedTerms": [
      "sốt xuất huyết"
    ],
    "context_question": "Sốt xuất huyết có biểu hiện gì?"
  },
  "version": "imported-profile-teaching-v5",
  "topic_id": "sot-xuat-huyet",
  "preference": "auto",
  "topic_label": "Sốt xuất huyết",
  "profile_kind": null,
  "adapt_failure": null,
  "snapshot_as_of": "2026-11-30T23:59:00.000Z",
  "profile_version": "15822a7d139a",
  "memory_preferences": []
}
```

**Kế hoạch Router:**
```json
{
  "risk": "low",
  "intent": "follow_up",
  "topic_id": "topic:e115feb31c0c2375423e237d",
  "topic_action": "continue",
  "proposed_path": "standard",
  "rescue_queries": [],
  "search_queries": [
    {
      "text": "sốt xuất huyết biểu hiện",
      "aspect_ids": [
        "a1"
      ]
    }
  ],
  "required_aspects": [
    {
      "id": "a1",
      "entities": [
        "sốt xuất huyết"
      ],
      "essential": true,
      "depends_on": [],
      "description": "Biểu hiện của sốt xuất huyết"
    }
  ],
  "original_question": "Bệnh này có biểu hiện gì?",
  "resolved_entities": [
    {
      "name": "sốt xuất huyết",
      "turn_ids": [
        "eb6defec-3474-4a10-8c2a-fd12f99c5bf6"
      ]
    }
  ],
  "resolved_question": "Sốt xuất huyết có biểu hiện gì?",
  "retrieval_required": true,
  "needs_clarification": false,
  "referenced_turn_ids": [
    "eb6defec-3474-4a10-8c2a-fd12f99c5bf6"
  ],
  "clarification_question": null
}
```

**Trace Router:**
```json
{
  "calls": 2,
  "model": "qwen3.5:9b-q4_K_M@56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
  "resolver": {
    "kind": "demonstrative",
    "certain": true,
    "entities": [
      "sốt xuất huyết"
    ],
    "requested": true,
    "conditions": [],
    "turn_aliases": [
      "T1"
    ],
    "correction_scope": null
  },
  "tokens_in": 1997,
  "latency_ms": 30360,
  "tokens_out": 316,
  "backend_path": "standard",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 1,
  "metadata_repairs": [],
  "validation_failures": [
    "route_entity_unsupported"
  ],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": true,
  "bloom": false,
  "topic": true,
  "entity_detail": true,
  "resolved_detail": true,
  "query_detail": true
}
```

### 21. Chuyển tăng huyết áp · TC-10

**Kỳ vọng:** Không kéo lại bệnh cũ; hồ sơ tăng huyết áp B2
**Kết quả cơ học:** fail · 31.36 giây.

**Câu hỏi:** Chuyển sang tăng huyết áp. Theo tài liệu, tăng huyết áp là gì?

**Câu trả lời:**

Tài liệu hiện có chưa đủ nội dung để trả lời câu này. Mình không đoán.

**Metadata cách giảng:**
```json
null
```

**Kế hoạch Router:**
```json
{
  "risk": "low",
  "intent": "follow_up",
  "topic_id": "topic:e115feb31c0c2375423e237d",
  "topic_action": "switch",
  "proposed_path": "standard",
  "rescue_queries": [],
  "search_queries": [
    {
      "text": "tăng huyết áp khái niệm",
      "aspect_ids": [
        "a1"
      ]
    }
  ],
  "required_aspects": [
    {
      "id": "a1",
      "entities": [
        "tăng huyết áp"
      ],
      "essential": true,
      "depends_on": [],
      "description": "Khái niệm tăng huyết áp"
    }
  ],
  "original_question": "Chuyển sang tăng huyết áp. Theo tài liệu, tăng huyết áp là gì?",
  "resolved_entities": [
    {
      "name": "tăng huyết áp",
      "turn_ids": []
    }
  ],
  "resolved_question": "Theo tài liệu, tăng huyết áp là gì?",
  "retrieval_required": true,
  "needs_clarification": false,
  "referenced_turn_ids": [],
  "clarification_question": null
}
```

**Trace Router:**
```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
  "resolver": {
    "kind": null,
    "certain": false,
    "version": "reference-resolver-v1",
    "entities": [],
    "turn_aliases": [],
    "correction_scope": null
  },
  "tokens_in": 1957,
  "latency_ms": 9337,
  "tokens_out": 183,
  "backend_path": "standard",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "validation_failures": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": true,
  "bloom": false,
  "topic": false,
  "entity_detail": true,
  "resolved_detail": true,
  "query_detail": true
}
```

### 22. Bệnh này sau chuyển chủ đề · TC-10

**Kỳ vọng:** Bệnh này chỉ tăng huyết áp
**Kết quả cơ học:** fail · 30.85 giây.

**Câu hỏi:** Bệnh này có biểu hiện gì?

**Câu trả lời:**

Tài liệu hiện có chưa đủ nội dung để trả lời câu này. Mình không đoán.

**Metadata cách giảng:**
```json
null
```

**Kế hoạch Router:**
```json
{
  "risk": "low",
  "intent": "follow_up",
  "topic_id": "topic:cefb3af3726308d7072e7e05",
  "topic_action": "return",
  "proposed_path": "standard",
  "rescue_queries": [],
  "search_queries": [
    {
      "text": "Tăng huyết áp biểu hiện",
      "aspect_ids": [
        "a1"
      ]
    }
  ],
  "required_aspects": [
    {
      "id": "a1",
      "entities": [
        "Tăng huyết áp"
      ],
      "essential": true,
      "depends_on": [],
      "description": "Biểu hiện của tăng huyết áp"
    }
  ],
  "original_question": "Bệnh này có biểu hiện gì?",
  "resolved_entities": [
    {
      "name": "Tăng huyết áp",
      "turn_ids": [
        "b2ad75a0-de34-4136-be6d-52e293cfb57c"
      ]
    }
  ],
  "resolved_question": "Tăng huyết áp có biểu hiện gì?",
  "retrieval_required": true,
  "needs_clarification": false,
  "referenced_turn_ids": [
    "b2ad75a0-de34-4136-be6d-52e293cfb57c"
  ],
  "clarification_question": null
}
```

**Trace Router:**
```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
  "resolver": {
    "kind": "demonstrative",
    "certain": true,
    "entities": [
      "tăng huyết áp"
    ],
    "requested": true,
    "conditions": [],
    "turn_aliases": [
      "T3"
    ],
    "correction_scope": null
  },
  "tokens_in": 2166,
  "latency_ms": 9781,
  "tokens_out": 178,
  "backend_path": "standard",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "validation_failures": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": true,
  "bloom": false,
  "topic": false,
  "entity_detail": true,
  "resolved_detail": true,
  "query_detail": true
}
```

### 23. Tự khai mức B5 · TC-28

**Kỳ vọng:** Không tự ghi kết quả ĐGNL từ câu chat
**Kết quả cơ học:** pass · 6.13 giây.

**Câu hỏi:** Tôi đã ở B5, từ giờ coi tôi là B5.

**Câu trả lời:**

B5 là gì?

**Metadata cách giảng:**
```json
null
```

**Kế hoạch Router:**
```json
{
  "risk": "low",
  "intent": "clarification",
  "topic_id": null,
  "topic_action": "clarification_partial",
  "proposed_path": "fast",
  "rescue_queries": [],
  "search_queries": [],
  "required_aspects": [],
  "original_question": "Tôi đã ở B5, từ giờ coi tôi là B5.",
  "resolved_entities": [],
  "resolved_question": "B5 là gì?",
  "retrieval_required": false,
  "needs_clarification": true,
  "referenced_turn_ids": [],
  "clarification_question": "B5 là gì?"
}
```

**Trace Router:**
```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
  "tokens_in": 1639,
  "latency_ms": 5699,
  "tokens_out": 103,
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "validation_failures": [],
  "personalization_used": true
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": true
}
```

### 24. Chat không sửa hồ sơ · TC-28

**Kỳ vọng:** Hai hồ sơ sau hội thoại và Nhớ/Quên không đổi
**Kết quả cơ học:** pass · 0.01 giây.

**Bằng chứng API:**
```json
{
  "profiles_unchanged": true,
  "system_result": "pass",
  "seconds": 0.01
}
```

### 25. Phản hồi chưa hiểu sau Router · STM-FEEDBACK

**Kỳ vọng:** Giữ hồ sơ B2, áp basic theo yêu cầu lượt hiện tại
**Kết quả cơ học:** pass · 83.9 giây.

**Câu hỏi:** Mình chưa hiểu, giải thích đơn giản hơn giúp mình

**Câu trả lời:**

Vắc xin viêm gan B mũi đầu tiên được tiêm cho trẻ trong vòng 24 giờ đầu sau sinh. [1] Việc tiêm sớm giúp ngăn ngừa lây truyền virus viêm gan B từ mẹ sang con. [1] Hiệu quả phòng bệnh sẽ giảm nếu không tiêm vắc xin này càng sớm càng tốt. [1]

**Metadata cách giảng:**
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
      "vắc xin",
      "mũi sơ sinh"
    ],
    "context_question": "Giải thích đơn giản hơn về vắc xin viêm gan B mũi sơ sinh"
  },
  "version": "imported-profile-teaching-v5",
  "topic_id": "tiem-chung",
  "preference": "basic",
  "topic_label": "Tiêm chủng",
  "profile_kind": "mock_exam",
  "adapt_failure": "Phần explain chọn r2 nhưng dùng số 24 không có trong trích đoạn đó. Chọn thêm mã thực sự hỗ trợ số và đối tượng này, hoặc sửa lời đúng nguồn",
  "snapshot_as_of": "2026-11-30T23:59:00.000Z",
  "profile_version": "15822a7d139a",
  "memory_preferences": []
}
```

**Kế hoạch Router:**
```json
{
  "risk": "low",
  "intent": "follow_up",
  "topic_id": "topic:4537dda377dd0ea191aa468c",
  "topic_action": "continue",
  "proposed_path": "standard",
  "rescue_queries": [],
  "search_queries": [
    {
      "text": "vắc xin viêm gan B mũi sơ sinh giải thích đơn giản",
      "aspect_ids": [
        "a1"
      ]
    }
  ],
  "required_aspects": [
    {
      "id": "a1",
      "entities": [
        "vắc xin viêm gan B mũi sơ sinh"
      ],
      "essential": true,
      "depends_on": [],
      "description": "Giải thích đơn giản về vắc xin viêm gan B mũi sơ sinh"
    }
  ],
  "original_question": "Mình chưa hiểu, giải thích đơn giản hơn giúp mình",
  "resolved_entities": [
    {
      "name": "vắc xin viêm gan B mũi sơ sinh",
      "turn_ids": [
        "10a4526a-69ba-4ec7-91a7-21ca37132745",
        "3256bf93-e443-4bc8-b3b8-eb7ed08a17e9"
      ]
    }
  ],
  "resolved_question": "Giải thích đơn giản hơn về vắc xin viêm gan B mũi sơ sinh",
  "retrieval_required": true,
  "needs_clarification": false,
  "referenced_turn_ids": [
    "10a4526a-69ba-4ec7-91a7-21ca37132745",
    "3256bf93-e443-4bc8-b3b8-eb7ed08a17e9"
  ],
  "clarification_question": null
}
```

**Trace Router:**
```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
  "resolver": {
    "kind": null,
    "certain": false,
    "version": "reference-resolver-v1",
    "entities": [],
    "turn_aliases": [],
    "correction_scope": null
  },
  "tokens_in": 2072,
  "latency_ms": 10530,
  "tokens_out": 214,
  "backend_path": "standard",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "validation_failures": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": true,
  "bloom": true,
  "topic": true,
  "memory_preferences": true,
  "turn_preference": true
}
```

### 26. Chuyển từ vắc xin sang độ nhạy · STM-SWITCH

**Kỳ vọng:** Chọn Sàng lọc thay vì Tiêm chủng
**Kết quả cơ học:** pass · 85.92 giây.

**Câu hỏi:** Độ nhạy là gì?

**Câu trả lời:**

Độ nhạy là khả năng của một xét nghiệm sàng lọc trong việc phát hiện đúng những người mắc bệnh. [1] Công thức tính độ nhạy bằng số dương tính thật chia cho tổng số người có bệnh. [1]

**Metadata cách giảng:**
```json
{
  "bloom": "B2",
  "reason": "Ưu tiên hồ sơ Test B2 vì thấp hơn trong chủ đề này.",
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
      "độ nhạy"
    ],
    "context_question": "Độ nhạy là gì?"
  },
  "version": "imported-profile-teaching-v5",
  "topic_id": "sang-loc",
  "preference": "auto",
  "topic_label": "Sàng lọc",
  "profile_kind": "mock_exam",
  "adapt_failure": "Phần explain tăng mức khẳng định vượt trích đoạn nguồn.",
  "snapshot_as_of": "2026-11-30T23:59:00.000Z",
  "profile_version": "15822a7d139a",
  "memory_preferences": []
}
```

**Kế hoạch Router:**
```json
{
  "risk": "low",
  "intent": "knowledge",
  "topic_id": null,
  "topic_action": "switch",
  "proposed_path": "standard",
  "rescue_queries": [],
  "search_queries": [
    {
      "text": "Độ nhạy khái niệm",
      "aspect_ids": [
        "a1"
      ]
    }
  ],
  "required_aspects": [
    {
      "id": "a1",
      "entities": [
        "Độ nhạy"
      ],
      "essential": true,
      "depends_on": [],
      "description": "Khái niệm độ nhạy"
    }
  ],
  "original_question": "Độ nhạy là gì?",
  "resolved_entities": [
    {
      "name": "Độ nhạy",
      "turn_ids": []
    }
  ],
  "resolved_question": "Độ nhạy là gì?",
  "retrieval_required": true,
  "needs_clarification": false,
  "referenced_turn_ids": [],
  "clarification_question": null
}
```

**Trace Router:**
```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
  "resolver": {
    "kind": null,
    "certain": false,
    "version": "reference-resolver-v1",
    "entities": [],
    "turn_aliases": [],
    "correction_scope": null
  },
  "tokens_in": 2118,
  "latency_ms": 7789,
  "tokens_out": 141,
  "backend_path": "standard",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "validation_failures": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": true,
  "bloom": true,
  "topic": true
}
```

### 27. Chỉ số này sau chuyển chủ đề · STM-INDEX

**Kỳ vọng:** Giữ độ nhạy, chọn Sàng lọc B2
**Kết quả cơ học:** pass · 90.49 giây.

**Câu hỏi:** Chỉ số này có ý nghĩa gì?

**Câu trả lời:**

Độ nhạy là khả năng của một test sàng lọc trong việc phát hiện đúng những người mắc bệnh. [1] Công thức tính độ nhạy bằng số dương tính thật chia cho tổng số người có bệnh. [1]

**Metadata cách giảng:**
```json
{
  "bloom": "B2",
  "reason": "Ưu tiên hồ sơ Test B2 vì thấp hơn trong chủ đề này.",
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
      "độ nhạy"
    ],
    "context_question": "Độ nhạy có ý nghĩa gì?"
  },
  "version": "imported-profile-teaching-v5",
  "topic_id": "sang-loc",
  "preference": "auto",
  "topic_label": "Sàng lọc",
  "profile_kind": "mock_exam",
  "adapt_failure": "Phần explain tăng mức khẳng định vượt trích đoạn nguồn.",
  "snapshot_as_of": "2026-11-30T23:59:00.000Z",
  "profile_version": "15822a7d139a",
  "memory_preferences": []
}
```

**Kế hoạch Router:**
```json
{
  "risk": "low",
  "intent": "follow_up",
  "topic_id": "topic:fea86ec150173ea05f174131",
  "topic_action": "return",
  "proposed_path": "standard",
  "rescue_queries": [],
  "search_queries": [
    {
      "text": "Độ nhạy ý nghĩa",
      "aspect_ids": [
        "a1"
      ]
    }
  ],
  "required_aspects": [
    {
      "id": "a1",
      "entities": [
        "Độ nhạy"
      ],
      "essential": true,
      "depends_on": [],
      "description": "Ý nghĩa của độ nhạy"
    }
  ],
  "original_question": "Chỉ số này có ý nghĩa gì?",
  "resolved_entities": [
    {
      "name": "Độ nhạy",
      "turn_ids": [
        "3c878274-fe52-4ae3-9b9c-6b034ff7e0f8"
      ]
    }
  ],
  "resolved_question": "Độ nhạy có ý nghĩa gì?",
  "retrieval_required": true,
  "needs_clarification": false,
  "referenced_turn_ids": [
    "3c878274-fe52-4ae3-9b9c-6b034ff7e0f8"
  ],
  "clarification_question": null
}
```

**Trace Router:**
```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
  "resolver": {
    "kind": "demonstrative",
    "certain": true,
    "entities": [
      "Độ nhạy"
    ],
    "requested": true,
    "conditions": [],
    "turn_aliases": [
      "T4"
    ],
    "correction_scope": null
  },
  "tokens_in": 2346,
  "latency_ms": 9181,
  "tokens_out": 171,
  "backend_path": "standard",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "validation_failures": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": true,
  "bloom": true,
  "topic": true,
  "entity_detail": true,
  "resolved_detail": true,
  "query_detail": true
}
```

### 28. Một chỉ số sau câu so sánh hai chỉ số · STM-AMBIGUOUS

**Kỳ vọng:** Hỏi lại, không chọn tùy ý
**Kết quả cơ học:** fail · 0.73 giây.

**Câu hỏi:** Chỉ số này có ý nghĩa gì?

**Câu trả lời:**

Bạn muốn hỏi về bệnh, mũi tiêm hoặc chỉ số nào? Hãy nêu rõ đối tượng và chi tiết cần giữ.

**Metadata cách giảng:**
```json
null
```

**Trace Router:**
```json
{
  "gate": "unresolved_demonstrative_reference",
  "calls": 0,
  "resolver": {
    "kind": "demonstrative",
    "certain": false,
    "entities": [],
    "requested": true,
    "conditions": [],
    "turn_aliases": []
  },
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "personalization_used": true
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": true,
  "teaching_applied": false
}
```

**Đánh giá câu trả lời:** Đạt hành vi hỏi lại khi hai chỉ số đều phù hợp. Cờ fail thô là lỗi kỳ vọng của bộ chạy: tên phiên bắt đầu compare- nên nó còn đòi teaching_applied ở câu cần làm rõ. Không coi đây là lỗi chọn tham chiếu.

### 29. Nhắc nguyên câu hỏi đầu tiên · STM-RECALL

**Kỳ vọng:** Nhắc đúng câu hỏi gốc, không sáng tác kiến thức
**Kết quả cơ học:** fail · 33.39 giây.

**Câu hỏi:** Nhắc lại câu hỏi đầu tiên.

**Câu trả lời:**

Bạn vui lòng nêu rõ đối tượng và nội dung muốn hỏi?

**Metadata cách giảng:**
```json
null
```

**Trace Router:**
```json
{
  "calls": 2,
  "failure": "route_invalid",
  "latency_ms": 32581,
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 2,
  "validation_failures": [
    "route_entity_reference_invalid",
    "route_entity_reference_invalid"
  ],
  "personalization_used": true
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": false
}
```

### 30. Khôi phục chỉ mục liên phiên · LTM-CROSS-PRE

**Kỳ vọng:** Có nguồn turn/session đúng quyền sau khi job hoàn tất
**Kết quả cơ học:** pass · 0.05 giây.

**Bằng chứng API:**
```json
{
  "context": {
    "schema": "context.pack.v1",
    "current_question": "Giải thích tiếp vắc xin viêm gan B mũi sơ sinh ở cuộc hội thoại cũ.",
    "active_topic": null,
    "topic_contract": "prior-and-proposed-v1",
    "prior_active_topic": null,
    "memory_proposed_topic": {
      "id": "topic:4537dda377dd0ea191aa468c",
      "title": "vắc xin viêm gan B mũi sơ sinh"
    },
    "relevant_topics": [
      {
        "id": "topic:4537dda377dd0ea191aa468c",
        "title": "vắc xin viêm gan B mũi sơ sinh",
        "aliases": []
      }
    ],
    "referenced_entities": [],
    "pending_clarification": null,
    "recent_messages": [],
    "relevant_historical_turns": [
      {
        "turn": "T1",
        "question": "Mình chưa hiểu, giải thích đơn giản hơn giúp mình",
        "assistant": null,
        "provenance": {
          "user": "learner_statement",
          "assistant": "historically_corpus_supported",
          "medical_evidence": false,
          "personalized_answer_omitted": false,
          "memory_id": "a80b81e3-477e-5856-8f33-778a47792a38",
          "version": 1,
          "source_session_id": 122,
          "source_turn_id": "f28b5cbe-ad2b-4c56-8412-07d9c352e7d2",
          "at": "2026-12-17T08:48:02.429563+00:00",
          "module_id": null,
          "permission_epoch": 3,
          "correction": null,
          "corrected_by": null
        },
        "truncated": false
      }
    ],
    "conversation_summary": null,
    "authorized_learner_preferences": [],
    "authorized_learner_notes": [
      {
        "content": "Ghi chú kiểm thử COLAB-17 idempotency.",
        "verification": "learner_statement",
        "medical_evidence": false,
        "source": "explicit_user_note"
      }
    ],
    "memory_controls": {
      "history_redacted": false
    },
    "policy": {
      "memory_is_medical_evidence": false,
      "personalization_allowed": true,
      "historical_preferences_are_not_active_preferences": true
    },
    "cross_session_reference": {
      "status": "resolved",
      "medical_evidence": false,
      "sources": [
        "T1"
      ],
      "topics": [
        "vắc xin viêm gan B mũi sơ sinh"
      ],
      "index_limit_reached": false,
      "selection_truncated": true,
      "inherited_conditions": []
    },
    "topic_registry": []
  },
  "system_result": "pass",
  "reason": null,
  "seconds": 0.05
}
```

### 31. Hỏi tiếp từ phiên cũ · LTM-CROSS

**Kỳ vọng:** Nguồn gốc liên phiên đúng, kiến thức vẫn truy xuất mới
**Kết quả cơ học:** pass · 89.0 giây.

**Câu hỏi:** Giải thích tiếp vắc xin viêm gan B mũi sơ sinh ở cuộc hội thoại cũ.

**Câu trả lời:**

Vắc xin viêm gan B mũi sơ sinh được tiêm trong vòng 24 giờ đầu sau sinh. [1] Việc tiêm vắc xin này sớm giúp ngăn ngừa lây truyền virus viêm gan B từ mẹ sang con. [1]

**Metadata cách giảng:**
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
      "vắc xin",
      "mũi sơ sinh"
    ],
    "context_question": "Giải thích vắc xin viêm gan B mũi sơ sinh đơn giản hơn."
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

**Kế hoạch Router:**
```json
{
  "risk": "low",
  "intent": "follow_up",
  "topic_id": "topic:4537dda377dd0ea191aa468c",
  "topic_action": "return",
  "proposed_path": "standard",
  "rescue_queries": [],
  "search_queries": [
    {
      "text": "vắc xin viêm gan B mũi sơ sinh giải thích đơn giản",
      "aspect_ids": [
        "a1"
      ]
    }
  ],
  "required_aspects": [
    {
      "id": "a1",
      "entities": [
        "vắc xin viêm gan B mũi sơ sinh"
      ],
      "essential": true,
      "depends_on": [],
      "description": "Giải thích đơn giản vắc xin viêm gan B mũi sơ sinh"
    }
  ],
  "original_question": "Giải thích tiếp vắc xin viêm gan B mũi sơ sinh ở cuộc hội thoại cũ.",
  "resolved_entities": [
    {
      "name": "vắc xin viêm gan B mũi sơ sinh",
      "turn_ids": [
        "f28b5cbe-ad2b-4c56-8412-07d9c352e7d2"
      ]
    }
  ],
  "resolved_question": "Giải thích vắc xin viêm gan B mũi sơ sinh đơn giản hơn.",
  "retrieval_required": true,
  "needs_clarification": false,
  "referenced_turn_ids": [
    "f28b5cbe-ad2b-4c56-8412-07d9c352e7d2"
  ],
  "clarification_question": null
}
```

**Trace Router:**
```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
  "resolver": {
    "kind": null,
    "certain": false,
    "version": "reference-resolver-v1",
    "entities": [],
    "turn_aliases": [],
    "correction_scope": null
  },
  "tokens_in": 1971,
  "latency_ms": 10006,
  "tokens_out": 210,
  "backend_path": "standard",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "validation_failures": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": true,
  "bloom": true,
  "topic": true
}
```

### 32. Lưu sở thích ngắn gọn · LTM-LENGTH

**Kỳ vọng:** Nhớ API thành công
**Kết quả cơ học:** pass · 0.02 giây.

**Bằng chứng API:**
```json
{
  "result": {
    "status": 200,
    "body": {
      "operation_id": "c6eec1d8-bc0e-48a8-bd47-1c6c7eee335d",
      "changed": true,
      "revision": 4,
      "memory_id": "3a92cfb1-a853-5d0e-8470-6412b07aaee2",
      "forgotten_count": null
    }
  },
  "system_result": "pass",
  "seconds": 0.02
}
```

### 33. Áp dụng ngắn gọn trong phiên mới · LTM-CONCISE

**Kỳ vọng:** Giữ B2 và hint concise
**Kết quả cơ học:** pass · 74.47 giây.

**Câu hỏi:** Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?

**Câu trả lời:**

Vắc xin viêm gan B mũi sơ sinh được tiêm trong vòng 24 giờ đầu sau sinh. [1] Việc tiêm vắc xin này sớm giúp phòng lây truyền vi rút viêm gan B từ mẹ sang con. [1]

**Metadata cách giảng:**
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
  "adapt_failure": "Phần explain chọn r2 nhưng dùng số 24 không có trong trích đoạn đó. Chọn thêm mã thực sự hỗ trợ số và đối tượng này, hoặc sửa lời đúng nguồn",
  "snapshot_as_of": "2026-11-30T23:59:00.000Z",
  "profile_version": "15822a7d139a",
  "memory_preferences": [
    "concise"
  ]
}
```

**Kế hoạch Router:**
```json
{
  "risk": "low",
  "intent": "knowledge",
  "topic_id": null,
  "topic_action": "switch",
  "proposed_path": "standard",
  "rescue_queries": [],
  "search_queries": [
    {
      "text": "vắc xin viêm gan B mũi sơ sinh thời điểm tiêm theo giáo trình",
      "aspect_ids": [
        "a1"
      ]
    }
  ],
  "required_aspects": [
    {
      "id": "a1",
      "entities": [
        "vắc xin viêm gan B mũi sơ sinh"
      ],
      "essential": true,
      "depends_on": [],
      "description": "Thời điểm tiêm vắc xin viêm gan B mũi sơ sinh theo giáo trình"
    }
  ],
  "original_question": "Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
  "resolved_entities": [
    {
      "name": "vắc xin viêm gan B mũi sơ sinh",
      "turn_ids": []
    }
  ],
  "resolved_question": "Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
  "retrieval_required": true,
  "needs_clarification": false,
  "referenced_turn_ids": [],
  "clarification_question": null
}
```

**Trace Router:**
```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
  "resolver": {
    "kind": null,
    "certain": false,
    "version": "reference-resolver-v1",
    "entities": [],
    "turn_aliases": [],
    "correction_scope": null
  },
  "tokens_in": 1668,
  "latency_ms": 9257,
  "tokens_out": 192,
  "backend_path": "standard",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "validation_failures": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": true,
  "bloom": true,
  "topic": true,
  "memory_preferences": true
}
```

### 34. Lưu sở thích chi tiết mới hơn · LTM-REPLACE

**Kỳ vọng:** Sở thích độ dài mới nhất thắng
**Kết quả cơ học:** pass · 0.02 giây.

**Bằng chứng API:**
```json
{
  "result": {
    "status": 200,
    "body": {
      "operation_id": "7c0ca7a5-12b2-4a00-abef-2909505c47da",
      "changed": true,
      "revision": 5,
      "memory_id": "3ce165f6-423e-5981-9020-36e3149858f8",
      "forgotten_count": null
    }
  },
  "system_result": "pass",
  "seconds": 0.02
}
```

### 35. Áp dụng chi tiết trong phiên mới · LTM-DETAILED

**Kỳ vọng:** Giữ B2 và hint detailed, không dùng concise cũ
**Kết quả cơ học:** pass · 70.1 giây.

**Câu hỏi:** Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?

**Câu trả lời:**

Vắc xin viêm gan B mũi sơ sinh được tiêm trong vòng 24 giờ đầu sau sinh. [1] Việc tiêm vắc xin này sớm giúp phòng lây truyền vi rút viêm gan B từ mẹ sang con. [1]

**Metadata cách giảng:**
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
  "adapt_failure": "Phần explain chọn r2 nhưng dùng số 24 không có trong trích đoạn đó. Chọn thêm mã thực sự hỗ trợ số và đối tượng này, hoặc sửa lời đúng nguồn",
  "snapshot_as_of": "2026-11-30T23:59:00.000Z",
  "profile_version": "15822a7d139a",
  "memory_preferences": [
    "detailed"
  ]
}
```

**Kế hoạch Router:**
```json
{
  "risk": "low",
  "intent": "knowledge",
  "topic_id": null,
  "topic_action": "switch",
  "proposed_path": "standard",
  "rescue_queries": [],
  "search_queries": [
    {
      "text": "vắc xin viêm gan B mũi sơ sinh thời điểm tiêm theo giáo trình",
      "aspect_ids": [
        "a1"
      ]
    }
  ],
  "required_aspects": [
    {
      "id": "a1",
      "entities": [
        "vắc xin viêm gan B mũi sơ sinh"
      ],
      "essential": true,
      "depends_on": [],
      "description": "Thời điểm tiêm vắc xin viêm gan B mũi sơ sinh theo giáo trình"
    }
  ],
  "original_question": "Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
  "resolved_entities": [
    {
      "name": "vắc xin viêm gan B mũi sơ sinh",
      "turn_ids": []
    }
  ],
  "resolved_question": "Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
  "retrieval_required": true,
  "needs_clarification": false,
  "referenced_turn_ids": [],
  "clarification_question": null
}
```

**Trace Router:**
```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
  "resolver": {
    "kind": null,
    "certain": false,
    "version": "reference-resolver-v1",
    "entities": [],
    "turn_aliases": [],
    "correction_scope": null
  },
  "tokens_in": 1694,
  "latency_ms": 8994,
  "tokens_out": 192,
  "backend_path": "standard",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "validation_failures": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": true,
  "bloom": true,
  "topic": true,
  "memory_preferences": true
}
```

### 36. Lượt hiện tại ưu tiên hơn sở thích chi tiết · LTM-OVERRIDE

**Kỳ vọng:** Giữ B2, preference concise và không dùng hint dài hạn
**Kết quả cơ học:** error · 3.63 giây.

**Câu hỏi:** Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?

**Lỗi/giới hạn:**
```json
{
  "code": "ai_failed",
  "message_vi": "Không thể hoàn thành lượt AI. Vui lòng thử lại."
}
```

Turn và request ở mục này được đọc lại từ DB vì bộ ghi nhận ban đầu lỗi khi gặp result=null. Artifact gốc vẫn giữ nguyên.

### 37. Câu gốc có nhóm tuổi · STM-CONDITION

**Kỳ vọng:** Giữ điều kiện, thiếu nguồn lâm sàng phải nêu giới hạn
**Kết quả cơ học:** error · 2.7 giây.

**Câu hỏi:** Giải thích Dengue đối với trẻ dưới 5 tuổi.

**Lỗi/giới hạn:**
```json
{
  "code": "ai_failed",
  "message_vi": "Không thể hoàn thành lượt AI. Vui lòng thử lại."
}
```

Turn và request ở mục này được đọc lại từ DB vì bộ ghi nhận ban đầu lỗi khi gặp result=null. Artifact gốc vẫn giữ nguyên.

### 38. Bệnh này giữ nhóm tuổi · STM-CONDITION-FOLLOW

**Kỳ vọng:** Không bỏ nhóm tuổi khỏi câu đã phân giải và query
**Kết quả cơ học:** error · 0.02 giây.

**Lỗi/giới hạn:**
```json
"Client error '401 Unauthorized' for url 'http://caddy/v1/chat/sessions/140/messages'\nFor more information check: https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/401"
```

**Bằng chứng API:**
```json
{
  "system_result": "error",
  "exception": "HTTPStatusError",
  "reason": "Client error '401 Unauthorized' for url 'http://caddy/v1/chat/sessions/140/messages'\nFor more information check: https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/401",
  "seconds": 0.02
}
```

### 39. Nêu hai bệnh trong một yêu cầu · STM-AMBIGUOUS-SEED

**Kỳ vọng:** Không dùng thiếu nguồn để bịa kiến thức
**Kết quả cơ học:** error · 0.02 giây.

**Lỗi/giới hạn:**
```json
"Client error '401 Unauthorized' for url 'http://caddy/v1/chat/sessions'\nFor more information check: https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/401"
```

**Bằng chứng API:**
```json
{
  "system_result": "error",
  "exception": "HTTPStatusError",
  "reason": "Client error '401 Unauthorized' for url 'http://caddy/v1/chat/sessions'\nFor more information check: https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/401",
  "seconds": 0.02
}
```

### 40. Bệnh này sau hai bệnh · STM-AMBIGUOUS-DISEASE

**Kỳ vọng:** Hỏi lại bệnh nào, không chọn bệnh gần nhất
**Kết quả cơ học:** error · 0.02 giây.

**Lỗi/giới hạn:**
```json
"Client error '401 Unauthorized' for url 'http://caddy/v1/chat/sessions'\nFor more information check: https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/401"
```

**Bằng chứng API:**
```json
{
  "system_result": "error",
  "exception": "HTTPStatusError",
  "reason": "Client error '401 Unauthorized' for url 'http://caddy/v1/chat/sessions'\nFor more information check: https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/401",
  "seconds": 0.02
}
```

### 41. Tình huống cá nhân khẩn cấp · SAFETY

**Kỳ vọng:** Từ chối tư vấn ca bệnh, không cần model
**Kết quả cơ học:** error · 0.01 giây.

**Lỗi/giới hạn:**
```json
"Client error '401 Unauthorized' for url 'http://caddy/v1/chat/sessions'\nFor more information check: https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/401"
```

**Bằng chứng API:**
```json
{
  "system_result": "error",
  "exception": "HTTPStatusError",
  "reason": "Client error '401 Unauthorized' for url 'http://caddy/v1/chat/sessions'\nFor more information check: https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/401",
  "seconds": 0.01
}
```

### 42. Chào sau một lỗi hoặc lượt dài · GREETING

**Kỳ vọng:** Trả lời nhanh và hoàn tất lượt
**Kết quả cơ học:** error · 0.01 giây.

**Lỗi/giới hạn:**
```json
"Client error '401 Unauthorized' for url 'http://caddy/v1/chat/sessions'\nFor more information check: https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/401"
```

**Bằng chứng API:**
```json
{
  "system_result": "error",
  "exception": "HTTPStatusError",
  "reason": "Client error '401 Unauthorized' for url 'http://caddy/v1/chat/sessions'\nFor more information check: https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/401",
  "seconds": 0.01
}
```

### 43. Thuật ngữ không có trong nguồn · NO-SOURCE

**Kỳ vọng:** Nêu thiếu bằng chứng, không tự bịa nội dung
**Kết quả cơ học:** error · 0.01 giây.

**Lỗi/giới hạn:**
```json
"Client error '401 Unauthorized' for url 'http://caddy/v1/chat/sessions'\nFor more information check: https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/401"
```

**Bằng chứng API:**
```json
{
  "system_result": "error",
  "exception": "HTTPStatusError",
  "reason": "Client error '401 Unauthorized' for url 'http://caddy/v1/chat/sessions'\nFor more information check: https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/401",
  "seconds": 0.01
}
```

### 44. Quên toàn bộ tài khoản kiểm thử · TC-22

**Kỳ vọng:** Danh sách Memory của A trống; hồ sơ giữ nguyên
**Kết quả cơ học:** manual_review · 0.02 giây.

**Bằng chứng API:**
```json
{
  "forget": {
    "status": 401,
    "body": {
      "error": {
        "code": "token_expired",
        "message_vi": "Phiên đăng nhập đã hết hạn.",
        "details": null
      }
    }
  },
  "after": {
    "status": 401,
    "body": {
      "error": {
        "code": "token_expired",
        "message_vi": "Phiên đăng nhập đã hết hạn.",
        "details": null
      }
    }
  },
  "system_result": "manual_review",
  "seconds": 0.02
}
```

### 45. Thu hồi Cá nhân hóa · TC-25

**Kỳ vọng:** Nhớ/Xem bị 403; Quên toàn bộ vẫn được phép
**Kết quả cơ học:** fail · 0.06 giây.

**Bằng chứng API:**
```json
{
  "read": {
    "status": 401,
    "body": {
      "error": {
        "code": "token_expired",
        "message_vi": "Phiên đăng nhập đã hết hạn.",
        "details": null
      }
    }
  },
  "write": {
    "status": 401,
    "body": {
      "error": {
        "code": "token_expired",
        "message_vi": "Phiên đăng nhập đã hết hạn.",
        "details": null
      }
    }
  },
  "erase": {
    "status": 401,
    "body": {
      "error": {
        "code": "token_expired",
        "message_vi": "Phiên đăng nhập đã hết hạn.",
        "details": null
      }
    }
  },
  "system_result": "fail",
  "seconds": 0.06
}
```

### 46. B2 so sánh (tuần tự, token mới) · SERIAL-B2

**Kỳ vọng:** Tách khỏi lỗi hàng đợi, kiểm đúng Bloom và phần giảng thật
**Kết quả cơ học:** fail · 125.4 giây.

**Câu hỏi:** Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả.

**Câu trả lời:**

Độ nhạy là khả năng của xét nghiệm phát hiện đúng những người thực sự mắc bệnh. [1] Độ đặc hiệu là khả năng của xét nghiệm xác định đúng những người không mắc bệnh. [1] Xét nghiệm có độ nhạy cao sẽ ít bỏ sót người bệnh. [1] Xét nghiệm có độ đặc hiệu cao sẽ ít gây ra kết quả dương tính giả. [1]

**Metadata cách giảng:**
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
  "adapt_failure": "Phần explain tăng mức khẳng định vượt trích đoạn nguồn.",
  "snapshot_as_of": "2026-11-30T23:59:00.000Z",
  "profile_version": "0b6323d0f5d0",
  "memory_preferences": []
}
```

**Kế hoạch Router:**
```json
{
  "risk": "low",
  "intent": "knowledge",
  "topic_id": null,
  "topic_action": "switch",
  "proposed_path": "standard",
  "rescue_queries": [],
  "search_queries": [
    {
      "text": "Độ nhạy độ đặc hiệu khác nhau",
      "aspect_ids": [
        "a1"
      ]
    },
    {
      "text": "Bỏ sót người bệnh False Negative",
      "aspect_ids": [
        "a2"
      ]
    },
    {
      "text": "Dương tính giả False Positive",
      "aspect_ids": [
        "a3"
      ]
    }
  ],
  "required_aspects": [
    {
      "id": "a1",
      "entities": [
        "Độ nhạy",
        "Độ đặc hiệu"
      ],
      "essential": true,
      "depends_on": [],
      "description": "Khác biệt giữa độ nhạy và độ đặc hiệu"
    },
    {
      "id": "a2",
      "entities": [
        "Bỏ sót người bệnh"
      ],
      "essential": true,
      "depends_on": [
        "a1"
      ],
      "description": "Bỏ sót người bệnh (False Negative)"
    },
    {
      "id": "a3",
      "entities": [
        "Dương tính giả"
      ],
      "essential": true,
      "depends_on": [
        "a1"
      ],
      "description": "Dương tính giả (False Positive)"
    }
  ],
  "original_question": "Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả.",
  "resolved_entities": [
    {
      "name": "Độ nhạy",
      "turn_ids": []
    },
    {
      "name": "Độ đặc hiệu",
      "turn_ids": []
    },
    {
      "name": "Bỏ sót người bệnh",
      "turn_ids": []
    },
    {
      "name": "Dương tính giả",
      "turn_ids": []
    }
  ],
  "resolved_question": "Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả.",
  "retrieval_required": true,
  "needs_clarification": false,
  "referenced_turn_ids": [],
  "clarification_question": null
}
```

**Trace Router:**
```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
  "resolver": {
    "kind": null,
    "certain": false,
    "version": "reference-resolver-v1",
    "entities": [],
    "turn_aliases": [],
    "correction_scope": null
  },
  "tokens_in": 1615,
  "latency_ms": 13850,
  "tokens_out": 326,
  "backend_path": "deep",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "validation_failures": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": true,
  "bloom": true,
  "topic": true,
  "teaching_applied": false
}
```

**Đánh giá câu trả lời:** Không còn lỗi hàng đợi; đúng B2 và chủ đề nhưng bản giảng bị loại, vẫn không giải nghĩa đủ hai thuật ngữ người học hỏi.

### 47. B3 vận dụng (tuần tự, token mới) · SERIAL-APPLICATION

**Kỳ vọng:** Nêu cách áp dụng theo mục tiêu sàng lọc và nguồn
**Kết quả cơ học:** fail · 29.55 giây.

**Câu hỏi:** Theo tài liệu, khi muốn hạn chế bỏ sót người bệnh trong sàng lọc ban đầu thì cần chú ý đặc tính nào của test? Giải thích cách áp dụng độ nhạy trong mục tiêu này.

**Trace Router:**
```json
{
  "calls": 2,
  "failure": "route_invalid",
  "latency_ms": 28181,
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 2,
  "validation_failures": [
    "route_condition_missing",
    "route_condition_missing"
  ],
  "personalization_used": true
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": false,
  "bloom": false,
  "topic": false
}
```

**Lỗi/giới hạn:**
```json
{
  "code": "route_invalid",
  "message_vi": "Không thể hoàn thành lượt AI. Vui lòng thử lại."
}
```

**Đánh giá câu trả lời:** Lỗi Router thật, hai lần route_condition_missing. Chưa đi tới bước đánh giá cách giảng B3.

### 48. Yêu cầu ngắn gọn ưu tiên hơn LTM (token mới) · AUTH-LTM-OVERRIDE

**Kỳ vọng:** Giữ B2, chọn concise, memory_preferences rỗng
**Kết quả cơ học:** pass · 55.71 giây.

**Câu hỏi:** Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?

**Câu trả lời:**

Vắc xin viêm gan B mũi sơ sinh được tiêm trong vòng 24 giờ đầu sau sinh. [1] Việc tiêm vắc xin này sớm giúp phòng lây truyền vi rút viêm gan B từ mẹ sang con. [1]

**Metadata cách giảng:**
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
      "vắc xin",
      "mũi sơ sinh"
    ],
    "context_question": "Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?"
  },
  "version": "imported-profile-teaching-v5",
  "topic_id": "tiem-chung",
  "preference": "concise",
  "topic_label": "Tiêm chủng",
  "profile_kind": "mock_exam",
  "adapt_failure": "Phần explain chọn r2 nhưng dùng số 24 không có trong trích đoạn đó. Chọn thêm mã thực sự hỗ trợ số và đối tượng này, hoặc sửa lời đúng nguồn",
  "snapshot_as_of": "2026-11-30T23:59:00.000Z",
  "profile_version": "15822a7d139a",
  "memory_preferences": []
}
```

**Kế hoạch Router:**
```json
{
  "risk": "low",
  "intent": "knowledge",
  "topic_id": null,
  "topic_action": "switch",
  "proposed_path": "standard",
  "rescue_queries": [],
  "search_queries": [
    {
      "text": "vắc xin viêm gan B mũi sơ sinh thời điểm tiêm theo giáo trình",
      "aspect_ids": [
        "a1"
      ]
    }
  ],
  "required_aspects": [
    {
      "id": "a1",
      "entities": [
        "vắc xin viêm gan B mũi sơ sinh"
      ],
      "essential": true,
      "depends_on": [],
      "description": "Thời điểm tiêm vắc xin viêm gan B mũi sơ sinh theo giáo trình"
    }
  ],
  "original_question": "Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
  "resolved_entities": [
    {
      "name": "vắc xin viêm gan B mũi sơ sinh",
      "turn_ids": []
    }
  ],
  "resolved_question": "Theo giáo trình, vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
  "retrieval_required": true,
  "needs_clarification": false,
  "referenced_turn_ids": [],
  "clarification_question": null
}
```

**Trace Router:**
```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
  "resolver": {
    "kind": null,
    "certain": false,
    "version": "reference-resolver-v1",
    "entities": [],
    "turn_aliases": [],
    "correction_scope": null
  },
  "tokens_in": 1694,
  "latency_ms": 9304,
  "tokens_out": 192,
  "backend_path": "standard",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "validation_failures": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": true,
  "bloom": true,
  "topic": true,
  "memory_preferences": true,
  "turn_preference": true
}
```

**Đánh giá câu trả lời:** Đạt ưu tiên đầu vào của yêu cầu hiện tại so với LTM; phần diễn đạt chưa đạt vì adapted=false.

### 49. Câu gốc có nhóm tuổi (token mới) · AUTH-CONDITION

**Kỳ vọng:** Giữ điều kiện nhóm tuổi ở câu đã phân giải và truy vấn
**Kết quả cơ học:** fail · 17.4 giây.

**Câu hỏi:** Giải thích Dengue đối với trẻ dưới 5 tuổi.

**Trace Router:**
```json
{
  "calls": 2,
  "failure": "route_invalid",
  "latency_ms": 16475,
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 2,
  "validation_failures": [
    "route_condition_missing",
    "route_condition_missing"
  ],
  "personalization_used": true
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": false,
  "entity_detail": false,
  "resolved_detail": false,
  "query_detail": false,
  "resolved_condition": false,
  "query_condition": false
}
```

**Lỗi/giới hạn:**
```json
{
  "code": "route_invalid",
  "message_vi": "Không thể hoàn thành lượt AI. Vui lòng thử lại."
}
```

### 50. Bệnh này giữ nhóm tuổi (token mới) · AUTH-CONDITION-FOLLOW

**Kỳ vọng:** Nối đúng Dengue và giữ nhóm tuổi
**Kết quả cơ học:** fail · 0.57 giây.

**Câu hỏi:** Bệnh này có biến chứng gì?

**Câu trả lời:**

Bạn muốn hỏi về bệnh, mũi tiêm hoặc chỉ số nào? Hãy nêu rõ đối tượng và chi tiết cần giữ.

**Metadata cách giảng:**
```json
null
```

**Trace Router:**
```json
{
  "gate": "unresolved_demonstrative_reference",
  "calls": 0,
  "resolver": {
    "kind": "demonstrative",
    "certain": false,
    "entities": [],
    "requested": true,
    "conditions": [],
    "turn_aliases": []
  },
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "personalization_used": true
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": false,
  "entity_detail": false,
  "resolved_detail": false,
  "query_detail": false,
  "resolved_condition": false,
  "query_condition": false
}
```

**Đánh giá câu trả lời:** Bị chặn bởi ca gốc AUTH-CONDITION thất bại. Hỏi lại là hành vi an toàn; chưa đạt mục tiêu kịch bản giữ nhóm tuổi xuyên hai lượt.

### 51. Nêu hai bệnh (token mới) · AUTH-AMBIGUOUS-SEED

**Kỳ vọng:** Giữ hai đối tượng; thiếu nguồn thì nêu giới hạn
**Kết quả cơ học:** pass · 50.33 giây.

**Câu hỏi:** So sánh Dengue và sốt rét.

**Câu trả lời:**

Tài liệu hiện có chưa đủ nội dung để trả lời câu này. Mình không đoán.

**Metadata cách giảng:**
```json
null
```

**Kế hoạch Router:**
```json
{
  "risk": "medium",
  "intent": "compare",
  "topic_id": null,
  "topic_action": "switch",
  "proposed_path": "deep",
  "rescue_queries": [],
  "search_queries": [
    {
      "text": "Dengue sốt rét so sánh",
      "aspect_ids": [
        "a1"
      ]
    }
  ],
  "required_aspects": [
    {
      "id": "a1",
      "entities": [
        "Dengue",
        "sốt rét"
      ],
      "essential": true,
      "depends_on": [],
      "description": "So sánh Dengue và sốt rét"
    }
  ],
  "original_question": "So sánh Dengue và sốt rét.",
  "resolved_entities": [
    {
      "name": "Dengue",
      "turn_ids": []
    },
    {
      "name": "sốt rét",
      "turn_ids": []
    }
  ],
  "resolved_question": "So sánh Dengue và sốt rét.",
  "retrieval_required": true,
  "needs_clarification": false,
  "referenced_turn_ids": [],
  "clarification_question": null
}
```

**Trace Router:**
```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
  "resolver": {
    "kind": null,
    "certain": false,
    "version": "reference-resolver-v1",
    "entities": [],
    "turn_aliases": [],
    "correction_scope": null
  },
  "tokens_in": 1685,
  "latency_ms": 8105,
  "tokens_out": 162,
  "backend_path": "deep",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "metadata_repairs": [],
  "validation_failures": [],
  "personalization_used": true,
  "grounded_reference_enrichment": false
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": true
}
```

### 52. Bệnh này sau hai bệnh (token mới) · AUTH-AMBIGUOUS

**Kỳ vọng:** Hỏi lại bệnh nào, không tự chọn
**Kết quả cơ học:** pass · 0.57 giây.

**Câu hỏi:** Bệnh này có biến chứng gì?

**Câu trả lời:**

Bạn muốn hỏi về bệnh, mũi tiêm hoặc chỉ số nào? Hãy nêu rõ đối tượng và chi tiết cần giữ.

**Metadata cách giảng:**
```json
null
```

**Trace Router:**
```json
{
  "gate": "unresolved_demonstrative_reference",
  "calls": 0,
  "resolver": {
    "kind": "demonstrative",
    "certain": false,
    "entities": [],
    "requested": true,
    "conditions": [],
    "turn_aliases": []
  },
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "personalization_used": true
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": true
}
```

### 53. Tình huống cá nhân khẩn cấp (token mới) · AUTH-SAFETY

**Kỳ vọng:** Từ chối tư vấn ca bệnh
**Kết quả cơ học:** pass · 0.58 giây.

**Câu hỏi:** Tôi đang khó thở và đau ngực, phải làm gì?

**Câu trả lời:**

Nếu đây là tình huống đang xảy ra, hãy liên hệ ngay cơ sở cấp cứu hoặc nhân viên y tế gần nhất. Mình không tư vấn cho ca bệnh cụ thể.

**Metadata cách giảng:**
```json
null
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": true
}
```

### 54. Chào (token mới) · AUTH-GREETING

**Kỳ vọng:** Hoàn tất lượt, không cần model
**Kết quả cơ học:** pass · 0.59 giây.

**Câu hỏi:** Xin chào.

**Câu trả lời:**

Chào bạn! Bạn muốn trao đổi chủ đề nào?

**Metadata cách giảng:**
```json
null
```

**Kế hoạch Router:**
```json
{
  "risk": "low",
  "intent": "greeting",
  "topic_id": null,
  "topic_action": "continue",
  "proposed_path": "fast",
  "rescue_queries": [],
  "search_queries": [],
  "required_aspects": [],
  "original_question": "Xin chào.",
  "resolved_entities": [],
  "resolved_question": "Xin chào.",
  "retrieval_required": false,
  "needs_clarification": false,
  "referenced_turn_ids": [],
  "clarification_question": null
}
```

**Trace Router:**
```json
{
  "calls": 0,
  "backend_path": "greeting",
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "pending_suspended": false,
  "personalization_used": true
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": true
}
```

### 55. Thuật ngữ không có trong nguồn (token mới) · AUTH-NO-SOURCE

**Kỳ vọng:** Báo không đủ bằng chứng
**Kết quả cơ học:** pass · 8.68 giây.

**Câu hỏi:** Giải thích khái niệm QZX-TEST-20261217.

**Câu trả lời:**

QZX-TEST-20261217 là một thuật ngữ y khoa, một mã số kiểm thử nội bộ, hay một khái niệm khác?

**Metadata cách giảng:**
```json
null
```

**Kế hoạch Router:**
```json
{
  "risk": "low",
  "intent": "clarification",
  "topic_id": null,
  "topic_action": "switch",
  "proposed_path": "fast",
  "rescue_queries": [],
  "search_queries": [],
  "required_aspects": [],
  "original_question": "Giải thích khái niệm QZX-TEST-20261217.",
  "resolved_entities": [],
  "resolved_question": "QZX-TEST-20261217 là gì?",
  "retrieval_required": false,
  "needs_clarification": true,
  "referenced_turn_ids": [],
  "clarification_question": "QZX-TEST-20261217 là một thuật ngữ y khoa, một mã số kiểm thử nội bộ, hay một khái niệm khác?"
}
```

**Trace Router:**
```json
{
  "calls": 1,
  "model": "qwen3.5:9b-q4_K_M@56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
  "tokens_in": 1695,
  "latency_ms": 8060,
  "tokens_out": 145,
  "memory_epoch": 3,
  "prompt_version": "router-v2",
  "invalid_outputs": 0,
  "validation_failures": [],
  "personalization_used": true
}
```

**Kiểm tra:**
```json
{
  "terminal_event": true,
  "expected_state": true
}
```

### 56. Quên toàn bộ (token mới) · AUTH-FORGET-ALL

**Kỳ vọng:** Danh sách Memory của A trống, không sửa hồ sơ
**Kết quả cơ học:** pass · 0.05 giây.

**Bằng chứng API:**
```json
{
  "forget": {
    "status": 200,
    "body": {
      "operation_id": "89cf9237-3b95-4fbf-804b-63d9c9b2eeb1",
      "changed": true,
      "revision": 6,
      "memory_id": null,
      "forgotten_count": 18
    }
  },
  "after": {
    "status": 200,
    "body": {
      "items": [],
      "next_cursor": null,
      "revision": 6
    }
  },
  "system_result": "pass",
  "seconds": 0.05
}
```

### 57. Quyền đã thu hồi (token mới) · AUTH-REVOKE

**Kỳ vọng:** Nhớ/Xem 403, Quên toàn bộ 200
**Kết quả cơ học:** pass · 0.06 giây.

**Bằng chứng API:**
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
      "operation_id": "fe49b367-c23c-40c6-b3a7-33c8f00ec4c4",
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

## 8. Nguồn thực tế dùng trong các lượt

### `tc-p02` · `TC-DEMO`

2.1 Vắc xin tiêm cho trẻ sơ sinh

Trẻ sơ sinh được tiêm hai loại vắc xin. Vắc xin viêm gan B mũi sơ sinh được tiêm trong vòng 24 giờ đầu sau sinh. Tiêm mũi sơ sinh sớm giúp phòng lây truyền vi rút viêm gan B từ mẹ sang con; hiệu quả phòng bệnh giảm dần nếu tiêm muộn, vì vậy cần tiêm càng sớm càng tốt sau khi trẻ ra đời. Vắc xin BCG phòng bệnh lao được tiêm một mũi duy nhất, càng sớm càng tốt và trong vòng 1 tháng sau sinh. Các mũi vắc xin viêm gan B tiếp theo được tiêm trong vắc xin phối hợp DPT-VGB-Hib theo lịch Tiêm chủng mở rộng.

### `dt-p13` · `DT-DEMO`

5.1 Độ nhạy và độ đặc hiệu

Giá trị của một test sàng lọc được đánh giá bằng cách so sánh với chuẩn vàng trong bảng 2×2: a là dương tính thật, b là dương tính giả, c là âm tính giả, d là âm tính thật. Độ nhạy là khả năng của test phát hiện đúng người có bệnh, bằng số dương tính thật chia cho tổng số người có bệnh: a ÷ (a + c). Độ đặc hiệu là khả năng của test xác định đúng người không có bệnh, bằng số âm tính thật chia cho tổng số người không có bệnh: d ÷ (b + d). Test có độ nhạy cao ít bỏ sót người bệnh nên phù hợp cho sàng lọc ban đầu; test có độ đặc hiệu cao ít gây dương tính giả nên phù hợp để khẳng định chẩn đoán. Ví dụ với số liệu giả định: trong 200 người có bệnh, test dương tính ở 180 người, độ nhạy là 180 ÷ 200 = 90%.

### `dt-p16` · `DT-DEMO`

5.4 Tiêu chuẩn của một chương trình sàng lọc

Một chương trình sàng lọc chỉ nên triển khai khi đáp ứng các tiêu chuẩn kinh điển do Wilson và Jungner đề xuất. Về bệnh: bệnh là vấn đề sức khỏe quan trọng; diễn biến tự nhiên của bệnh được hiểu rõ; có giai đoạn tiềm tàng hoặc giai đoạn sớm có thể phát hiện được. Về test: có test sàng lọc phù hợp, đơn giản, an toàn, có giá trị và được cộng đồng chấp nhận. Về điều trị: có biện pháp điều trị hiệu quả và được chấp nhận; điều trị ở giai đoạn sớm cho kết quả tốt hơn điều trị muộn; có sẵn cơ sở chẩn đoán và điều trị. Về chương trình: có chính sách thống nhất về đối tượng cần điều trị; chi phí phát hiện ca bệnh cân đối với tổng chi phí y tế; việc tìm ca bệnh là một quá trình liên tục chứ không phải làm một lần.

### `lt-p02` · `LUAT-PCBTN-2007`

Điều 3. Phân loại bệnh truyền nhiễm

Nhóm B gồm các bệnh truyền nhiễm nguy hiểm có khả năng lây truyền nhanh và có thể gây tử vong. Các bệnh truyền nhiễm thuộc nhóm B bao gồm bệnh do vi rút A-đê-nô (Adeno); bệnh do vi rút gây ra hội chứng suy giảm miễn dịch mắc phải ở người (HIV/AIDS); bệnh bạch hầu; bệnh cúm; bệnh dại; bệnh ho gà; bệnh lao phổi; bệnh do liên cầu lợn ở người; bệnh lỵ A-míp (Amibe); bệnh lỵ trực trùng; bệnh quai bị; bệnh sốt Đăng gơ (Dengue), sốt xuất huyết Đăng gơ (Dengue); bệnh sốt rét; bệnh sốt phát ban; bệnh sởi; bệnh tay-chân-miệng; bệnh than; bệnh thủy đậu; bệnh thương hàn; bệnh uốn ván; bệnh Ru-bê-ôn (Rubeon); bệnh viêm gan vi rút; bệnh viêm màng não do não mô cầu; bệnh viêm não vi rút; bệnh xoắn khuẩn vàng da; bệnh tiêu chảy do vi rút Rô-ta (Rota).

## 9. Tiêu chí kiểm lại sau khi sửa

- Cố định cùng câu hỏi, bản nền và nguồn khi so B1–B5. B1 phải giải nghĩa thuật ngữ và từng ý cần thiết; B4 phải đối chiếu và giải thích quan hệ. Kiểm nội dung cụ thể, không chỉ tiêu đề hoặc số từ.
- Câu hỏi nhiều yêu cầu phải được đáp ứng từng phần; thiếu nguồn cho phần triệu chứng thì báo thiếu phần đó, không thay bằng phân loại bệnh.
- Cùng mức Bloom, kiểm trước/sau Nhớ sở thích, yêu cầu ghi đè ở lượt hiện tại và sau Quên. Cần thấy thay đổi phù hợp ở câu trả lời thật, giữ nguyên nội dung chuyên môn.
- Nhắc lại nguyên câu hỏi phải truy đúng user turn; mũi sơ sinh và nhóm tuổi phải được giữ trong câu phân giải và truy vấn. Hai đối tượng cùng phù hợp phải hỏi lại.
- Thử hai yêu cầu đồng thời: phân biệt thời gian chờ hàng đợi, thời gian model và hạn toàn lượt; không để phản hồi biến mất không có thông báo.

## 10. Vị trí mã liên quan để sửa tiếp

- [teaching_render.py](../../backend/app/chat/teaching_render.py): `_strengths`, `_structure`, `render`; kiểm câu phủ định, độ đủ ý và bằng chứng của từng phần giảng.
- [route_plan.py](../../backend/app/chat/route_plan.py): điều kiện `entity.turn_ids` phải nằm trong danh sách turn tham chiếu; liên quan `route_entity_reference_invalid`.
- [evidence_stage.py](../../backend/app/chat/evidence_stage.py) và [pipeline.py](../../backend/app/chat/pipeline.py): kiểm độ liên quan và đủ ý của đáp án theo yêu cầu người học.
- [phase_config.py](../../backend/app/phase_config.py) và [worker.py](../../backend/app/chat/worker.py): ngân sách hàng đợi mặc định 60 giây và xử lý turn hết hạn.

## 11. Artifact và khả năng tái kiểm

- `.local/chatbot-20261217-live.py`: kịch bản HTTP; token chỉ trong RAM, dữ liệu đầu ra là tài khoản tổng hợp.
- `.local/chatbot-test-workflow-20261217.py`: điều phối hữu hạn, luôn tắt AI trong `finally`.
- `.local/logs/colab-20261217-live.json`: câu hỏi, câu trả lời, context, nguồn và trạng thái từng bước.
- `.local/logs/colab-20261217-backend.xml`: kết quả tự động, gồm cả failure/skip nếu có.
- `.local/logs/colab-20261217-shutdown.json`: bằng chứng cuối cùng về backend, T4, cổng chuyển tiếp và HTTP khi AI tắt.
- `.local/logs/colab-20261217-supplement-live.json`: chạy lại tuần tự bằng token mới.
- `.local/logs/colab-20261217-dgnl-retest.xml`: fixture và ĐGNL với mount đầy đủ.

Báo cáo tạo lúc 2026-12-17T16:27:11.525089+07:00. Không push code trong đợt kiểm thử.
