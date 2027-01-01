import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";
import {registerStaticServiceWorker,usePwaInstall,useLocalNotifications} from "./pwa";
void registerStaticServiceWorker();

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
  const pwa=usePwaInstall();const notices=useLocalNotifications();const [deviceAlerts,setDeviceAlerts]=useState(false);
  const [runtime, setRuntime] = useState<Runtime | null>(null);
  const [session, setSession] = useState<Session | null>(null);
  const [error, setError] = useState("");
  const [page, setPage] = useState("home");
  const [refresh, setRefresh] = useState(0);
  const [copilotInput,setCopilotInput]=useState(""); const [copilotSource,setCopilotSource]=useState("");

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

  useEffect(()=>{
    if(!session||!deviceAlerts||notices.permission!=="granted")return;
    let last:Set<string>|null=null,active=true;
    const check=async()=>{try{const all=await get<Row[]>("/notifications");if(!active)return;const unread=new Set(all.filter(x=>!x.read_at).map(x=>text(x.id)));if(last&&[...unread].some(x=>!last!.has(x))){void navigator.serviceWorker.ready.then(reg=>reg.showNotification("Digital Academy",{body:"Bạn có thông báo mới. Mở ứng dụng để xem.",icon:"/icon.svg"})).catch(()=>{});}last=unread;}catch{}};
    void check();const timer=window.setInterval(()=>void check(),15000);return()=>{active=false;window.clearInterval(timer);};
  },[session?.user.id,deviceAlerts,notices.permission]);
  async function logout() {
    if (session) await post("/auth/logout", {}, session.csrf_token).catch(() => {});
    setSession(null); setPage("home");setCopilotInput("");setCopilotSource("");setDeviceAlerts(false);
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
      {pwa.canInstall&&<button className="quiet" onClick={()=>void pwa.install()}>Cài ứng dụng</button>}{notices.supported&&notices.permission!=="denied"&&<button className="quiet" onClick={async()=>{if(deviceAlerts){setDeviceAlerts(false);return;}const granted=notices.permission==="granted"||await notices.enable()==="granted";setDeviceAlerts(granted);}}>{deviceAlerts?"Tắt thông báo thiết bị":"Bật thông báo thiết bị"}</button>}<button className="quiet" onClick={() => void logout()}>Đăng xuất</button>
    </header>
    <div className="layout">
      <nav aria-label="Điều hướng">{nav.map(([id, label]) =>
        <button key={id} className={page === id ? "active" : ""} onClick={() => { if(id==="copilot"){setCopilotInput("");setCopilotSource("");}setPage(id); }}>{label}</button>)}</nav>
      <main className="content">
        {page === "home" && <Dashboard csrf={session.csrf_token} reload={refresh} profile={runtime.profile} />}
        {page === "chat" && <Chat csrf={session.csrf_token} userId={session.user.id} onCopilot={(value,source)=>{setCopilotInput(value);setCopilotSource(source);setPage("copilot");}} />}
        {page === "tasks" && <Tasks csrf={session.csrf_token} reload={refresh} />}
        {page === "calendar" && <Calendar csrf={session.csrf_token} userId={session.user.id} />}
        {page === "courses" && !office && <Courses csrf={session.csrf_token} role={session.user.role} />}
        {page === "announcements" && office && <Announcements csrf={session.csrf_token} />}
        {page === "directory" && <Directory csrf={session.csrf_token} role={session.user.role} />}
        {page === "notifications" && <Notifications csrf={session.csrf_token} runtime={runtime} user={session.user} />}
        {page === "copilot" && <Copilot csrf={session.csrf_token} initialText={copilotInput} initialSource={copilotSource} mode={runtime.ai_mode||"disabled"} />}
      </main>
    </div>
  </div>;
}

