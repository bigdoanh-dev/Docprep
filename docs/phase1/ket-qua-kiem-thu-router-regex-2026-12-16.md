# Kiểm tra Router và regex — 16/12/2026

**Cập nhật bản sửa:** mục 9 ghi thay đổi cho yêu cầu 1–2: câu có dẫn nhập/chuyển chủ đề, bảo toàn điều kiện/phân biệt giảng lại với định dạng. Mục 10 ghi bản sửa yêu cầu 3 về tham chiếu STM và mô tả mũi sơ sinh. Mục 1–8 giữ kết quả trước bản sửa để đối chiếu; không đọc trạng thái lịch sử “chưa sửa” ở đó như trạng thái mới nhất.

**Kết quả: 134 ca kiểm thử hiện có đều qua; 64 ca thử biên bổ sung có 49 ca đạt và 15 ca lệch kỳ vọng.** Các ca lệch tập trung vào bốn nhóm dưới đây; không phải 15 lỗi độc lập.

**Bổ sung sau khi đối chiếu hai lỗi Colab:** bốn ca tái hiện riêng ở mục 8 cho thấy hai câu nguyên văn vẫn bị từ chối, hai câu rút gọn qua. Đây là nhóm lỗi bổ sung chưa nằm trong 64 ca thử biên đầu tiên, cần ưu tiên sửa trước các nhóm ở mục 2–5.

Kiểm tra trên checkout `Docprep-alpha-v1-backend-2`, branch `feat/alpha-v1-backend-2`, với PostgreSQL/Redis của môi trường kiểm thử và model giả lập. Đường Router được kiểm là Router v2 với resolver bật, không phải bộ semantic planner tùy chọn. Không bật Ollama/Colab, không sửa hồ sơ hay dữ liệu tài khoản thật và không thay đổi mã Router trong lần kiểm tra này.

## 1. Phạm vi và bằng chứng

| Tập kiểm thử | Kết quả | Nội dung |
|---|---|---|
| `test_router.py`, `test_dialogue_context.py`, `test_memory_teaching_merge.py`, `test_memory_teaching_preferences.py` | 88 qua | Hợp đồng RoutePlan, tham chiếu được phép, Memory, sửa kế hoạch có giới hạn, ghép Bloom và sở thích |
| `test_pregate.py` và ba nhóm test từ khóa/chủ đề trong `test_adaptive_teaching.py` | 46 qua | Tiền kiểm câu hỏi cá nhân, từ khóa có/không dấu, chủ đề mơ hồ, ánh xạ hồ sơ |
| [check-router-regex.py](../../scripts/check-router-regex.py) | 49 đạt / 15 lệch trên 64 ca | Thử thêm điều kiện bị bỏ, yêu cầu pha trộn định dạng/giải thích, đại từ “này”, Unicode và thứ tự |

Artifacts local:

- `.local/logs/router-regex-baseline-20261216.xml`
- `.local/logs/router-regex-keywords-20261216.xml`
- `.local/logs/router-regex-audit-20261216.json`

Các ca dùng kế hoạch Router giả lập cố ý sai để đo khả năng chặn của backend. Chúng chứng minh backend chấp nhận hoặc từ chối kế hoạch nào; chưa đo xác suất model Colab thực sự tạo kế hoạch sai đó, chất lượng câu trả lời hoặc thời gian suy luận trên GPU.

## 2. P1 — Chưa giữ mọi loại điều kiện của câu hỏi

Ví dụ câu hỏi:

> Giải thích Dengue đối với phụ nữ mang thai.

Kế hoạch giả lập làm rơi điều kiện, chỉ giữ `resolved_question="Giải thích Dengue."` và tìm `Dengue kiến thức`. **Router vẫn chấp nhận kế hoạch.** Hành vi tương tự được tái hiện với:

- `khi mang thai`
- `ngoại trừ thể nặng`
- `trong trường hợp mang thai`

Hai đối chứng `nếu có thai` và `trong điều kiện mang thai` bị chặn đúng khi điều kiện bị bỏ. Cả sáu dạng đều chạy được khi kế hoạch và truy vấn giữ nguyên điều kiện.

Nguyên nhân: [clauses()](../../backend/app/chat/conversation_request.py) tách được nhiều loại điều kiện, nhưng kiểm tra cuối trong [validate()](../../backend/app/chat/route_plan.py) chỉ bắt `nếu`, `trong điều kiện`, `không áp dụng`, `chống chỉ định`. Hai nơi chưa dùng chung tập ràng buộc.

