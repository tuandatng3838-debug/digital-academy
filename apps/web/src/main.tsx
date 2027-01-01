import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";

type Runtime = { profile: "office" | "lms"; deployment_id: string; ai_mode?: string };
type User = { id: string; username: string; display_name: string; role: string };
type Session = { user: User; csrf_token: string };
type Row = Record<string, unknown>;

const api = async <T,>(path: string, init: RequestInit = {}, csrf?: string): Promise<T> => {
  const headers = new Headers(init.headers);
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  headers.set("Accept", "application/json");
  if (csrf && init.method && init.method !== "GET") headers.set("X-CSRF-Token", csrf);
  const res = await fetch(`/api${path}`, { ...init, headers, credentials: "same-origin" });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.detail || `Lỗi máy chủ (${res.status})`);
  return body as T;
};
const get = <T,>(p: string) => api<T>(p);
const post = <T,>(p: string, data: unknown, csrf: string) =>
  api<T>(p, { method: "POST", body: JSON.stringify(data) }, csrf);
const patch = <T,>(p: string, data: unknown, csrf: string) =>
  api<T>(p, { method: "PATCH", body: JSON.stringify(data) }, csrf);
const arr = <T,>(x: unknown): T[] => Array.isArray(x) ? x as T[] : [];
const text = (x: unknown) => typeof x === "string" ? x : "";
const stamp = (x: unknown) => {
  const d = new Date(text(x));
  return Number.isFinite(d.getTime()) ? d.toLocaleString("vi-VN") : "Chưa đặt";
};
const json = (x: unknown) => JSON.stringify(x);

function App() {
  const [runtime, setRuntime] = useState<Runtime | null>(null);
  const [session, setSession] = useState<Session | null>(null);
  const [error, setError] = useState("");
  const [page, setPage] = useState("home");
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    get<Runtime>("/runtime").then(r => {
      if (r.profile !== "office" && r.profile !== "lms") throw new Error("Cấu hình hồ sơ không hợp lệ.");
      setRuntime(r);
    }).catch(e => setError(e.message));
  }, []);
  useEffect(() => {
    if (!runtime) return;
    get<Session>("/auth/me").then(setSession).catch(() => setSession(null));
  }, [runtime]);

  async function logout() {
    if (session) await post("/auth/logout", {}, session.csrf_token).catch(() => {});
    setSession(null); setPage("home");
  }

  if (error && !runtime) return <main className="center"><section className="card"><h1>Digital Academy</h1><p role="alert">{error}</p></section></main>;
  if (!runtime) return <main className="center">Đang tải cấu hình…</main>;
  if (!session) return <Login onLogin={s => { setSession(s); setError(""); }} />;

  const office = runtime.profile === "office";
  const nav = [
    ["home", "Tổng quan"],
    ["chat", "Trò chuyện"],
    ["tasks", "Công việc"],
    ["calendar", "Lịch"],
    ...(office ? [["announcements", "Thông báo"]] : [["courses", "Khóa học"]]),
    ["directory", "Danh bạ"],
    ["notifications", "Hộp thông báo"],
    ["copilot", "Trợ lý"]
  ];
  return <div className="app">
    <header className="top">
      <a className="brand" href="#" onClick={e => { e.preventDefault(); setPage("home"); }}>DA <span>Digital Academy</span></a>
      <span className="profile">{office ? "Office" : "LMS"} · {session.user.display_name}</span>
      <button className="quiet" onClick={() => void logout()}>Đăng xuất</button>
    </header>
    <div className="layout">
      <nav aria-label="Điều hướng">{nav.map(([id, label]) =>
        <button key={id} className={page === id ? "active" : ""} onClick={() => setPage(id)}>{label}</button>)}</nav>
      <main className="content">
        {page === "home" && <Dashboard csrf={session.csrf_token} reload={refresh} profile={runtime.profile} />}
        {page === "chat" && <Chat csrf={session.csrf_token} />}
        {page === "tasks" && <Tasks csrf={session.csrf_token} reload={refresh} />}
        {page === "calendar" && <Calendar csrf={session.csrf_token} />}
        {page === "courses" && !office && <Courses csrf={session.csrf_token} />}
        {page === "announcements" && office && <Announcements csrf={session.csrf_token} />}
        {page === "directory" && <Directory />}
        {page === "notifications" && <Notifications csrf={session.csrf_token} />}
        {page === "copilot" && <Copilot csrf={session.csrf_token} />}
      </main>
    </div>
  </div>;
}

