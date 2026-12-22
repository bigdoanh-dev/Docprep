# AI Tutor / DocPrep

## Module đánh giá năng lực độc lập

Module [dgnl](dgnl/README.md) chứa bộ tính thuần Python, API FastAPI và 14 bộ mock JSON; không có giao diện, không gọi AI/DB. Module chạy độc lập với backend hiện tại. Các chỉ số cố định trong mã: cửa sổ 40, tối thiểu 5 câu / 2 lượt / 80% tại từng mức Bloom.

Cài dependency bằng `python -m pip install -r dgnl/requirements-dev.txt`. Chạy API bằng `python -m uvicorn dgnl.api:app --host 127.0.0.1 --port 8010`, xem Swagger tại `http://127.0.0.1:8010/docs`. CLI: `python -m dgnl`; kiểm thử: `python -m pytest dgnl/tests -q`. Xem [hướng dẫn API và đầu ra](dgnl/README.md).

**Demo chatbot với hồ sơ ĐGNL có sẵn:** chạy `npm.cmd run demo:chat`, mở **http://127.0.0.1:4180** để nạp JSON hồ sơ và so sánh cách giảng qua Ollama. Không cần database hoặc cài dependency runtime. Xem [hướng dẫn demo](demo/adaptive-chat/README.md).