function Login({ onLogin }: { onLogin: (s: Session) => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);const [activation,setActivation]=useState(false),[code,setCode]=useState(""),[result,setResult]=useState("");
  async function submit(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setError("");
    try { if(activation){await post("/auth/activate",{code,password},"");setCode("");setPassword("");setActivation(false);setResult("Kích hoạt thành công. Hãy đăng nhập bằng tài khoản đã cấp.");}else onLogin(await post<Session>("/auth/login", { username, password }, "")); }
    catch (x) { setError(x instanceof Error ? x.message : "Đăng nhập thất bại."); }
    finally { setBusy(false); }
  }
  return <main className="center"><form className="card login" onSubmit={submit}>
    <p className="eyebrow">DIGITAL ACADEMY</p><h1>{activation?"Kích hoạt tài khoản":"Đăng nhập"}</h1>
    {activation?<label>Mã kích hoạt<input type="password" autoComplete="one-time-code" minLength={43} maxLength={43} required value={code} onChange={e=>setCode(e.target.value)}/></label>:<label>Tài khoản<input autoComplete="username" required value={username} onChange={e => setUsername(e.target.value)} /></label>}
    <label>{activation?"Mật khẩu mới":"Mật khẩu"}<input type="password" autoComplete={activation?"new-password":"current-password"} minLength={activation?10:1} required value={password} onChange={e => setPassword(e.target.value)} /></label>
    {result&&<Notice>{result}</Notice>}{error && <p role="alert">{error}</p>}<button disabled={busy}>{busy?"Đang xử lý…":activation?"Kích hoạt":"Đăng nhập"}</button><button type="button" className="quiet" onClick={()=>{setActivation(x=>!x);setCode("");setPassword("");setError("");setResult("");}}>{activation?"Về đăng nhập":"Nhập mã kích hoạt"}</button>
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
  const [tick,bump]=useState(0);
  const { data, error } = useLoad<Row>("/tasks", reload+tick);
  const rows = arr<Row>(data);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [due, setDue] = useState("");
  const [msg, setMsg] = useState("");
  async function create(e: React.FormEvent) {
    e.preventDefault(); setMsg("");
    try {
      await post("/tasks", { title, description, ...(due ? { due_at: new Date(due).toISOString() } : {}) }, csrf);
      setTitle(""); setDescription(""); bump(x=>x+1);setMsg("Đã tạo công việc.");
    } catch (x) { setMsg(x instanceof Error ? x.message : "Không tạo được công việc."); }
  }
  async function status(t: Row, value: string) {
    try { await patch(`/tasks/${String(t.id)}`, { status: value }, csrf); bump(x=>x+1);setMsg("Đã cập nhật trạng thái."); }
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

function Calendar({ csrf,userId }: { csrf: string;userId:string }) {
  const {data:groups}=useLoad<Row[]>("/directory/groups");const [groupId,setGroupId]=useState("");
  const [remindTitle,setRemindTitle]=useState(""),[remindAt,setRemindAt]=useState("");
  const [tick,bump]=useState(0);
  const { data, error } = useLoad<Row>("/calendar",tick);
  const rows = arr<Row>(data);
  const {data:reminders}=useLoad<Row[]>("/reminders",tick);
  const [title, setTitle] = useState(""); const [start, setStart] = useState(""); const [end, setEnd] = useState("");
  const [msg, setMsg] = useState("");
  async function add(e: React.FormEvent) {
    e.preventDefault();
    try { await post("/calendar", { title, ...(groupId?{group_id:groupId}:{}), start_at: new Date(start).toISOString(), ...(end ? { end_at: new Date(end).toISOString() } : {}) }, csrf); bump(x=>x+1);setMsg("Đã tạo sự kiện."); }
    catch (x) { setMsg(x instanceof Error ? x.message : "Không tạo được sự kiện."); }
  }
  return <><Heading title="Lịch" />
    <form className="card form-grid" onSubmit={add}>
      <label>Tiêu đề<input required value={title} onChange={e => setTitle(e.target.value)} /></label>
      <label>Bắt đầu<input type="datetime-local" required value={start} onChange={e => setStart(e.target.value)} /></label>
      <label>Kết thúc (không bắt buộc)<input type="datetime-local" value={end} onChange={e => setEnd(e.target.value)} /></label><label>Lịch<select value={groupId} onChange={e=>setGroupId(e.target.value)}><option value="">Lịch cá nhân</option>{(groups??[]).filter(g=>g.owner_id===userId).map(g=><option key={text(g.id)} value={text(g.id)}>{text(g.name)} (lịch chung)</option>)}</select></label><button>Tạo sự kiện</button>
    </form>
    {msg && <Notice>{msg}</Notice>}{error ? <Notice>{error}</Notice> : !data ? <Notice>Đang tải…</Notice> :
      rows.length ? <div className="stack">{rows.map(r => <article className="card" key={String(r.id)}><h3>{text(r.title)}</h3><p>{r.group_id?"Lịch chung":"Lịch cá nhân / hạn việc"} · {stamp(r.start_at)} — {stamp(r.end_at)}</p></article>)}</div> : <Empty>Lịch trống.</Empty>}
    <h2>Nhắc việc cá nhân</h2><form className="card form-grid" onSubmit={async e=>{e.preventDefault();try{await post("/reminders",{title:remindTitle,remind_at:new Date(remindAt).toISOString()},csrf);setRemindTitle("");setRemindAt("");bump(x=>x+1);}catch(x){setMsg(x instanceof Error?x.message:"Không tạo được nhắc việc");}}}><label>Nhắc việc<input required value={remindTitle} onChange={e=>setRemindTitle(e.target.value)}/></label><label>Thời gian<input type="datetime-local" required value={remindAt} onChange={e=>setRemindAt(e.target.value)}/></label><button>Thêm nhắc việc</button></form>{(reminders??[]).map(r=><article className="card" key={text(r.id)}>{text(r.title)} · {stamp(r.remind_at)} {r.due?"(đến hạn)":""}</article>)}
  </>;
}

function Chat({ csrf, userId, onCopilot }: { csrf: string; userId: string; onCopilot:(value:string,source:string)=>void }) {
  const [tick, setTick] = useState(0);
  const { data: conversationData, error } = useLoad<Row>("/conversations", tick);
  const { data: directoryData } = useLoad<Row>("/directory/users");
  const conversations = arr<Row>(conversationData);
  const people = arr<Row>(directoryData).filter(p => p.id !== userId);
  const [id, setId] = useState("");
  const [messages, setMessages] = useState<Row[] | null>(null);
  const [title, setTitle] = useState("");
  const [members, setMembers] = useState<string[]>([]);
  const [body, setBody] = useState("");
  const [notice, setNotice] = useState("");
  const [errorText, setErrorText] = useState("");
  const [busy, setBusy] = useState(false);
  const [live,setLive]=useState(false);

  useEffect(() => {
    if (!id) { setMessages([]);setLive(false); return; }
    const c = new AbortController();
    setMessages(null);
    const load = () => fetch(`/api/conversations/${encodeURIComponent(id)}/messages`, {
      credentials: "same-origin", signal: c.signal
    }).then(async r => {
      const result = await r.json();
      if (!r.ok) {if([401,403,404].includes(r.status))setMessages([]);throw new Error(result.detail || "Không tải được tin nhắn.");}
      if (!c.signal.aborted) setMessages(arr<Row>(result));
    });
    void load().catch(e => { if (!c.signal.aborted) setErrorText(e.message); });
    const refresh=()=>void load().catch(e=>{if(!c.signal.aborted)setErrorText(e.message);});
    const scheme=location.protocol==='https:'?'wss:':'ws:';
    const socket=new WebSocket(`${scheme}//${location.host}/api/conversations/${encodeURIComponent(id)}/ws`);
    socket.onopen=()=>{if(!c.signal.aborted){setLive(true);refresh();}};
    socket.onmessage=event=>{try{if(JSON.parse(event.data).type==='conversation.changed')refresh();}catch{}};
    socket.onclose=event=>{if(!c.signal.aborted){setLive(false);if(event.code===1008)setMessages([]);}};
    socket.onerror=()=>{if(!c.signal.aborted)setLive(false);};
    const timer=window.setInterval(refresh,4000);
    return () => { c.abort();window.clearInterval(timer);socket.close();setLive(false); };
  }, [id, tick]);

  async function create(e: React.FormEvent) {
    e.preventDefault();
    if (!members.length) { setErrorText("Chọn ít nhất một thành viên."); return; }
    setBusy(true); setErrorText(""); setNotice("");
    try {
      const created = await post<Row>("/conversations", {
        title: title.trim(), member_ids: members
      }, csrf);
      setTitle(""); setMembers([]);
      setId(text(created.id)); setTick(x => x + 1);
      setNotice("Đã tạo cuộc trò chuyện.");
    } catch (e) {
      setErrorText(e instanceof Error ? e.message : "Không tạo được cuộc trò chuyện.");
    } finally { setBusy(false); }
  }

  async function send(e: React.FormEvent) {
    e.preventDefault();
    if (!id || !body.trim()) return;
    setBusy(true); setErrorText(""); setNotice("");
    try {
      await post(`/conversations/${encodeURIComponent(id)}/messages`, { text: body.trim() }, csrf);
      setBody("");
      setTick(x => x + 1);
    } catch (e) {
      setErrorText(e instanceof Error ? e.message : "Gửi tin nhắn thất bại.");
    } finally { setBusy(false); }
  }

  return <>
    <Heading title="Trò chuyện" />
    <form className="card form-grid" onSubmit={create}>
      <h2>Tạo nhóm trò chuyện</h2>
      <label>Tên nhóm<input required maxLength={160} value={title}
        onChange={e => setTitle(e.target.value)} /></label>
      <fieldset className="member-picker">
        <legend>Thành viên</legend>
        {people.map(person => {
          const personId = text(person.id);
          return <label className="member-option" key={personId}>
            <input type="checkbox" checked={members.includes(personId)} disabled={busy}
              onChange={e => setMembers(current => e.target.checked
                ? [...current, personId] : current.filter(x => x !== personId))} />
            {text(person.display_name)}
          </label>;
        })}
      </fieldset>
      <button disabled={busy || !members.length}>{busy ? "Đang tạo…" : "Tạo nhóm"}</button>
    </form>

    {error && <Notice>{error}</Notice>}
    {errorText && <p role="alert">{errorText}</p>}
    {notice && <Notice>{notice}</Notice>}
    {error ? null : !conversationData ? <Notice>Đang tải cuộc trò chuyện…</Notice> :
      <label>Cuộc trò chuyện
        <select value={id} disabled={busy} onChange={e => { setId(e.target.value); setErrorText(""); }}>
          <option value="">Chọn nhóm</option>
          {conversations.map(c =>
            <option key={text(c.id)} value={text(c.id)}>{text(c.title)}</option>)}
        </select>
      </label>}
    {id&&<small>{live?"Cập nhật trực tiếp":"Cập nhật định kỳ"}</small>}
    {id && (messages === null ? <Notice>Đang tải tin nhắn…</Notice> :
      <div className="stack">{messages.map(m =>
        <article className="card" key={text(m.id)}>
          <strong>{text(m.sender_name)}</strong><p>{text(m.text)}</p>
          <small>{stamp(m.created_at)}</small><button className="quiet" onClick={()=>onCopilot(text(m.text),id)}>Tạo việc với AI</button>
        </article>)}</div>)}
    {id && <ParentFiles csrf={csrf} kind="conversation" id={id} canUpload/>}
    {id && <form className="inline" onSubmit={send}>
      <label>Tin nhắn<input required maxLength={10000} value={body} disabled={busy}
        onChange={e => setBody(e.target.value)} /></label>
      <button disabled={busy || !body.trim()}>{busy ? "Đang gửi…" : "Gửi"}</button>
    </form>}
  </>;
}

function Courses({ csrf, role }: { csrf: string; role: string }) {
  const { data, error } = useLoad<Row>("/courses");
  const courses = arr<Row>(data);
  const [courseId, setCourseId] = useState("");
  const [materials, setMaterials] = useState<Row[]>([]);
  const [assignments, setAssignments] = useState<Row[]>([]);
  const [submissions, setSubmissions] = useState<Record<string, Row[]>>({});
  const [materialTitle, setMaterialTitle] = useState("");
  const [materialBody, setMaterialBody] = useState("");
  const [assignmentTitle, setAssignmentTitle] = useState("");
  const [assignmentDescription, setAssignmentDescription] = useState("");
  const [assignmentDue, setAssignmentDue] = useState("");
  const [submissionBody, setSubmissionBody] = useState<Record<string, string>>({});
  const [feedback, setFeedback] = useState<Record<string, string>>({});
  const [grade, setGrade] = useState<Record<string, string>>({});
  const [message, setMessage] = useState("");
  const [loadError, setLoadError] = useState("");
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    if (!courseId) {
      setMaterials([]); setAssignments([]); setSubmissions({}); return;
    }
    const c = new AbortController();
    let active = true;
    const refresh = async () => {
      try {
        const [m, a] = await Promise.all([
          fetch(`/api/courses/${encodeURIComponent(courseId)}/materials`, {
            credentials: "same-origin", signal: c.signal
          }).then(async r => {
            const x = await r.json(); if (!r.ok) throw new Error(x.detail || "Tải tài liệu thất bại."); return arr<Row>(x);
          }),
          fetch(`/api/courses/${encodeURIComponent(courseId)}/assignments`, {
            credentials: "same-origin", signal: c.signal
          }).then(async r => {
            const x = await r.json(); if (!r.ok) throw new Error(x.detail || "Tải bài tập thất bại."); return arr<Row>(x);
          })
        ]);
        if (!active) return;
        setMaterials(m); setAssignments(a); setLoadError(""); setLoaded(true);
        if (role === "teacher" || role === "student") {
          const pairs = await Promise.all(a.map(async item => {
            const rows = await fetch(`/api/assignments/${encodeURIComponent(String(item.id))}/submissions`, {
              credentials: "same-origin", signal: c.signal
            }).then(async r => {
              const x = await r.json(); if (!r.ok) throw new Error(x.detail || "Tải bài nộp thất bại."); return arr<Row>(x);
            });
            return [String(item.id), rows] as const;
          }));
          if (active) setSubmissions(Object.fromEntries(pairs));
        }
      } catch (e) {
        if (active && !c.signal.aborted) {
          setMaterials([]); setAssignments([]); setSubmissions({});
          setLoadError(e instanceof Error ? e.message : "Không tải được dữ liệu khóa học.");
        }
      }
    };
    void refresh();
    const timer = window.setInterval(() => { if (active) setTick(x => x + 1); }, 10000);
    return () => { active = false; c.abort(); window.clearInterval(timer); };
  }, [courseId, role, tick]);

  async function mutate(action: () => Promise<void>) {
    setBusy(true); setMessage("");
    try { await action(); setTick(x => x + 1); }
    catch (e) { setMessage(e instanceof Error ? e.message : "Thao tác thất bại."); }
    finally { setBusy(false); }
  }

  return <section className="stack">
    <Heading title="Khóa học" />
    {error && <Notice>{error}</Notice>}
    {data === null ? <Notice>Đang tải khóa học…</Notice> : courses.length === 0
      ? <Empty>Không có khóa học được cấp quyền.</Empty>
      : <label>Khóa học<select value={courseId} disabled={busy}
          onChange={e => { setCourseId(e.target.value); setLoaded(false); setMaterials([]);setAssignments([]);setSubmissions({});setLoadError(""); setMessage(""); }}>
          <option value="">Chọn khóa học</option>
          {courses.map(c => <option key={text(c.id)} value={text(c.id)}>{text(c.name)}</option>)}
        </select></label>}
    {message && <Notice>{message}</Notice>}
    {courseId && (loadError ? <p role="alert">{loadError}</p> :
      !loaded ? <Notice>Đang tải tài liệu và bài tập…</Notice> : null)}
    {courseId && !loadError && loaded && <>
      <ParentFiles csrf={csrf} kind="course" id={courseId} canUpload={role === "teacher"}/>
      <section className="stack"><h2>Tài liệu</h2>
        {materials.length ? materials.map(m => <article className="card" key={text(m.id)}>
          <h3>{text(m.title)}</h3><p>{text(m.body)}</p>
        </article>) : <Empty>Chưa có tài liệu.</Empty>}
      </section>

      {role === "teacher" && <form className="card form-grid" onSubmit={e => {
        e.preventDefault();
        void mutate(async () => {
          await post(`/courses/${encodeURIComponent(courseId)}/materials`,
            { title: materialTitle.trim(), body: materialBody.trim() }, csrf);
          setMaterialTitle(""); setMaterialBody("");
        });
      }}>
        <h2>Đăng tài liệu</h2>
        <label>Tiêu đề<input required maxLength={160} value={materialTitle} disabled={busy}
          onChange={e => setMaterialTitle(e.target.value)} /></label>
        <label>Nội dung<textarea maxLength={10000} value={materialBody} disabled={busy}
          onChange={e => setMaterialBody(e.target.value)} /></label>
        <button disabled={busy}>Đăng tài liệu</button>
      </form>}

      <section className="stack"><h2>Bài tập</h2>
        {assignments.length ? assignments.map(a => {
          const aid = text(a.id);
          const rows = submissions[aid] ?? [];
          return <article className="card" key={aid}>
            <h3>{text(a.title)}</h3><p>{text(a.description)}</p>
            <p>Hạn: {stamp(a.due_at)}</p>
            {role === "student" && (rows.length ? rows.map(s => <div key={text(s.id)}>
              <h4>Bài đã nộp</h4><p>{text(s.body)}</p>
              <p>Phản hồi: {text(s.feedback) || "Chưa có phản hồi"}</p>
              {text(s.grade) && <p>Điểm: {text(s.grade)}</p>}
            </div>) : <form onSubmit={e => {
              e.preventDefault();
              void mutate(async () => {
                await post(`/assignments/${encodeURIComponent(aid)}/submissions`,
                  { body: (submissionBody[aid] ?? "").trim() }, csrf);
                setSubmissionBody(v => ({ ...v, [aid]: "" }));
              });
            }}>
              <label>Bài làm<textarea required maxLength={10000} disabled={busy}
                value={submissionBody[aid] ?? ""}
                onChange={e => setSubmissionBody(v => ({ ...v, [aid]: e.target.value }))} /></label>
              <button disabled={busy}>Nộp bài</button>
            </form>)}
            {role === "teacher" && (rows.length ? rows.map(s => <form key={text(s.id)}
              className="card" onSubmit={e => {
                e.preventDefault();
                void mutate(() => post(`/submissions/${encodeURIComponent(text(s.id))}/feedback`,
                  { feedback: (feedback[text(s.id)] ?? text(s.feedback)).trim(), grade: grade[text(s.id)] ?? (text(s.grade) || null) }, csrf)
                  .then(() => undefined));
              }}>
              <h4>Bài nộp · {text(s.author_id)}</h4><p>{text(s.body)}</p>
              <label>Phản hồi<textarea required maxLength={10000} disabled={busy}
                value={feedback[text(s.id)] ?? text(s.feedback)}
                onChange={e => setFeedback(v => ({ ...v, [text(s.id)]: e.target.value }))} /></label>
              <label>Điểm (không bắt buộc)<input maxLength={40} disabled={busy}
                value={grade[text(s.id)] ?? text(s.grade)}
                onChange={e => setGrade(v => ({ ...v, [text(s.id)]: e.target.value }))} /></label>
              <button disabled={busy}>Lưu phản hồi</button>
            </form>) : <Empty>Chưa có bài nộp.</Empty>)}
          </article>;
        }) : <Empty>Chưa có bài tập.</Empty>}
      </section>

      {role === "teacher" && <form className="card form-grid" onSubmit={e => {
        e.preventDefault();
        void mutate(async () => {
          const dueAt = assignmentDue ? new Date(assignmentDue).toISOString() : null;
          await post(`/courses/${encodeURIComponent(courseId)}/assignments`, {
            title: assignmentTitle.trim(), description: assignmentDescription.trim(), due_at: dueAt
          }, csrf);
          setAssignmentTitle(""); setAssignmentDescription(""); setAssignmentDue("");
        });
      }}>
        <h2>Tạo bài tập</h2>
        <label>Tiêu đề<input required maxLength={160} value={assignmentTitle} disabled={busy}
          onChange={e => setAssignmentTitle(e.target.value)} /></label>
        <label>Mô tả<textarea maxLength={10000} value={assignmentDescription} disabled={busy}
          onChange={e => setAssignmentDescription(e.target.value)} /></label>
        <label>Hạn (giờ địa phương)<input type="datetime-local" value={assignmentDue} disabled={busy}
          onChange={e => setAssignmentDue(e.target.value)} /></label>
        <button disabled={busy}>Đăng bài tập</button>
      </form>}
    </>}
  </section>;
}