function Login({ onLogin }: { onLogin: (s: Session) => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setError("");
    try { onLogin(await post<Session>("/auth/login", { username, password }, "")); }
    catch (x) { setError(x instanceof Error ? x.message : "Đăng nhập thất bại."); }
    finally { setBusy(false); }
  }
  return <main className="center"><form className="card login" onSubmit={submit}>
    <p className="eyebrow">DIGITAL ACADEMY</p><h1>Đăng nhập</h1>
    <label>Tài khoản<input autoComplete="username" required value={username} onChange={e => setUsername(e.target.value)} /></label>
    <label>Mật khẩu<input type="password" autoComplete="current-password" required value={password} onChange={e => setPassword(e.target.value)} /></label>
    {error && <p role="alert">{error}</p>}<button disabled={busy}>{busy ? "Đang đăng nhập…" : "Đăng nhập"}</button>
  </form></main>;
}

function useLoad<T>(path: string, reload = 0) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const c = new AbortController(); setData(null); setError("");
    fetch(`/api${path}`, { credentials: "same-origin", signal: c.signal })
      .then(async r => { const b = await r.json(); if (!r.ok) throw new Error(b.detail || "Không tải được dữ liệu."); return b; })
      .then(x => { if (!c.signal.aborted) setData(x); })
      .catch(e => { if (!c.signal.aborted) setError(e.message); });
    return () => c.abort();
  }, [path, reload]);
  return { data, error };
}

function Dashboard({ csrf, reload, profile }: { csrf: string; reload: number; profile: string }) {
  const { data, error } = useLoad<Row>("/dashboard", reload);
  const counts = data ? Object.entries(data).filter(([, v]) => typeof v === "number") : [];
  return <><Heading title="Tổng quan" subtitle={profile === "office" ? "Không gian Office" : "Không gian học tập"} />
    {error ? <Notice>{error}</Notice> : !data ? <Notice>Đang tải…</Notice> :
      <div className="grid">{counts.map(([k, v]) => <article className="card" key={k}><span>{k.replaceAll("_", " ")}</span><strong className="big">{String(v)}</strong></article>)}</div>}
    <Tasks csrf={csrf} reload={reload} compact />
  </>;
}

function Tasks({ csrf, reload, compact = false }: { csrf: string; reload: number; compact?: boolean }) {
  const { data, error } = useLoad<Row>("/tasks", reload);
  const rows = arr<Row>(data);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [due, setDue] = useState("");
  const [msg, setMsg] = useState("");
  async function create(e: React.FormEvent) {
    e.preventDefault(); setMsg("");
    try {
      await post("/tasks", { title, description, ...(due ? { due_at: new Date(due).toISOString() } : {}) }, csrf);
      setTitle(""); setDescription(""); setMsg("Đã tạo công việc. Tải lại trang để xem cập nhật.");
    } catch (x) { setMsg(x instanceof Error ? x.message : "Không tạo được công việc."); }
  }
  async function status(t: Row, value: string) {
    try { await patch(`/tasks/${String(t.id)}`, { status: value }, csrf); setMsg("Đã cập nhật trạng thái."); }
    catch (x) { setMsg(x instanceof Error ? x.message : "Cập nhật thất bại."); }
  }
  return <section><Heading title={compact ? "Công việc" : "Công việc"} />
    {!compact && <form className="card form-grid" onSubmit={create}>
      <label>Tiêu đề<input required maxLength={160} value={title} onChange={e => setTitle(e.target.value)} /></label>
      <label>Mô tả<textarea maxLength={5000} value={description} onChange={e => setDescription(e.target.value)} /></label>
      <label>Hạn (giờ địa phương rõ ràng)<input type="datetime-local" value={due} onChange={e => setDue(e.target.value)} /></label>
      <button>Tạo công việc cá nhân</button>
    </form>}
    {msg && <Notice>{msg}</Notice>}
    {error ? <Notice>{error}</Notice> : !data ? <Notice>Đang tải…</Notice> :
      rows.length ? <div className="stack">{rows.map(t => <article className="card" key={String(t.id)}>
        <h3>{text(t.title)}</h3><p>{text(t.description)}</p><p>Hạn: {stamp(t.due_at)} · {text(t.status)}</p>
        <select aria-label="Trạng thái" value={text(t.status) || "open"} onChange={e => void status(t, e.target.value)}>
          <option value="open">Mở</option><option value="in_progress">Đang làm</option><option value="done">Hoàn tất</option>
        </select></article>)}</div> : <Empty>Chưa có công việc.</Empty>}
  </section>;
}

