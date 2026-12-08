/* การเชื่อมต่อ Backend API + ล็อกอินด้วยชื่อผู้ใช้/รหัสผ่าน (ไม่ใช้อีเมล)
   ไม่มี API Key ลับอยู่ในฝั่งเว็บ: เว็บเก็บเพียง token เข้าสู่ระบบของผู้ใช้ (หมดอายุเองตามที่เซิร์ฟเวอร์กำหนด) */
const CFG = window.KVC_CONFIG || {};
const API_BASE = String(CFG.API_BASE || "").replace(/\/+$/, "");
const CONFIG_OK = Boolean(API_BASE);
const TOKEN_KEY = "kvc_token";

const Auth = {
  get: () => localStorage.getItem(TOKEN_KEY) || sessionStorage.getItem(TOKEN_KEY) || "",
  set(t, remember) {
    this.clear();
    (remember ? localStorage : sessionStorage).setItem(TOKEN_KEY, t);
  },
  clear() { localStorage.removeItem(TOKEN_KEY); sessionStorage.removeItem(TOKEN_KEY); },
};

class ApiError extends Error {
  constructor(message, status) { super(message); this.status = status; }
}

async function token() {
  const t = Auth.get();
  if (!t) { onUnauthorized(); throw new ApiError("กรุณาเข้าสู่ระบบ", 401); }
  return t;
}

/* ล็อกอิน: คืน {token, user} */
async function loginRequest(username, password) {
  let r;
  try {
    r = await fetch(API_BASE + "/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }) });
  } catch { throw new ApiError(NET_ERR, 0); }
  let body = null;
  try { body = await r.json(); } catch { /* ignore */ }
  if (!r.ok) throw new ApiError(errText(r.status, body), r.status);
  return body;
}

function errText(status, body) {
  const d = body?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return "ข้อมูลที่ส่งไม่ถูกต้อง กรุณาตรวจสอบอีกครั้ง";
  if (status === 413) return "ไฟล์ใหญ่เกินกำหนดของเซิร์ฟเวอร์";
  if (status >= 500) return "เซิร์ฟเวอร์ขัดข้อง กรุณาลองใหม่";
  return `เกิดข้อผิดพลาด (${status})`;
}

function onUnauthorized() {
  window.dispatchEvent(new CustomEvent("kvc:unauth"));
}

const NET_ERR = "เชื่อมต่อเซิร์ฟเวอร์ไม่ได้ ถ้าใช้ Hosting แบบฟรี เซิร์ฟเวอร์อาจกำลังเริ่มทำงาน (รอประมาณ 1 นาทีแล้วลองใหม่)";

async function api(path, { method = "GET", json, raw = false } = {}) {
  const headers = { Authorization: "Bearer " + await token() };
  if (json !== undefined) headers["Content-Type"] = "application/json";
  let r;
  try {
    r = await fetch(API_BASE + path, { method, headers, body: json !== undefined ? JSON.stringify(json) : undefined });
  } catch {
    throw new ApiError(NET_ERR, 0);
  }
  if (!r.ok) {
    let body = null;
    try { body = await r.json(); } catch { /* ไม่ใช่ JSON */ }
    if (r.status === 401) onUnauthorized();
    throw new ApiError(errText(r.status, body), r.status);
  }
  if (raw) return r;
  return r.json();
}

/* อัปโหลดพร้อมแสดงความคืบหน้า (fetch ยังไม่รองรับ upload progress จึงใช้ XHR) */
async function uploadVideo(file, fields, onProgress) {
  const t = await token();
  const fd = new FormData();
  fd.append("file", file, file.name);
  for (const [k, v] of Object.entries(fields)) fd.append(k, typeof v === "string" ? v : JSON.stringify(v));
  return new Promise((resolve, reject) => {
    const x = new XMLHttpRequest();
    x.open("POST", API_BASE + "/api/videos");
    x.setRequestHeader("Authorization", "Bearer " + t);
    x.upload.onprogress = e => { if (e.lengthComputable) onProgress?.(e.loaded / e.total); };
    x.onload = () => {
      let body = null;
      try { body = JSON.parse(x.responseText); } catch { /* ignore */ }
      if (x.status >= 200 && x.status < 300) return resolve(body);
      if (x.status === 401) onUnauthorized();
      reject(new ApiError(errText(x.status, body), x.status));
    };
    x.onerror = () => reject(new ApiError(NET_ERR, 0));
    x.send(fd);
  });
}

async function downloadFile(path, fallbackName) {
  const r = await api(path, { raw: true });
  const cd = r.headers.get("content-disposition") || "";
  const m = cd.match(/filename\*=UTF-8''([^;]+)/i);
  const name = m ? decodeURIComponent(m[1]) : fallbackName;
  saveBlob(await r.blob(), name);
}

async function health() {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), 70000);
  try {
    const r = await fetch(API_BASE + "/api/health", { signal: ctl.signal });
    return r.ok ? await r.json() : null;
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

const API = {
  dashboard: () => api("/api/dashboard"),
  list: (p = {}) => api("/api/videos?" + new URLSearchParams(p)),
  get: id => api(`/api/videos/${encodeURIComponent(id)}`),
  addDrive: body => api("/api/videos/drive", { method: "POST", json: body }),
  addLink: body => api("/api/videos/link", { method: "POST", json: body }),
  config: (id, body) => api(`/api/videos/${encodeURIComponent(id)}/config`, { method: "PUT", json: body }),
  retry: id => api(`/api/videos/${encodeURIComponent(id)}/retry`, { method: "POST" }),
  del: id => api(`/api/videos/${encodeURIComponent(id)}`, { method: "DELETE" }),
  templates: () => api("/api/templates"),
  createTpl: b => api("/api/templates", { method: "POST", json: b }),
  updateTpl: (id, b) => api(`/api/templates/${encodeURIComponent(id)}`, { method: "PUT", json: b }),
  deleteTpl: id => api(`/api/templates/${encodeURIComponent(id)}`, { method: "DELETE" }),
  exportReport: (format, sheet, ids = []) =>
    downloadFile(`/api/export/report?${new URLSearchParams({ format, sheet, ids: ids.join(",") })}`,
      format === "xlsx" ? "kivo-report.xlsx" : `kivo-${sheet}.csv`),
  me: () => api("/api/me"),
  changePassword: (current_password, new_password) => api("/api/me/password", { method: "POST", json: { current_password, new_password } }),
  users: () => api("/api/users"),
  createUser: b => api("/api/users", { method: "POST", json: b }),
  updateUser: (id, b) => api(`/api/users/${encodeURIComponent(id)}`, { method: "PUT", json: b }),
  deleteUser: id => api(`/api/users/${encodeURIComponent(id)}`, { method: "DELETE" }),
  exportTxt: id => downloadFile(`/api/videos/${encodeURIComponent(id)}/transcript.txt`, "transcript.txt"),
};
