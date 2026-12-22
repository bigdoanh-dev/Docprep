# Hướng dẫn nạp dữ liệu Rechunk (release v3) vào DocPrep

Người gửi: Nguyễn Hoàng Dũng · Gói tạo ngày 07/12/2026 · Code: nhánh `feat/yhdp-corpus-rechunk`, commit `ca0dbde`

> **Gói dữ liệu đã có trong Git** (từ 22/12/2026, nhánh `feat/yhdp-corpus-rechunk`): `.local/content/yhdp-rechunk-demo-v3.json` và `.local/content/yhdp-rechunk-demo-v3.chunks.txt`. Thư mục `.local/` vẫn bị `.gitignore` loại trừ; hai file này được thêm riêng bằng `git add -f`, nên sau khi pull, gói nằm sẵn đúng thư mục công cụ publisher đọc (bỏ qua bước 2). Nếu chưa nạp gói, Chat dùng bộ seed mẫu `demo-2026-10-09` trong `backend/seed/content/documents.yaml` (31 passage), không phải dữ liệu rechunk.
>
> Không dùng `yhdp-rechunk-demo-v1.json`/`v2.json` (942 đoạn, thiếu 9 tài liệu bổ sung ngày 05–07/12). Không cần chạy lại `rechunk` từ `data.zip` và file Word gốc: kết quả chạy lại là chunk chưa gắn nhãn, chưa duyệt.

## 1. File nhận được

| File | Dung lượng | Bắt buộc |
|---|---|---|
| `yhdp-rechunk-demo-v3.json` | 28,8 MB | Có. Toàn bộ dữ liệu đã chia chunk |
| `yhdp-rechunk-demo-v3.chunks.txt` | 52 KB | Không. Danh sách 1.415 mã chunk, chỉ để đối chiếu |

Kiểm tra file không bị hỏng khi gửi (PowerShell):

```powershell
Get-FileHash .\yhdp-rechunk-demo-v3.json -Algorithm SHA256
# Phải ra: 8F3735BCB7FF2D657DA728C6E4147BA7370F808230D695EAA33A83C9B6C27AD8
```

Trong file còn có `manifest_sha256` = `ad92a2b85851b588f926d4ccadb4e910107b9a124f46dcec6a22edf0fd1c8b3f`. Bước nạp ở mục 3 tự kiểm tra mã này và từ chối nếu nội dung bị sửa.

## 2. Trong gói có gì

1.415 đoạn đã chia chunk. Mỗi đoạn có:
- nội dung và vị trí trong tài liệu (chương, mục, số trang với tài liệu scan);
- nhãn: vấn đề, miền, mức Bloom, loại nội dung, đối tượng;
- mapping sang mã năng lực runtime `yhdp-qd51-runtime-v1`;
- bằng chứng duyệt.

| Tài liệu | Số đoạn |
|---|---|
| Hướng dẫn chẩn đoán và xử trí ngộ độc | 381 |
| Dự phòng tiên phát bệnh tim mạch (QĐ 5333) | 290 |
| Chẩn đoán, điều trị sốt xuất huyết Dengue (QĐ 2760) | 207 |
| Chẩn đoán và điều trị một số bệnh truyền nhiễm (QĐ 5642) | 168 |
| Một số bệnh không lây nhiễm (QĐ 5904) | 112 |
| Dịch tễ học cơ bản | 74 |
| Giám sát, phòng chống bệnh do vi rút Hanta (2026) | 66 |
| Điều lệ kiểm dịch y tế biên giới (NĐ 41/1998) | 56 |
| Giám sát và đáp ứng bệnh truyền nhiễm (TT 17/2019) | 24 |
| Quản lý bệnh nghề nghiệp (TT 56/2025) | 24 |
| Tài liệu đào tạo An toàn người bệnh | 13 |

## 3. Các bước nạp

Chạy từ thư mục `Docprep_FE`, Docker Desktop đang bật.

**Bước 1. Dựng hệ thống** (bỏ qua nếu đã dựng):

```powershell
powershell -ExecutionPolicy Bypass -File scripts/setup-phase1.ps1
```

- Script tự tạo `.env.phase1` với mật khẩu ngẫu nhiên, build image, tạo database và nạp dữ liệu nền (danh mục vấn đề, mã năng lực).
- Lần cài mới **không** thêm `-SkipSeed`, vì bước nạp gói cần dữ liệu nền này.
- Kiểm tra `.env.phase1` có `APP_ENV=dev`.

**Bước 2. Chép gói vào thư mục được mount cho công cụ publisher** (bỏ qua nếu đã pull nhánh có gói, xem đầu file):

```powershell
New-Item -ItemType Directory -Force .local\content | Out-Null
Copy-Item <đường-dẫn>\yhdp-rechunk-demo-v3.json .local\content\
```

**Bước 3. Kiểm tra, nạp và kích hoạt:**

```powershell
$C = 'deploy/compose.phase1.yml'
# Chỉ kiểm tra, không ghi gì. Kết quả phải có "passages": 1415
docker compose -f $C --env-file .env.phase1 --profile tools run --rm publisher publish /exports/yhdp-rechunk-demo-v3.json --verify-only
# Nạp vào runtime
docker compose -f $C --env-file .env.phase1 --profile tools run --rm publisher publish /exports/yhdp-rechunk-demo-v3.json
# Kích hoạt cho Chat dùng. Trên nhánh feat/alpha-v1-backend-2 activate đòi release gate (đánh giá corpus + chính sách
# đã duyệt). Bản demo chưa có hai thứ đó, nên ở dev phải tắt gate cho đúng lệnh này (APP_ENV phải là dev):
docker compose -f $C --env-file .env.phase1 --profile tools run --rm -e PHASE_RELEASE_GATE_REQUIRED=0 publisher activate --version yhdp-rechunk-demo-v3 --channel local --reason "Nhận dữ liệu Rechunk v3"
```

