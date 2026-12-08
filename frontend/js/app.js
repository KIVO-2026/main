/* เริ่มต้นแอป: หน้าเข้าสู่ระบบ, เมนู, การเปลี่ยนหน้า, อัปเดตสถานะอัตโนมัติ */
const PAGES = {
  dashboard: ["ภาพรวม", pageDashboard, "01 · Overview"], add: ["เพิ่มวิดีโอ", pageAdd, "02 · New check"],
  videos: ["ตรวจสอบวิดีโอ", pageVideos, "03 · Review"], templates: ["ชุด Keyword", pageTemplates, "04 · Keyword sets"],
  history: ["ประวัติการตรวจสอบ", pageHistory, "05 · History"], settings: ["ตั้งค่าระบบ", pageSettings, "06 · Settings"],
};
let SESSION = null, pollTimer = null, routeSeq = 0;

/* ---------- หน้าก่อนเข้าระบบ ---------- */
const BRAND = `<div class="brand"><span class="logo">KIVO</span><span class="tagline">Every word, in one place.</span></div>`;
const HERO = `<div class="gate-hero"><span class="eyebrow">KIVO</span><h1>Every word,<br>in one place.</h1><p class="lead">Turn videos into searchable text. Watch less. Find more.</p><p>ถอดเสียง · ค้นหาคำพูด · ตรวจ Keyword และ Brief · Proof Read ข้อความบนวิดีโอ ไทยและอังกฤษ</p></div>`;

function showSetup() {
  const g = $("#gate");
  g.hidden = false; $("#shell").hidden = true;
  g.innerHTML = HERO + `<div class="box wide">${BRAND}<h2>ยังไม่ได้ตั้งค่าการเชื่อมต่อ</h2>
    <p class="muted">เว็บนี้ต้องเชื่อมกับ Backend ก่อนจึงจะใช้งานได้</p>
    <ol><li>Deploy Backend ตาม <code>docs/DEPLOYMENT.md</code></li>
      <li>เปิดไฟล์ <code>frontend/js/config.js</code> แล้วใส่ <code>API_BASE</code></li>
      <li>รีเฟรชหน้านี้</li></ol></div>`;
}

function showLogin(msg = "") {
  const g = $("#gate");
  g.hidden = false; $("#shell").hidden = true;
  g.innerHTML = HERO + `<div class="box">${BRAND}<span class="eyebrow">Welcome back to KIVO</span><h2>เข้าสู่ระบบ</h2>
    <form id="lf" novalidate>
      <label class="f">ชื่อผู้ใช้<input type="text" id="lUser" autocomplete="username" autocapitalize="none" spellcheck="false" required></label>
      <label class="f">รหัสผ่าน<input type="password" id="lPw" autocomplete="current-password" required></label>
      <label class="row hint" style="gap:8px"><input type="checkbox" id="lRem" checked>จดจำการเข้าสู่ระบบบนเครื่องนี้</label>
      <div id="lMsg">${msg}</div>
      <button class="btn pri" type="submit">เข้าสู่ระบบ</button>
      <p class="hint" style="margin:0">ไม่มีบัญชีหรือลืมรหัสผ่าน ติดต่อผู้ดูแลระบบเพื่อสร้างบัญชี / ตั้งรหัสใหม่</p>
    </form></div>`;
  $("#lUser").focus();
  $("#lf").onsubmit = async e => {
    e.preventDefault();
    const username = $("#lUser").value.trim().toLowerCase(), pw = $("#lPw").value;
    const out = t => $("#lMsg").innerHTML = `<div class="note err">${esc(t)}</div>`;
    if (!username || !pw) return out("กรุณากรอกชื่อผู้ใช้และรหัสผ่าน");
    const btn = $("button[type=submit]", g);
    btn.disabled = true; btn.innerHTML = `<span class="spin"></span> กำลังเข้าสู่ระบบ…`;
    try {
      const r = await loginRequest(username, pw);
      Auth.set(r.token, $("#lRem").checked);
      SESSION = { user: r.user };
      enterApp();
    } catch (er) {
      out(er.message);
    } finally { btn.disabled = false; btn.textContent = "เข้าสู่ระบบ"; }
  };
}

function logout(msg = "") {
  Auth.clear();
  SESSION = null;
  clearTimeout(pollTimer);
  $("#view").dataset.page = "";
  showLogin(msg);
}