function Announcements({ csrf }: { csrf: string }) {
  const [tick,bump]=useState(0);
  const { data, error } = useLoad<Row>("/announcements",tick);
  const rows = arr<Row>(data); const [title, setTitle] = useState(""); const [body, setBody] = useState(""); const [msg, setMsg] = useState("");
  async function ack(a: Row) { try { await post(`/announcements/${String(a.id)}/ack`, {}, csrf); bump(x=>x+1);setMsg("Đã xác nhận."); } catch (e) { setMsg(e instanceof Error ? e.message : "Thất bại."); } }
  return <><Heading title="Thông báo" />
    <form className="card form-grid" onSubmit={async e => {
      e.preventDefault();
      try { await post("/announcements", { title, text: body }, csrf); setTitle(""); setBody(""); bump(x=>x+1);setMsg("Đã đăng thông báo."); }
      catch (x) { setMsg(x instanceof Error ? x.message : "Không đăng được."); }
    }}><label>Tiêu đề<input required maxLength={160} value={title} onChange={e => setTitle(e.target.value)} /></label>
      <label>Nội dung<textarea required maxLength={10000} value={body} onChange={e => setBody(e.target.value)} /></label><button>Đăng</button></form>
    {msg && <Notice>{msg}</Notice>}{error ? <Notice>{error}</Notice> : !data ? <Notice>Đang tải…</Notice> : rows.map(a =>
      <article className="card" key={String(a.id)}><h3>{text(a.title)}</h3><p>{text(a.body || a.text)}</p><small>{stamp(a.created_at || a.published_at)}</small>
        {!a.acknowledged_at && <button onClick={() => void ack(a)}>Xác nhận đã đọc</button>}</article>)}
  </>;
}