function Calendar({ csrf }: { csrf: string }) {
  const { data, error } = useLoad<Row>("/calendar");
  const rows = arr<Row>(data);
  const [title, setTitle] = useState(""); const [start, setStart] = useState(""); const [end, setEnd] = useState("");
  const [msg, setMsg] = useState("");
  async function add(e: React.FormEvent) {
    e.preventDefault();
    try { await post("/calendar", { title, start_at: new Date(start).toISOString(), ...(end ? { end_at: new Date(end).toISOString() } : {}) }, csrf); setMsg("Đã tạo sự kiện."); }
    catch (x) { setMsg(x instanceof Error ? x.message : "Không tạo được sự kiện."); }
  }
  return <><Heading title="Lịch" />
    <form className="card form-grid" onSubmit={add}>
      <label>Tiêu đề<input required value={title} onChange={e => setTitle(e.target.value)} /></label>
      <label>Bắt đầu<input type="datetime-local" required value={start} onChange={e => setStart(e.target.value)} /></label>
      <label>Kết thúc (không bắt buộc)<input type="datetime-local" value={end} onChange={e => setEnd(e.target.value)} /></label><button>Tạo sự kiện</button>
    </form>
    {msg && <Notice>{msg}</Notice>}{error ? <Notice>{error}</Notice> : !data ? <Notice>Đang tải…</Notice> :
      rows.length ? <div className="stack">{rows.map(r => <article className="card" key={String(r.id)}><h3>{text(r.title)}</h3><p>{stamp(r.start_at)} — {stamp(r.end_at)}</p></article>)}</div> : <Empty>Lịch trống.</Empty>}
  </>;
}

function Chat({ csrf }: { csrf: string }) {
  const { data, error } = useLoad<Row>("/conversations");
  const conversations = arr<Row>(data);
  const [id, setId] = useState(""); const [messages, setMessages] = useState<Row[]>([]);
  const [title, setTitle] = useState(""); const [body, setBody] = useState(""); const [msg, setMsg] = useState("");
  useEffect(() => {
    if (!id) { setMessages([]); return; }
    const c = new AbortController();
    fetch(`/api/conversations/${id}/messages`, { credentials: "same-origin", signal: c.signal })
      .then(r => r.json()).then(x => { if (!c.signal.aborted) setMessages(arr<Row>(x)); })
      .catch(() => { if (!c.signal.aborted) setMsg("Không tải được tin nhắn."); });
    return () => c.abort();
  }, [id]);
  async function send(e: React.FormEvent) {
    e.preventDefault();
    try { await post(`/conversations/${id}/messages`, { text: body }, csrf); setBody(""); setMsg("Đã gửi tin nhắn."); }
    catch (x) { setMsg(x instanceof Error ? x.message : "Gửi thất bại."); }
  }
  async function create(e: React.FormEvent) {
    e.preventDefault();
    try {
      const c = await post<Row>("/conversations", { title, member_ids: [] }, csrf);
      setTitle(""); setId(text(c.id)); setMsg("Đã tạo cuộc trò chuyện.");
    } catch (x) { setMsg(x instanceof Error ? x.message : "Không tạo được cuộc trò chuyện."); }
  }
  return <><Heading title="Trò chuyện" />
    <form className="card inline" onSubmit={create}><label>Tên nhóm<input required value={title} onChange={e => setTitle(e.target.value)} /></label><button>Tạo nhóm</button></form>
    {error && <Notice>{error}</Notice>}
    <label>Cuộc trò chuyện<select value={id} onChange={e => setId(e.target.value)}><option value="">Chọn nhóm</option>{conversations.map(c => <option key={String(c.id)} value={String(c.id)}>{text(c.title)}</option>)}</select></label>
    {id && <><div className="stack">{messages.map(m => <article className="card" key={String(m.id)}><strong>{text(m.sender_name)}</strong><p>{text(m.text)}</p><small>{stamp(m.created_at)}</small></article>)}</div>
      <form className="inline" onSubmit={send}><label>Tin nhắn<input required value={body} onChange={e => setBody(e.target.value)} /></label><button>Gửi</button></form></>}
    {msg && <Notice>{msg}</Notice>}
  </>;
}

