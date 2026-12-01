# DGNL — Python / FastAPI

Module đánh giá năng lực theo quy tắc cố định, gồm bộ tính Python, API FastAPI, CLI và 14 bộ mock JSON. Không giao diện, database hoặc LLM. Không cần Node.js. Module chạy độc lập; backend nghiệp vụ hiện tại không bị thay đổi.

## 1. Cài đặt và chạy API

Từ **gốc repo**, dùng Python 3.13:

```powershell
python -m venv .venv-dgnl
.\.venv-dgnl\Scripts\Activate.ps1
python -m pip install -r dgnl/requirements-dev.txt
python -m uvicorn dgnl.api:app --host 127.0.0.1 --port 8010
```

Mở Swagger: **http://127.0.0.1:8010/docs**. Chỉ cần chạy module này, không cần frontend, Redis, PostgreSQL hoặc các dịch vụ AI. API dùng dữ liệu snapshot trong request, chưa lưu hồ sơ vào database.

| Endpoint | Chức năng |
|---|---|
| `GET /health` | Kiểm tra app và phiên bản chính sách |
| `GET /v1/dgnl/policy` | Đọc các ngưỡng cố định |
| `GET /v1/dgnl/scenarios` | Danh mục 14 mock và tình huống |
| `GET /v1/dgnl/scenarios/{filename}` | Đọc JSON của một mock trong danh mục |
| `POST /v1/dgnl/assess` | Nhận snapshot và tính hai hồ sơ |

Gửi bộ mock mặc định bằng PowerShell:

```powershell
$assessment = Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8010/v1/dgnl/assess `
  -ContentType 'application/json; charset=utf-8' `
  -InFile dgnl/mock/hai-ho-so-bloom-ro-rang.json
$assessment.profiles | ConvertTo-Json -Depth 100
```

API trả `422` khi sai schema/liên kết nghiệp vụ, `415` khi body không phải JSON, `413` khi vượt 2 MiB. Input có `policy` hoặc kết quả tự khai như `score`, `correct`, `estimatedBloomLevel` trên phản hồi sẽ bị từ chối. Đây là API thử thuật toán với dữ liệu mô phỏng; cần xác thực và adapter xác minh dữ liệu từ hệ thống trước khi tích hợp dữ liệu người học thật.

## 2. Hai hồ sơ đầu ra

- `profiles.learningProfile`: Quiz nghiệp vụ và Ôn tập.
- `profiles.mockExamProfile`: Test/Thi thử, có thêm báo cáo toàn bài gần nhất.

Mỗi hồ sơ có `topics[]`. Mỗi chủ đề có `metrics`, `bloomEvidence`, `bloomEstimate`, `structuredEvidence`, `baseline`. Một bài Test gồm nhiều chủ đề được tách theo chủ đề của từng câu; điểm toàn bài không được cộng thêm vào Bloom.

Trong `bloomEstimate`, `estimatedBloomLevel` là mức tổng kết, `displayLabel` là tên đọc được, `levels` chứa N/M/K/R và các điều kiện kiểm tra, `nextTarget` là mức tiếp theo cần củng cố. Không trộn Ôn/Test thành một mức.

Kết quả mock mặc định:

| Chủ đề | Ôn tập | Test |
|---|---|---|
| Sàng lọc | B4 · Phân tích | B2 · Hiểu |
| Dịch tễ học | B3 · Vận dụng | B1 · Nhớ |
| Sức khỏe môi trường | B5 · Đánh giá | B3 · Vận dụng |

Ngoài `profiles`, response còn có `evidence` giải thích từng bản trả lời được chọn/loại, `diagnostics` đếm từng bước, `activityReports` báo cáo bài và `comparisons` đối chiếu cùng chủ đề.

Đầu ra tính từ câu trả lời; thay đáp án sẽ thay kết quả. Thiếu dữ liệu hoặc không có mức đáp ứng thì mức là `null` kèm lý do, không tự gán B1. Nhãn Bloom của câu và kết quả demo chưa được kiểm định; đầu ra giữ `experimental_not_validated`.

## 3. Chính sách cố định

Tất cả ngưỡng nằm ở [policy.py](policy.py), dùng dataclass bất biến. Không đọc cấu hình từ JSON, biến môi trường hoặc tham số CLI.

