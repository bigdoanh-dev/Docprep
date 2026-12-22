# Chủ đề theo nhãn chunk, vấn đề nội bộ 55–64 và release v4 (22/12/2026)

Quyết định của trưởng nhóm ngày 22/12/2026:

- **K1.** Danh mục chủ đề chung là 54 vấn đề của QĐ 51 (`CI-01`…`CI-54`).
- **K2.** Đưa vấn đề nội bộ 55–64 vào runtime.
- **K3.** Bỏ chủ đề "Môi trường".

## 1. Đã sửa trong code

**Vấn đề nội bộ 55–64 thành mã `NB-55`…`NB-64`.** Có ở migration `0030_internal_issue_nodes` và trong seed (`seed/blueprint.py`).

- Các mã nằm dưới nút cấp 1 `NB`, trọng số 0, không có dòng `core_issue`.
- Vì vậy đề thi 54 vấn đề, học phần G1–G8, bảng tiến độ và `content.topics()` không đổi.
- Đoạn có vấn đề chính 55–64 được phát hành với `passage.competency_code = 'NB-nn'`.

**Mapping v2** ([backend/config/mappings/yhdp-qd51-runtime-v2.json](../../backend/config/mappings/yhdp-qd51-runtime-v2.json)):

- Giữ nguyên v1: vấn đề 1–54 → `CI-nn`; 13 miền → 13 thành phần năng lực.
- Thêm 55–64 → `NB-nn` (`internal: true`, `runtime_issue_id: null`).
- Có `supersedes: yhdp-qd51-runtime-v1`.

**Luật chọn mapping** (`publication.approved_mapping`):

- Gom mapping đã duyệt của snapshot và mọi mapping đã duyệt cùng payload danh mục.
- Bỏ mapping bị mapping khác ghi trong `supersedes`.
- Nếu còn đúng một mapping thì dùng mapping đó. Nếu còn nhiều mapping không thay thế nhau, hệ thống vẫn từ chối (`mapping_ambiguous`).

**Publish** nhận đích nội bộ khi đủ ba điều kiện:

- mã là `NB-nn`;
- nút có cha là `NB`;
- `core_issue_id` rỗng.

Đích sai bị từ chối.

**Chủ đề lấy từ nhãn chunk** (`app/chat/teaching.py`):

- Câu hỏi không khớp từ khóa không còn bị chặn để hỏi lại. Lượt hỏi chuyển sang trạng thái `deferred`.
- Sau khi tìm nguồn, `resolve_topic()` lấy mã vấn đề chiếm từ 60% số đoạn trở lên làm chủ đề:
  - `routing.method = 'sources'`;
  - mã lưu ở `routing.competency_code`.
- Mã đó được ghép với chủ đề trong hồ sơ người học theo thứ tự:
  - trước hết là `topicId` trùng mã (ví dụ `CI-04`);
  - sau đó là chủ đề demo cũ tương ứng: `sang-loc`→`NB-58`, `dich-te`→`NB-55..57`, `tiem-chung`→`CI-04`, `sot-xuat-huyet`→`CI-22`, `ngo-doc`→`CI-06/17/25`, `tang-huyet-ap`→`CI-39`, `dai-thao-duong`→`CI-38`.
- Không có mã nào chiếm đa số thì giảng trung tính.
- Câu khớp từ khóa vẫn giữ mức Bloom khi đa số nguồn mang đúng mã của chủ đề đó. Trước đây phải toàn bộ nguồn khớp, dựa theo tên tài liệu.
- Câu khớp hai chủ đề cùng lúc vẫn được hỏi lại như cũ.
- `moi-truong` không ứng với mã nào nên không bao giờ khớp đoạn có nhãn. Riêng `config/adaptive-teaching.json` được sinh từ demo JS và có test đối chiếu, nên Tùng xóa ở phía demo.

## 2. Các bước Dũng tự chạy (cần mật khẩu reviewer/publisher)

Chạy từ `backend`, với `CONTENT_DATABASE_URL` trỏ DB biên tập như khi gắn nhãn. Ở bước nào cũng không dán mật khẩu vào lệnh; CLI sẽ tự hỏi.

**Bước 1. Xem các phiên bản danh mục** (chỉ đọc):

```sql
select version, left(sha256,8) as payload, mapping->>'version' as mapping
from taxonomy_snapshot order by sha256, version;
```

**Bước 2. Duyệt mapping v2 cho từng payload có nhãn.** Gồm các họ payload 7247, e7ba và 4dfba (4dfba chứa 12 chunk chưa có mapping), thêm b75f nếu còn nhãn dùng nó. Mỗi payload chạy một lần, `--base` là một version bất kỳ thuộc payload đó:

```powershell
.\.venv\Scripts\python.exe -m app.content.cli taxonomy --base <version> --mapping config\mappings\yhdp-qd51-runtime-v2.json
```

**Bước 3. Lấy danh sách chunk đủ điều kiện** (chỉ đọc), lưu vào `..\.local\content\yhdp-rechunk-demo-v4.chunks.txt`:

```sql
select chunk_id from chunk_state
where classification_status='classified' and content_status='approved' order by chunk_id;
```

**Bước 4. Xuất gói v4** (tài khoản publisher):

```powershell
.\.venv\Scripts\python.exe -m app.content.cli export --version yhdp-rechunk-demo-v4 --chunks-file ..\.local\content\yhdp-rechunk-demo-v4.chunks.txt --output ..\.local\content\yhdp-rechunk-demo-v4.json
```

**Bước 5. Nạp vào runtime.** Trước đó phải chạy migration lên `0030`. Sau đó chạy các lệnh như [nap-du-lieu-rechunk-v3.md](nap-du-lieu-rechunk-v3.md), đổi `v3` thành `v4`:

- chạy `publish --verify-only`;
- chạy `publish`;
- chạy `activate` kèm `-e PHASE_RELEASE_GATE_REQUIRED=0`;
- tạo embedding.

## 3. Còn lại

- Gắn nhãn 41 hình đang chờ: AI đề xuất, Dũng xác nhận.
- Đánh giá truy hồi trên v4 (Recall@k, MRR, nDCG), và đo độ đúng chủ đề của `resolve_topic` trên khoảng 50 câu.
- Phía Tùng:
  - xóa `moi-truong` khỏi demo;
  - chuyển `topicId` của DGNL sang mã `CI-nn`/`NB-nn`;
  - lưu `routing.competency_code` vào dữ liệu học tập.
