import test from 'node:test';
import assert from 'node:assert/strict';
import { isConversationSummaryCommand, summaryPagePath, type ConversationSummaryPage } from '../src/lib/conversationSummary';

test('whole-conversation recap commands do not intercept knowledge requests or quoted instructions', () => {
  for (const text of ['Tóm tắt cuộc hội thoại này.', 'Hãy tổng hợp nội dung đã trao đổi.', 'Tóm tắt hội thoại hiện tại'])
    assert.equal(isConversationSummaryCommand(text), true, text);
  for (const text of ['Tóm tắt Dengue.', 'Tóm tắt câu trả lời trước.', 'Không tóm tắt cuộc hội thoại này', 'Giải thích “tóm tắt hội thoại” là gì?', 'Hãy nhớ: tóm tắt cuộc hội thoại này'])
    assert.equal(isConversationSummaryCommand(text), false, text);
});

test('continuation pins state and memory revision; fresh reads do not reuse a stale cursor', () => {
  const first=summaryPagePath(8);
  assert.equal(first,'/chat/sessions/8/summary?limit=20');
  const page={next_cursor:17,state_version:9,memory_revision:4} as ConversationSummaryPage;
  assert.equal(summaryPagePath(8,page),'/chat/sessions/8/summary?limit=20&after=17&state_version=9&memory_revision=4');
});
