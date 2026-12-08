/* ตัวช่วยทั่วไป */
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function fmtTs(sec) {
  sec = Math.max(0, Math.floor(Number(sec) || 0));
  const h = Math.floor(sec / 3600), m = Math.floor(sec % 3600 / 60), s = sec % 60;
  return [h, m, s].map(n => String(n).padStart(2, "0")).join(":");
}

function fmtSize(b) {
  if (!b) return "0 B";
  const u = ["B", "KB", "MB", "GB"]; let i = 0;
  while (b >= 1024 && i < u.length - 1) { b /= 1024; i++; }
  return (i ? b.toFixed(1) : b) + " " + u[i];
}

function fmtDate(iso) {
  if (!iso) return "—";
  const d = new Date(iso.length === 10 ? iso + "T00:00:00" : iso);
  if (isNaN(d)) return iso;
  return d.toLocaleDateString("th-TH", { day: "numeric", month: "short", year: "numeric" });
}

function fmtDateTime(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  return isNaN(d) ? iso : d.toLocaleString("th-TH", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

function today() {
  const d = new Date();
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}

/* ป้ายสถานะ */
const STATUS = {
  queued: ["รอคิว", "b-gray"], processing: ["กำลังประมวลผล", "b-blue"], done: ["ตรวจเสร็จ", "b-ok"], failed: ["ล้มเหลว", "b-err"],
};
const STAGE = {
  queued: "รอคิว", starting: "เริ่มประมวลผล", downloading: "ดาวน์โหลดวิดีโอจากลิงก์", extracting: "แยกเสียงจากวิดีโอ",
  transcribing: "ถอดเสียงเป็นข้อความ", analyzing: "วิเคราะห์ Keyword และเงื่อนไข", done: "เสร็จสิ้น", failed: "ล้มเหลว",
};
const KW_ST = { found: ["พบ", "b-ok"], similar_only: ["พบแบบใกล้เคียง", "b-warn"], not_found: ["ไม่พบ", "b-err"] };
const CP_ST = {
  pass: ["ผ่าน", "b-ok"], fail: ["ไม่ผ่าน", "b-err"], partial: ["พบข้อมูลบางส่วน", "b-warn"], needs_review: ["ต้องตรวจสอบเพิ่มเติม", "b-blue"],
};
const RULE_T = { keyword_count: "นับจำนวน Keyword", phrase: "ต้องพูดข้อความนี้", semantic: "ต้องพูดถึงเรื่องนี้ (AI)" };

function badge(map, key) {
  const [t, c] = map[key] || [key || "—", "b-gray"];
  return `<span class="badge ${c}">${esc(t)}</span>`;
}

function statusBadge(v) {
  if (v.status === "queued" && v.error_message) return `<span class="badge b-warn">รอลองใหม่</span>`;
  return badge(STATUS, v.status);
}

function ruleLabel(r) {
  if (r.label) return r.label;
  if (r.type === "keyword_count") return `พูด "${r.keyword}" อย่างน้อย ${r.min_count} ครั้ง`;
  if (r.type === "phrase") return `พูดข้อความ "${r.phrase}"`;
  return r.description || "";
}

/* แจ้งเตือน */
function toast(msg, type = "") {
  const el = document.createElement("div");
  el.className = "toast " + type;
  el.textContent = msg;
  $("#toasts").append(el);
  setTimeout(() => el.remove(), type === "err" ? 6500 : 3800);
}

/* หน้าต่างยืนยัน: คืน Promise<boolean> */
function confirmBox(title, body, okText = "ยืนยัน", danger = true) {
  return new Promise(res => {
    const m = $("#modal"), b = $("#modalBox");
    b.innerHTML = `<h3>${esc(title)}</h3><div class="muted">${body}</div>
      <div class="row"><button class="btn" data-a="0">ยกเลิก</button>
      <button class="btn ${danger ? "danger" : "pri"}" data-a="1">${esc(okText)}</button></div>`;
    m.hidden = false;
    const done = v => { m.hidden = true; m.onclick = null; document.removeEventListener("keydown", key); res(v); };
    const key = e => { if (e.key === "Escape") done(false); };
    document.addEventListener("keydown", key);
    m.onclick = e => {
      if (e.target === m) return done(false);
      const a = e.target.closest("[data-a]");
      if (a) done(a.dataset.a === "1");
    };
    $("[data-a='1']", b).focus();
  });
}

/* กล่องกรอกรหัสผ่าน: คืน Promise<string|null> */
function promptBox(title, label) {
  return new Promise(res => {
    const m = $("#modal"), b = $("#modalBox");
    b.innerHTML = `<h3>${esc(title)}</h3><form id="pbF"><label class="f">${esc(label)}<input type="password" id="pbIn" autocomplete="new-password"></label>
      <div class="row"><button type="button" class="btn" data-a="0">ยกเลิก</button><button class="btn pri" type="submit">บันทึก</button></div></form>`;
    m.hidden = false;
    const done = v => { m.hidden = true; m.onclick = null; res(v); };
    m.onclick = e => { if (e.target === m || e.target.closest("[data-a=\"0\"]")) done(null); };
    $("#pbF").onsubmit = e => { e.preventDefault(); done($("#pbIn").value || null); };
    $("#pbIn").focus();
  });
}

function splitKeywords(text) {
  return String(text || "").split(/[\n,，]+/).map(s => s.trim()).filter(Boolean);
}

function uniqKeywords(list) {
  const seen = new Set(), out = [];
  for (const k of list) {
    const key = k.toLocaleLowerCase();
    if (!seen.has(key)) { seen.add(key); out.push(k); }
  }
  return out;
}

/* ตรวจลิงก์ Google Drive (ตรรกะเดียวกับ backend/app/media.py) */
function parseDriveUrl(url) {
  let u;
  try { u = new URL(String(url).trim()); } catch { return { error: "รูปแบบลิงก์ไม่ถูกต้อง" }; }
  if (!["http:", "https:"].includes(u.protocol) || !["drive.google.com", "docs.google.com"].includes(u.hostname))
    return { error: "ลิงก์ไม่ใช่ Google Drive กรุณาวางลิงก์จาก drive.google.com" };
  if (u.pathname.includes("/folders/")) return { error: "ลิงก์นี้เป็นโฟลเดอร์ กรุณาวางลิงก์ของไฟล์วิดีโอแต่ละไฟล์" };
  const m = u.pathname.match(/\/d\/([A-Za-z0-9_-]{10,})/);
  if (m) return { id: m[1] };
  const q = u.searchParams.get("id");
  if (q && /^[A-Za-z0-9_-]{10,}$/.test(q)) return { id: q };
  return { error: "อ่านรหัสไฟล์จากลิงก์ไม่ได้ กรุณาใช้ลิงก์แบบ drive.google.com/file/d/…" };
}

/* ลิงก์โซเชียลที่รองรับ (ตรงกับ SOCIAL_HOSTS ใน backend/app/media.py) */
const SOCIAL_HOSTS = {
  "youtube.com": "YouTube", "youtu.be": "YouTube", "tiktok.com": "TikTok", "instagram.com": "Instagram",
  "facebook.com": "Facebook", "fb.watch": "Facebook", "fb.com": "Facebook",
};
function socialPlatform(url) {
  let u;
  try { u = new URL(String(url).trim()); } catch { return ""; }
  if (!["http:", "https:"].includes(u.protocol)) return "";
  const host = u.hostname.toLowerCase();
  for (const [h, name] of Object.entries(SOCIAL_HOSTS)) if (host === h || host.endsWith("." + h)) return name;
  return "";
}

/* ตรวจลิงก์ที่วาง: Google Drive หรือโซเชียล → {kind, name, error} */
function parseLink(url) {
  let u;
  try { u = new URL(String(url).trim()); } catch { return { error: "รูปแบบลิงก์ไม่ถูกต้อง" }; }
  if (["drive.google.com", "docs.google.com"].includes(u.hostname)) {
    const d = parseDriveUrl(url);
    return d.error ? { kind: "drive", name: "Google Drive", error: d.error } : { kind: "drive", name: "Google Drive" };
  }
  const p = socialPlatform(url);
  if (p) return { kind: "social", name: p };
  return { error: "รองรับลิงก์ Google Drive, YouTube, TikTok, Instagram และ Facebook" };
}

/* ชื่อแหล่งที่มาของคลิปสำหรับแสดงผล */
function sourceName(v) {
  if (v.source_type === "drive") return "Google Drive";
  if (v.source_type === "social") return socialPlatform(v.source_url) || "ลิงก์โซเชียล";
  return "อัปโหลด";
}

/* ดาวน์โหลด Blob เป็นไฟล์ */
function saveBlob(blob, name) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  document.body.append(a);
  a.click();
  setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
}

/* เก็บไฟล์วิดีโอไว้ในเบราว์เซอร์เครื่องนี้ (IndexedDB) เพื่อเปิดเล่นคู่กับ Transcript
   ไฟล์ไม่ถูกส่งไปไหน เซิร์ฟเวอร์ลบไฟล์ต้นฉบับทิ้งหลังถอดเสียงเสร็จ */
const LocalMedia = (() => {
  let dbp;
  function db() {
    if (!("indexedDB" in window)) return Promise.reject(new Error("no idb"));
    dbp ??= new Promise((res, rej) => {
      const r = indexedDB.open("kivo", 1);
      r.onupgradeneeded = () => r.result.createObjectStore("media");
      r.onsuccess = () => res(r.result);
      r.onerror = () => rej(r.error);
    });
    return dbp;
  }
  async function tx(mode, fn) {
    const d = await db();
    return new Promise((res, rej) => {
      const t = d.transaction("media", mode), st = t.objectStore("media");
      const r = fn(st);
      t.oncomplete = () => res(r?.result);
      t.onerror = () => rej(t.error);
      t.onabort = () => rej(t.error);
    });
  }
  return {
    put: (id, file) => tx("readwrite", s => s.put(file, id)),
    get: id => tx("readonly", s => s.get(id)).catch(() => null),
    del: id => tx("readwrite", s => s.delete(id)).catch(() => null),
    clear: () => tx("readwrite", s => s.clear()),
    keys: () => tx("readonly", s => s.getAllKeys()).catch(() => []),
  };
})();