Tác động có thể xảy ra: tìm tài liệu và trả lời cho phạm vi rộng hơn phạm vi người học hỏi. Đây là lỗi bảo toàn ý định, không phải bằng chứng model đã đưa lời khuyên y khoa sai trong lần kiểm tra này.

Hướng sửa: trích các điều kiện ngoài phần trích dẫn một lần, giữ nguyên span gốc, rồi dùng chung cho trích đối tượng, kiểm câu hỏi đã phân giải và truy vấn. Không tự coi điều kiện nằm trong tên tài liệu được đặt trong dấu ngoặc kép là điều kiện cần áp dụng.

## 3. P1 — Yêu cầu giải thích có thể bị coi là chỉ đổi định dạng

Ví dụ:

> Định dạng lại câu trả lời và giải thích lý do.

`format_only()` trả `True`. Với một lượt nguồn hợp lệ trong ContextPack, kế hoạch `intent=reformat`, `retrieval_required=false`, không query/aspect mới vẫn được Router chấp nhận. Trong [Worker](../../backend/app/chat/worker.py), đường `fast_verified_format` chỉ thêm gạch đầu dòng vào câu trả lời cũ; nó không tạo phần giải thích lý do. Đây là suy luận từ kế hoạch đã được chấp nhận và mã Worker, chưa phải một lượt AI thật được gửi qua giao diện.

Regex cũng trả `True` cho:

- `Trình bày lại câu trả lời và phân tích ý nghĩa.`
- `Trình bày lại câu trả lời cho dễ hiểu hơn.`

Với đúng hai câu sau, kế hoạch thử còn bị bộ kiểm trích đối tượng từ chối vì lý do khác. Vì vậy kết quả hiện chỉ xác nhận regex phân loại sai hai câu này; không khẳng định cả hai đã đi qua Worker bằng đường nhanh.

Đối chứng: yêu cầu đổi thành gạch đầu dòng thuần túy được nhận đúng; câu có `bổ sung chẩn đoán` bị chặn đúng.

Nguyên nhân: regex cấm một số từ như `bổ sung`, `thêm`, `so sánh`, `giải thích thêm`; chưa loại hết yêu cầu cần giải nghĩa hoặc phân tích. Đường trả lời nhanh kết thúc trước bước ghép chính sách giảng.

Hướng sửa: dùng danh sách cho phép hẹp cho thao tác định dạng thuần túy; yêu cầu có giải nghĩa, phân tích hoặc phản hồi chưa hiểu phải đi qua luồng giảng. Không gán mọi trường hợp có chữ “trình bày lại” thành thao tác giữ nguyên nội dung.

## 4. P2 — Thiếu đại từ “này” khi quyết định hỏi lại

`dependent()` trả `False` với:

- `Bệnh này có biến chứng gì?`
- `Mũi này tiêm khi nào?`
- `Hai chỉ số này khác nhau thế nào?`

Khi model giả lập trả JSON sai ở cả hai lần thử, hai câu đầu kết thúc với `terminal=None`, lỗi `route_invalid`, thay vì `needs_clarification`. Đối chứng `Bệnh đó có biến chứng gì?` hỏi lại đúng.

Nguyên nhân: [dependent()](../../backend/app/chat/route_plan.py) có `nó`, `đó`, `ấy`, nhưng thiếu `này`. Không đồng nghĩa chatbot luôn không hiểu “bệnh này”: model vẫn có thể phân giải đúng nếu lịch sử rõ và kế hoạch hợp lệ. Lỗi đã tái hiện nằm ở đường xử lý đầu ra Router không hợp lệ.

Hướng sửa: bổ sung nhận diện tham chiếu trong cấu trúc câu phù hợp, kết hợp tên thực thể rõ ràng và lịch sử được phép; không thay bằng quy tắc cứ có chữ `này` là kéo lịch sử vào. Khi chưa xác định được đối tượng thì hỏi lại, không đoán bệnh.

## 5. P2 — Chuẩn hóa đầu vào chưa đồng nhất giữa các lớp

`named("Giai thich Dengue")` trả `[]`. Chuỗi `Giải thích Dengue.` ở Unicode NFD cũng trả `[]`, trong khi NFC có dấu trả `["Dengue"]`.

