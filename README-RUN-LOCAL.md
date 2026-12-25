# Chạy AI Tutor / DocPrep trên Windows

## Bật chatbot AI trên nhánh `feat/personalization-consent` (25/12/2026)

Cần Docker Desktop và Ollama trên máy, đã chạy `ollama pull bge-m3`. Chạy tại thư mục gốc repo:

1. `powershell -ExecutionPolicy Bypass -File scripts/setup-phase1.ps1` (tạo `.env.phase1` và `backend/.env` nếu chưa có; AI đang tắt).
2. Trong `.env.phase1`: `PHASE_MODEL_PROVIDER=anthropic`, `PHASE_CONTEXT_ENABLED=1`, `PHASE_ROUTER_ENABLED=1`, `PHASE_ALLOW_UNVERIFIED_CORPUS=1`.
3. Trong `backend/.env`: `ANTHROPIC_API_KEY=<khóa của bạn>`. Nếu file này có từ trước, script **không ghi đè**: tự sửa `YHDP_ANTHROPIC_MODEL=claude-haiku-5-5`, `YHDP_ANTHROPIC_EFFORT=low`, `YHDP_OLLAMA_URL=http://host.docker.internal:11434`.
4. Chạy lại lệnh ở bước 1 để tải tokenizer và tạo lại container (`docker compose restart` không nạp cấu hình mới).
5. Nạp bộ tài liệu đã dùng khi kiểm thử (1.415 đoạn, có sẵn trong Git): [docs/phase1/nap-du-lieu-rechunk-v3.md](docs/phase1/nap-du-lieu-rechunk-v3.md). Ở bước 4 của file đó, giữ `PHASE_MODEL_PROVIDER=anthropic` thay vì `ollama`.

Kịch bản kiểm thử và kết quả: [docs/uat/kich-ban-test-4-van-de.md](docs/uat/kich-ban-test-4-van-de.md). Các mục bên dưới được viết cho nhánh cũ hơn.

Hướng dẫn cho nhánh `feat/alpha-v1-backend`, sử dụng backend Phase 1: hai Business API, hai Chat Orchestrator, PostgreSQL, Redis và Caddy. AI đang tắt (`PHASE_MODEL_PROVIDER=disabled`); các chức năng nghiệp vụ và lịch sử vẫn sử dụng API/database thật. Nút dùng dữ liệu trải nghiệm là chế độ demo riêng trong trình duyệt.

## 1. Chuẩn bị

- Cài Node.js 22.12 trở lên và Docker Desktop với Linux engine. Máy đang dùng Node.js 24.
- Mở Docker Desktop và đợi Engine chạy. Lệnh sau phải trả phiên bản Server:

```powershell
docker version --format '{{.Server.Version}}'
```

Mở PowerShell tại đúng thư mục chứa `package.json`:

```powershell
cd D:\InternAIRC\AI_TuTor\ALPHAV1\Docprep_FE
```

Không chạy npm từ thư mục `ALPHAV1` phía ngoài: thư mục đó không có `package.json`.

## 2. Khởi động toàn bộ dự án

```powershell
npm.cmd run dev:full
```

Lệnh dùng `scripts/start-local.ps1` để dựng database/Redis, build image, chạy migration, cấp quyền database, seed dữ liệu local và mở Vite. Lần đầu có thể cần vài phút để tải image và dependency. Giữ terminal này mở khi sử dụng frontend.

| Địa chỉ | Chức năng |
|---|---|
| http://127.0.0.1:5190/dang-nhap | Giao diện Vite, tự cập nhật khi sửa frontend |
| http://127.0.0.1:18880/dang-nhap | Giao diện đã build, phục vụ qua Caddy |
| http://127.0.0.1:18880/api/health | Trạng thái Chat/runtime |

Cổng `18880` lấy từ `PHASE_HTTP_PORT` trong `.env.phase1`. Khi đổi cổng này, dùng lại `dev:full` để Vite nhận đúng proxy. Caddy bỏ `/api` trước khi chuyển request về backend `/v1`.

