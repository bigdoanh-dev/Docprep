export type SummaryEntry = {
  source_turn_id: string; turn: string; topic: string | null;
  question: string; assistant: string | null; conditions: string[];
  terminal_state: string; truncated: boolean; assistant_truncated: boolean;
  personalized_answer_omitted: boolean; assistant_verification: string;
};
export type ConversationSummaryPage = {
  summary: {
    entries: SummaryEntry[];
    brief?: { title: string; points: { turn: string; text: string }[] }[];
    topics: { title: string; source_turn_ids: string[] }[];
    corrections: { source_turn_id: string; question: string; topic: string | null }[];
    open_items: { source_turn_id: string; question: string; status: string }[];
    pending: { original_question?: string } | null;
  };
  state_version: number; memory_revision: number;
  total_visible_turns: number; next_cursor: number | null;
};

export function isConversationSummaryCommand(input: string): boolean {
  return /^(?:(?:hãy|vui lòng)\s+)?(?:tóm tắt|tổng hợp)\s+(?:(?:nội dung|lịch sử|context)\s+)?(?:(?:cuộc\s+)?(?:hội thoại|trò chuyện)(?:\s+(?:này|hiện tại))?|(?:những gì|nội dung)\s+(?:đã|vừa)\s+trao đổi)[.!?]*$/iu.test(input.normalize('NFC').trim());
}

export function summaryPagePath(sessionId: number, previous?: ConversationSummaryPage): string {
  const query = new URLSearchParams({ limit: '20' });
  if (previous?.next_cursor !== null && previous?.next_cursor !== undefined) {
    query.set('after', String(previous.next_cursor));
    query.set('state_version', String(previous.state_version));
    query.set('memory_revision', String(previous.memory_revision));
  }
  return `/chat/sessions/${sessionId}/summary?${query}`;
}