function ParentFiles({csrf,kind,id,canUpload}:{csrf:string;kind:"conversation"|"course";id:string;canUpload:boolean}) {
  const [tick,bump]=useState(0),[message,setMessage]=useState("");
  const path=`/files?parent_type=${kind}&parent_id=${encodeURIComponent(id)}`;
  const {data,error}=useLoad<Row[]>(path,tick);
  return <section className="card"><h3>Tệp đính kèm</h3>
    {error && <Notice>{error}</Notice>}{message && <Notice>{message}</Notice>}
    {(data??[]).map(f=><p key={text(f.id)}><a href={`/api/files/${encodeURIComponent(text(f.id))}`} download>{text(f.name)}</a> · {String(f.size_bytes)} byte</p>)}
    {canUpload && <form className="inline" onSubmit={async e=>{e.preventDefault();const form=e.currentTarget;const fd=new FormData(form);fd.append("parent_type",kind);fd.append("parent_id",id);try{await api("/files",{method:"POST",body:fd},csrf);form.reset();bump(v=>v+1);setMessage("Đã tải lên");}catch(x){setMessage(x instanceof Error?x.message:"Tải lên thất bại");}}}>
      <label>Tệp mẫu<input name="file" type="file" required accept={kind==="course"?".txt,.pdf,.png,.jpg,.jpeg,.zip":".txt,.pdf,.png,.jpg,.jpeg"}/></label><button>Tải lên</button>
    </form>}
  </section>;
}
function AdminAccounts({csrf}:{csrf:string}) {
 const [tick,bump]=useState(0),[busy,setBusy]=useState(false),[notice,setNotice]=useState(""),[issued,setIssued]=useState<Row|null>(null);
 const {data,error}=useLoad<Row[]>("/directory/admin/users",tick);
 async function update(actor:Row,active:boolean){setBusy(true);setNotice("");setIssued(null);try{await patch(`/directory/users/${text(actor.id)}`,{active},csrf);bump(x=>x+1);setNotice("Đã cập nhật trạng thái.");}catch(x){setNotice(x instanceof Error?x.message:"Lỗi cập nhật");}finally{setBusy(false);}}
 async function activate(actor:Row){if(!window.confirm(`Tạo mã kích hoạt mới cho ${text(actor.display_name)}? Phiên cũ và mật khẩu cũ sẽ bị thu hồi.`))return;setBusy(true);setNotice("");setIssued(null);try{const result=await post<Row>(`/directory/users/${text(actor.id)}/enrollment`,{},csrf);setIssued(result);setNotice("Mã chỉ hiện một lần. Chuyển riêng cho người được cấp và không đăng vào nhóm.");}catch(x){setNotice(x instanceof Error?x.message:"Không cấp được mã");}finally{setBusy(false);}}
 return <section className="card stack"><h2>Quản lý tài khoản</h2>{error&&<Notice>{error}</Notice>}{notice&&<Notice>{notice}</Notice>}{issued&&<section className="card"><p>Mã kích hoạt (hết hạn {stamp(issued.expires_at)})</p><code style={{overflowWrap:"anywhere"}}>{text(issued.code)}</code><button onClick={()=>setIssued(null)}>Đã ghi nhận / Ẩn mã</button></section>}
 {(data??[]).map(a=><article className="card" key={text(a.id)}><strong>{text(a.display_name)}</strong><p>{text(a.username)} · {text(a.role)} · {a.active?"Đang hoạt động":"Đã khóa"}</p>{a.role!=="admin"&&<div className="inline"><button disabled={busy} onClick={()=>void update(a,!a.active)}>{a.active?"Khóa tài khoản":"Mở khóa"}</button>{Boolean(a.active)&&<button disabled={busy} onClick={()=>void activate(a)}>Cấp mã kích hoạt / đặt lại</button>}</div>}</article>)}
 </section>;
}

