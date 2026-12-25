import { Sheet } from "./Sheet";
import { parseMemoryCommand, executeMemoryCommand } from "../lib/memoryControl";
import { isConversationSummaryCommand, summaryPagePath, type ConversationSummaryPage } from "../lib/conversationSummary";
import { useActor } from "../app/identity";
import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import {
  api,
  type ChatMessageList,
  type ExamForm,
  type Listed,
} from "../lib/api";
import {
  applyEvent,
  failTurn,
  fromStored,
  sessionLimit,
  startTurn,
  type TurnView,
} from "../lib/chatTurn";
import { postSSE, activeSessionTurn, resumeTurn, cancelTurn } from "../lib/sse";
import { useSourceSheet } from "./Answer";
import { AssistantTurn, type QuizContext } from "./ChatTurn";
import { ArrowUp, ArrowUpRight, BookOpenText, History } from "lucide-react";
import { formatDate } from "../lib/format";

type Turn =
  { role: "user"; text: string } | { role: "assistant"; view: TurnView };

const FOLLOW_UP = "Giải thích thêm";
const NO_ANSWER = "Không nhận được câu trả lời. Vui lòng thử lại.";

// A conversation of Hỏi đáp: its turns, the answer stream, and the composer. Used by the chat tab and
// by the chat opened from a quiz item. `sessionId` is the conversation to show (null: a new one);
// `onSession` is told the id of a conversation this component started.
export function Conversation({
  sessionId,
  onSession,
  questionId,
  starters,
  starterLabels,
  autoSend,
  resume,
  onResume,
  onNewSession,
  intro,
  quiz,
}: {
  sessionId: number | null;
  onSession?: (id: number) => void;
  questionId?: string;
  starters: string[];
  starterLabels?: string[]; // the kind of question each starter is, shown above it
  autoSend?: string; // a new conversation that starts with this question at once
  resume?: { id: number; title: string; updated_at: string }; // offered on the welcome screen
  onResume?: (id: number) => void;
  onNewSession?: () => void; // offered when this conversation has grown too long
  intro?: ReactNode;
  quiz?: QuizContext;
}) {
  const actor = useActor();
  const [turns, setTurns] = useState<Turn[]>([]);
  const [historyCursor, setHistoryCursor] = useState<string | null>(null),
    [historyBusy, setHistoryBusy] = useState(false),
    [historyError, setHistoryError] = useState("");
  const [historyLoading, setHistoryLoading] = useState(sessionId !== null),
    [historyReload, setHistoryReload] = useState(0);
  const [current, setCurrent] = useState<number | null>(sessionId);
  const [draft, setDraft] = useState("");
  const [memoryNotice, setMemoryNotice] = useState<{message:string;items:string[];error?:boolean}|null>(null);
  const [confirmMemoryForget,setConfirmMemoryForget]=useState(false);
  const [summaryOpen, setSummaryOpen] = useState(false);
  const [summaryPage, setSummaryPage] = useState<ConversationSummaryPage | null>(null);
  const [summaryBusy, setSummaryBusy] = useState(false);
  const [summaryError, setSummaryError] = useState("");
  const summaryRequest = useRef(0);
  const memoryIntent = useRef<{text:string;key:string}|null>(null);
  const [busy, setBusy] = useState(false);
  const [activeTurnId, setActiveTurnId] = useState<string | null>(null);
  // The conversation whose turns are on screen. Each time another one is shown the generation moves
  // on: an answer still arriving for the previous one is dropped from the screen (it is stored all
  // the same), and the turns are new components, so nothing opened or pressed carries over.
  const shown = useRef<number | null>(null);
  const generationRef = useRef(0);
  const [generation, setGeneration] = useState(0);
  const source = useSourceSheet();
  const endRef = useRef<HTMLDivElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const followLatest = useRef(true);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    setCurrent(sessionId);
    setActiveTurnId(null);
    setDraft("");
    setMemoryNotice(null);
    setConfirmMemoryForget(false);
    summaryRequest.current += 1;
    setSummaryOpen(false); setSummaryPage(null); setSummaryBusy(false); setSummaryError("");
    memoryIntent.current=null;
    if (sessionId !== null && sessionId === shown.current) return; // its turns are already here
    // `shown` is set only once the turns are really here (loaded, or started on this screen): set
    // earlier, an effect run twice on mount would skip the load it had just begun.
    shown.current = null;
    generationRef.current += 1;
    setGeneration(generationRef.current);
    setBusy(false);
    setTurns([]);
    setHistoryCursor(null);
    setHistoryError("");
    setHistoryBusy(false);
    setHistoryLoading(sessionId !== null);
    if (sessionId === null) return;
    let alive = true;
    let recovering = false;
    const controller = new AbortController();
    api
      .get<ChatMessageList>(`/chat/sessions/${sessionId}/messages?limit=100`)
      .then(
        async ({ items, next_cursor }) => {
          if (!alive) return;
          setHistoryLoading(false);
          shown.current = sessionId;
          setHistoryCursor(next_cursor ?? null);
          setTurns(
            items.map((m): Turn =>
              m.role === "user"
                ? { role: "user", text: m.text }
                : { role: "assistant", view: fromStored(m) },
            ),
          );
          try {
            const active = await activeSessionTurn(sessionId);
            if (!alive || !active) return;
            recovering = true;
            setBusy(true);
            setActiveTurnId(active.turn_id);
            setTurns((all) => [...all, { role: "assistant", view: startTurn() }]);
            await resumeTurn(active.turn_id, (event, data) => {
              if (!alive) return;
              setTurns((all) => all.map((turn, i) => i === all.length - 1 && turn.role === "assistant"
                ? { ...turn, view: applyEvent(turn.view, event, data) } : turn));
            }, controller.signal);
          } catch (error) {
            if (alive && recovering) setTurns((all) => all.map((turn, i) => i === all.length - 1 && turn.role === "assistant"
              ? { ...turn, view: failTurn(turn.view, (error as Error).message) } : turn));
          } finally {
            if (alive) { setBusy(false); setActiveTurnId(null); }
          }
        },
        (e: Error) => {
          if (alive) {
            setHistoryError(e.message);
            setHistoryLoading(false);
          }
        },
      );
    return () => {
      alive = false;
      controller.abort();
    };
  }, [sessionId, historyReload]);

  useEffect(() => {
    const area = scrollRef.current;
    if (
      turns.length > 0 &&
      area &&
      area.getClientRects().length &&
      followLatest.current
    )
      area.scrollTop = area.scrollHeight;
  }, [turns]);

  useEffect(() => {
    const input = inputRef.current;
    if (!input) return;
    input.style.height = "24px";
    input.style.height = `${Math.min(Math.max(24, input.scrollHeight), 120)}px`;
  }, [draft]);

  // The last answer is a quiz question: what is typed next is the learner's answer to it.
  const lastTurn = turns[turns.length - 1];
  const awaitingAnswer =
    lastTurn?.role === "assistant" &&
    lastTurn.view.phase === "done" &&
    lastTurn.view.mode === "kiem_tra";
  const limit = onNewSession && sessionLimit(turns.flatMap((t) => (t.role === "assistant" ? [t.view] : [])));
  const lastQuestion = [...turns]
    .reverse()
    .find((t) => t.role === "user" && t.text !== FOLLOW_UP) as
    { role: "user"; text: string } | undefined;
  // Changes the turn being answered, as long as its conversation is still the one shown.
  const updateFor =
    (generationAtSend: number) => (change: (view: TurnView) => TurnView) => {
      if (generationRef.current !== generationAtSend) return;
      setTurns((all) =>
        all.map((t, i) =>
          i === all.length - 1 && t.role === "assistant"
            ? { ...t, view: change(t.view) }
            : t,
        ),
      );
    };

  // `clarifies`: the id of the answer that asked back, when this message is the learner's choice of a sense.
  // `mode`: a supported tutor move sent to Phase 1; the server owns its evidence and history.
  const send = async (
    text: string,
    detail = false,
    clarifies?: number,
    mode?: string,
    topicId?: string | null,
  ) => {
    if (busy || historyLoading || historyCursor || historyError || !text.trim())
      return;
    if (actor?.mode !== 'demo' && !detail && clarifies === undefined && !mode && !questionId && isConversationSummaryCommand(text)) {
      setDraft(""); void loadSummary(); return;
    }
    summaryRequest.current += 1;
    setSummaryOpen(false); setSummaryPage(null); setSummaryBusy(false);
    const command = !detail && clarifies === undefined && !mode ? parseMemoryCommand(text) : null;
    if (command?.action==='forget_all') {setConfirmMemoryForget(true);return;}
    if (command) {
      const gen = generationRef.current;
      const intent = memoryIntent.current?.text === text.trim() ? memoryIntent.current : {text:text.trim(),key:crypto.randomUUID()};
      memoryIntent.current=intent; setBusy(true); setMemoryNotice(null);
      try {
        const result=await executeMemoryCommand(command,intent.key);
        if (generationRef.current===gen) {setMemoryNotice(result);setDraft("");memoryIntent.current=null;}
      } catch(e) {
        if (generationRef.current===gen) setMemoryNotice({message:(e as Error).message,items:[],error:true});
      } finally {if (generationRef.current===gen) setBusy(false);}
      return;
    }
    const generationAtSend = generationRef.current;
    const update = updateFor(generationAtSend);
    followLatest.current = true;
    setBusy(true);
    setDraft("");
    setTurns((all) => [
      ...all,
      { role: "user", text: detail ? FOLLOW_UP : text.trim() },
      { role: "assistant", view: startTurn() },
    ]);
    try {
      const exams = await api.get<Listed<ExamForm>>("/exams");
      if (
        exams.items.some(
          (f) => f.open_attempt_id !== null && (f.open_remaining_s ?? 0) > 0,
        )
      )
        throw new Error(
          "Không mở tutor khi đang có bài thi chưa nộp. Hãy hoàn thành bài thi trước.",
        );
      let id = current;
      if (id === null) {
        id = (
          await api.post<{ id: number }>(
            "/chat/sessions",
            questionId ? { question_id: questionId } : {},
          )
        ).id;
        if (generationRef.current === generationAtSend) {
          shown.current = id;
          setCurrent(id);
          onSession?.(id);
        }
      }
      let ended = false;
      const body = {
        text: text.trim(),
        detail,
        ...(clarifies === undefined ? {} : { clarifies_message_id: clarifies }),
        ...(mode ? { mode } : {}),
        // The server reads the learner's profile and routes by keywords by default.
        // Only a reply to an ambiguous-topic clarification sends a topic explicitly.
        ...(topicId ? { topic_id: topicId } : {}),
      };
      await postSSE(`/chat/sessions/${id}/messages`, body, (event, data) => {
        if (data.turn_id && generationRef.current === generationAtSend) setActiveTurnId(data.turn_id);
        update((view) => applyEvent(view, event, data));
        if (event === "final") ended = true;
      });
      if (!ended) throw new Error(NO_ANSWER);
    } catch (e) {
      update((view) => failTurn(view, (e as Error).message || NO_ANSWER));
    } finally {
      if (generationRef.current === generationAtSend) { setBusy(false); setActiveTurnId(null); }
    }
  };

  async function loadSummary(previous?: ConversationSummaryPage) {
    setSummaryOpen(true); setSummaryError("");
    if (current === null) { setSummaryPage(null); return; }
    const requestId = ++summaryRequest.current;
    const gen = generationRef.current;
    setSummaryBusy(true); setSummaryPage(null);
    try {
      const page = await api.get<ConversationSummaryPage>(summaryPagePath(current, previous));
      if (requestId === summaryRequest.current && gen === generationRef.current) setSummaryPage(page);
    } catch (error) {
      if (requestId === summaryRequest.current && gen === generationRef.current) setSummaryError((error as Error).message);
    } finally {
      if (requestId === summaryRequest.current && gen === generationRef.current) setSummaryBusy(false);
    }
  }

  const loadMoreHistory = async () => {
    if (!historyCursor || sessionId === null || historyBusy) return;
    const gen = generationRef.current;
    setHistoryBusy(true);
    setHistoryError("");
    try {
      const page = await api.get<ChatMessageList>(
        `/chat/sessions/${sessionId}/messages?limit=100&cursor=${encodeURIComponent(historyCursor)}`,
      );
      if (gen !== generationRef.current) return;
      setTurns((prev) => [
        ...prev,
        ...page.items.map((m): Turn =>
          m.role === "user"
            ? { role: "user", text: m.text }
            : { role: "assistant", view: fromStored(m) },
        ),
      ]);
      setHistoryCursor(page.next_cursor ?? null);
    } catch (e) {
      if (gen === generationRef.current) setHistoryError((e as Error).message);
    } finally {
      if (gen === generationRef.current) setHistoryBusy(false);
    }
  };
  // Asked once, when a new conversation is opened with a question from another screen.
  const autoSent = useRef(false);
  useEffect(() => {
    let active = true;
    // StrictMode replays mount effects in Vite. Dispatch only after its cleanup,
    // otherwise the first send belongs to a discarded conversation generation.
    queueMicrotask(() => {
      if (!active || !autoSend || autoSent.current || sessionId !== null || historyLoading || historyCursor || historyError) return;
      autoSent.current = true;
      void send(autoSend);
    });
    return () => { active = false; };
  }, [autoSend, sessionId, historyLoading, historyCursor, historyError]);

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    send(draft);
  };

  return (
    <>
      <div
        className="body tutor-messages"
        ref={scrollRef}
        aria-live="polite"
        onScroll={(e) => {
          const el = e.currentTarget;
          followLatest.current =
            el.scrollHeight - el.scrollTop - el.clientHeight < 100;
        }}
      >
        {intro}
        {actor?.mode !== 'demo' && current !== null && !questionId && !historyLoading && <button className="btn" disabled={busy || summaryBusy} onClick={() => void loadSummary()}>Tóm tắt hội thoại</button>}
        {historyLoading && (
          <p className="tutor-loading" role="status">
            Đang mở cuộc trò chuyện…
          </p>
        )}
        {turns.length === 0 && !historyLoading && !historyError && (
          <div className="tutor-welcome">
            {!quiz && (
              <div className="tutor-welcome-intro">
                <div className="tutor-welcome-mark">
                  <BookOpenText size={28} strokeWidth={1.5} />
                </div>
                <h2>Bạn muốn hiểu rõ điều gì hôm nay?</h2>
                <p>Cùng làm rõ kiến thức, từng câu hỏi một.</p>
              </div>
            )}
            {resume && !quiz && (
              <button
                className="tutor-resume"
                onClick={() => onResume?.(resume.id)}
                disabled={busy}
              >
                <History size={18} aria-hidden="true" />
                <span>
                  <small>
                    Tiếp tục cuộc trò chuyện · {formatDate(resume.updated_at)}
                  </small>
                  <strong>{resume.title}</strong>
                </span>
                <ArrowUpRight size={16} />
              </button>
            )}
            <div className="tutor-starters">
              {starters.map((q, i) => (
                <button key={q} onClick={() => send(q)} disabled={busy}>
                  <span>
                    <small>
                      {quiz
                        ? "Tìm hiểu thêm"
                        : (starterLabels ?? [
                            "So sánh khái niệm",
                            "Làm rõ kiến thức",
                            "Giải thích ý nghĩa",
                          ])[i % (starterLabels?.length ?? 3)]}
                    </small>
                    <strong>{q}</strong>
                  </span>
                  <ArrowUpRight size={16} />
                </button>
              ))}
            </div>
          </div>
        )}
        <div className="stack tutor-turns">
          {turns.map((turn, i) =>
            turn.role === "user" ? (
              <div key={`${generation}-${i}`} className="tutor-user-message">
                {turn.text}
              </div>
            ) : (
              <AssistantTurn
                key={`${generation}-${i}`}
                view={turn.view}
                latest={i === turns.length - 1}
                busy={busy}
                quiz={quiz}
                onCite={source.show}
                onExplainMore={() =>
                  lastQuestion && send(lastQuestion.text, true)
                }
                onAskAnother={() => inputRef.current?.focus()}
                onClarify={(query, messageId, topicId) => send(query, false, messageId, undefined, topicId)}
                onMove={(text, mode) => send(text, false, undefined, mode)}
                onRetry={() => lastQuestion && send(lastQuestion.text)}
              />
            ),
          )}
        </div>
        {historyCursor && (
          <button
            className="btn"
            onClick={loadMoreHistory}
            disabled={historyBusy}
          >
            {historyBusy ? "Đang tải…" : "Tải tiếp hội thoại"}
          </button>
        )}
        {historyError && (
          <div>
            <p className="warn" role="alert">
              {historyError}
            </p>
            <button
              className="btn"
              onClick={() =>
                historyCursor
                  ? loadMoreHistory()
                  : setHistoryReload((v) => v + 1)
              }
            >
              Thử tải lại hội thoại
            </button>
          </div>
        )}
        <div ref={endRef} />
      </div>

      {busy && activeTurnId && <button type="button" onClick={() => {
        void cancelTurn(activeTurnId).catch((error: Error) => setHistoryError(error.message));
      }}>Hủy lượt AI</button>}
      <Sheet open={summaryOpen} onClose={() => { summaryRequest.current += 1; setSummaryOpen(false); setSummaryBusy(false); setSummaryPage(null); }} title="Tóm tắt hội thoại">
        <p>Bản rút gọn từ hội thoại được phép sử dụng. Nội dung AI là câu trả lời lịch sử, cần đối chiếu học liệu khi dùng lại.</p>
        {summaryBusy && <p role="status">Đang đọc hội thoại…</p>}
        {summaryError && <p className="warn" role="alert">{summaryError}</p>}
        {!summaryBusy && !summaryError && !summaryPage?.summary.entries.length && <p>Chưa có lượt hội thoại hợp lệ để tóm tắt.</p>}
        {summaryPage && <div className="stack">
          <p>Đang xem {summaryPage.summary.entries.length} trên {summaryPage.total_visible_turns} lượt được phép. {summaryPage.next_cursor !== null ? 'Còn nội dung ở trang tiếp theo.' : ''}</p>
          {summaryPage.summary.brief?.map(group => <div key={group.title}><h3>{group.title}</h3><ul>{group.points.map(point => <li key={point.turn}>{point.text}</li>)}</ul></div>)}
          {summaryPage.summary.pending?.original_question && <p><strong>Yêu cầu đang làm rõ:</strong> {summaryPage.summary.pending.original_question}</p>}
          {summaryPage.summary.entries.length > 0 && <details><summary>Xem chi tiết từng lượt</summary><div className="stack">
          {summaryPage.summary.topics.length > 0 && <p><strong>Chủ đề trong trang:</strong> {summaryPage.summary.topics.map(t => t.title).join('; ')}</p>}
          {summaryPage.summary.corrections.length > 0 && <div><h3>Đính chính</h3><ul>{summaryPage.summary.corrections.map(c => <li key={c.source_turn_id}>{c.question}</li>)}</ul></div>}
          {summaryPage.summary.open_items.length > 0 && <div><h3>Nội dung chưa giải quyết trong trang</h3><ul>{summaryPage.summary.open_items.map(c => <li key={c.source_turn_id}>{c.question} — {c.status === 'needs_clarification' ? 'cần làm rõ' : 'chưa đủ bằng chứng'}</li>)}</ul></div>}
          {summaryPage.summary.entries.map(entry => <article key={entry.source_turn_id}>
            <h3>Lượt {entry.turn}{entry.topic ? ` · ${entry.topic}` : ''}</h3>
            <p><strong>Bạn hỏi:</strong> {entry.question || 'Câu hỏi dài; xem nội dung gốc trong lịch sử.'}</p>
            {entry.conditions.length > 0 && <p><strong>Điều kiện đã nêu:</strong> {entry.conditions.join('; ')}</p>}
            {entry.assistant && <p style={{whiteSpace:'pre-wrap'}}><strong>AI đã trả lời:</strong> {entry.assistant}</p>}
            {entry.assistant && <p className="muted">{entry.assistant_verification === 'historically_corpus_supported' ? 'Đã được kiểm chứng tại lượt gốc; chưa tái kiểm chứng cho yêu cầu mới.' : 'Nội dung AI chưa được xác minh; không dùng làm bằng chứng.'}</p>}
            {entry.personalized_answer_omitted && <p>Đã ẩn câu trả lời cá nhân hóa không còn quyền sử dụng.</p>}
            {(entry.truncated || entry.assistant_truncated) && <p className="muted">Đã lược một phần. Xem lại lượt gốc trong lịch sử để có đầy đủ ngữ cảnh.</p>}
          </article>)}
          </div></details>}
          {summaryPage.next_cursor !== null && <button className="btn" disabled={summaryBusy} onClick={() => void loadSummary(summaryPage)}>Xem trang tiếp</button>}
        </div>}
        <button className="btn" disabled={summaryBusy} onClick={() => void loadSummary()}>Tải lại từ đầu</button>
      </Sheet>
      <Sheet open={confirmMemoryForget} onClose={()=>!busy&&setConfirmMemoryForget(false)} title="Quên toàn bộ bộ nhớ?">
        <p>Nội dung đã lưu và ngữ cảnh từ hội thoại cũ sẽ không được dùng lại. Lịch sử chat vẫn được giữ. Nội dung mới vẫn có thể được ghi nhớ khi có consent.</p>
        <button className="btn primary" disabled={busy} onClick={async()=>{
          setBusy(true);const gen=generationRef.current;
          const intent=memoryIntent.current?.text==='forget_all' ? memoryIntent.current : {text:'forget_all',key:crypto.randomUUID()};memoryIntent.current=intent;
          try{const result=await executeMemoryCommand({action:'forget_all'},intent.key);if(gen===generationRef.current){setMemoryNotice(result);setDraft('');memoryIntent.current=null;setConfirmMemoryForget(false);}}
          catch(e){if(gen===generationRef.current)setMemoryNotice({message:(e as Error).message,items:[],error:true});}
          finally{if(gen===generationRef.current)setBusy(false);}
        }}>Xác nhận quên</button>
        <button className="btn" disabled={busy} onClick={()=>setConfirmMemoryForget(false)}>Giữ lại</button>
      </Sheet>
      {memoryNotice && <div className={memoryNotice.error ? "warn" : "notice"} role={memoryNotice.error ? "alert" : "status"}>
        <strong>Thao tác bộ nhớ: </strong>{memoryNotice.message}
        {memoryNotice.items.length>0 && <ul>{memoryNotice.items.map((item,i)=><li key={i}>{item}</li>)}</ul>}
        <a href="/profile">Mở Profile để xem hoặc chọn mục cần quên</a>
      </div>}
      {limit && <div className="notice stack" role="status">
        <p><strong>Cuộc trò chuyện đã dài. </strong>
        {limit === "history_trimmed"
          ? "AI không còn đọc được đầy đủ các lượt trước nên có thể trả lời thiếu ngữ cảnh. "
          : "AI có thể khó theo sát các nội dung đã trao đổi. "}
        Bạn nên chuyển sang cuộc trò chuyện mới; cuộc này vẫn được lưu trong lịch sử.</p>
        <div><button type="button" className="btn" onClick={onNewSession}>Mở cuộc trò chuyện mới</button></div>
      </div>}
      <form className="footer tutor-composer" onSubmit={onSubmit}>
        <div className="tutor-composer-box">
          <textarea
            ref={inputRef}
            rows={1}
            value={draft}
            onChange={(e) => {
              setDraft(e.target.value);
              e.target.style.height = "auto";
              e.target.style.height = `${Math.min(e.target.scrollHeight, 120)}px`;
            }}
            onKeyDown={(e) => {
              if (
                e.key === "Enter" &&
                !e.shiftKey &&
                !e.nativeEvent.isComposing &&
                window.matchMedia("(pointer: fine)").matches
              ) {
                e.preventDefault();
                send(draft);
              }
            }}
            disabled={
              busy || historyLoading || !!historyCursor || !!historyError
            }
            placeholder={
              awaitingAnswer
                ? "Nhập câu trả lời của bạn…"
                : "Hỏi gia sư về bài học…"
            }
            aria-label="Câu hỏi của bạn"
          />
          <div className="tutor-composer-bottom">
            <button
              type="submit"
              disabled={
                busy ||
                historyLoading ||
                !!historyCursor ||
                !!historyError ||
                !draft.trim()
              }
              aria-label="Gửi câu hỏi"
            >
              <ArrowUp size={18} />
            </button>
          </div>
        </div>
        <p className="tutor-footnote">
          AI có thể sai. Hãy đối chiếu nguồn học liệu.
        </p>
      </form>
      {source.sheet}
    </>
  );
}
