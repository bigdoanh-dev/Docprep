# Module DGNL — logic và mock JSON

Module Node.js ES Modules, tách từ demo DGNL 3.4, cập nhật **02/12/2026**. Gồm thuật toán xác định, 14 bộ mock, hàm nhận JSON và CLI xuất hai hồ sơ. Không có HTML/CSS, HTTP server hoặc thư viện ngoài; không gọi LLM hay database.

Đặt tại `dgnl/` trong repo DocPrep. Backend hiện tại của repo là Python; module này giữ Node.js như demo gốc, **chưa được nối vào FastAPI/Elo/FSRS hay dữ liệu thật**. Không có migration hoặc thay đổi quy trình chấm đang vận hành. Đây là module tính toán độc lập để thử và đối chiếu thuật toán.

## 1. Chạy từ gốc repo

Cần Node.js 20 trở lên; repo frontend hiện tại đã yêu cầu phiên bản Node mới hơn mức này. Không cần chạy npm install trong module.

```powershell
node dgnl/cli.mjs
```

Lệnh mặc định đọc `dgnl/mock/hai-ho-so-bloom-ro-rang.json`, tạo:

- `dgnl/output/profiles.json`: hai hồ sơ theo chủ đề, mỗi hồ sơ có mức Bloom B1–B5 khi đủ căn cứ.
- `dgnl/output/audit.json`: hai hồ sơ, chính sách cố định, bằng chứng, các phép tính và lý do.

CLI cũng in ra tên chủ đề và mức Bloom của cả hai hồ sơ. `output/` là kết quả sinh ra, được bỏ qua bởi Git.

| Chủ đề | Ôn tập | Test |
|---|---|---|
| Sàng lọc | B4 · Phân tích | B2 · Hiểu |
| Dịch tễ học | B3 · Vận dụng | B1 · Nhớ |
| Sức khỏe môi trường | B5 · Đánh giá | B3 · Vận dụng |

Đây là kết quả tính từ mock, không phải giá trị ghi cứng vào đầu ra. Ngưỡng cố định; thay câu trả lời sẽ thay kết quả tương ứng.

## 2. Chỉ số đã cố định

Tất cả nằm tại [src/policy.mjs](src/policy.mjs):

| Chỉ số | Giá trị | Ý nghĩa |
|---|---:|---|
| Cửa sổ bằng chứng | 40 | Tối đa 40 đơn vị mới tự làm cho một chủ đề/hồ sơ, trước khi chia Bloom |
| Mẫu mỗi mức | 5 | Tối thiểu năm mẫu ở chính mức được xét |
| Lượt mỗi mức | 2 | Tối thiểu hai runId khác nhau ở chính mức đó |
| Tỷ lệ đúng mỗi mức | 80% | Đủ N/K rồi mới xét tỷ lệ, lấy mức cao nhất đáp ứng |
| Đủ số liệu mô tả | 5 mẫu / 2 lượt | Kiểm số liệu toàn chủ đề; khác kiểm riêng mỗi mức |
| Dung sai cơ cấu Ôn/Test | 0,2 | Chênh tỷ trọng tối đa ở từng nhóm độ khó và từng mức Bloom |
| Chênh lệch để gợi ý đối chiếu | 0,15 | Tương ứng 15 điểm phần trăm, chỉ sau khi kiểm khả năng so sánh |
| Báo cáo Test gần nhất | 10 | Giới hạn báo cáo toàn bài trong hồ sơ Test |

Giới hạn kỹ thuật cố định: 5.000 phản hồi, 2.500 câu, 1.000 hoạt động. CLI giới hạn file đầu vào 2 MiB. Không nhận tham số thay ngưỡng qua JSON, CLI hoặc biến môi trường. Input có `policy` sẽ bị từ chối dù giá trị giống mặc định. Muốn thay chính sách phải sửa mã, cập nhật phiên bản chính sách và kiểm thử.

## 3. Đánh giá một bộ JSON khác

