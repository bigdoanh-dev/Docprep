# Hướng dẫn sử dụng và bàn giao chatbot Docprep — Bloom, Memory, Colab T4, Google Drive

Ngày cập nhật: **16/12/2026**, múi giờ Asia/Saigon.

Tài liệu dành cho người dùng và AI tiếp nhận công việc trong workspace Windows `F:\dl`. Có thể gửi nguyên file này cho AI khác để cung cấp bối cảnh. Các đường dẫn, tài khoản Google và quyền truy cập vẫn thuộc môi trường của người dùng; chỉ có tài liệu không đồng nghĩa AI đã truy cập được máy hoặc Drive.

## 1. Đọc trước khi tiếp tục

- Dự án đang làm nằm tại **`F:\dl\Docprep-alpha-v1-backend-2`**, nhánh **`feat/alpha-v1-backend-2`**. Có nhiều thay đổi local chưa commit. Không đổi checkout sang thư mục `Docprep` khác chỉ vì tên gần giống.
- Frontend, API, database, Redis chạy trên máy Windows qua Docker Desktop. **Chỉ Ollama và model chạy trên Colab T4.**
- Người dùng đã yêu cầu dừng phiên T4 ngày 15/12. Kiểm tra ngày 16/12: CLI báo **không còn phiên Colab hoạt động**. Không tự tạo GPU runtime khi người dùng chỉ yêu cầu đọc hoặc viết tài liệu.
- Kiểm tra ngày 16/12: Docker CLI không kết nối được `dockerDesktopLinuxEngine`; chưa thấy cổng `5190`, `18880`, `11435` lắng nghe. Cần mở Docker Desktop và kiểm tra lại khi khởi chạy; chưa có căn cứ kết luận dữ liệu hoặc volume đã mất.
- Hai model đã sao lưu lên Google Drive, archive đã được đọc lại và kiểm tra checksum. **Chưa hoàn tất thử khôi phục toàn bộ model thật trên một phiên Colab mới.**
- **Notebook khôi phục đang có lỗi đối chiếu digest**, mô tả tại mục 6. Không hướng dẫn người dùng chạy toàn bộ notebook rồi khẳng định chắc chắn sẽ thành công. Có thể dùng luồng CLI tại mục 7 để tránh đoạn assert sai đó.
- Không push, reset repo, xóa volume, đổi nguồn dữ liệu hoặc tự chấp thuận điều khoản thay người dùng nếu chưa có yêu cầu tương ứng.

## 2. Mục tiêu tính năng chatbot

Chatbot dùng tài liệu RAG để trả lời và điều chỉnh cách giảng theo hồ sơ năng lực của tài khoản. Mỗi chủ đề có hai hồ sơ độc lập:

1. **Ôn tập**: `learningProfile`.
2. **Test/thi thử**: `mockExamProfile`.

Chính sách đang sử dụng là **ưu tiên hồ sơ thấp hơn của đúng chủ đề** khi có dữ liệu phù hợp. Không lấy trung bình hai mức Bloom. Không dùng một mức của chủ đề này để đại diện cho mọi chủ đề khác. Thiếu dữ liệu hoặc hồ sơ không còn đủ căn cứ phải xử lý theo chính sách hiện có; không suy thành người học ở B1.

Bloom điều chỉnh cách diễn giải, không cho phép cắt bớt yêu cầu hoặc tự thêm kiến thức. Không tự sửa kết quả Test/Ôn tập dựa trên vài câu chat.

| Mức | Trọng tâm cách giảng |
|---|---|
| B1 — Nhớ | Giải nghĩa thuật ngữ, tách từng ý, hỗ trợ hiểu dữ kiện. |
| B2 — Hiểu | Diễn giải ý nghĩa, lý do và điểm phân biệt. |
| B3 — Vận dụng | Cách làm, điều kiện áp dụng và diễn giải kết quả khi câu hỏi yêu cầu. |
| B4 — Phân tích | Đối chiếu cùng tiêu chí, phân tách thành phần và quan hệ. |
| B5 — Đánh giá | Tiêu chí, bằng chứng và kết luận có điều kiện khi nhiệm vụ cần đánh giá. |