function Directory({csrf,role}:{csrf:string;role:string}) {
  const [q,setQ]=useState(""),[tick,bump]=useState(0),[message,setMessage]=useState(""),[preview,setPreview]=useState<Row|null>(null),[busy,setBusy]=useState(false);
  const {data:rows,error}=useLoad<Row[]>(`/directory/users?q=${encodeURIComponent(q.slice(0,80))}`,tick);
  const {data:groups}=useLoad<Row[]>("/directory/groups");
  async function inspect(e:React.FormEvent<HTMLFormElement>){e.preventDefault();setBusy(true);setPreview(null);setMessage("");try{const f=new FormData(e.currentTarget);setPreview(await api<Row>("/directory/users/import/preview",{method:"POST",body:f},csrf));}catch(x){setMessage(x instanceof Error?x.message:"Không đọc được Excel");}finally{setBusy(false);}}
  async function confirmImport(){if(!preview?.can_confirm)return;setBusy(true);try{await post("/directory/users/import/confirm",{preview_id:preview.id},csrf);setPreview(null);bump(x=>x+1);setMessage("Đã tạo tài khoản; cần đặt mật khẩu riêng trước khi đăng nhập.");}catch(x){setMessage(x instanceof Error?x.message:"Nhập thất bại");}finally{setBusy(false);}}
  return <><Heading title="Danh bạ"/><label>Tìm kiếm<input maxLength={80} value={q} onChange={e=>setQ(e.target.value)}/></label>{error&&<Notice>{error}</Notice>}
    {(rows??[]).map(r=><article className="card" key={text(r.id)}>{text(r.display_name)}</article>)}
    <h2>Đơn vị / Lớp học</h2>{(groups??[]).map(g=><article className="card" key={text(g.id)}>{text(g.name)}{role==="admin"&&<small> · ID {text(g.id)}</small>}</article>)}
    {role==="admin"&&<section className="card"><h2>Nhập tài khoản từ Excel</h2><p>Cột: username, display_name, role, group_ids. Không nhập mật khẩu.</p><form className="inline" onSubmit={inspect}><label>Tệp .xlsx<input type="file" name="file" accept=".xlsx" required disabled={busy}/></label><button disabled={busy}>Xem trước</button></form>
      {preview&&<><h3>Bản xem trước</h3><p>{arr<Row>(preview.rows).length} dòng hợp lệ, {arr<Row>(preview.issues).length} lỗi</p>{arr<Row>(preview.rows).map((r,i)=><p key={i}>{text(r.username)} · {text(r.display_name)} · {text(r.role)}</p>)}{arr<Row>(preview.issues).map((r,i)=><p key={i}>Dòng {String(r.row)}: {text(r.code)}</p>)}<button disabled={busy||!preview.can_confirm} onClick={()=>void confirmImport()}>Xác nhận nhập</button></>}
      {message&&<Notice>{message}</Notice>}</section>}{role==="admin"&&<AdminAccounts csrf={csrf}/>}
  </>;
}