function Courses({ csrf }: { csrf: string }) {
  const { data, error } = useLoad<Row>("/courses");
  const courses = arr<Row>(data);
  const [id, setId] = useState(""); const [assignments, setAssignments] = useState<Row[]>([]);
  const [materials, setMaterials] = useState<Row[]>([]); const [body, setBody] = useState(""); const [msg, setMsg] = useState("");
  useEffect(() => {
    if (!id) return;
    const c = new AbortController();
    Promise.all([`/courses/${id}/assignments`, `/courses/${id}/materials`].map(p =>
      fetch(`/api${p}`, { credentials: "same-origin", signal: c.signal }).then(r => r.json())))
      .then(([a, m]) => { if (!c.signal.aborted) { setAssignments(arr<Row>(a)); setMaterials(arr<Row>(m)); } })
      .catch(() => { if (!c.signal.aborted) setMsg("Không tải được nội dung khóa học."); });
    return () => c.abort();
  }, [id]);
  async function submit(a: Row) {
    try { await post(`/assignments/${String(a.id)}/submissions`, { body }, csrf); setBody(""); setMsg("Đã nộp bài."); }
    catch (e) { setMsg(e instanceof Error ? e.message : "Nộp bài thất bại."); }
  }
  async function feedback(s: Row) {
    const value = prompt("Nhập phản hồi:");
    if (value === null) return;
    try { await post(`/submissions/${String(s.id)}/feedback`, { feedback: value }, csrf); setMsg("Đã gửi phản hồi."); }
    catch (e) { setMsg(e instanceof Error ? e.message : "Gửi phản hồi thất bại."); }
  }
  return <><Heading title="Khóa học" />
    {error && <Notice>{error}</Notice>}
    <label>Khóa học<select value={id} onChange={e => setId(e.target.value)}><option value="">Chọn khóa học</option>{courses.map(c => <option key={String(c.id)} value={String(c.id)}>{text(c.name || c.title)}</option>)}</select></label>
    {id && <><h2>Tài liệu</h2>{materials.map(m => <article className="card" key={String(m.id)}><h3>{text(m.title)}</h3><p>{text(m.body)}</p></article>)}
      <h2>Bài tập</h2>{assignments.map(a => <article className="card" key={String(a.id)}>
        <h3>{text(a.title)}</h3><p>{text(a.description)} · Hạn {stamp(a.due_at)}</p>
        <form className="inline" onSubmit={e => { e.preventDefault(); void submit(a); }}><label>Bài làm<textarea required value={body} onChange={e => setBody(e.target.value)} /></label><button>Nộp bài</button></form>
        {arr<Row>(a.submissions).map(s => <div key={String(s.id)}><p>{text(s.body)} · Phản hồi: {text(s.feedback) || "Chưa có"}</p><button onClick={() => void feedback(s)}>Phản hồi</button></div>)}
      </article>)}</>}
    {msg && <Notice>{msg}</Notice>}
  </>;
}

function Announcements({ csrf }: { csrf: string }) {
  const { data, error } = useLoad<Row>("/announcements");
  const rows = arr<Row>(data); const [title, setTitle] = useState(""); const [body, setBody] = useState(""); const [msg, setMsg] = useState("");
  async function ack(a: Row) { try { await post(`/announcements/${String(a.id)}/ack`, {}, csrf); setMsg("Đã xác nhận."); } catch (e) { setMsg(e instanceof Error ? e.message : "Thất bại."); } }
  return <><Heading title="Thông báo" />
    <form className="card form-grid" onSubmit={async e => {
      e.preventDefault();
      try { await post("/announcements", { title, text: body }, csrf); setTitle(""); setBody(""); setMsg("Đã đăng thông báo."); }
      catch (x) { setMsg(x instanceof Error ? x.message : "Không đăng được."); }
    }}><label>Tiêu đề<input required maxLength={160} value={title} onChange={e => setTitle(e.target.value)} /></label>
      <label>Nội dung<textarea required maxLength={10000} value={body} onChange={e => setBody(e.target.value)} /></label><button>Đăng</button></form>
    {msg && <Notice>{msg}</Notice>}{error ? <Notice>{error}</Notice> : !data ? <Notice>Đang tải…</Notice> : rows.map(a =>
      <article className="card" key={String(a.id)}><h3>{text(a.title)}</h3><p>{text(a.text)}</p><small>{stamp(a.published_at)}</small>
        {!a.acknowledged_at && <button onClick={() => void ack(a)}>Xác nhận đã đọc</button>}</article>)}
  </>;
}