Đối chứng: nhận diện chủ đề bằng từ khóa vẫn xử lý được `do nhay` và `Độ nhạy` ở NFD. Đây là hạn chế riêng của bộ trích đối tượng dùng regex, không phải mọi câu không dấu đều thất bại ở Router hoặc chatbot.

Hướng sửa: chuẩn hóa NFC trước khi chạy regex. Nếu hỗ trợ cú pháp không dấu, so khớp trên bản chuẩn hóa nhưng giữ tên và span của văn bản gốc; không bỏ dấu trực tiếp trên đối tượng đưa vào truy vấn.

## 6. Những phần đã qua kiểm tra

- Từ khóa cho tám nhóm chủ đề: dịch tễ, sàng lọc, tiêm chủng, sốt xuất huyết, ngộ độc, tăng huyết áp, đái tháo đường, môi trường.
- Không ép gán chủ đề cho `SpO2`, `Test là gì?`, câu chung chung hoặc câu có nhiều chủ đề.
- Nhận thứ tự bằng chữ/số, không lấy “bệnh thứ hai” nằm trong tên đặt trong ngoặc kép làm tham chiếu.
- Tách cụm “dựa trên nguồn trong thư viện” khỏi tên đối tượng trong những mẫu đã kiểm.
- Không nuốt câu hỏi kiến thức theo sau lời chào.
- Tham chiếu ngoài ContextPack, thiếu quyền, nguồn cũ hoặc sai module bị chặn trong các ca hiện có.
- Yêu cầu `don_gian`/`ngan_gon` qua Router vẫn giữ Bloom đo được và đổi chính sách trình bày đúng trong các ca hiện có.

## 7. Chạy lại

Từ thư mục gốc checkout, chạy trong PowerShell:

```powershell
$repoRoot = (Get-Location).Path.Replace('\', '/')
docker compose --env-file .env.phase1 -f deploy/compose.phase1.yml run --rm --no-deps -e PYTHONPATH=/srv/backend -v "${repoRoot}/.local/tokenizers:/srv/.local/tokenizers:ro" -v "${repoRoot}/scripts:/srv/scripts:ro" test python /srv/scripts/check-router-regex.py
```

Script dùng helper của backend test suite, cần các tokenizer đã được chuẩn bị cho môi trường kiểm thử. Nó không gọi model thật và không sửa database. Exit code `1` có nghĩa ít nhất một ca chưa đạt kỳ vọng; JSON ghi rõ `expected`, `actual`, nhóm và câu hỏi. Các ca này chưa được sửa trong lần kiểm tra này.

Ưu tiên sửa: bảo toàn điều kiện → phân biệt giảng lại với định dạng → hỏi lại với tham chiếu chưa rõ → chuẩn hóa Unicode và cú pháp không dấu.

## 8. P0 — Tái hiện câu hỏi rõ chủ đề vẫn bị `route_invalid`

Bổ sung sau khi người dùng yêu cầu đối chiếu đúng hai câu trong báo cáo Colab. Bộ test có sẵn và 64 ca thử biên ở trên chưa bao phủ đúng hai cách mở đầu này.

| Câu hỏi | Chủ đề từ khóa | `named()` trích ra | Kết quả kế hoạch giả lập |
|---|---|---|---|
| Theo giáo trình, sốt xuất huyết là gì? | `sot-xuat-huyet` | `Theo giáo trình, sốt xuất huyết` | `route_entity_missing` → hai lần bị từ chối → `route_invalid` |
| Chuyển sang tăng huyết áp. Theo tài liệu, tăng huyết áp là gì? | `tang-huyet-ap` | `Chuyển sang tăng huyết áp. Theo tài liệu, tăng huyết áp` | `route_entity_missing` → hai lần bị từ chối → `route_invalid` |
| Sốt xuất huyết là gì? | `sot-xuat-huyet` | `Sốt xuất huyết` | Chấp nhận ngay lần đầu |
| Tăng huyết áp là gì? | `tang-huyet-ap` | `Tăng huyết áp` | Chấp nhận ngay lần đầu |

Kế hoạch thử giữ nguyên câu hỏi, đặt thực thể lần lượt là `sốt xuất huyết`/`tăng huyết áp`, có aspect và query đúng thực thể. Cả bốn ca dùng model giả lập và ContextPack rỗng để cô lập bộ trích đối tượng. Kết quả JSON: `.local/logs/router-clear-topic-probe-20261216.json`.