**Chatbot gốc trả lời theo năng lực:** đã nối nhận diện chủ đề bằng từ khóa, hai hồ sơ Test/Ôn tập và khung giảng B1–B5 vào backend Python. Chat tự đọc hồ sơ gắn với tài khoản và ưu tiên hồ sơ thấp hơn của chủ đề; không có khung chọn/nạp hồ sơ trong Hỏi đáp. Chưa có hồ sơ thì giảng trung tính. Phần tự động xuất bản hồ sơ từ ĐGNL còn chờ tích hợp. Xem [hướng dẫn tích hợp](docs/phase1/adaptive-chatbot-implementation-plan.md#sử-dụng-phần-tích-hợp-hiện-có).

**Hồ sơ trong Profile:** xem hai mức Ôn tập/Test, mức chatbot ưu tiên và gắn JSON mô phỏng trong dev/test tại **Profile → Hồ sơ năng lực**. Lệnh `python -m app.cli seed-teaching-demo` tạo tài khoản `bloom.demo` với hồ sơ tính sẵn từ mock của engine ĐGNL; xem [tài khoản và lệnh Docker](README-RUN-LOCAL.md#3-đăng-nhập).

[Báo cáo tổng hợp backend và 6 sơ đồ hệ thống](docs/phase1/implementation-summary.md) — kết quả triển khai, dữ liệu hiện tại, kiểm thử và những phần còn chờ nghiệm thu.

**Kho tài liệu YHDP:** đã bổ sung Content API và giao diện reviewer riêng, hai nhóm chunk, xác nhận nhãn/nội dung và publication local/dev. Xem [hướng dẫn kho content](docs/phase1/content-workspace.md). Khởi động bằng `powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/setup-content.ps1`, mở **http://127.0.0.1:18882**. Tài khoản content được cấp riêng; không dùng tài khoản learner.

Frontend tại `src/` đã ghép các cập nhật từ `main` (`46f6b3e`) và tích hợp backend Phase 1. Nhánh `feat/alpha-v1-backend` đã cập nhật đến `29708ae`. Xem [hướng dẫn chạy Windows mới](README-RUN-LOCAL.md) và [ghi chú ghép frontend](docs/phase1/frontend-merge.md).

Để chạy frontend mới với backend Phase 1 trên Windows, mở Docker Desktop rồi chạy `npm.cmd run dev:full` tại gốc repo. Lệnh chuẩn bị backend và dữ liệu local, kiểm tra API thật rồi mở Vite tại **http://127.0.0.1:5190/dang-nhap**. Khi backend đã chạy, dùng `npm.cmd run dev:full -- -SkipSetup` để chỉ mở frontend. Script tự đặt proxy theo cổng Phase 1 trong `.env.phase1`; mặc định là `18880`. Xem [hướng dẫn kết nối và kiểm tra](docs/phase1/frontend-connection.md).

**Phase 1 local:** Business API ×2, Chat ×2, Redis, PostgreSQL/pgvector và Caddy; frontend YHDP đã tích hợp với API Phase 1. Generation hiện **disabled** vì AI server chưa bật; adapter Ollama và index qua worker đã có. Chạy từ thư mục này:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/setup-phase1.ps1
```

Mở **http://127.0.0.1:18880**. Xem [hướng dẫn Phase 1](docs/phase1/handover.md), [kiến trúc](docs/phase1/architecture.md) và [báo cáo kiểm thử](docs/phase1/verification.md). Lệnh Alpha dưới đây vẫn dành cho runtime monolith riêng.

[Trạng thái tích hợp theo tài liệu Lead](docs/phase1/integration-plan.md), [nguồn và hợp đồng chuyển đổi](docs/phase1/yhdp-source-map.md), [kiểm chứng mới](docs/phase1/yhdp-verification.md). Model env nằm riêng trong `backend/.env`, chỉ cấp Chat; không tự bật model thật. Khi server hoạt động, làm theo [runbook Ollama local/dev](docs/phase1/ollama-local.md).

Nếu muốn sửa frontend bằng Vite ở cổng **5190**, thêm hoặc sửa dòng sau trong `.env.local` tại thư mục `Docprep_FE`:

```dotenv
BACKEND_URL=http://127.0.0.1:18880
```

Sau đó chạy `npm.cmd run dev -- --strictPort` từ thư mục này. Nếu Vite đang chạy, dừng bằng `Ctrl+C` rồi chạy lại để nạp cấu hình. Chỉ chạy một Vite trên cổng 5190. Lệnh npm này chỉ mở frontend; backend Phase 1 phải đang chạy qua Docker như bước trên. Nếu để proxy trỏ tới cổng 8000 khi chỉ chạy Phase 1, giao diện sẽ gặp lỗi API 502.

## Router, Multi-turn và Bộ nhớ hội thoại

Bản cập nhật trên nhánh `feat/multi-turn-memory-fixes` khắc phục các lỗi định tuyến, regex, bộ nhớ hội thoại nhiều lượt và đồng bộ với cơ chế **Nhớ/Quên** (`memory_control`):

- **Hợp đồng Router `semantic-planner-v3` (`new_entities`, `relation`):** cho phép chuyển chủ đề A → B mà không bị khóa cứng trong catalog lịch sử; backend tự xác thực span NFC/case, cấp `E`-ID và chặn đại từ, offset sai hoặc ID ngoài danh sách, đồng thời giữ nguyên câu hỏi độc lập không kéo lịch sử A làm mặc định.
- **Bảo vệ `active_topic` và pending:** không tự gán `entity[0]` làm `active_topic` khi đang làm rõ hoặc so sánh nhiều đối tượng; hỗ trợ điền pending comparison kèm đối chiếu yêu cầu gốc thuộc quyền sở hữu.
- **Siết regex và chuẩn hóa tiếng Việt (NFC/NFD):** tách từ khóa thời gian khỏi ý định truy xuất bộ nhớ dài hạn, siết `format_only` để không nhầm câu hỏi kiến thức có gạch đầu dòng sang tái sử dụng câu trả lời cũ, chỉ coi đính chính toàn câu là `correction`, resolve thứ tự ordinal trước khi nén `ContextPack` và bảo toàn tương thích `session_ordinal` / `history_redacted` của **Nhớ/Quên**.
- **Observability & guard:** lưu đầy đủ `router_trace` và mã lỗi chi tiết trên turn thất bại; giữ nguyên các guard quyền sở hữu, consent, release và kiểm chứng NLI.

Chạy kiểm thử hồi quy trên PostgreSQL/Redis test riêng (cần khai báo `PHASE_TEST_DATABASE_URL`, `REDIS_URL`, `CONTEXT_TOKENIZER_PATH`, `EMBEDDING_TOKENIZER_PATH`):

```bash
pytest backend/tests_phase1/test_router_bugfixes.py \
  backend/tests_phase1/test_router_bugfix_chain.py \
  backend/tests_phase1/test_semantic_planner.py \
  backend/tests_phase1/test_pending_completion.py \
  backend/tests_phase1/test_memory_runtime_fixes.py \
  backend/tests_phase1/test_long_term_memory.py \
  backend/tests_phase1/test_memory_controls.py \
  backend/tests_phase1/test_memory_chain_contract.py \
  backend/tests_phase1/test_memory_handoff.py \
  backend/tests_phase1/test_memory_migration_bridge.py \
  backend/tests_phase1/test_dialogue_context.py \
  backend/tests_phase1/test_router.py -q
```

**Giới hạn E2E hiện tại:** luồng sinh câu trả lời kiến thức trên UI còn phụ thuộc việc phát hành/xác minh nguồn học liệu (`corpus_not_verified`) và cấu hình thẩm định NLI (`qualified_nli_models`). Khi tích hợp với lớp Teaching ở nhánh khác, cần giữ `resolved_question` và tập target từ Conversational Router làm nguồn chuẩn.

### Hoàn thiện Memory, tóm tắt và Nhớ/Quên

- **Memory liên phiên:** nhận diện intent với NFC/NFD và câu không dấu; tìm theo từ đã chuẩn hóa, alias hội thoại và đồng nghĩa trong glossary đã phê duyệt. Không tự suy ra tương đương y khoa. Lọc owner/module/consent/suppression trước khi đưa ứng viên vào kết quả; giữ `ambiguous`/`not_found` thay vì đoán. Đọc tối đa 4.097 dòng để phát hiện tràn, xét 4.096 dòng và tối đa 256 ứng viên khớp; không tuyên bố đã tìm hết khi vượt giới hạn.
- **Tóm tắt hội thoại:** `conversation.summary.v2` chọn các câu nguyên vẹn từ cả câu hỏi và câu trả lời, lưu offset/source turn, chủ đề, điều kiện, đính chính và phần chưa giải quyết. Câu quá dài được đánh dấu lược bỏ, không cắt thành một nhận định đổi nghĩa. Phân biệt lời người học, AI chưa xác minh và câu trả lời từng được kiểm chứng; mọi phần vẫn có `medical_evidence=false`. Đây là recap có cấu trúc bằng trích rút, không phải tóm tắt diễn giải tự do bằng LLM.
- **API/UI:** `GET /v1/chat/sessions/{session_id}/summary?limit=20&after=...` trả từng trang (tối đa 64 lượt), số lượt còn nhìn thấy và cursor. Trang tiếp theo gửi lại `state_version`/`memory_revision`; nếu dữ liệu đổi, API trả `409 summary_changed`. Trong Hỏi đáp thật, dùng nút **Tóm tắt hội thoại** hoặc nhập **Tóm tắt cuộc hội thoại này**. Không cần model/corpus activation để đọc bản tóm tắt của chính mình.
- **Context:** summary nền được tạo từ originals, nâng cấp chỉ mục v1 khi có lượt hoàn tất kế tiếp. Kiểm tra lại quyền khi pack; entry không vừa token budget không làm lượt gốc bị loại khỏi việc xét recent history. Hỏi tiếp một nguồn giữ điều kiện/phủ định/đơn vị cũ nếu người dùng chưa đưa điều kiện mới.
- **Nhớ/Quên:** giữ nguyên API và Profile hiện có, idempotency, suppression source/key/all, dependency, `memory_revision`, kiểm tra in-flight turn và vô hiệu hóa state/summary. Publish summary cũ bị chặn khi revision hoặc nguồn đã thay đổi. Quên Memory không xóa chat history và không tự tắt consent.

Không thay đổi release/NLI gates hoặc tự cấp phê duyệt nguồn/model. Bộ kiểm thử Memory dùng nguồn hội thoại tổng hợp và đầu ra model được kiểm soát để kiểm tra chức năng; không dùng các kết quả đó để tuyên bố nghiệm thu nội dung y khoa.

Kiểm thử tập trung (chỉ trỏ `PHASE_TEST_DATABASE_URL` vào database **phase1_test** dùng một lần; fixture sẽ dựng lại schema test):

```bash
cd backend
pytest -q tests_phase1/test_memory_completion.py \
  tests_phase1/test_dialogue_context.py tests_phase1/test_long_term_memory.py \
  tests_phase1/test_memory_controls.py tests_phase1/test_router_bugfixes.py \
  tests_phase1/test_semantic_planner.py tests_phase1/test_router_bugfix_chain.py
cd ..
npx tsx --tsconfig tsconfig.app.json --test tests/conversationSummary.test.ts tests/memoryControl.test.ts
npm run lint
npm run build
```

[Báo cáo tổng quát HTML](docs/bao-cao-memory-context-nho-quen.html) đọc được ngoại tuyến, có mục lục và chế độ in.

## Alpha V1 local

Frontend React/Vite kết nối FastAPI và PostgreSQL thật. AI chạy **kịch bản cố định, không gọi API mô hình**. Nội dung và số liệu cohort chỉ dùng minh họa, chưa được thẩm định để mở pilot.

## Cài đặt trên Windows

Cần Python **3.13**, Node.js **22.12+**, Docker Desktop đang chạy Linux engine và PowerShell. Chạy các lệnh tại thư mục chứa `package.json`.

```powershell
powershell -ExecutionPolicy Bypass -File scripts/setup-alpha.ps1
npm.cmd exec playwright -- install chromium
```

Setup tạo `.env` từ `.env.example` nếu chưa có, cài dependency theo lockfile, dựng PostgreSQL/pgvector 16, chạy migration đến head hiện tại (0016; giữ 12 migration Alpha gốc) rồi nạp tài khoản và cohort minh họa. Lần seed sau giữ nguyên mật khẩu, hồ sơ và lịch sử đã có. Cohort đã tồn tại sẽ không được tạo lại hoặc cập nhật thời gian tự động.

Nếu chỉ cần người học và chưa cần dashboard: thêm `-SkipCohort` vào lệnh setup. Tạo cohort lần đầu có thể mất vài phút.

## Chạy dự án

Các lệnh trong phần này chạy **Alpha V1 monolith**. Khi dùng Alpha, đặt `BACKEND_URL=http://127.0.0.1:8000` trong `.env.local` nếu file này đang cấu hình cho Phase 1, rồi khởi động lại Vite.

Terminal 1:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/start-backend.ps1
```

Terminal 2:

```powershell
npm.cmd run dev -- --strictPort
```

- Frontend: http://127.0.0.1:5190/dang-nhap
- Backend: http://127.0.0.1:8000/health
- Swagger: http://127.0.0.1:8000/docs
- PostgreSQL local: `127.0.0.1:15433`; database `alphav1` và `alphav1_test` tách riêng.

Tài khoản local do `seed-alpha` tạo:

| Loại | Đăng nhập |
|---|---|
| Người học | `learner.demo` / `AlphaLocal2026!` |
| Quản trị | `admin@alpha.local` / `AlphaLocal2026!` |
| Chỉ xem báo cáo | `viewer@alpha.local` / `AlphaLocal2026!` |

Nhập username người học hoặc email cán bộ vào form **Tên đăng nhập / Mật khẩu** để gọi backend thật. Xem [cấp và đặt lại tài khoản](docs/phase1/password-login.md). Nút “Dùng dữ liệu trải nghiệm” vẫn là demo trong trình duyệt, không phải đường nghiệm thu Alpha.

Mật khẩu và database credential trên chỉ dành cho môi trường local. Không dùng cấu hình này khi triển khai online. Không commit `.env`.

## AI kịch bản

`.env` dùng `APP_ENV=dev`, `APP_MODE=real`, `MODEL_PROVIDER=scripted`. Giao diện hiện nhãn **AI mô phỏng — dữ liệu minh họa**. Mô hình scripted bị từ chối ngoài dev/test; không cần API key và không tự chuyển sang gọi mô hình thật.

Câu hỏi có câu trả lời và nguồn:

- `Tỷ lệ hiện mắc là gì?`
- `Tỷ lệ mới mắc là gì?`
- `Vắc xin viêm gan B mũi sơ sinh tiêm khi nào?`

Thử thêm `Tỷ lệ mắc là gì?` để thấy yêu cầu làm rõ; hỏi về ca bệnh cụ thể để thấy từ chối; hỏi ngoài kịch bản để thấy thiếu bằng chứng. Nguồn trích dẫn là passage trong PostgreSQL, qua pipeline kiểm tra và lưu lịch sử thật. Phần giải thích quiz chỉ có đáp án kịch bản khi nguồn phù hợp; trường hợp khác trả thiếu bằng chứng.

## Kiểm thử

Giữ backend ở cổng 8000, sau đó chạy:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/test-alpha.ps1
```

Lệnh này kiểm tra OpenAPI, chạy pytest, test SSE frontend, build và Playwright desktop/mobile. Playwright tự mở Vite nếu chưa chạy. **Browser plugin not available** trong phiên triển khai; kiểm thử trình duyệt sử dụng Playwright.

Pytest dựng lại schema của `DATABASE_URL_TEST`; phải khác `DATABASE_URL`. Playwright tạo password account `e2e.*` mới qua fixture local, không reset tài khoản `learner.demo`. Artifact nằm trong `.local/` và `test-results/`, không commit.

## Backup, phục hồi và reset

```powershell
backend\.venv\Scripts\python.exe scripts/db-maintenance.py backup
backend\.venv\Scripts\python.exe scripts/db-maintenance.py restore backups\TEN_FILE.dump
```

Backup dùng định dạng PostgreSQL custom và ghi nhị phân an toàn trên Windows. Restore luôn tạo database `alphav1_restore_*` mới; không ghi đè database học/test. Đổi tên file trong lệnh restore theo đường dẫn mà backup in ra.

Dừng PostgreSQL bằng `docker compose stop`; mở lại bằng `docker compose up -d --wait`. Named volume giữ dữ liệu khi tạo lại container. Không chạy `docker compose down -v` nếu cần giữ dữ liệu.

**Reset sẽ xóa toàn bộ dữ liệu trong database dev đang cấu hình.** Chỉ dùng khi muốn bắt đầu lại bản demo; backup trước nếu cần:

```powershell
cd backend
.venv\Scripts\python.exe -m app.cli reset-dev
.venv\Scripts\python.exe -m app.cli seed-alpha
```

## Phạm vi và tài liệu

Alpha gồm tài khoản/consent, học, phiên ngày, ôn thẻ đến hạn, thi thử, tiến độ, chat kịch bản và dashboard. CSV, bàn duyệt, luyện tập tự chọn, toàn bộ thư viện thẻ và đồng bộ bookmark/thông báo/lộ trình chưa được mở. Header live hiển thị `streak_days` từ `/v1/progress/rhythm`, không dùng streak localStorage làm số liệu chính thức. Số 0 là đã tải và chưa có chuỗi; `…` là đang tải, `—` là tải lỗi. Ngày học theo múi giờ Việt Nam và cùng loại hoạt động với `week.study_days`; nếu hôm nay chưa học thì giữ chuỗi đến hôm qua, bỏ trọn một ngày thì về 0.

- [Hướng dẫn trình diễn và backlog](docs/alpha-v1/handover.md)
- [Thiết kế kiến trúc hệ thống](docs/alpha-v1/architecture.md)
- [Ma trận 55 API](docs/alpha-v1/api-matrix.md)
- [Kết quả kiểm thử và giới hạn](docs/alpha-v1/verification.md)
- [Hợp đồng frontend chi tiết](docs/handoffs/mobile-backend-handoff.md)
- [Đồng bộ frontend/backend và kiểm chứng live](docs/testing/frontend-backend-contract-fix.md)

Backend, migration, seed và OpenAPI ban đầu được tiếp nhận từ `NLHN-YHDP-main.zip`; frontend cũ trong ZIP không được nhập. Các handler đã có chỉ được coi là hoạt động trong phạm vi đã kiểm thử ghi ở báo cáo.