Chỉ cần bản build qua Caddy, không cần Vite:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/setup-phase1.ps1
```

Backend đã chạy và không cần build/migration/seed lại:

```powershell
npm.cmd run dev:full -- -SkipSetup
```

## 3. Đăng nhập

| Loại tài khoản | Tên đăng nhập | Mật khẩu local mặc định |
|---|---|---|
| Người học | `learner.demo` | `AlphaLocal2026!` |
| Demo có hai hồ sơ Bloom | `bloom.demo` | `BloomDemo2026!` |
| Quản trị | `admin@alpha.local` | `AlphaLocal2026!` |
| Xem báo cáo | `viewer@alpha.local` | `AlphaLocal2026!` |

Người học mới cần đồng ý dịch vụ trước khi học. Seed không ghi đè mật khẩu đã đổi hoặc lịch sử đã lưu. Nếu đã đổi mật khẩu, dùng mật khẩu hiện tại; xem [cách cấp/đặt lại tài khoản](docs/phase1/password-login.md).

Tạo riêng tài khoản Bloom sau khi setup Phase 1:

```powershell
docker compose --env-file .env.phase1 -f deploy/compose.phase1.yml run --rm --no-deps seed python -m app.cli seed-teaching-demo
```

Tài khoản `bloom.demo` là người học synthetic, có sẵn đồng ý dịch vụ/cá nhân hóa cho việc thử nghiệm và hai hồ sơ tính từ dữ liệu mô phỏng bằng engine ĐGNL. Script `backend/seed/export_teaching_demo.py` mở rộng mẫu `dgnl/mock/hai-ho-so-bloom-ro-rang.json` để xuất fixture. Không coi đây là kết quả đánh giá thật. Lệnh chỉ chạy dev/test, không chiếm username của người khác và không đặt lại mật khẩu, consent hoặc hồ sơ đã chỉnh sau khi tài khoản được tạo. Hồ sơ fixture có kiểm thử đối chiếu trực tiếp với đầu ra engine ĐGNL.

Trong **Profile → Hồ sơ năng lực**, tài khoản mới có đủ tám chủ đề:

| Chủ đề | Ôn tập | Test | Chat ưu tiên |
|---|---|---|---|
| Sàng lọc | B4 | B2 | B2 |
| Dịch tễ học | B3 | B1 | B1 |
| Sức khỏe môi trường | B5 | B3 | B3 |
| Tiêm chủng | B4 | B2 | B2 |
| Sốt xuất huyết | B3 | B1 | B1 |
| Ngộ độc | B5 | B3 | B3 |
| Tăng huyết áp | B4 | B2 | B2 |
| Đái tháo đường | B5 | B3 | B3 |

Nếu tài khoản demo đã tồn tại với ba chủ đề, chạy lệnh dưới để chỉ thêm mục thiếu vào hai hồ sơ mô phỏng. Các mức đã chỉnh và đồng ý cá nhân hóa được giữ nguyên; snapshot nguồn `business` không được ghi đè.

```powershell
docker compose --env-file .env.phase1 -f deploy/compose.phase1.yml run --rm --no-deps seed python -m app.cli seed-teaching-demo --add-missing-topics
```

Chatbot nhận diện tám chủ đề qua từ khóa, kể cả câu không dấu. Câu khớp nhiều chủ đề cần chọn lại. Seed chưa có tài liệu Sức khỏe môi trường; nhận diện chủ đề không tự tạo nguồn RAG cho chủ đề đó.

Trong dev/test, người dùng có thể mở **Profile → Hồ sơ năng lực → Gắn hồ sơ mô phỏng để kiểm thử** và chọn JSON của riêng mình. Hồ sơ được lưu theo tài khoản, tồn tại qua đăng nhập lại; chatbot tự đọc hồ sơ và chọn mức thấp hơn theo chủ đề. Thao tác nạp không tự bật cá nhân hóa. Giao diện chat không có bộ chọn/nạp hồ sơ. API nạp mô phỏng bị khóa trong production; việc tự cập nhật hồ sơ từ các bài làm thật vẫn cần adapter nghiệp vụ riêng.

Đây là tài khoản minh họa local. Không dùng bộ mật khẩu này khi triển khai online. Giữ `.env.phase1` và `backend/.env` ngoài Git; không bật Ollama khi AI server chưa sẵn sàng.

## 4. Dừng và mở lại

Nhấn `Ctrl+C` trong terminal Vite để dừng frontend. Docker vẫn chạy backend. Để dừng stack và giữ dữ liệu:

```powershell
docker compose --env-file .env.phase1 -f deploy/compose.phase1.yml stop
```

Mở lại bằng `npm.cmd run dev:full`. PostgreSQL lưu trong named volume. Không dùng `docker compose down -v` nếu cần giữ tài khoản và dữ liệu học.

## 5. Kiểm tra và xử lý lỗi

Kiểm tra container và API từ thư mục `Docprep_FE`:

```powershell
docker compose --env-file .env.phase1 -f deploy/compose.phase1.yml ps
Invoke-RestMethod http://127.0.0.1:18880/api/health
```

Xem log khi khởi động lỗi:

```powershell
docker compose --env-file .env.phase1 -f deploy/compose.phase1.yml logs --tail 80 migrate api-1 api-2 chat-1 chat-2 caddy
```

| Lỗi | Cách xử lý |
|---|---|
| `ENOENT ... package.json` | Chuyển vào `Docprep_FE` rồi chạy npm lại. |
| Không tìm thấy pipe `dockerDesktopLinuxEngine` | Mở Docker Desktop, đợi Engine chạy rồi kiểm tra `docker version`. |
| Docker báo thiếu Virtual Machine Platform | Bật tính năng Windows theo thông báo Docker và khởi động lại máy; chưa cần sửa Dockerfile. |
| PowerShell chặn `npm.ps1` | Dùng `npm.cmd` như các lệnh trong hướng dẫn. |
| Cổng 5190 đang được dùng | Dùng cửa sổ Vite đã chạy hoặc dừng đúng tiến trình cũ; có thể chạy `npm.cmd run dev:full -- -SkipSetup -Port 5191`. |
| Giao diện mở nhưng API 502/không đăng nhập được | Kiểm tra container và `/api/health`, sau đó khởi động bằng `dev:full` để nhận đúng proxy. |
| Vừa sửa `.env` nhưng container vẫn dùng giá trị cũ | Chạy lại `dev:full` để tạo lại container khi cần; `docker compose restart` không nạp biến môi trường mới. |
| Chat báo AI chưa sẵn sàng | Đây là trạng thái dự kiến khi provider là `disabled`; không phải xác nhận model thật đã hoạt động. |

Sau khi sửa frontend và muốn cập nhật bản giao diện tại cổng 18880, chạy lại `setup-phase1.ps1`. Vite ở cổng 5190 cập nhật trực tiếp khi sửa source.

## 6. Kết quả chạy trên máy ngày 12/11/2026

- Docker Engine 29.6.2; Node.js 24.14.0; npm 11.9.0. Setup kết thúc với mã 0; PostgreSQL, Redis và cả bốn ứng dụng API/Chat đều healthy. Database ở migration `0016`.
- Vite chạy tại cổng 5190, Caddy tại cổng 18880; runtime là `real`, model provider `disabled`.
- Playwright/Chromium kiểm tra cả hai địa chỉ ở chiều rộng 1440 và 390: đăng nhập `learner.demo` trả HTTP 200, `/me` trả 200, tải lại vẫn giữ đăng nhập. Nút hiện/ẩn mật khẩu hoạt động; không tràn ngang, không có lỗi console/page hoặc Vite overlay. Thông báo AI đang tắt đã được gỡ khỏi giao diện.
- Browser plugin không có trong phiên kiểm tra nên dùng Playwright. Log và ảnh local nằm ở `%TEMP%\docprep-start-20261112`; log setup ở `%TEMP%\docprep-start-phase1-20261112.log`.
- Lượt này kiểm tra khởi động và đăng nhập; chưa chạy lại toàn bộ regression, luồng học/thi hay model AI thật.

Xem thêm [kiến trúc Phase 1](docs/phase1/architecture.md) và [hướng dẫn bàn giao](docs/phase1/handover.md).

## Bản merge local BE2 + Multi-turn Memory (15/12/2026)

Bản local ghép `feat/multi-turn-memory-fixes` tại `e106116` vào BE2 tại `d9bd3d3`.
Profile giữ cả **Hồ sơ năng lực** và **Bộ nhớ của tôi**. Chat vẫn dùng snapshot gắn với
tài khoản và ưu tiên mức Bloom thấp hơn theo chủ đề; Router có thể giải tham chiếu
câu nối tiếp trước khi bộ chọn hồ sơ xử lý câu đã làm rõ. API hồ sơ thuộc Business;
API Nhớ/Quên thuộc Chat. Quyền cá nhân hóa phải khớp cả phiên bản consent lẫn policy.
Neo câu hỏi nối tiếp của BE2 cũng kiểm tra hàng rào Quên và quyền của lượt nguồn;
metadata cách giảng được bỏ khỏi kết quả bị thu hồi quyền, tránh đường đọc cũ dùng
lại ngữ cảnh mà Memory đã chặn.

Hai nhánh từng dùng revision `0022` cho hai schema khác nhau. Chuỗi merge chỉ giữ
một revision `0022` của Memory, thêm `0022_reconcile_memory` trước `0023` để tạo các
bảng Memory còn thiếu trên database BE2 cũ, và thêm `0029_teaching_profiles` sau
Memory `0028` để bổ sung schema hồ sơ trên database Memory cũ. Các bước bổ sung
không ghi đè hồ sơ hoặc tin nhắn. Khi nâng cấp môi trường thật, sao lưu database,
chạy migration đến head, áp dụng lại `deploy/grants.sql` theo quy trình Phase 1 rồi
khởi động các dịch vụ từ cùng phiên bản code. Không dùng stamp để thay migration.

Mặc định Router/ContextPack và các bước Evidence AIv2 vẫn theo cờ cấu hình của nhánh;
merge không tự bật chúng hoặc đổi provider AI. Luồng trả lời thường giữ renderer
B1–B5 của BE2. Luồng grounded AIv2 nhận chính sách trong bước sinh đáp án, giữ các
kiểm tra bằng chứng hiện có và không gắn `adapted=true` khi chưa qua kiểm tra bố cục
của renderer B1–B5 riêng. Không coi metadata chọn Bloom là bằng chứng model đã giảng
đúng năng lực.

Kiểm thử nâng cấp hai nhánh nằm ở `backend/tests_merge/test_branch_upgrade.py`, yêu
cầu database tạm riêng tên `merge_upgrade_test` qua `MERGE_MIGRATION_TEST_DATABASE_URL`.
Các test này dựng lại schema của chính database tạm đó; không trỏ vào database demo.
Bộ test Worker kết hợp Router, snapshot Bloom và commit Memory nằm ở
`backend/tests_phase1/test_memory_teaching_merge.py`.

Kiểm chứng bản merge local (các nhóm có ca trùng nhau, không cộng gộp):

- Hồi quy `tests tests_phase1`: 1.700 đạt, 106 bỏ qua; 5 ca khác biệt test sau merge
  đã sửa và chạy lại riêng, đạt 5/5. Các sửa gồm import trong test, định danh request,
  tổng 68 API và ngân sách output Ollama được nhập từ nhánh Memory.
- Nhóm mã mới nhất về hồ sơ, policy consent, Worker Router–Memory–Bloom và hợp đồng
  grounded: 62 đạt. Nhóm Quên/thu hồi quyền liên quan đường đọc cũ: 5 đạt.
- Nâng cấp từ BE2 `0022` và Memory `0028`: 2 đạt; schema sau ghép: 7 đạt.
- ĐGNL: 72 đạt; frontend unit: 137 đạt; demo Node: 87 đạt; browser desktop/mobile: 4 đạt.
- Build, lint và kiểm tra OpenAPI đã đồng bộ đều đạt. Các kiểm thử model dùng gateway
  có kiểm soát; chưa đánh giá chất lượng với model thật. Không chạy migration lên
  database demo hiện tại trong thao tác merge này.

### Nối Memory vào chatbot BE2 (15/12/2026)

Luồng hỏi đáp hiện tại: câu hỏi → ContextPack từ lịch sử được phép đọc → Router
giải tham chiếu/chuyển chủ đề → tìm chủ đề năng lực bằng từ khóa trên câu đã làm rõ
→ chọn mức thấp hơn giữa Ôn tập và Test của chủ đề đó → RAG → kiểm tra nguồn →
diễn đạt theo Bloom → commit câu trả lời cùng trạng thái Memory. Nếu chưa xác định
được đối tượng thì hỏi lại. Memory không sửa hồ sơ năng lực và không là nguồn RAG.

`.env.phase1.example` bật `PHASE_CONTEXT_ENABLED=1`, `PHASE_ROUTER_ENABLED=1` và
`PHASE_ROUTER_RESOLVER_ENABLED=1` cho cài đặt local mới. Với môi trường đã có, thêm
ba biến này vào `.env.phase1`, rồi tạo lại các dịch vụ Chat. Không chỉ bật Context:
ContextPack riêng không đưa ngữ cảnh vào luồng trả lời nếu Router vẫn tắt.
`PHASE_MODEL_PROVIDER=disabled` vẫn được giữ cho đến khi chủ động cấu hình AI.

Hai dịch vụ Chat mount `.local/tokenizers` chỉ đọc. `setup-phase1.ps1` chuẩn bị
tokenizer sau khi build và trước khi khởi động dịch vụ; chỉ tải hai JSON đã ghim
revision/SHA256, không tải trọng số model. Qwen 3.5 `9b` / `9b-q4_K_M` dùng bộ riêng,
Qwen 2.5 `3b` giữ bộ cũ. Model không có manifest tương ứng sẽ dừng ở bước chuẩn bị.
Có thể chuẩn bị riêng bằng Python có các dependency trong requirements-lock:

```powershell
python scripts/setup-context-tokenizer.py --model qwen3.5:9b-q4_K_M
```

Trong tài khoản đã bật Cá nhân hóa, có thể dùng ngay các lệnh trong ô chat:

- `Hãy nhớ rằng tôi thích ví dụ minh họa.`
- `Hãy nhớ rằng tôi thích câu trả lời ngắn.`
- `Hãy nhớ rằng tôi thích giải thích chi tiết.`
- `Bạn nhớ gì về tôi?`
- `Quên tôi thích ví dụ minh họa.`

Ba sở thích trên được biên dịch thành chỉ dẫn trình bày đã định sẵn; không ghép
ghi chú tùy ý vào prompt giảng. Ngắn gọn/chi tiết dùng sở thích mới nhất; ví dụ vẫn
phải có trong nguồn. Yêu cầu cách giảng ở lượt hiện tại ưu tiên hơn Memory. Mức
Bloom và kết quả Test/Ôn tập giữ nguyên. Metadata `memory_preferences` chỉ ghi mã
sở thích đã chọn, không khẳng định model đã tuân thủ. Nội dung ghi nhớ khác vẫn
được quản lý bằng Memory hiện có; chưa có bộ hiểu mọi cách nói về sở thích.

Nhớ/Quên/Xem bộ nhớ dùng API Memory, không cần gọi model. Hỏi đáp có Memory vẫn
cần AI và các điều kiện RAG hiện có. Cần migration đến `0029_teaching_profiles`
và quyền DB trong `deploy/grants.sql` trước khi chạy image mới trên dữ liệu cũ.
Kiểm thử tích hợp dùng gateway có kiểm soát; không thay cho đánh giá model thật.

### Dùng nguồn mẫu cũ với Ollama local

`scripts/prepare-local-demo-corpus.py` chỉ hỗ trợ dev/test, đối chiếu nguyên văn
nguồn hiện có với seed trong repo trước khi tạo snapshot. Preview là mặc định;
`--apply` yêu cầu đồng thời `PHASE_ALLOW_UNVERIFIED_CORPUS=1` và
`PHASE_RELEASE_GATE_REQUIRED=0` trong container thao tác fixture. Ngoại lệ gate
này chỉ dùng cho lần chuẩn bị fixture, không cần đặt trong dịch vụ Chat.

Snapshot có schema `unreviewed.demo-seed.v1`, trust `local_dev`, cờ `reviewed=false`
và không tạo phê duyệt chuyên môn. Nó giữ passage ID để các liên kết câu hỏi cũ
còn dùng được; dữ liệu tổng hợp trong document `is_synthetic` không được đưa vào
RAG. Passage đã đóng snapshot được giữ bất biến. Seed chạy lại chỉ dùng lại
passage giống hệt; nếu nội dung khác phải tạo phiên bản nguồn mới.

Khi dùng bộ mẫu này, `.env.phase1` cần `PHASE_MODEL_PROVIDER=ollama` và
`PHASE_ALLOW_UNVERIFIED_CORPUS=1`. Backend trong Docker dùng
`YHDP_OLLAMA_URL=http://docprep-ollama-demo:11434`; container Ollama phải chạy và
nằm trong mạng `docprep-phase1_private`. Generator là `qwen3.5:9b-q4_K_M`, embedding
là `bge-m3`. Lập index bằng `python -m app.phase_cli index` trong dịch vụ Chat và
đợi job hoàn tất trước khi hỏi kiến thức. Cấu hình local này không phải xác nhận
nguồn đã được nghiệm thu cho môi trường thật.