```powershell
node dgnl/cli.mjs --input dgnl/mock/on-tot-thi-thap.json
node dgnl/cli.mjs --input dgnl/mock/hai-ho-so-bloom-ro-rang.json --output dgnl/output/profiles.json --audit dgnl/output/audit.json
```

Đường dẫn input/output chỉ định qua CLI được hiểu theo thư mục đang chạy. Khi bỏ cờ, đường dẫn mặc định luôn theo thư mục module. Input/output/audit phải khác nhau.

Các mock được chuyển từ bản 3.4 và đã bỏ `policy`. Module chỉ nhận `schemaVersion: "3.0"`, không mang theo engine/adapter cũ 1.0. Danh sách bộ dữ liệu và tình huống nằm tại [mock/scenarios.json](mock/scenarios.json).

## 4. Gọi hàm trong Node.js

Từ một file ESM tại gốc repo:

```js
import {readFile} from 'node:fs/promises';
import {assessProfiles, InputError} from './dgnl/index.mjs';

const input=JSON.parse(await readFile('./dgnl/mock/hai-ho-so-bloom-ro-rang.json','utf8'));
try {
  const result=assessProfiles(input);
  const learning=result.profiles.learningProfile;
  const test=result.profiles.mockExamProfile;
  console.log(learning.topics[0].bloomEstimate.displayLabel);
  console.log(test.topics[0].bloomEstimate.displayLabel);
} catch(error) {
  if(error instanceof InputError) console.error(error.issues);
  else throw error;
}
```

Hàm đồng bộ, không mutate input, không tự đọc/ghi file hoặc truy cập mạng. Chỉ CLI đọc/ghi JSON. Ví dụ chạy được sẵn:

```powershell
node dgnl/examples/use-module.mjs
```

## 5. Cấu trúc

```text
dgnl/
  index.mjs                  API công khai
  cli.mjs                    Đọc JSON và xuất kết quả
  src/
    policy.mjs               Toàn bộ chỉ số cố định
    errors.mjs               InputError có danh sách lỗi
    profile-engine.mjs       Validation, nguồn, chống trùng, mẫu, hai hồ sơ
    question-bloom.mjs       Nhãn câu và thống kê B1–B5
    bloom-rule-summary.mjs   Công thức, mức tổng kết và mục tiêu tiếp theo
    structured-evidence.mjs  Chấm lý do/bước giải có phiên bản
  mock/                      14 bộ JSON + danh mục
  docs/algorithm.md          Luồng và công thức chi tiết
  tests/                     Kiểm thử logic và CLI, không cần DB
  scripts/verify-mock.mjs     Kiểm toàn bộ mock
  examples/use-module.mjs    Ví dụ gọi API
  output/                    Kết quả sau khi chạy CLI
```

## 6. Kiểm thử

Từ gốc repo:

```powershell
npm.cmd --prefix dgnl test
npm.cmd --prefix dgnl run verify:mock
```

Các kiểm thử chỉ dùng Node.js và JSON, không khởi động backend, không chạy migration, không chạm database và không cần frontend. Có kiểm ngưỡng 80%, thiếu mẫu/lượt, các nguồn bị loại, câu lặp, hỗ trợ, chống trùng/revision, bản nộp/cutoff, phân tách chủ đề, chấm chi tiết và hợp đồng CLI.

## 7. Phạm vi kết luận

Nhãn Bloom và nhóm phụ thuộc của mock do người viết khai báo để thử phần mềm, chưa được kiểm định. Đầu ra giữ `experimental_not_validated`. Không gán B1 vì chưa có dữ liệu, không gán B2 chỉ vì B3 chưa đạt, không suy mọi mức thấp hơn từ một mức cao. Câu Chat/Quiz chatbot hoặc điểm chấm AI không vào đánh giá.

Thời gian ôn tích cực, khoảng ôn theo sự kiện, chuỗi phản hồi đầy đủ và nhánh duy trì kiến thức trong tài liệu mở rộng trước đó chưa được thêm vào công thức của module này. Xem [thuật toán hiện hành](docs/algorithm.md) để biết chính xác dữ liệu đang được dùng.