function LivePushSettings({csrf,runtime,user}:{csrf:string;runtime:Runtime;user:User}) {
  const {data:policy}=useLoad<{enabled:boolean;public_key:string|null}>("/push/live/config");
  const [busy,setBusy]=useState(false),[message,setMessage]=useState("");
  const key="academy-live-push:"+runtime.deployment_id;
  const [registered,setRegistered]=useState(false),[other,setOther]=useState(false);
  const supported=window.isSecureContext&&"serviceWorker" in navigator&&"PushManager" in window&&"Notification" in window;
  function record():{account:string;id:string}|null {
    const raw=localStorage.getItem(key);if(!raw)return null;
    const value=JSON.parse(raw);
    if(typeof value.account!=="string"||typeof value.id!=="string"||!/^[0-9a-f-]{36}$/i.test(value.id))throw new Error("Invalid local subscription record");
    return value;
  }
  useEffect(()=>{try{const saved=record();setRegistered(saved?.account===user.id);setOther(!!saved&&saved.account!==user.id);}catch{setMessage("Không đọc được trạng thái thiết bị.");}},[key,user.id]);
  async function enable(){
    if(!supported||!policy?.enabled||!policy.public_key)return;
    setBusy(true);setMessage("");
    let created:PushSubscription|null=null,serverId:string|null=null;
    try{
      const saved=record();if(saved&&saved.account!==user.id)throw new Error("Other account");
      // Check storage before creating a browser subscription.
      localStorage.setItem(key+":check","1");localStorage.removeItem(key+":check");
      if(await Notification.requestPermission()!=="granted")throw new Error("Permission denied");
      const worker=await navigator.serviceWorker.ready;
      const existing=await worker.pushManager.getSubscription();
      const encoded=policy.public_key.replace(/-/g,"+").replace(/_/g,"/");
      const padded=encoded+"=".repeat((4-encoded.length%4)%4);
      const publicKey=Uint8Array.from(atob(padded),c=>c.charCodeAt(0));
      let subscription=existing;
      if(!subscription){subscription=await worker.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:publicKey});created=subscription;}
      const receipt=await post<{id:string}>("/push/live/subscriptions",subscription.toJSON(),csrf);
      serverId=receipt.id;
      localStorage.setItem(key,JSON.stringify({account:user.id,id:receipt.id}));
      setRegistered(true);setMessage("Đã đăng ký. Dịch vụ gửi thật cần được nghiệm thu trên thiết bị.");
    }catch{
      if(serverId)await api("/push/live/subscriptions/"+encodeURIComponent(serverId),{method:"DELETE"},csrf).catch(()=>{});
      if(created)await created.unsubscribe().catch(()=>{});
      setMessage("Không đăng ký được. Kiểm tra quyền thông báo và đăng ký hiện tại.");
    }finally{setBusy(false);}
  }
  async function disable(){
    setBusy(true);setMessage("");
    try{
      const saved=record();if(!saved||saved.account!==user.id)throw new Error("No matching subscription");
      await api("/push/live/subscriptions/"+encodeURIComponent(saved.id),{method:"DELETE"},csrf);
      const worker=await navigator.serviceWorker.getRegistration();
      const subscription=await worker?.pushManager.getSubscription();
      if(subscription)await subscription.unsubscribe();
      localStorage.removeItem(key);setRegistered(false);setMessage("Đã thu hồi quyền gửi trên thiết bị.");
    }catch{setMessage("Chưa thu hồi hoàn toàn. Hãy thử lại.");}
    finally{setBusy(false);}
  }
  if(!policy&&!registered&&!other)return null;
  return <section className="card stack"><h2>Thông báo nền trên điện thoại</h2>
    <p>Chỉ bật trên thiết bị cá nhân. Thông báo chung có thể đến khi ứng dụng đóng hoặc đã đăng xuất; nội dung chi tiết cần đăng nhập.</p>
    {other?<Notice>Thiết bị có đăng ký của tài khoản khác. Hãy dùng tài khoản đó để tắt trước.</Notice>:registered?<button disabled={busy} onClick={()=>void disable()}>Tắt thông báo nền</button>:policy?.enabled&&supported?<button disabled={busy} onClick={()=>void enable()}>Đăng ký thông báo nền</button>:<Notice>Chưa bật dịch vụ gửi thật hoặc trình duyệt không hỗ trợ.</Notice>}
    {message&&<Notice>{message}</Notice>}
  </section>;
}

