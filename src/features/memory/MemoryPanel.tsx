import { useState, type FormEvent } from 'react';
import { api, ApiError } from '../../lib/api';
import { useLoad } from '../../lib/hooks';
import { Sheet } from '../../components/Sheet';
import type { MemoryItem, MemoryPage } from '../../lib/memoryControl';

export function MemoryPanel({ enabled, live }: { enabled: boolean; live: boolean }) {
  const [tick, setTick] = useState(0), [content, setContent] = useState('');
  const [busy, setBusy] = useState(false), [error, setError] = useState(''), [notice, setNotice] = useState('');
  const [confirm, setConfirm] = useState<MemoryItem | 'all' | null>(null);
  const [intent, setIntent] = useState<{ content: string; key: string } | null>(null);
  const [forgetKey, setForgetKey] = useState('');
  const { data, error: loadError } = useLoad(() => enabled && live ? api.get<MemoryPage>('/chat/memory?limit=50') : Promise.resolve(null), [enabled, live, tick]);
  const [older, setOlder] = useState<MemoryItem[]>([]), [next, setNext] = useState<string | null | undefined>();
  function refresh() { setOlder([]); setNext(undefined); setTick(x => x + 1); }
  async function remember(event: FormEvent) {
    event.preventDefault(); if (busy || !content.trim() || !enabled) return;
    const request = intent?.content === content.trim() ? intent : { content: content.trim(), key: crypto.randomUUID() };
    setIntent(request); setBusy(true); setError(''); setNotice('');
    try {
      await api.post('/chat/memory', { content: request.content }, { idempotencyKey: request.key });
      setContent(''); setIntent(null); refresh(); setNotice('Đã ghi nhớ.');
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  function choose(item: MemoryItem | 'all') { setConfirm(item); setForgetKey(crypto.randomUUID()); setError(''); }
  async function forget() {
    if (!confirm || busy) return; setBusy(true); setError(''); setNotice('');
    try {
      await api.post('/chat/memory/forget', confirm === 'all' ? { all_memories: true } : { memory_id: confirm.id }, { idempotencyKey: forgetKey });
      setConfirm(null); refresh(); setNotice('Đã quên và chặn việc tự ghi lại từ nguồn cũ. Lịch sử chat vẫn được giữ.');
    } catch (e) {
      setError((e as Error).message);
      if (e instanceof ApiError && e.status === 404) { setConfirm(null); refresh(); }
    } finally { setBusy(false); }
  }
  const cursor = next === undefined ? data?.next_cursor : next;
  async function more() {
    if (!cursor || busy) return; setBusy(true); setError('');
    try {
      const page = await api.get<MemoryPage>('/chat/memory?limit=50&cursor=' + encodeURIComponent(cursor));
      setOlder(items => [...items, ...page.items]); setNext(page.next_cursor);
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  return <section className="panel stack" aria-labelledby="memory-panel-title">
    <h2 id="memory-panel-title">Bộ nhớ của tôi</h2>
    <p>Chỉ ghi nhớ điều bạn xác nhận. Bộ nhớ giúp hiểu hội thoại, không phải bằng chứng y khoa hay đánh giá năng lực.</p>
    {!live ? <p className="notice">Đăng nhập tài khoản kết nối máy chủ để quản lý bộ nhớ liên phiên.</p> : <>
      {!enabled && <p className="notice">Cá nhân hóa đang tắt. Không đọc hoặc thêm bộ nhớ; bạn vẫn có thể yêu cầu quên toàn bộ.</p>}
      {enabled && <form className="stack" onSubmit={remember}>
        <label className="field">Nội dung muốn ghi nhớ
          <textarea value={content} onChange={e => setContent(e.target.value)} maxLength={1200} rows={3} required disabled={busy} />
        </label>
        <p className="muted small">Ghi nhớ chung cho tài khoản của bạn. Không nhập mật khẩu hoặc thông tin nhận dạng nhạy cảm.</p>
        <button className="btn primary" disabled={busy || !content.trim()}>{busy ? 'Đang xử lý…' : 'Ghi nhớ'}</button>
      </form>}
      {loadError && <p className="warn" role="alert">{loadError} <button className="btn" onClick={refresh}>Tải lại bộ nhớ</button></p>}
      {enabled && data && <div className="stack">
        {!data.items.length && <p>Chưa có mục bộ nhớ nào.</p>}
        {[...data.items, ...older].map(item => <div className="panel stack" key={item.id}>
          <p style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{item.content}</p>
          <p className="muted small">{item.kind === 'learning_preference' ? 'Sở thích bạn xác nhận' : item.source_operation_id ? 'Ghi nhớ chủ động' : 'Nội dung đã trao đổi'} · phiên bản {item.version}</p>
          <button className="btn" disabled={busy} onClick={() => choose(item)} aria-label={'Quên: ' + item.content.slice(0,80)}>Quên mục này</button>
        </div>)}
        {cursor && <button className="btn" onClick={more} disabled={busy}>Xem thêm bộ nhớ</button>}
      </div>}
      <button className="btn" onClick={() => choose('all')} disabled={busy}>Quên toàn bộ bộ nhớ</button>
    </>}
    {notice && <p className="notice" role="status">{notice}</p>}
    {error && !confirm && <p className="warn" role="alert">{error}</p>}
    <Sheet open={confirm !== null} onClose={() => !busy && setConfirm(null)} title={confirm === 'all' ? 'Quên toàn bộ bộ nhớ?' : 'Quên mục bộ nhớ này?'}>
      <div className="stack">
        <p>{confirm === 'all' ? 'Xóa toàn bộ bộ nhớ đã lưu và ngăn dùng lại nội dung hội thoại cũ làm ngữ cảnh. Nội dung mới sau thao tác này vẫn có thể được ghi nhớ khi có consent.' : 'Mục đã chọn và các ngữ cảnh dẫn xuất từ nguồn liên quan sẽ không được dùng lại. Tác vụ cũ không được phép ghi nhớ lại.'}</p>
        <p>Lịch sử hội thoại vẫn được giữ riêng. Thao tác này không tắt quyền cá nhân hóa.</p>
        {error && <p className="warn" role="alert">{error}</p>}
        <button className="btn primary" onClick={forget} disabled={busy}>{busy ? 'Đang quên…' : 'Xác nhận quên'}</button>
        <button className="btn" onClick={() => setConfirm(null)} disabled={busy}>Giữ lại</button>
      </div>
    </Sheet>
  </section>;
}