Nguyên nhân tái hiện được: [named()](../../backend/app/chat/reference_resolver.py) bắt rộng phần đứng trước “là gì”, lấy luôn phần dẫn nhập làm tên đối tượng. Sau đó [validate()](../../backend/app/chat/route_plan.py) yêu cầu đối tượng trích sai này có trong `resolved_entities`. Kế hoạch nêu đúng tên bệnh bị từ chối. Kiểm chủ đề từ khóa không lỗi trong bốn ca này.

**Trạng thái tại lần tái hiện ban đầu: chưa sửa; xem cập nhật mục 9.** Trace của đợt Colab cũ chỉ lưu `calls=2`, `invalid_outputs=2`, không lưu lý do validator từng lần hoặc output Router thô. Vì thế chưa thể chứng minh đây chính là nguyên nhân duy nhất của hai output Qwen lịch sử; kết quả mới xác nhận mã hiện tại có đường lỗi tái hiện được với đúng hai câu nguyên văn.

Hướng sửa ưu tiên: tách phần dẫn nhập/chuyển chủ đề khỏi phần xác định đối tượng, giữ nguyên câu hỏi và điều kiện để truy xuất/kiểm tra; bổ sung hai câu nguyên văn và các biến thể vào test hồi quy. Bổ sung mã chẩn đoán validator an toàn theo từng lần thử. Không tắt validation hoặc tự nới quyền/tham chiếu để vượt lỗi. Sau khi sửa bằng fixture, cần kiểm thử lại hai câu với Qwen thật trên Colab. Thiếu tài liệu lâm sàng vẫn là hạn chế riêng của bước lấy nguồn, không được dùng để giải thích `route_invalid`.

## 9. Bản sửa theo yêu cầu 1–2

### 9.1. Đối tượng trong câu có phần dẫn nhập/chuyển chủ đề

- `request_surface()` bỏ phần dẫn nhập chung như `Theo giáo trình,`, `Theo tài liệu,`, `Dựa trên tài liệu trong thư viện:` chỉ trên bản dùng để phân tích. Không sửa câu hỏi gốc, không bỏ tên tài liệu được đặt trong dấu ngoặc kép hoặc tiêu đề cụ thể.
- `named()` tách lệnh chuyển chủ đề khỏi câu hỏi tiếp theo. Với `Chuyển sang tăng huyết áp. Theo tài liệu, tăng huyết áp là gì?`, tên đối tượng là `tăng huyết áp`. Nếu phần chuyển và câu hỏi sau nêu hai đối tượng khác nhau, giữ cả hai để kiểm tra/làm rõ; không âm thầm bỏ một bên.
- Hai câu nguyên văn ở mục 8 có test Worker/queue riêng, xác nhận đi qua Router tới luồng lấy nguồn. Model trả `insufficient` trong test này để không giả định corpus có tài liệu lâm sàng; test không khẳng định đã trả lời được kiến thức về hai bệnh.

### 9.2. Điều kiện và nhiệm vụ giảng không bị làm rơi

- Bộ tách clause được dùng chung để giữ `khi`, `nếu`, `đối với`, `ngoại trừ`, `trong trường hợp`, `trong điều kiện`, `không áp dụng` ngoài tiêu đề trích dẫn. Validator yêu cầu phần điều kiện, kể cả nhiều điều kiện/phủ định nối tiếp, còn trong câu đã phân giải và ít nhất một query.
- Giữ kiểm tra `chống chỉ định` đã có trước; không để nó làm mất đối tượng trong câu như `Giải thích chống chỉ định của BCG.`.
- Phân biệt câu hỏi thời điểm `tiêm khi nào?` với qualifier. Không bắt query phải giữ nguyên chữ “khi nào”; nếu phía sau có điều kiện thực sự như `nếu trẻ chưa được tiêm` thì vẫn phải giữ điều kiện đó.
- `format_only()` chuyển sang danh sách mẫu toàn câu được phép: thao tác định dạng lại câu trả lời/nội dung, có thể yêu cầu gạch đầu dòng. Các mẫu không nằm trong danh sách không được dùng đường trả lời nhanh chỉ đổi định dạng.
- `Định dạng lại câu trả lời và giải thích lý do.`, `Trình bày lại câu trả lời và phân tích ý nghĩa.` và yêu cầu trình bày dễ hiểu/đơn giản hơn phải đi qua luồng giảng/truy xuất/kiểm chứng phù hợp. Không được bỏ phần yêu cầu giảng trong `resolved_question` rồi coi chỉ đổi định dạng là hoàn tất.
- Lưu `validation_failures` gồm các mã kiểm tra theo lần thử trong trace. Không ghi output thô của model hay nội dung riêng tư vào danh sách mã này. Vẫn giữ giới hạn sửa một lần và mọi kiểm tra quyền/tham chiếu.