Luồng rút gọn:

```text
Giao diện → Caddy → Chat worker
  → Khôi phục ngữ cảnh hội thoại / ContextPack
  → Router giải tham chiếu và lập kế hoạch câu hỏi
  → Nhận diện chủ đề bằng từ khóa, thuật ngữ
  → Chọn chính sách từ hồ sơ đúng chủ đề
  → Tìm, xếp hạng tài liệu và kiểm tra câu trả lời nền
  → Diễn đạt theo Bloom và kiểm tra lại
  → Hiển thị kết quả; lưu hội thoại theo cơ chế Memory hiện có
```

Nếu phần giảng Bloom không đạt kiểm tra, hệ thống có thể hiển thị **bản nền đã kiểm tra** và báo chưa áp dụng được cách giảng. `adapted=false` không được tính là thử nghiệm giảng đúng Bloom đã thành công.

Nhận diện chủ đề để chọn hồ sơ hiện dùng **từ khóa**, không dùng embedding để phân loại hồ sơ. Tuy nhiên, luồng **RAG của repo gốc vẫn cần embedding `bge-m3`** để tìm tài liệu. Không bỏ model embedding chỉ vì phần chọn chủ đề dùng từ khóa.

## 3. Các vị trí cần biết

| Thành phần | Vị trí |
|---|---|
| Repo đang làm | `F:\dl\Docprep-alpha-v1-backend-2` |
| Công cụ Colab ngoài repo | `F:\dl\colab-tools` |
| Docker Compose | `deploy/compose.phase1.yml` trong repo |
| Cấu hình stack local | `.env.phase1` trong repo; chứa cả thông tin riêng, không gửi nguyên file |
| Cấu hình model | `backend/.env`; không gửi nguyên file |
| Cấu hình SSH | `$env:USERPROFILE\.ssh\config`, host `colab-gpu` |
| Khóa SSH chuyên dụng | `$env:USERPROFILE\.ssh\colab_gpu`; không chia sẻ nội dung khóa |
| Model trên ổ Colab | `/content/docprep-ollama/models` |
| Log Ollama trên Colab | `/content/docprep-ollama/server.log` |
| Giao diện Vite | `http://127.0.0.1:5190` |
| Caddy/API và bản giao diện build | `http://127.0.0.1:18880` |
| Ollama trên Colab | `http://127.0.0.1:11434`, chỉ bind loopback của Colab |
| Cổng chuyển tiếp trên Windows | `http://127.0.0.1:11435` |
| Địa chỉ model mà Docker gọi | `http://host.docker.internal:11435` |

Tài khoản tổng hợp có hồ sơ Bloom: **`bloom.demo`**. Mật khẩu và hướng dẫn tài khoản nằm trong tài liệu local của dự án; không chép thông tin đăng nhập vào tài liệu bàn giao gửi ra ngoài. Nếu giao diện yêu cầu đồng ý điều khoản hiện hành, người dùng tự thực hiện.

## 4. Cấu hình đã kiểm tra trên máy

Các giá trị dưới đây được đọc chọn lọc ngày 16/12, không bao gồm mật khẩu hoặc token.

`backend/.env`:

```dotenv
YHDP_OLLAMA_URL=http://host.docker.internal:11435
YHDP_LLM_MODEL=qwen3.5:9b-q4_K_M
YHDP_EMBED_MODEL=bge-m3
YHDP_LLM_NUM_CTX=16384
YHDP_OLLAMA_TIMEOUT_SECONDS=300
```

`.env.phase1`:

