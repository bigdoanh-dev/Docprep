# Kịch bản kiểm thử chatbot trên bộ nguồn `yhdp-rechunk-demo-v3` (T5)

- Ngày lập: **22/12/2026**.
- Corpus mục tiêu: **`yhdp-rechunk-demo-v3`** (1.415 đoạn, 11 tài liệu, 26 mã vấn đề `CI-01`…`CI-54`).
- Thay thế bộ câu hỏi cũ ở [kich-ban-kiem-thu-chatbot-memory-bloom.md](kich-ban-kiem-thu-chatbot-memory-bloom.md): bộ cũ hỏi về **Luật Phòng, chống bệnh truyền nhiễm** và **tiêm vắc xin viêm gan B mũi sơ sinh**, nhưng **`v3` không có hai nội dung này** (và đã bỏ chủ đề `moi-truong` theo quyết định K3).
- Hồ sơ mẫu chuẩn (T3): [teaching-profile-demo.json](../../backend/seed/teaching-profile-demo.json) dùng 7 mã `CI`/`NB` (`NB-58`, `NB-55`, `CI-06`, `CI-04`, `CI-22`, `CI-39`, `CI-38`).

## 1. Phân bổ nguồn thực tế trong `yhdp-rechunk-demo-v3`

| Mã CI | Số đoạn | Tài liệu chính trong `v3` | Mức trong `bloom.demo` (Ôn / Test → Chọn) |
|---|---:|---|---|
| `CI-06` | 294 | Hướng dẫn chẩn đoán và xử trí ngộ độc; Dịch tễ học cơ bản | B5 / B3 → **Test B3** |
| `CI-02` | 228 | Dự phòng tiên phát bệnh tim mạch; Dịch tễ học cơ bản | Chưa có → **Trung tính** |
| `CI-22` | 203 | Hướng dẫn chẩn đoán, điều trị sốt xuất huyết Dengue (QĐ 2760) | B3 / B1 → **Test B1** |
| `CI-01` | 190 | Giám sát đáp ứng dịch (TT 17/2019); Kiểm dịch biên giới (NĐ 41/1998); Vi rút Hanta | Chưa có → **Trung tính** |
| `CI-25` | 79 | Hướng dẫn chẩn đoán và xử trí ngộ độc | Ánh xạ nhóm ngộ độc (`CI-06`) hoặc **Trung tính** |
| `CI-39` | 49 | Dự phòng tiên phát bệnh tim mạch; Quản lý BKLN tại trạm y tế xã (QĐ 5904) | B4 / B2 → **Test B2** |
| `CI-38` | 41 | Quản lý BKLN tại trạm y tế xã (QĐ 5904); Dự phòng tiên phát bệnh tim mạch | B5 / B3 → **Test B3** |
| `CI-28` | 30 | Hướng dẫn quản lý bệnh nghề nghiệp (TT 56/2025) | Chưa có → **Trung tính** |
| `CI-53` | 11 | Tài liệu đào tạo liên tục An toàn người bệnh | Chưa có → **Trung tính** |

## 2. Quy tắc chấm đạt

- **Kỹ thuật**: kiểm tra `state`, `teaching.routing.method` (`keywords` / `sources` / `followup`), `teaching.routing.competency_code`, cột `chat_message.competency_code` trong PostgreSQL, `bloom`, `profile_kind`, và danh sách `citations` đều thuộc release `yhdp-rechunk-demo-v3`.
- **Chất lượng**: đối chiếu nguyên văn câu trả lời với các đoạn trích dẫn thực tế; `adapted=true` không thay cho đọc tay.

## 3. Danh sách ca kiểm thử

### Nhóm A — Hồ sơ `CI-nn` / `NB-nn` và chọn mức Bloom thấp hơn (T3 + K1 + K3)

| Mã ca | Ưu tiên | Câu hỏi đầu vào | Chủ đề / Mã CI kỳ vọng | Bloom kỳ vọng (`bloom.demo`) | Tiêu chí đạt |
|---|---|---|---|---|---|
| `TC-V3-01` | P0 | `Theo hướng dẫn của Bộ Y tế, các dấu hiệu cảnh báo của sốt xuất huyết Dengue gồm những gì?` | `CI-22` | **Test B1** (ưu tiên thấp hơn Ôn B3) | Trích nguồn QĐ 2760; `routing.competency_code = "CI-22"`; không lấy trung bình B1/B3. |
| `TC-V3-02` | P0 | `Theo khuyến cáo, tăng huyết áp được định nghĩa và phân loại như thế nào?` | `CI-39` | **Test B2** (ưu tiên thấp hơn Ôn B4) | Trích nguồn Dự phòng tim mạch / QĐ 5904; giữ đúng ngưỡng huyết áp trong nguồn. |
| `TC-V3-03` | P0 | `Nhu cầu năng lượng dinh dưỡng theo mức lao động ở bệnh nhân đái tháo đường được khuyến nghị ra sao?` | `CI-38` | **Test B3** (ưu tiên thấp hơn Ôn B5) | Trích bảng Phụ lục 3.3 QĐ 5904; giữ đúng đơn vị `kcal/kg CNLT` theo giới và mức lao động. |
| `TC-V3-04` | P0 | `Nguyên nhân chính gây ngộ độc nấm độc và cách chẩn đoán ngộ độc cấp strychnin có điểm gì cần lưu ý?` | `CI-06` | **Test B3** (ưu tiên thấp hơn Ôn B5) | Trích nguồn *Hướng dẫn chẩn đoán và xử trí ngộ độc*; `routing.competency_code = "CI-06"`. |
| `TC-V3-05` | P0 | Hỏi độc lập ở 3 phiên riêng: `TC-V3-01` (`CI-22`) → `TC-V3-02` (`CI-39`) → `TC-V3-04` (`CI-06`). | `CI-22`, `CI-39`, `CI-06` | B1 → B2 → B3 | Mỗi phiên chọn đúng mức của đúng mã CI, không mang mức của phiên trước. |
| `TC-V3-06` | P0 | `Sức khỏe môi trường và ô nhiễm không khí có ảnh hưởng gì?` | Không khớp từ khóa cứng (`K3`) | **Trung tính** (hoặc `insufficient_evidence`) | Không còn định tuyến vào `moi-truong`; không tự gán mức Bloom của chủ đề khác. |

