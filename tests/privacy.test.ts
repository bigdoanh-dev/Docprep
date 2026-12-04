import { test } from "node:test";
import assert from "node:assert/strict";
import { minimiseText } from "../src/lib/privacy.ts";
// Same samples as backend/tests_phase1/test_runtime.py: both filters must agree.
const identifiers = [
  "Số em là 0912345678", "gọi 091 234 5678 nhé", "+84 912 345 678", "84912345678", "máy bàn 028 3822 1234",
  "0912.345.678", "0912-345-678", "email nguyenvana@gmail.com", "mã HV-001102", "CCCD 001203004567",
  "CMND 123456789", "Bearer abc.def", "token at_x9Y",
];
const medical = [
  "Penicilin G: người lớn 300.000-1000.000 đơn vị/kg", "trẻ em 100.000-400.000đơn vị/kg", "99 00 01 02 2003 Năm",
  "liều 1.000.000 đơn vị", "SpO2 92-96%", "0,5 - 1,0 mg/kg/giờ", "Natri máu < 125 mmol/l", "tiêm 2 liều cách 2 tháng",
  "theo mục 4.1.2.1 và 3.2", "tiểu cầu 0.100.000/mm3", "Hct tăng 20%, tiểu cầu < 100.000/mm3",
];
test("identifiers a learner types are removed before the question is sent", () => {
  for (const text of identifiers) assert.match(minimiseText(text), /\[REDACTED\]/, text);
});
test("doses, ranges and section numbers are sent unchanged", () => {
  for (const text of medical) assert.equal(minimiseText(text), text);
});
