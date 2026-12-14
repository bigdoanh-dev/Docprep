export type MemoryItem = {
  id: string; content: string; kind: string; module_id: string | null;
  version: number; source_turn_id: string | null; source_operation_id: string | null;
  created_at: string; verification: string; medical_evidence: false;
};
export type MemoryPage = { items: MemoryItem[]; next_cursor: string | null; revision: number };
export type MemoryCommand = { action: 'remember'; content: string } |
  { action: 'forget'; query: string } | { action: 'forget_all' } | { action: 'list' };
export function parseMemoryCommand(input: string): MemoryCommand | null {
  const text = input.normalize('NFC').trim();
  if (/^(?:hãy\s+)?(?:liệt kê|xem|nhắc lại)\s+(?:những gì|các điều|nội dung|bộ nhớ)(?:\s+(?:bạn|đã|đang|ghi|nhớ|của tôi|lưu))*[.!?]*$/iu.test(text) ||
      /^(?:bạn|bạn đang)\s+nhớ gì về tôi[.!?]*$/iu.test(text)) return { action: 'list' };
  const remember = /^(?:(?:hãy|vui lòng)\s+nhớ(?:\s+rằng)?|ghi nhớ(?:\s+rằng)?|nhớ rằng|lưu vào bộ nhớ)\s*[:：]?\s+(.+)$/iu.exec(text);
  if (remember && !/^(?:điều này|nội dung này|câu trả lời này)[.!?]*$/iu.test(remember[1]))
    return { action: 'remember', content: remember[1].trim() };
  const forget = /^(?:(?:hãy|vui lòng)\s+)?(?:quên|xóa khỏi bộ nhớ)\s*[:：]?\s+(.+)$/iu.exec(text);
  if (!forget || /là gì[?!.]*$/iu.test(forget[1])) return null;
  if (/^(?:tất cả(?: bộ nhớ)?|toàn bộ(?: bộ nhớ)?)[.!]*$/iu.test(forget[1])) return { action: 'forget_all' };
  return { action: 'forget', query: forget[1].trim().replace(/[.!]+$/u, '') };
}
export async function executeMemoryCommand(command: MemoryCommand, idempotencyKey: string) {
  const { api } = await import("./api");
  if (command.action === 'list') {
    const page = await api.get<MemoryPage>('/chat/memory?limit=20');
    return { message: page.items.length ? 'Bộ nhớ đang được phép sử dụng' + (page.next_cursor ? ' (20 mục đầu)' : '') : 'Chưa có bộ nhớ hợp lệ.', items: page.items.map(x => x.content) };
  }
  if (command.action === 'remember') {
    await api.post('/chat/memory', { content: command.content }, { idempotencyKey });
    return { message: 'Đã ghi nhớ nội dung bạn xác nhận. Đây không phải bằng chứng chuyên môn.', items: [] };
  }
  await api.post('/chat/memory/forget', command.action === 'forget_all' ? { all_memories: true } : { query: command.query }, { idempotencyKey });
  return { message: 'Đã quên bộ nhớ đã chọn và chặn việc dùng lại nguồn liên quan. Lịch sử hội thoại vẫn được giữ.', items: [] };
}