| Chỉ số | Giá trị |
|---|---:|
| Cửa sổ mỗi chủ đề/hồ sơ, trước khi chia mức | 40 mẫu tự làm mới |
| Tối thiểu ở chính mức được xét | 5 câu độc lập |
| Số lượt tại chính mức đó | 2 |
| Tỷ lệ đúng tại chính mức đó | ≥ 80% |
| Đủ số liệu mô tả toàn chủ đề | 5 mẫu / 2 lượt |
| Dung sai tỷ trọng độ khó và Bloom khi đối chiếu | 0,2 |
| Chênh lệch gợi ý đối chiếu | 15 điểm phần trăm |
| Báo cáo Test gần nhất | 10 |

Giới hạn input: 5.000 phản hồi, 2.500 câu, 1.000 hoạt động; HTTP/CLI giới hạn 2 MiB. Câu lặp, có gợi ý, thiếu nhật ký hoặc nguồn Chat/Quiz chatbot không thành bằng chứng tự làm mới. Điểm chấm AI không được nhận. Thay chính sách cần sửa mã, đổi phiên bản và kiểm thử lại.

## 4. CLI và hàm Python

```powershell
python -m dgnl
python -m dgnl --input dgnl/mock/on-tot-thi-thap.json
python -m dgnl --input dgnl/mock/hai-ho-so-bloom-ro-rang.json --output dgnl/output/profiles.json --audit dgnl/output/audit.json
python -m dgnl.examples.use_module
```

Mặc định CLI đọc mock có Bloom rõ ràng, ghi `dgnl/output/profiles.json` và `dgnl/output/audit.json`. Các đường dẫn chỉ định tính theo thư mục chạy; ba file phải khác nhau. Kết quả sinh ra được bỏ qua bởi Git.

Gọi trực tiếp trong Python:

```python
import json
from pathlib import Path
from dgnl import InputError, assess_profiles

payload = json.loads(Path("dgnl/mock/hai-ho-so-bloom-ro-rang.json").read_text(encoding="utf-8"))
try:
    result = assess_profiles(payload)
    print(result["profiles"]["learningProfile"]["topics"][0]["bloomEstimate"]["displayLabel"])
except InputError as error:
    print(error.issues)
```

Hàm đồng bộ, không sửa input, không đọc/ghi file, không gọi mạng hoặc subprocess. Router tái sử dụng ở `dgnl.router.router`; khi gắn vào app khác cần thêm giới hạn body và exception handler như [api.py](api.py). Chưa tự gắn router vào app nghiệp vụ để tránh kéo theo các dependency DB/AI.

## 5. Cấu trúc

```text
dgnl/
  __init__.py           Hàm assess_profiles công khai
  __main__.py           CLI đọc/ghi JSON
  api.py                Ứng dụng FastAPI độc lập, giới hạn body và lỗi
  router.py             Endpoint đánh giá, policy và mock
  schemas.py            Hợp đồng JSON bằng Pydantic
  validation.py         Kiểm tham chiếu, phiên bản, người học, thời điểm
  engine.py             Chống trùng, nguồn, chấm, chọn mẫu và hai hồ sơ
  bloom.py              N/M/K/R, xét mức B1–B5
  structured.py         Chấm lý do/bước giải có phiên bản
  policy.py             Chỉ số cố định
  mock/                 14 mock JSON và danh mục
  docs/algorithm.md     Luồng và công thức chi tiết
  tests/                Kiểm thử engine, API, CLI và đối chiếu bản cũ
  scripts/verify_mock.py
```

## 6. Kiểm thử

```powershell
python -m pytest dgnl/tests -q
python -m dgnl.scripts.verify_mock
```

Kiểm thử riêng, không cần DB hoặc chạy toàn bộ backend. Bao gồm ngưỡng biên, câu lặp, hỗ trợ, nguồn AI/chatbot, revision/cutoff, tách chủ đề, bài thi tổng hợp, phần lý do/bước giải, API và CLI. `tests/fixtures/node-reference.json` lưu kết quả tính tham chiếu của cả 14 mock từ commit Node `1dd8c8f` để đối chiếu sau khi chuyển sang Python; không cần Node khi chạy kiểm thử.

CI [DGNL FastAPI](https://github.com/bigdoanh-dev/Docprep/actions/workflows/dgnl.yml) chạy riêng trên Python 3.13. Trên máy hiện tại, Application Control chặn Python; kết quả thực thi được kiểm tra bằng workflow trên GitHub.

Chi tiết dữ liệu định tính/định lượng, công thức và giới hạn: [docs/algorithm.md](docs/algorithm.md).