function Notifications({ csrf,runtime,user }: { csrf: string;runtime:Runtime;user:User }) {
  const [tick,bump]=useState(0);
  const { data, error } = useLoad<Row>("/notifications",tick);
  const rows = arr<Row>(data); const [busy, setBusy] = useState("");
  return <><Heading title="Hộp thông báo" />{runtime.profile==="lms"&&<LivePushSettings csrf={csrf} runtime={runtime} user={user}/>}{error ? <Notice>{error}</Notice> : !data ? <Notice>Đang tải…</Notice> :
    rows.length ? rows.map(n => <article className="card inline" key={String(n.id)}><div><b>{text(n.kind)}</b><p>{stamp(n.created_at)}</p></div>
      {!n.read_at && <button disabled={busy === String(n.id)} onClick={async () => {
        setBusy(String(n.id));
        try { await post(`/notifications/${String(n.id)}/read`, {}, csrf);bump(x=>x+1); }
        catch { /* Keep item visible; retry is safe because endpoint is idempotent. */ }
        finally { setBusy(""); }
      }}>Đánh dấu đã đọc</button>}</article>) : <Empty>Không có thông báo.</Empty>}</>;
}

function Copilot({ csrf,initialText,initialSource,mode }: { csrf: string;initialText:string;initialSource:string;mode:string }) {
  const cloud=mode==="cloud";const [cloudApproved,setCloudApproved]=useState(false);
  const [useSource,setUseSource]=useState(!!initialSource&&!cloud);
  const [input,setInput]=useState(cloud?"Nhắc học":initialText.slice(0,2000));const [draft,setDraft]=useState<Row|null>(null);
  const [title,setTitle]=useState(""),[description,setDescription]=useState(""),[due,setDue]=useState("");const [error,setError]=useState(""),[busy,setBusy]=useState(false),[dirty,setDirty]=useState(false),[saved,setSaved]=useState(false);
  async function send(e:React.FormEvent){e.preventDefault();setBusy(true);setError("");setDraft(null);setSaved(false);try{const d=await post<Row>("/copilot/draft",{text:input,...(cloud?{cloud_approved:cloudApproved}:{}),...(!cloud&&useSource&&initialSource?{source_type:"conversation",source_id:initialSource}:{})},csrf);setDraft(d);setTitle(text(d.title));setDescription(text(d.description));const date=new Date(text(d.due_at));setDue(Number.isFinite(date.getTime())?new Date(date.getTime()-date.getTimezoneOffset()*60000).toISOString().slice(0,16):"");setDirty(false);}catch(x){setError(x instanceof Error?x.message:"Trợ lý không khả dụng");}finally{setBusy(false);}}
  async function save(){if(!draft)return;setBusy(true);setError("");try{const d=await patch<Row>(`/copilot/drafts/${text(draft.id)}`,{title,description,due_at:due?new Date(due).toISOString():null,version:draft.version},csrf);setDraft(d);setDirty(false);setSaved(true);}catch(x){setError(x instanceof Error?x.message:"Không lưu được");}finally{setBusy(false);}}
  async function confirm(){if(!draft||dirty)return;setBusy(true);setError("");try{const done=await api<Row>(`/copilot/drafts/${text(draft.id)}/confirm`,{method:"POST",body:JSON.stringify({version:draft.version}),headers:{"Idempotency-Key":`${text(draft.id)}:${String(draft.version)}`}},csrf);setDraft({...draft,...done});}catch(x){setError(x instanceof Error?x.message:"Không xác nhận được");}finally{setBusy(false);}}
  async function cancel(){if(!draft)return;setBusy(true);try{setDraft(await post<Row>(`/copilot/drafts/${text(draft.id)}/cancel`,{version:draft.version},csrf));}catch(x){setError(x instanceof Error?x.message:"Không hủy được");}finally{setBusy(false);}}
  return <><Heading title="Trợ lý AI" subtitle="Chỉ thực hiện sau khi bạn xem lại và xác nhận."/><form className="card form-grid" onSubmit={send}><label>Yêu cầu{cloud?<select value={input} onChange={e=>{setInput(e.target.value);setCloudApproved(false);}}>{["Nhắc học","Tạo công việc đọc sách.","Nhắc ôn tập lúc 2030-01-10T03:00:00Z."].map(x=><option key={x}>{x}</option>)}</select>:<textarea required maxLength={2000} value={input} onChange={e=>setInput(e.target.value)}/>}</label>{cloud&&<label><input type="checkbox" checked={cloudApproved} onChange={e=>setCloudApproved(e.target.checked)}/> Đồng ý gửi câu mẫu giả lập này đến DeepSeek; không gửi nội dung chat hoặc thông tin cá nhân.</label>}{!cloud&&initialSource&&<label><input type="checkbox" checked={useSource} onChange={e=>setUseSource(e.target.checked)}/> Dùng tối đa 4 tin nhắn gần nhất trong cuộc trò chuyện được cấp quyền</label>}<button disabled={busy||(cloud&&!cloudApproved)}>Tạo bản nháp</button></form>{error&&<Notice>{error}</Notice>}
    {draft&&<article className="card form-grid"><p><strong>{draft.provider==="fixture"?"Dữ liệu minh họa (fixture)":draft.provider==="cloud"?"DeepSeek cloud (dữ liệu mẫu)":"AI nội bộ"}</strong> · {text(draft.status)}</p>
      {draft.status==="pending"?<><label>Tiêu đề<input required value={title} onChange={e=>{setTitle(e.target.value);setDirty(true);setSaved(false);}}/></label><label>Mô tả<textarea value={description} onChange={e=>{setDescription(e.target.value);setDirty(true);setSaved(false);}}/></label><label>Hạn (để trống nếu không có)<input type="datetime-local" value={due} onChange={e=>{setDue(e.target.value);setDirty(true);setSaved(false);}}/></label>{arr<string>(draft.missing_fields).length>0&&<Notice>Hãy chọn hoặc xác nhận bỏ hạn bằng nút Lưu chỉnh sửa.</Notice>}<button disabled={busy||!title.trim()} onClick={()=>void save()}>Lưu chỉnh sửa</button>{saved&&<Notice>Đã lưu bản nháp.</Notice>}<button disabled={busy||dirty||arr<string>(draft.missing_fields).length>0} onClick={()=>void confirm()}>Xác nhận tạo công việc</button><button className="quiet" disabled={busy} onClick={()=>void cancel()}>Hủy bản nháp</button></>:<Notice>{draft.status==="confirmed"?"Đã tạo công việc. Mở mục Công việc để xem.":text(draft.status)}</Notice>}
    </article>}</>;
}

function Heading({ title, subtitle }: { title: string; subtitle?: string }) {
  return <header className="heading"><p className="eyebrow">DIGITAL ACADEMY</p><h1>{title}</h1>{subtitle && <p>{subtitle}</p>}</header>;
}
function Notice({ children }: { children: React.ReactNode }) { return <p className="notice" role="status">{children}</p>; }
function Empty({ children }: { children: React.ReactNode }) { return <p className="empty">{children}</p>; }

createRoot(document.getElementById("root")!).render(<React.StrictMode><App /></React.StrictMode>);