Với Ollama, bước diễn đạt Bloom gửi JSON Schema theo đúng hợp đồng của lượt:
`lesson` cho B1/B2 thông thường, `sentences` cho bố cục còn lại, các phần bắt buộc
và mã trích đoạn được lấy từ chính lượt hỏi. Schema không giới hạn thêm độ dài
câu hoặc số ý của chatbot gốc. Kiểm tra ý nghĩa, số liệu và độ đủ ý vẫn chạy sau
khi model trả JSON; nếu không đạt, giao diện hiển thị bản nền và báo chưa áp dụng
được cách giảng. Schema đúng không tự chứng minh nội dung đã đúng năng lực.

Router khôi phục tên đối tượng đã xác minh vào truy vấn khi model diễn đạt tên
bằng từ khác; sau đó chạy lại toàn bộ kiểm tra và ngân sách truy vấn. Việc này
tránh một lần gọi sửa chỉ do khác cách viết tên, không cho phép tự suy đối tượng
chưa có căn cứ hoặc bỏ phần câu hỏi còn thiếu.

#### Kết quả chạy local ngày 15/12/2026

- Đã nâng database local lên `0029_teaching_profiles`, giữ bản backup trước khi
  nâng cấp và trước khi đóng snapshot nguồn trong `.local/backups`.