function Directory() {
  const [q, setQ] = useState(""); const [rows, setRows] = useState<Row[] | null>(null); const [error, setError] = useState("");
  useEffect(() => {
    const c = new AbortController();
    const timer = setTimeout(() => fetch(`/api/directory/users?q=${encodeURIComponent(q.slice(0, 80))}`, { credentials: "same-origin", signal: c.signal })
      .then(r => r.json()).then(x => { if (!c.signal.aborted) setRows(arr<Row>(x)); })
      .catch(() => { if (!c.signal.aborted) { setRows([]); setError("Danh bạ không khả dụng."); } }), 180);
    return () => { clearTimeout(timer); c.abort(); };
  }, [q]);
  return <><Heading title="Danh bạ" /><label>Tìm kiếm<input maxLength={80} value={q} onChange={e => setQ(e.target.value)} /></label>
    {error ? <Notice>{error}</Notice> : !rows ? <Notice>Đang tìm…</Notice> : rows.length ? rows.map(r => <article className="card" key={String(r.id)}>{text(r.display_name)}</article>) : <Empty>Không có kết quả.</Empty>}
  </>;
}

function Notifications({ csrf }: { csrf: string }) {
  const { data, error } = useLoad<Row>("/notifications");
  const rows = arr<Row>(data); const [busy, setBusy] = useState("");
  return <><Heading title="Hộp thông báo" />{error ? <Notice>{error}</Notice> : !data ? <Notice>Đang tải…</Notice> :
    rows.length ? rows.map(n => <article className="card inline" key={String(n.id)}><div><b>{text(n.kind)}</b><p>{stamp(n.created_at)}</p></div>
      {!n.read_at && <button disabled={busy === String(n.id)} onClick={async () => {
        setBusy(String(n.id));
        try { await post(`/notifications/${String(n.id)}/read`, {}, csrf); }
        catch { /* Keep item visible; retry is safe because endpoint is idempotent. */ }
        finally { setBusy(""); }
      }}>Đánh dấu đã đọc</button>}</article>) : <Empty>Không có thông báo.</Empty>}</>;
}

function Copilot({ csrf }: { csrf: string }) {
  const [input, setInput] = useState(""); const [draft, setDraft] = useState<Row | null>(null);
  const [reply, setReply] = useState(""); const [error, setError] = useState(""); const [busy, setBusy] = useState(false);
  async function send(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setError(""); setDraft(null);
    try { const d = await post<Row>("/copilot/draft", { text: input }, csrf); setDraft(d); setReply(text(d.title)); }
    catch { setError("Trợ lý không khả dụng. Bạn vẫn có thể thao tác thủ công."); }
    finally { setBusy(false); }
  }
  return <><Heading title="Trợ lý" subtitle="Bản nháp chỉ thực hiện sau khi bạn xác nhận." />
    <form className="card" onSubmit={send}><label>Yêu cầu<textarea required maxLength={2000} value={input} onChange={e => setInput(e.target.value)} /></label><button disabled={busy}>Tạo bản nháp</button></form>
    {error && <Notice>{error}</Notice>}{draft && <article className="card"><p>{text(draft.provider) === "fixture" ? "Fixture demo · " : ""}{text(draft.action)}</p>
      <label>Tiêu đề<input value={reply} onChange={e => setReply(e.target.value)} /></label>
      <label>Mô tả<textarea value={text(draft.description)} readOnly /></label>
      <button disabled={busy} onClick={async () => {
        try { const updated = await patch<Row>(`/copilot/drafts/${String(draft.id)}`, { title: reply, description: text(draft.description), due_at: draft.due_at ?? null, version: draft.version }, csrf); setDraft(updated); }
        catch { setError("Không lưu được bản nháp."); }
      }}>Lưu chỉnh sửa</button>
      <button disabled={busy || text(draft.status) !== "pending"} onClick={async () => {
        try { const done = await post<Row>(`/copilot/drafts/${String(draft.id)}/confirm`, {version: draft.version}, csrf); setDraft(done); }
        catch { setError("Không xác nhận được bản nháp."); }
      }}>Xác nhận thực hiện</button>
    </article>}</>;
}

function Heading({ title, subtitle }: { title: string; subtitle?: string }) {
  return <header className="heading"><p className="eyebrow">DIGITAL ACADEMY</p><h1>{title}</h1>{subtitle && <p>{subtitle}</p>}</header>;
}
function Notice({ children }: { children: React.ReactNode }) { return <p className="notice" role="status">{children}</p>; }
function Empty({ children }: { children: React.ReactNode }) { return <p className="empty">{children}</p>; }

createRoot(document.getElementById("root")!).render(<React.StrictMode><App /></React.StrictMode>);