Mã nguồn: [conversation_request.py](../../backend/app/chat/conversation_request.py), [reference_resolver.py](../../backend/app/chat/reference_resolver.py), [route_plan.py](../../backend/app/chat/route_plan.py), [router.py](../../backend/app/chat/router.py).

### 9.3. Bằng chứng sau bản sửa và phần còn lại

- Test hồi quy mới: [test_router_request_integrity.py](../../backend/tests_phase1/test_router_request_integrity.py). Có đối chứng cho tên trong dấu ngoặc kép, chỉ định, câu hỏi thời điểm, nhiều qualifier, chỉ đổi định dạng, yêu cầu giảng lại và nguồn chẩn đoán validator.
- Audit bổ sung hai câu nguyên văn và hai phép kiểm Router: **62/68 ca đạt**. Những nhóm thuộc hai mục sửa đều qua; sáu ca còn lệch gồm câu không dấu `Giai thich Dengue` và nhóm tham chiếu “này”/fallback. Các ca đó thuộc phần chưa được yêu cầu sửa trong lượt này.
- Artifact audit mới: `.local/logs/router-regex-after-fix-20261216.json`. Artifact trước bản sửa không bị ghi đè. Script hiện ghi mặc định vào `router-regex-audit-latest.json`, hoặc nhận `--output` để lưu từng lần.
- **Bộ hồi quy cuối: 251/251 ca qua**, không lỗi hoặc bỏ qua. Bao gồm 71 ca trong file hồi quy mới cùng các ca Router, STM/LTM, quyền Memory, ghép Bloom, semantic planner và pending completion. Artifact: `.local/logs/router-intent-fix-regression-final-20261216.xml`. Đây là kiểm thử với gateway giả lập và PostgreSQL/Redis thử nghiệm, không phải 251 lượt hỏi đáp trên Colab.

Chưa chạy lại Qwen/Colab thật. AI vẫn được giữ tắt. Độ đúng của câu trả lời chuyên môn, chất lượng giảng thực tế và tính đầy đủ của corpus vẫn phải chấm ở đợt hỏi đáp thật riêng.

## 10. Bản sửa yêu cầu 3 — tham chiếu STM và giữ chi tiết đối tượng

### Hành vi

- Nhận diện các cấu trúc `bệnh này`, `mũi này`, `mũi tiêm này`, `chỉ số này`, `hai chỉ số này`; dùng cùng cách xử lý với `đó`/`ấy`. Chỉ có chữ `này` hoặc cụm từ nằm trong tiêu đề có dấu ngoặc kép không tự tạo tham chiếu.
- Bộ giải tham chiếu đọc câu hỏi gốc mới nhất trong ContextPack được phép. Một đối tượng rõ thì nối tiếp; hai đối tượng cho một yêu cầu số ít thì hỏi lại. `Hai chỉ số này` chỉ nối khi lượt gốc nêu rõ hai đối tượng, không tự lấy hai chủ đề bất kỳ trong lịch sử.
- Chuỗi câu tham chiếu/giải thích thêm có thể nối về lượt nêu tên gốc nếu các lượt liên tiếp đều hiện diện. Không lấy một chủ đề cũ chỉ vì còn trong `active_topic`; lượt bị ẩn, cắt ngắn, thay thế hoặc thiếu nguồn không đủ căn cứ. Lời chào hay câu không phân giải được làm ngắt chuỗi này.
- Bổ sung tách chủ ngữ cho câu `Vắc xin viêm gan B mũi sơ sinh tiêm khi nào?`: đối tượng nguyên văn là `Vắc xin viêm gan B mũi sơ sinh`. Câu `Mũi này tiêm khi nào?` phải giữ cả mô tả mũi trong thực thể, câu đã phân giải và query, kể cả query dự phòng. Chỉ có tên vắc xin mà chưa chỉ rõ mũi nào thì hỏi lại.
- Nếu lượt gốc có điều kiện như `đối với trẻ dưới 5 tuổi`, câu nối tiếp phải giữ điều kiện trong câu đã phân giải và truy vấn. Điều kiện mới khác điều kiện cũ cần làm rõ; không âm thầm thay thế nhóm đang xét. Chuỗi tham chiếu trung gian có điều kiện chưa phân giải cũng được hỏi lại thay vì bỏ điều kiện đó.
- Thiếu hoặc mơ hồ đối tượng thì trả `needs_clarification` trước khi gọi model, không tạo truy vấn chung chung. Model không được chọn một thực thể trong lịch sử mơ hồ chỉ bằng tên/ID hợp lệ.
- Với đối tượng đủ căn cứ, Router v2 nhận `resolver_hint` chứa tên đầy đủ và điều kiện. Validator độc lập chặn việc bỏ mô tả; vẫn cho một lượt sửa output sai. Semantic planner tùy chọn dùng cùng bộ giải tham chiếu và ghép điều kiện trước khi tạo truy vấn.
- STM chỉ chỉ ra người học đang nhắc tới đối tượng nào. Kiến thức trong câu trả lời vẫn cần nguồn được phép; không dùng hội thoại làm bằng chứng y khoa. Không sửa mức Bloom, hồ sơ hay cơ chế LTM.