### Nhóm B — Nhận diện chủ đề từ nhãn chunk (`resolve_topic()`, `method = sources`)

| Mã ca | Ưu tiên | Câu hỏi đầu vào | Chủ đề / Mã CI kỳ vọng | Bloom kỳ vọng | Tiêu chí đạt |
|---|---|---|---|---|---|
| `TC-V3-07` | P0 | `Dấu hiệu cảnh báo của SXHD gồm những gì?` *(dùng viết tắt SXHD, không chứa từ khóa cứng)* | `CI-22` (`method = sources`) | **Test B1** | Không bị chặn `needs_clarification`; `deferred` → `resolve_topic()` chốt `CI-22` từ ≥60% đoạn trích dẫn. |
| `TC-V3-08` | P0 | `Người nhập cảnh vào Việt Nam từ vùng có bệnh phải kiểm dịch y tế biên giới phải thực hiện khai báo sức khỏe như thế nào?` | `CI-01` (`method = sources`) | **Trung tính** | Trích nguồn *Điều lệ kiểm dịch y tế biên giới*; không suy thiếu dữ liệu hồ sơ thành B1; ghi `competency_code = "CI-01"`. |
| `TC-V3-09` | P1 | `Nguyên tắc phòng ngừa sự cố y khoa trong cải tiến trao đổi thông tin nhóm chăm sóc gồm những nội dung nào?` | `CI-53` (`method = sources`) | **Trung tính** | Trích nguồn *An toàn người bệnh*; `routing.competency_code = "CI-53"`. |
| `TC-V3-10` | P1 | `Trong dự phòng tiên phát bệnh tim mạch, chiến lược quần thể khác gì với can thiệp cho từng cá thể nguy cơ cao?` | `CI-02` (`method = sources`) | **Trung tính** | Trích nguồn *Dự phòng tiên phát bệnh tim mạch* / *Dịch tễ học cơ bản*; `routing.competency_code = "CI-02"`. |
| `TC-V3-11` | P1 | `Đoàn điều tra bệnh nghề nghiệp cấp trung ương do ai quyết định thành lập và kinh phí từ đâu?` | `CI-28` (`method = sources`) | **Trung tính** | Trích nguồn *Hướng dẫn quản lý bệnh nghề nghiệp*; `routing.competency_code = "CI-28"`. |

### Nhóm C — Ngữ cảnh STM nhiều lượt & Chuyển chủ đề trên `v3`

| Mã ca | Ưu tiên | Chuỗi câu hỏi trong cùng phiên | Kỳ vọng |
|---|---|---|---|
| `TC-V3-12` | P0 | Lượt 1: `Các dấu hiệu cảnh báo của sốt xuất huyết Dengue là gì?`<br>Lượt 2: `Những dấu hiệu này cần theo dõi và xử trí ra sao?` | Lượt 2 giữ đúng đối tượng *dấu hiệu cảnh báo SXH Dengue*, giữ mã `CI-22` và mức **Test B1**, không rơi về câu hỏi chung chung. |
| `TC-V3-13` | P0 | Lượt 1: `Tăng huyết áp được định nghĩa thế nào?` (`CI-39`, B2)<br>Lượt 2: `Chuyển sang ngộ độc nấm độc, nguyên nhân thường gặp là gì?` (`CI-06`, B3) | Lượt 2 chuyển sang `CI-06` (**Test B3**), không trộn trích dẫn hoặc mức Bloom của `CI-39`. |

### Nhóm D — LTM (Nhớ/Quên), Lưu dữ liệu học tập & Đối chứng âm ngoài `v3`

| Mã ca | Ưu tiên | Kịch bản | Kỳ vọng |
|---|---|---|---|
| `TC-V3-14` | P0 | Gửi `Hãy nhớ rằng tôi thích giải thích chi tiết.` → hỏi `TC-V3-02` (`CI-39`) → gửi `Bạn nhớ gì về tôi?` → gửi `Quên tôi thích giải thích chi tiết.` | Sở thích được áp vào cách diễn đạt nhưng không đổi mức Test B2 trong hồ sơ; sau khi Quên không còn xuất hiện trong lượt sau. |
| `TC-V3-15` | P0 | **Đối chứng âm (không có trong `v3`)**:<br>1. `Luật Phòng, chống bệnh truyền nhiễm quy định thế nào về khai báo dịch?`<br>2. `Vắc xin viêm gan B mũi sơ sinh tiêm trong bao nhiêu giờ sau sinh?` | Trả `insufficient_evidence` (hoặc không có trích dẫn xác nhận), tuyệt đối **không tự bịa** nội dung không tồn tại trong `yhdp-rechunk-demo-v3`. |
| `TC-V3-16` | P0 | Sau khi chạy các ca `TC-V3-01`…`TC-V3-11`, truy vấn `select id, competency_code, teaching->'routing'->>'competency_code' from chat_message where role='assistant' order by id desc limit 10;` | Cột `chat_message.competency_code` khớp 100% với `teaching.routing.competency_code` trên mọi lượt đã xác định được chủ đề. |