```dotenv
APP_ENV=dev
PHASE_MODEL_PROVIDER=ollama
PHASE_HTTP_PORT=18880
PHASE_TURN_SECONDS=360
PHASE_CONTEXT_ENABLED=1
PHASE_ROUTER_ENABLED=1
PHASE_ROUTER_RESOLVER_ENABLED=1
PHASE_ALLOW_UNVERIFIED_CORPUS=1
```

`api-1`, `api-2` là dịch vụ nghiệp vụ. Hai dịch vụ xử lý model là `chat-1`, `chat-2`. Không cần bật provider model cho dịch vụ nghiệp vụ.

Chỉ mục RAG đã dùng `bge-m3`, corpus `demo-2026-10-09`, release `202d9728-8dbd-5c63-9420-959930acaf88`, gồm **31 passage từ 3 tài liệu mẫu**. Đã loại 54 passage tổng hợp khỏi snapshot này. Đây là nguồn demo `local_dev`, chưa phải corpus được duyệt chuyên môn. Sau khi mở lại phải kiểm tra trạng thái DB thực tế; không seed hoặc lập lại index mặc định.

## 5. Bản sao model trên Google Drive

[Mở thư mục bản sao lưu](https://drive.google.com/drive/folders/1XZi_-UL86JNTa4odBdZMcXLi_eetafRK).

```text
My Drive/
└── Docprep/
    ├── ollama_drive.py
    ├── Docprep-Colab-Drive.ipynb
    └── ollama-backups/
        ├── models-ed87ff0abe8bbf23ed41.tar
        ├── backup-ed87ff0abe8bbf23ed41.json
        └── latest.json
```

- Archive khoảng **7,7 GB**, kích thước đã ghi nhận **7.708.518.400 byte**.
- Gồm manifest và các blob mà hai model tham chiếu. Không gồm khóa SSH, token Google, lịch sử chat hoặc file `.env`.
- Công cụ chỉ công bố `latest.json` sau khi kiểm tra checksum toàn archive trên Drive.
- SHA256 đầy đủ của archive phải đọc từ `latest.json`; không dùng tiền tố trong tên file thay cho checksum đầy đủ.
- Bản sao chỉ lưu model. Ollama vẫn cần được cài trong VM Colab mới nếu chưa có.
- Chạy model từ ổ `/content` sau khi khôi phục, không trỏ `OLLAMA_MODELS` trực tiếp vào Drive.

[Notebook đã lưu trên Drive](https://colab.research.google.com/drive/1ZjazH_-xsDb8dM7X9Mwes5nPCW7G2KKP). **Đọc lỗi ở mục 6 trước khi sử dụng.**

### Công cụ local liên quan

Trong `F:\dl\colab-tools`:

| File | Chức năng / lưu ý |
|---|---|
| `ollama_drive.py` | Tạo archive, kiểm tra checksum và khôi phục model. |
| `start-drive-backup.py` | Khởi chạy một tác vụ backup hữu hạn trên runtime đã có. |
| `setup-ollama-colab.py` | Nếu thấy backup Drive thì khôi phục trước; cài Ollama, chạy server, chỉ pull tag khi chưa có model. |
| `attach-existing.py` | Gắn runtime đã tồn tại vào tên session local, cập nhật khối SSH quản lý; không cấp phát VM mới. |
| `colab-cli.cmd` | Wrapper chạy CLI bằng Python module trên Windows. |
| `create-drive-notebook.py` | Sinh notebook local; vẫn chứa đoạn assert sai được mô tả bên dưới. |
| `Docprep-Colab-Drive.ipynb` | Bản notebook local tương ứng với bản đã lưu Drive. |
| `start-drive-restore-check.py` | Định thử khôi phục vào thư mục riêng; chưa hoàn tất chạy với model thật và cũng cần sửa so sánh digest. |

## 6. Lỗi phải biết: checksum manifest khác digest API Ollama

`ollama_drive.py:model_files()` tính SHA256 của **byte file manifest** và lưu vào `latest.json["models"]`. Giá trị đó dùng để kiểm tra file sau giải nén, không phải bằng chứng rằng nó bằng `digest` từ `/api/tags`.

Các giá trị đã quan sát trước khi dừng T4:

| Model | SHA256 file manifest trong backup | Digest từ API Ollama |
|---|---|---|
| `qwen3.5:9b-q4_K_M` | `7dd7bb310c1f18ad132c7fd72e73d4f6cff2e916c596a818701d2a1269037c7f` | `56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90` |
| `bge-m3` | `7d6f58682469e9b05a020f9e52cd9ba1abd6c99c4016dae95ade7d94b7420083` | `7907646426070047a77226ac3e684fbbe8410524f7b4a74d02837e43f2146bab` |

Notebook hiện lấy `latest.json["models"]` rồi assert bằng `actual[tag]["digest"]` từ API. Điều này có thể báo **“Sai hoặc thiếu model” dù các file đã khôi phục đúng**. `start-drive-restore-check.py` có cùng vấn đề ở bước kiểm API.

Hướng xử lý khi được yêu cầu sửa:

1. Giữ kiểm tra checksum archive, từng file, blob và manifest trong công cụ restore.
2. Không thay các hash file trong `latest.json["models"]` bằng digest API; làm vậy sẽ phá kiểm tra nội bộ của restore.
3. Tách digest API thành trường riêng nếu muốn lưu, ví dụ `api_model_digests`. Hoặc kiểm tra tên tag qua API rồi đối chiếu digest API với giá trị API đã ghi nhận, độc lập với kiểm tra file.
4. Sửa nguồn sinh notebook và nguồn kiểm thử; cập nhật cả bản local lẫn bản Drive khi có runtime/quyền truy cập.
5. Sau đó chạy thử khôi phục thật. Hiện chưa được báo là bước này đã đạt.

Không cần sửa hoặc tải lại archive chỉ vì hai loại digest khác nhau. Chưa xác định nguyên nhân chi tiết khiến hai giá trị khác nhau; không tự giả định thuật toán chuẩn hóa của Ollama.

## 7. Mở lại chatbot bằng model từ Drive

Đây là luồng cho workspace đã có cấu hình, quyền Google và dữ liệu local. Chỉ thực hiện khi người dùng yêu cầu khởi chạy lại.

### Bước 1 — Mở một runtime T4 và gắn Drive

Người dùng chọn T4 trong Colab rồi kết nối. Trong notebook nối với runtime đó, chạy:

```python
from google.colab import drive
drive.mount('/content/drive')
```

Người dùng chọn đúng tài khoản Google và cấp quyền trên giao diện Google. Không yêu cầu gửi mã xác thực hoặc token vào chat. Chờ `Mounted at /content/drive`.

Kiểm tra backup trong ô Python:

```python
from pathlib import Path
import json

saved = Path('/content/drive/MyDrive/Docprep')
backup = json.loads((saved / 'ollama-backups/latest.json').read_text())
assert (saved / 'ollama-backups' / backup['archive']).is_file()
print(backup['archive'], backup['size'])
```

### Bước 2 — Gắn đúng runtime mới vào CLI Windows

Trong PowerShell trên máy Windows:

```powershell
$colabPython = Join-Path $env:APPDATA 'uv\tools\google-colab-cli\Scripts\python.exe'
colab-cli sessions
```

Chọn endpoint T4 đang tồn tại từ kết quả. Không dùng endpoint của phiên ngày 15/12 đã dừng. Đặt tên local chưa bị runtime khác chiếm, ví dụ:

```powershell
$colabSession = 'docprep-t4-20261216'
& $colabPython F:\dl\colab-tools\attach-existing.py --name $colabSession --endpoint 'DIEN_ENDPOINT_T4_HIEN_TAI'
```

Nếu tên đã gắn với endpoint khác, dùng tên mới theo hướng dẫn của script. Không chỉnh token trong file state bằng tay. Nếu `colab-cli` không có trên PATH, dùng `& $colabPython -m colab_cli.cli ...`.

CLI cài bằng uv, phiên bản đã dùng `0.8.1`. Launcher `colab.exe` từng bị Windows chặn; wrapper `colab-cli` hoặc Python module chạy được. Python nền hoạt động đã dùng `F:\tqhdl\.tools\cpython312\python.exe` bản 3.12.10. Không đổi sang Python có SQLite bị Windows chặn và không tắt cơ chế bảo vệ Windows để chạy launcher.

### Bước 3 — Khôi phục và bật Ollama

Luồng CLI sau dùng script đã chuẩn bị, tránh đoạn assert digest sai trong notebook:

```powershell
colab-cli exec -s $colabSession -f F:\dl\colab-tools\setup-ollama-colab.py
```

Script chạy bootstrap nền; lệnh trả về không có nghĩa model đã sẵn sàng. Theo dõi:

```powershell
@'
from pathlib import Path
p = Path('/content/docprep-ollama')
print((p / 'status.txt').read_text())
print((p / 'bootstrap.log').read_text(errors='replace')[-1800:])
'@ | colab-cli exec -s $colabSession
```

Khi Drive có `latest.json`, script khôi phục về `/content/docprep-ollama/models` trước khi khởi động server. Nó chỉ gọi `ollama pull` nếu tag chưa tồn tại. Nếu restore thành công nhưng vẫn thấy tải lại toàn bộ trọng số từ registry, dừng để kiểm tra mount, model path và manifest; không mặc định tải lại là cần thiết.

Muốn chạy riêng bước restore trong notebook:

```python
import subprocess, sys
subprocess.run([
    sys.executable,
    '/content/drive/MyDrive/Docprep/ollama_drive.py',
    'restore',
], check=True)
```

Restore riêng không cài hoặc khởi động Ollama. Bootstrap cấu hình server bằng:

```text
OLLAMA_HOST=127.0.0.1:11434
OLLAMA_MODELS=/content/docprep-ollama/models
OLLAMA_NO_CLOUD=1
OLLAMA_CONTEXT_LENGTH=16384
```

Trong terminal Colab, kiểm tra `ollama list`, `ollama ps`, `nvidia-smi`. Dùng đúng context 16384 khi nạp thử Qwen. Lần đầu trước đây mất gần 100 giây để nạp model và còn thời gian khởi tạo GPU; nên nạp thử trước khi đưa lượt hỏi thật vào router có thời hạn ngắn hơn. Chỉ thấy file model hoặc `/api/version` hoạt động chưa đủ để kết luận sinh câu trả lời đã hoạt động.

Sau khi server sẵn sàng, có thể chạy ô Python sau trong notebook Colab để nạp thử cả hai model trước khi mở chatbot:

```python
import json, urllib.request

def post_model(path, body):
    request = urllib.request.Request(
        'http://127.0.0.1:11434' + path,
        data=json.dumps(body).encode(),
        headers={'Content-Type': 'application/json'},
    )
    with urllib.request.urlopen(request, timeout=600) as response:
        return json.load(response)

answer = post_model('/api/chat', {
    'model': 'qwen3.5:9b-q4_K_M', 'stream': False, 'think': False,
    'messages': [{'role': 'user', 'content': 'Reply with OK.'}],
    'options': {'num_ctx': 16384, 'num_predict': 8}, 'keep_alive': '30m',
})
embedding = post_model('/api/embed', {
    'model': 'bge-m3', 'input': ['Docprep'], 'keep_alive': '30m',
})
print(answer['message']['content'])
print('Embedding dimensions:', len(embedding['embeddings'][0]))
```

Kỳ vọng: có nội dung trả lời và embedding 1024 chiều. Tiếp tục kiểm tra GPU bằng `ollama ps`/`nvidia-smi`; lời trả `OK` chỉ kiểm đường gọi model, không xác nhận chất lượng RAG hoặc Bloom.

### Bước 4 — Kết nối VS Code và chuyển tiếp cổng

`attach-existing.py` cập nhật khối `# BEGIN DOCPREP COLAB` trong SSH config, dùng session đã chọn. Proxy phải có tên session và `--colab-internal-mode cmd` để chỉ dùng phiên có sẵn.

Không chạy lại `setup-local.py` một cách máy móc trên máy đã cấu hình: bản đó có thể thay ProxyCommand thành dạng không gắn session. Kiểm tra cấu hình trước nếu cần dùng lại script.

```powershell
code --new-window --remote ssh-remote+colab-gpu /content
```

Trong VS Code **SSH: colab-gpu**, nhấn Ctrl+Shift+P → **Forward a Port** → nhập `11434`. Đổi Local Address Port sang `11435` nếu cần.

Kiểm tra trên Windows:

```powershell
Invoke-RestMethod http://127.0.0.1:11435/api/version
(Invoke-RestMethod http://127.0.0.1:11435/api/tags).models | Select-Object name,digest
```

Nếu `ssh colab-gpu ...` báo HTTP 429 khi VS Code đang kết nối, không dùng `--force` để chiếm phiên. Dùng terminal VS Code hoặc `colab-cli exec` cho thao tác bổ sung.

### Bước 5 — Mở stack local và giao diện

Mở Docker Desktop, đợi Linux engine sẵn sàng, rồi:

```powershell
Set-Location F:\dl\Docprep-alpha-v1-backend-2
docker version --format '{{.Server.Version}}'
docker compose --env-file .env.phase1 -f deploy/compose.phase1.yml up -d --wait db redis api-1 api-2 chat-1 chat-2 caddy
```

Với dữ liệu/cấu hình đã có, không cần chạy seed chỉ để mở lại ứng dụng. Kiểm tra model từ bên trong Docker:

```powershell
docker compose --env-file .env.phase1 -f deploy/compose.phase1.yml exec -T chat-1 python -m app.phase_cli check-models
```

Nếu đổi `backend/.env`, tạo lại hai dịch vụ Chat để nhận biến môi trường:

```powershell
docker compose --env-file .env.phase1 -f deploy/compose.phase1.yml up -d --no-deps --wait chat-1 chat-2
```

Mở Vite với proxy backend đúng cấu hình:

```powershell
npm.cmd run dev:full -- -SkipSetup
```

Truy cập `http://127.0.0.1:5190/dang-nhap`. Giữ terminal Vite, VS Code SSH, chuyển tiếp cổng và runtime Colab hoạt động khi dùng chatbot.

Nếu digest **API** của `bge-m3` vẫn là digest đã lập index thì không cần lập lại chỉ mục. Nếu khác, kiểm tra model thực tế và index; không gán SHA256 file manifest vào trường revision của index để bỏ qua kiểm tra.

## 8. Kiểm thử sử dụng

### Kiểm tra RAG và ngữ cảnh trong cùng phiên chat

Gửi lần lượt:

1. `Vắc xin viêm gan B mũi sơ sinh tiêm khi nào?`
2. `Mũi này tiêm khi nào?`

Kỳ vọng: câu hai giữ đúng đối tượng từ câu một; có nguồn hợp lệ. Các lượt đã chạy trước đây dùng `tc-p02`, nhận chủ đề Tiêm chủng, chọn hồ sơ Test B2 thấp hơn. Trên T4, hai lượt đã đo khoảng 83 và 60 giây. Đây là kết quả lịch sử, không phải cam kết thời gian cho mỗi lượt mới.

### Kiểm tra cách giảng

```text
Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả “bỏ sót người bệnh” và “dương tính giả”.
```

Đối chiếu tài khoản có mức khác nhau của chủ đề Sàng lọc. Chỉ thay cách giảng, giữ kiến thức và bằng chứng nhất quán. Kiểm tra cả nội dung thực tế và metadata; không chỉ nhìn tiêu đề Bloom.

### Kiểm tra Memory

Khi người dùng đã bật cá nhân hóa, có thể thử:

```text
Hãy nhớ rằng tôi thích giải thích chi tiết.
Bạn nhớ gì về tôi?
Quên tôi thích giải thích chi tiết.
```

Sở thích giảng không được tự thay mức Bloom đo được. Tài khoản thật tự chấp thuận quyền sử dụng và cá nhân hóa trên giao diện.

## 9. Những hạn chế và lỗi đang biết

| Vấn đề | Trạng thái / hành động tiếp theo |
|---|---|
| Notebook so sánh nhầm hai loại digest | Chưa sửa; xem mục 6. Backup đã kiểm checksum, nhưng khôi phục thật chưa hoàn tất kiểm chứng. |
| Chất lượng giảng B2 | Hai lượt T4 trước đây có `adapted=false`, do số `24` gắn với mã trích đoạn không chứa số đó; đã trả bản nền. Chưa được kết luận giảng B2 đạt. |
| Model kiểm nghĩa có thể chấp nhận nhầm | Một replay trước đây có lời khẳng định mạnh hơn nguồn nhưng qua bộ kiểm model. Vẫn cần đánh giá nội dung bằng người. |
| Chủ đề tổng quát chưa có ánh xạ từ khóa | Câu `Giải thích Bệnh truyền nhiễm có nguy cơ gây dịch dựa trên nguồn trong thư viện.` hiện hỏi chọn chủ đề, chưa trả nội dung chuyên môn. Không tự đồng nhất cả nhóm bệnh với Sốt xuất huyết. |
| Lỗi `route_invalid` ở câu trên | Đã sửa tách cụm yêu cầu nguồn khỏi tên chủ đề; bổ sung chỉ dẫn router và tắt phạt lặp cho JSON router. Lượt API sau sửa kết thúc `completed`, trạng thái `needs_clarification`, không phải `answered`. |
| Khởi động model lần đầu | Có thể vượt thời hạn router nếu gửi lượt hỏi trước khi nạp model. Phân biệt cold start với tốc độ khi model đã nạp. |
| Colab/SSH ngắt | Backend local có thể vẫn chạy nhưng không gọi được model qua cổng 11435. Không tự bật Ollama local để thay thế mà không xác định cấu hình mong muốn. |

Sau bản sửa router, đã chạy đạt **125 kiểm thử liên quan**: 77 kiểm thử router/Ollama và 48 kiểm thử Memory/semantic planner. Các kiểm thử này không chứng minh model luôn hiểu mọi câu hỏi hoặc cách giảng đã đúng năng lực.

## 10. Mã nguồn để AI tiếp nhận đọc

Các đường dẫn dưới đây tương đối với repo đang làm:

| File | Trách nhiệm chính |
|---|---|
| `backend/app/chat/worker.py` | Điều phối lượt, giới hạn thời gian, gọi model, xử lý trạng thái. |
| `backend/app/chat/context_pack.py` | Xây ngữ cảnh có giới hạn cho router. |
| `backend/app/chat/dialogue_memory.py` | Khôi phục/trạng thái hội thoại, chủ đề và đối tượng. |
| `backend/app/chat/router.py` | Gọi planner và kiểm kế hoạch. |
| `backend/app/chat/route_plan.py` | Schema, kiểm tham chiếu, ý định, điều kiện và truy vấn. |
| `backend/app/chat/reference_resolver.py` | Tách đối tượng và tham chiếu cấu trúc. |
| `backend/app/prompts/router_v2.txt` | Chỉ dẫn router đang sử dụng theo cấu hình hiện có. |
| `backend/app/chat/teaching.py` | Từ khóa chủ đề, chọn hồ sơ/chính sách giảng. |
| `backend/config/adaptive-teaching.json` | Quy tắc Bloom và từ khóa; bản `imported-profile-teaching-v5`. |
| `backend/app/chat/teaching_render.py` | Sinh và kiểm cấu trúc, bằng chứng, số liệu của cách giảng. |
| `backend/app/chat/memory_teaching.py` | Chuyển sở thích Memory được phép thành chỉ dẫn trình bày. |
| `backend/app/chat/pipeline.py` | Luồng trả lời, chọn chủ đề, bản nền và fallback. |
| `backend/app/ollama_gateway.py` | Giao thức Ollama, schema đầu ra, metadata và lỗi transport. |
| `backend/seed/teaching-profile-demo.json` | Hồ sơ mẫu; không đại diện cho tài khoản thật. |

Tài liệu bổ sung:

- [Khung giảng Bloom](khung-giang-day-chatbot-bloom.md).
- [Kịch bản kiểm thử Memory và Bloom](kich-ban-kiem-thu-chatbot-memory-bloom.md).
- [Hướng dẫn chạy local](../../README-RUN-LOCAL.md). File này có cả phần lịch sử; một số đoạn đầu mô tả nhánh/đường dẫn cũ. Ưu tiên kiểm tra repo, env và trạng thái thực tế.

`demo/adaptive-chat` là demo độc lập. Sửa demo không tự cập nhật chatbot gốc trong backend. Người dùng đã yêu cầu giữ các giới hạn do tài nguyên máy ở demo và gỡ những giới hạn tự bổ sung đó khỏi chatbot gốc; không tự đưa lại các mức giới hạn chỉ để vừa RTX 3050.

## 11. Dừng phiên và sao lưu lần sau

Chỉ dừng khi người dùng yêu cầu và đã xác nhận không còn việc ghi backup cần hoàn tất:

```powershell
colab-cli stop -s $colabSession
colab-cli sessions
```

Không dùng `stop --all` khi chưa xác định các phiên khác có thuộc công việc này hay không. Dừng runtime có thể làm mất dữ liệu `/content`; Drive là nơi giữ bản sao model.

Muốn tạo bản backup mới khi đã gắn Drive và có đủ hai model, chạy trong notebook Colab:

```python
import subprocess, sys
subprocess.run([
    sys.executable,
    '/content/drive/MyDrive/Docprep/ollama_drive.py',
    'backup',
], check=True)
```

Chờ `backup_complete` và xác nhận `latest.json` đã trỏ tới archive hoàn chỉnh trước khi dừng. Không xóa bản cũ hoặc volume model local để tiết kiệm chỗ khi chưa có yêu cầu.

## 12. Đoạn bàn giao có thể gửi kèm cho AI khác

```text
Hãy đọc toàn bộ file Markdown này trước khi tiếp tục.

Tôi làm chatbot Docprep trong F:\dl\Docprep-alpha-v1-backend-2,
branch feat/alpha-v1-backend-2. Có thay đổi local chưa commit.
Chatbot dùng hồ sơ Test và Ôn tập theo chủ đề, ưu tiên hồ sơ thấp hơn,
nhận diện chủ đề bằng từ khóa và đã tích hợp Memory.

Model qwen3.5:9b-q4_K_M + bge-m3 chạy trên Colab T4;
ứng dụng và DB chạy local. Model đã backup lên Google Drive.
Phiên T4 trước đã dừng theo yêu cầu của tôi.

Lưu ý lỗi còn tồn tại: notebook khôi phục đang so sánh hash file manifest
với digest API Ollama, hai loại hash khác nhau. Chưa kiểm chứng xong
khôi phục model thật trên phiên mới. Giảng B2 cũng chưa được xác nhận đạt.

Chỉ thực hiện yêu cầu mới của tôi. Trước khi sửa, kiểm tra trạng thái thực tế,
giữ thay đổi local và dữ liệu. Không tự tạo GPU runtime, push code,
xóa volume, sửa hồ sơ năng lực hoặc chấp thuận quyền sử dụng thay tôi.
Không đưa mật khẩu, token, khóa SSH hoặc nguyên file env vào phản hồi.
```