- Bộ nguồn đang chọn: `demo-2026-10-09`, 3 tài liệu mẫu, 31 passage, embedding
  `bge-m3`. Model trả lời: `qwen3.5:9b-q4_K_M`; frontend ở cổng `5190`.
- Hai lượt API thật trên một tài khoản tổng hợp riêng: “Vắc xin viêm gan B mũi sơ
  sinh tiêm khi nào?” rồi “Mũi này tiêm khi nào?” đều hoàn tất, có trích dẫn
  `tc-p02`, nhận đúng chủ đề Tiêm chủng và chọn hồ sơ Test B2 thấp hơn. Các lượt
  này chạy trước bản sửa schema và hiển thị bản nền vì phần giảng sai cấu trúc.
- Sau bản sửa schema và phản hồi sửa JSON, replay riêng phần giảng B2 với bản nền
  đã kiểm tra qua được kiểm cấu trúc, số liệu và model kiểm nghĩa, sau một lần sửa.
  Đây là kiểm thử thành phần, chưa phải chạy lại toàn bộ HTTP với bản mới nhất.
- Khi đọc thủ công, bản replay vẫn có khẳng định mạnh hơn nguồn, như “đảm bảo
  hiệu quả phòng bệnh cao nhất”, và cách diễn đạt thời gian chưa đủ chính xác.
  Model kiểm nghĩa đã chấp nhận các câu này: đây là trường hợp chấp nhận nhầm,
  không phải bằng chứng chất lượng giảng B2 đã đạt. Cần tiếp tục cải thiện kiểm
  nghĩa và đánh giá bằng người trước khi dùng kết quả giảng như nội dung đã duyệt.
