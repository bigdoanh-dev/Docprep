import { useState } from "react";
import { api } from "../../lib/api";
import { useLoad } from "../../lib/hooks";
import { formatDate } from "../../lib/format";
import { LoadError, Loading } from "../../components/Status";
import "./competency-profile.css";

type Topic = { topicId: string; topicLabel: string; estimatedBloomLevel: string | null; status: string; currentValidity: string };
type Snapshot = { asOf: string; topics: Topic[] };
type ProfileView = {
  profiles: { learningProfile?: Snapshot; mockExamProfile?: Snapshot } | null;
  source: string | null;
  updated_at: string | null;
  imports_allowed: boolean;
  personalization_enabled: boolean;
};
const usable = (topic?: Topic) => topic?.status === "estimated_demo" &&
  !["stale", "pending", "needs_reassessment"].includes(topic.currentValidity) &&
  /^B[1-5]$/.test(topic.estimatedBloomLevel ?? "") ? topic!.estimatedBloomLevel : null;

export function CompetencyProfile({ accountId, personalizationAt }: { accountId: string; personalizationAt: string | null }) {
  const { data, error, reload, setData } = useLoad(() => api.get<ProfileView>("/me/teaching-profile"), [accountId, personalizationAt]);
  const [busy, setBusy] = useState(false), [message, setMessage] = useState("");
  const loadFile = async (file?: File) => {
    if (!file || busy) return;
    setBusy(true); setMessage("");
    try {
      if (file.size > 4 * 1024 * 1024) throw new Error("File vượt giới hạn 4 MB.");
      let profiles;
      try { profiles = JSON.parse(await file.text()); } catch { throw new Error("File JSON không hợp lệ."); }
      setData(await api.put<ProfileView>("/me/teaching-profile", { profiles }));
      setMessage("Đã gắn hồ sơ vào tài khoản. Chatbot sẽ dùng hồ sơ này khi cá nhân hóa được bật.");
    } catch (e) { setMessage((e as Error).message); }
    finally { setBusy(false); }
  };
  const learning = data?.profiles?.learningProfile?.topics ?? [];
  const exams = data?.profiles?.mockExamProfile?.topics ?? [];
  const topics = [...new Map([...learning, ...exams].map(t => [t.topicId, t.topicLabel])).entries()];
  return <section className="panel stack competency-profile" aria-labelledby="competency-profile-heading">
    <h2 id="competency-profile-heading">Hồ sơ năng lực</h2>
    {error ? <LoadError message={error} onRetry={reload} /> : !data ? <Loading /> : <>
      <p>Hồ sơ được lưu theo tài khoản. Chatbot tự nhận diện chủ đề bằng từ khóa và ưu tiên mức thấp hơn giữa Ôn tập và Test.</p>
      {data.source === "imported_demo" && <p className="notice">Dữ liệu mô phỏng chưa xác minh, không phải kết quả đánh giá năng lực thật.</p>}
      {!data.profiles ? <p>Chưa có hồ sơ năng lực. Chatbot giải thích trung tính, không mặc định bạn ở B1.</p> : <>
        {data.updated_at && <p className="muted small">Lưu vào tài khoản: {formatDate(data.updated_at)}</p>}
        <div className="competency-profile-table"><table>
          <thead><tr><th>Chủ đề</th><th>Ôn tập</th><th>Test</th><th>Chatbot ưu tiên</th></tr></thead>
          <tbody>{topics.map(([id, label]) => {
            const a = usable(learning.find(t => t.topicId === id)), b = usable(exams.find(t => t.topicId === id));
            const chosen = a && b ? (a <= b ? a : b) : a ?? b;
            return <tr key={id}><th scope="row">{label}</th><td>{a ?? "Chưa đủ dữ liệu"}</td><td>{b ?? "Chưa đủ dữ liệu"}</td><td>{chosen ?? "Trung tính"}</td></tr>;
          })}</tbody>
        </table></div>
      </>}
      {!data.personalization_enabled && <p>Cá nhân hóa đang tắt. Bật “Cá nhân hóa” trong phần Quyền dữ liệu bên dưới để chatbot dùng hồ sơ này.</p>}
      {data.imports_allowed && <details>
        <summary>Gắn hồ sơ mô phỏng để kiểm thử</summary>
        <p>Chỉ dành cho môi trường thử nghiệm. Nhận file profiles.json hoặc kết quả có khối profiles từ ĐGNL. Không thay thế hồ sơ do hệ thống công bố.</p>
        <label className="field">File hồ sơ năng lực (JSON, tối đa 4 MB)
          <input aria-label="Gắn hồ sơ năng lực JSON vào tài khoản" type="file" accept=".json,application/json" disabled={busy}
            onChange={e => { void loadFile(e.target.files?.[0]); e.target.value = ""; }} />
        </label>
      </details>}
      {message && <p role="status">{message}</p>}
    </>}
  </section>;
}