/* ---------- แอปหลัก ---------- */
function enterApp() {
  $("#gate").hidden = true;
  $("#shell").hidden = false;
  $("#whoami").innerHTML = esc(SESSION?.user?.username || "") + (SESSION?.user?.is_admin ? ` <span class="badge b-blue">Admin</span>` : "");
  if (!location.hash || location.hash === "#") location.hash = "#/dashboard";
  else route();
  checkConn();
}

async function checkConn() {
  const c = $("#conn");
  c.className = "conn"; c.textContent = "กำลังเชื่อมต่อเซิร์ฟเวอร์…";
  const h = await health();
  if (h) { c.className = "conn ok"; c.textContent = "เชื่อมต่อแล้ว"; if (h.max_upload_mb) { MAX_MB = h.max_upload_mb; const m = $("#maxmb"); if (m) m.textContent = MAX_MB; } }
  else { c.className = "conn bad"; c.textContent = "เชื่อมต่อเซิร์ฟเวอร์ไม่ได้"; }
}

async function refreshBusy() {
  try {
    const d = await API.list({ limit: 200 });
    const n = d.filter(v => v.status === "queued" || v.status === "processing").length;
    const p = $("#navBusy");
    p.hidden = !n; p.textContent = n;
    return n;
  } catch { return 0; }
}

async function route() {
  clearTimeout(pollTimer);
  if (!SESSION) return;
  const seq = ++routeSeq;
  const [, name = "dashboard", arg] = location.hash.split("/");
  const view = $("#view");
  const isDetail = name === "video" && arg;
  const page = PAGES[name];
  if (!isDetail && !page) { location.hash = "#/dashboard"; return; }
  $$("#nav a").forEach(a => a.classList.toggle("on", a.dataset.r === (isDetail ? "videos" : name)));
  $("#side").classList.remove("open");
  const title = isDetail ? "ผลการตรวจสอบวิดีโอ" : page[0];
  const changed = view.dataset.page !== (isDetail ? "video/" + arg : name);
  if (changed) {
    view.dataset.page = isDetail ? "video/" + arg : name;
    $("#pageTitle").textContent = title;
    $("#pageEyebrow").textContent = isDetail ? "03 · Review / Result" : page[2];
    document.title = title + " · KIVO";
    view.innerHTML = `<div class="empty"><span class="spin"></span> กำลังโหลด…</div>`;
    view.onclick = null;
    window.scrollTo(0, 0);
  }
  let poll = false;
  try {
    poll = isDetail ? await pageDetail(view, decodeURIComponent(arg)) : await page[1](view, SESSION);
  } catch (e) {
    if (seq !== routeSeq) return;
    if (e.status === 404) { view.innerHTML = `<div class="empty"><b>ไม่พบข้อมูล</b>${esc(e.message)}<br><br><a class="btn" href="#/videos">กลับ</a></div>`; return; }
    if (changed) view.innerHTML = `<div class="note err">${esc(e.message)} <button class="btn sm" id="again">ลองใหม่</button></div>`;
    else toast(e.message, "err");
    const a = $("#again"); if (a) a.onclick = () => { view.dataset.page = ""; route(); };
    poll = true;   // ลองใหม่อัตโนมัติ
  }
  if (seq !== routeSeq) return;
  refreshBusy();
  /* หน้าที่มีคลิปกำลังประมวลผล: อัปเดตทุก 4 วินาที (หยุดเมื่อแท็บถูกซ่อน) */
  if (poll && name !== "add" && name !== "templates" && name !== "settings") {
    pollTimer = setTimeout(function tick() {
      if (document.hidden) { pollTimer = setTimeout(tick, 4000); return; }
      if (seq === routeSeq) route();
    }, 4000);
  }
}

window.addEventListener("hashchange", () => { $("#view").dataset.page = ""; route(); });
window.addEventListener("kvc:unauth", () => { if (SESSION) logout(`<div class="note warn">เซสชันหมดอายุ กรุณาเข้าสู่ระบบใหม่</div>`); });
$("#menuBtn").onclick = () => $("#side").classList.toggle("open");
document.addEventListener("click", e => {
  const side = $("#side");
  if (side.classList.contains("open") && !side.contains(e.target) && e.target.id !== "menuBtn") side.classList.remove("open");
});

/* ---------- เริ่ม ---------- */
(async function start() {
  if (!CONFIG_OK) return showSetup();
  if (!Auth.get()) return showLogin();
  try {
    SESSION = { user: await API.me() };
    enterApp();
  } catch (e) {
    if (e.status === 401) return;   // kvc:unauth แสดงหน้าล็อกอินแล้ว
    showLogin(`<div class="note err">${esc(e.message)}</div>`);
  }
})();