- Trong lượt đo này Qwen dùng khoảng 47% CPU / 53% GPU theo `ollama ps`; hai lượt
  HTTP mất khoảng 5 phút mỗi lượt. Chỉ riêng replay phần giảng mất khoảng 145 giây.

### Chạy model trên Colab T4 qua SSH

Trong cấu hình ngày 15/12/2026, frontend, API, PostgreSQL và Redis vẫn chạy trên máy
Windows; chỉ Ollama chạy trên phiên Colab T4. VS Code Remote SSH chuyển tiếp cổng
`127.0.0.1:11434` của Colab tới `127.0.0.1:11435` trên Windows. Không mở Ollama ra
Internet. Trong VS Code đang kết nối `SSH: colab-gpu`, dùng **Forward a Port** trong
Command Palette để chuyển tiếp `11434`; đổi cổng local thành `11435` nếu cần.

Ollama trên Colab dùng `qwen3.5:9b-q4_K_M` và `bge-m3`. Hai digest trùng với cấu hình
local nên tiếp tục dùng chỉ mục hiện có. Model và log được đặt trong
`/content/docprep-ollama`; dữ liệu này cần chuẩn bị lại nếu Colab xóa runtime.
Trong Terminal Colab, có thể kiểm tra bằng `ollama ps` và `nvidia-smi`.