Chạy lại lệnh `publish` vẫn an toàn: nếu gói đã nạp, hệ thống báo `"reused": true` và không nạp lần nữa.

**Bước 4. Tạo embedding (bge-m3 qua Ollama).** Chi tiết cấu hình xem `docs/phase1/ollama-local.md`.

1. Trong `backend/.env`: `YHDP_OLLAMA_URL=<địa chỉ Ollama>`, `YHDP_EMBED_MODEL=bge-m3`, `YHDP_LLM_MODEL=<model sinh câu trả lời>`. Ollama phải có sẵn cả hai model. Nếu Ollama chạy trên Colab qua cổng chuyển tiếp (ví dụ `127.0.0.1:11435`), dùng địa chỉ mà container Chat truy cập được tới cổng đó, như trong `docs/phase1/huong-dan-su-dung-chatbot-colab-drive-va-ban-giao-ai.md` của nhánh `feat/alpha-v1-backend-2`.
2. Trong `.env.phase1`:
   - `PHASE_MODEL_PROVIDER=ollama`
   - `PHASE_ALLOW_UNVERIFIED_CORPUS=1`: gói là bản dev chưa ký số, chỉ dùng cho dev. DocPrep hiện chưa có cơ chế ký số gói (`SignatureVerifier` từ chối mặc định); ngoại lệ này chỉ có hiệu lực khi `APP_ENV` là `dev` hoặc `test`.
   - `PHASE_TURN_SECONDS=3600`: lập index 1.415 đoạn lâu hơn mức mặc định 360 giây. Trên GPU GTX 1650 mất khoảng 12 phút.
3. Tạo lại Chat (restart thường không nạp cấu hình mới), kiểm tra model, rồi lập index:

```powershell
docker compose -f $C --env-file .env.phase1 up -d --no-deps --force-recreate --wait chat-1 chat-2
docker compose -f $C --env-file .env.phase1 exec -T chat-1 python -m app.phase_cli check-models
docker compose -f $C --env-file .env.phase1 exec -T chat-1 python -m app.phase_cli index --corpus-version yhdp-rechunk-demo-v3
# Thay <turn_id> bằng mã vừa in ra, chạy lại tới khi status là "completed"
docker compose -f $C --env-file .env.phase1 exec -T chat-1 python -m app.phase_cli job <turn_id>
```

Xong khi kết quả có `"embedded": 1415, "passages": 1415`. Nếu job hết giờ trước khi xong, chạy lại lệnh `index`: các đoạn đã có vector được giữ lại.

**Kiểm tra Chat đang dùng bộ nào** (chỉ đọc):

```powershell
docker compose -f $C --env-file .env.phase1 exec -T db psql -U phase_owner -d phase1 -c "select r.version, a.generation, (select count(*) from corpus_release_member m where m.release_id=r.id) as so_doan, (select count(*) from passage_embedding e where e.corpus_version=r.version) as da_embedding from corpus_activation a join corpus_release r on r.id=a.release_id where a.channel='local';"
```

Đúng khi ra `yhdp-rechunk-demo-v3`, `so_doan` = 1415, `da_embedding` = 1415.

## 4. Lưu ý

- **Chưa thử trên máy sạch.** Các bước trên đã chạy trên máy người gửi; việc dựng từ một máy hoàn toàn mới chưa được thử. Nếu gặp lỗi, gửi lại nội dung lỗi cho người gửi.
- **Nhãn và duyệt chưa có chuyên gia thẩm định.** Việc gắn nhãn và duyệt có AI hỗ trợ (Gemini gắn nhãn, Claude rà soát), người gửi là người chịu trách nhiệm duyệt. Chuyên gia y khoa chưa thẩm định; mỗi quyết định duyệt đều ghi rõ điều này.
- **Còn đoạn đã duyệt nhưng chưa vào gói:**
  - 695 đoạn (427 đoạn từ đợt trước, 268 đoạn từ 9 tài liệu mới) mang các vấn đề bổ sung nội bộ 55–64 (thống kê y sinh, an toàn người bệnh, kháng kháng sinh, hậu COVID-19…) chưa có trong gói, vì runtime chưa có mã năng lực cho các vấn đề này. Phần này cần trưởng nhóm quyết định.
  - 12 đoạn khác chưa có mapping runtime được duyệt.
  - Khi bổ sung các đoạn này sẽ có gói v4.
- **Bản embedding gốc:** người gửi dùng bge-m3 revision `7907646426070047a77226ac3e684fbbe8410524f7b4a74d02837e43f2146bab`, vector 1024 chiều. Bản bge-m3 khác vẫn chạy được, vì vector được tạo lại trên máy người nhận.
- **Không cần** `data.zip` hay file nguồn Word, trừ khi muốn chia chunk lại từ đầu.
- **Không cần** database của người gửi: gói đã có đủ những gì Chat cần. Nếu muốn xem lịch sử duyệt hoặc sửa nhãn, xin bản backup database content riêng.