### Bằng chứng kiểm thử

- [test_stm_demonstratives.py](../../backend/tests_phase1/test_stm_demonstratives.py): **46 ca qua** ở lượt cuối, gồm Router v2, compact/deterministic, kiểm tra validator độc lập, query dự phòng, phạm vi điều kiện, quyền/alias, lịch sử không đầy đủ, câu có hai đối tượng trong cùng một cụm và hai ca Worker với PostgreSQL/Redis thử nghiệm.
- Ca Worker thứ nhất xác nhận câu không có đối tượng được hoàn tất bằng yêu cầu làm rõ và không gọi AI. Ca thứ hai đọc lượt vắc xin đã commit, giữ đúng `mũi sơ sinh` qua Router và query; model giả lập trả `insufficient` nên đây không phải bằng chứng về đáp án chuyên môn.
- Audit cũ chạy lại: **67/68 ca đạt**. Nhóm tham chiếu `này` và fallback đã qua. Ca còn lại là cú pháp không dấu `Giai thich Dengue` trong bộ trích tên; không thuộc yêu cầu 3. Artifact: `.local/logs/router-regex-stm-after-fix-20261216.json`.
- **Lượt xác nhận cuối: 50/50 ca qua**, gồm 46 ca STM và bốn ca [ghép Memory/Bloom](../../backend/tests_phase1/test_memory_teaching_merge.py). Các ca ghép xác nhận vẫn chọn hồ sơ thấp hơn, áp dụng sở thích LTM và tôn trọng yêu cầu đơn giản/ngắn gọn trong khi giữ đối tượng đầy đủ. Artifact: `.local/logs/stm-reference-and-bloom-final-20261216.xml`.
- Lượt hồi quy rộng trước đó có **288/291 ca qua**; ba ca còn lại dùng output Router giả lập bỏ `mũi sơ sinh` và bị guard mới chặn. Đã cập nhật fixture giữ đối tượng đầy đủ, thêm kiểm tra đối tượng trong ca ghép Bloom và chạy lại toàn bộ file bị ảnh hưởng trong lượt 50/50 trên. Artifact rộng `.local/logs/stm-reference-regression-20261216.xml` giữ nguyên kết quả ban đầu, không coi nó là một lượt 291/291.
- Artifact lượt STM riêng ban đầu: `.local/logs/stm-demonstratives-20261216.xml` (40 ca trước khi thêm sáu biến thể mơ hồ). Kịch bản hỏi đáp thực tế tương ứng: [STM-01, STM-02 và các ca tham chiếu](kich-ban-kiem-thu-stm-ltm.md).

Mã nguồn: [reference_resolver.py](../../backend/app/chat/reference_resolver.py), [route_plan.py](../../backend/app/chat/route_plan.py), [router.py](../../backend/app/chat/router.py), [semantic_planner.py](../../backend/app/chat/semantic_planner.py), [router_v2.txt](../../backend/app/prompts/router_v2.txt).

Đây vẫn là giải tham chiếu theo cấu trúc thận trọng, chưa phải hiểu mọi cách nói tiếng Việt. Không phân loại tên bệnh từ triệu chứng hay suy mũi tiêm từ tên vắc xin. Chưa kiểm lại với Qwen/Colab thật; AI được giữ tắt.
