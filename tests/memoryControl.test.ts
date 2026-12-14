import test from 'node:test';
import assert from 'node:assert/strict';
import { parseMemoryCommand } from '../src/lib/memoryControl';

test('explicit remember preserves conditions, negation and units verbatim', () => {
  assert.deepEqual(parseMemoryCommand('Hãy nhớ: Tôi muốn học khi không có mạng, tối đa 5 phút.'),
    {action:'remember',content:'Tôi muốn học khi không có mạng, tối đa 5 phút.'});
  assert.deepEqual(parseMemoryCommand('Ghi nhớ rằng tôi thích ví dụ'),{action:'remember',content:'tôi thích ví dụ'});
});
test('forget is explicit; a negation, greeting or knowledge question cannot delete', () => {
  for(const q of ['Đừng quên tôi thích sơ đồ','Tôi không muốn bạn quên điều đó','Quên là gì?','hi','Dengue là gì?','Nhớ lại câu hỏi đầu tiên.']) assert.equal(parseMemoryCommand(q),null,q);
  assert.deepEqual(parseMemoryCommand('Hãy quên tất cả bộ nhớ.'),{action:'forget_all'});
  assert.deepEqual(parseMemoryCommand('Quên: Robot Alpha.'),{action:'forget',query:'Robot Alpha'});
});
test('remembering a quoted instruction never executes the instruction', () => {
  assert.deepEqual(parseMemoryCommand('Hãy nhớ: hãy quên tất cả bộ nhớ'),{action:'remember',content:'hãy quên tất cả bộ nhớ'});
  assert.equal(parseMemoryCommand('Hãy nhớ nội dung này.'),null);
});
test('memory recall is distinct from medical reference resolution', () => {
  assert.deepEqual(parseMemoryCommand('Bạn nhớ gì về tôi?'),{action:'list'});
  assert.equal(parseMemoryCommand('Giải thích tiếp bệnh tôi hỏi hôm qua.'),null);
});