Địa chỉ trong `backend/.env` cho hai dịch vụ Chat:

```dotenv
YHDP_OLLAMA_URL=http://host.docker.internal:11435
```

Sau khi kiểm tra cổng chuyển tiếp và hai model, áp dụng cấu hình bằng PowerShell
tại thư mục repo:

```powershell
docker compose --env-file .env.phase1 -f deploy/compose.phase1.yml up -d --no-deps --wait chat-1 chat-2
docker compose --env-file .env.phase1 -f deploy/compose.phase1.yml exec -T chat-1 python -m app.phase_cli check-models
```

Giữ VS Code Remote SSH và phiên Colab hoạt động trong lúc dùng chatbot. Nếu mất
chuyển tiếp hoặc runtime kết thúc, chatbot sẽ không gọi được model. Lần nạp model
đầu có thể chậm đáng kể; đo riêng thời gian khởi động và thời gian các lượt sau.
Việc dùng GPU khác không tự cải thiện độ chính xác của cách giảng theo Bloom.

Để quay lại Ollama Docker local, khởi động `docker start docprep-ollama-demo`, đổi
`YHDP_OLLAMA_URL` về `http://docprep-ollama-demo:11434`, rồi chạy lại hai lệnh Compose
trên. Không cần xóa volume model hay tạo lại index khi digest không đổi. Bản sao
`backend/.env` trước khi chuyển Colab được lưu riêng trong `.local/backups`.

Kiểm thử HTTP sau khi chuyển T4: hai lượt trên tài khoản tổng hợp riêng hoàn tất
trong khoảng 83 và 60 giây. Câu nối tiếp “Mũi này tiêm khi nào?” khôi phục được đối
tượng vắc xin viêm gan B mũi sơ sinh; cả hai lượt dẫn `tc-p02`, nhận chủ đề Tiêm
chủng và chọn Test B2 thấp hơn. Cả hai có `adapted=false`: phần giảng gắn số `24`
với mã trích đoạn không chứa số này, nên bị loại và trả bản nền. Kết quả xác nhận
đường kết nối Colab, hỏi đáp và ngữ cảnh hoạt động; chưa xác nhận cách giảng B2 đạt.
