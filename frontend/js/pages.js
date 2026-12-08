/* หน้า: ภาพรวม, เพิ่มวิดีโอ, ตรวจสอบวิดีโอ, ชุด Keyword, ประวัติ, ตั้งค่า */
const ACCEPT = [".mp4", ".mov", ".webm"];
let MAX_MB = 200;

function progressCell(v) {
  if (v.status === "done") return `<div class="bar ok"><span style="width:100%"></span></div>`;
  if (v.status === "failed") return `<div class="err-t">${esc(v.error_message || "ล้มเหลว")}</div>`;
  return `<div class="bar"><span style="width:${Math.max(3, v.progress || 0)}%"></span></div>
    <small>${esc(STAGE[v.stage] || v.stage)} · ${v.progress || 0}%</small>`;
}

function resultCell(v) {
  if (v.status !== "done") return `<span class="muted">—</span>`;
  const kw = v.keywords_total ? `Keyword ${v.keywords_found}/${v.keywords_total}` : `<span class="muted">ไม่มี Keyword</span>`;
  const cp = v.compliance_overall ? " " + badge(CP_ST, v.compliance_overall) : "";
  return kw + cp;
}

/* ---------- ภาพรวม ---------- */
async function pageDashboard(view) {
  const bars = Array.from({ length: 56 }, (_, i) =>
    `<i style="--d:${(-((i * 137) % 1300) / 1000).toFixed(2)}s;--h:${(0.25 + Math.abs(Math.sin(i * 0.55)) * 0.75).toFixed(2)}"></i>`).join("");
  view.innerHTML = `<div class="stack">
    <section class="card hero-dash rise" style="--i:0">
      <div class="aurora" aria-hidden="true"><span></span><span></span><span></span></div>
      <div class="hero-in">
        <span class="eyebrow">KIVO · Live</span>
        <h2 class="shine">Every word,<br>in one place.</h2>
        <p class="hero-sub" id="heroSub">กำลังโหลดสถานะ…</p>
        <div class="row"><a class="btn pri glow" href="#/add">＋ เพิ่มวิดีโอ</a><a class="btn" href="#/videos">ดูรายการวิดีโอ</a></div>
      </div>
      <div class="wave" id="wave" aria-hidden="true">${bars}</div>
    </section>
    <div class="tiles" id="tiles">${"<div class='card tile'><small>กำลังโหลด…</small><b>—</b></div>".repeat(6)}</div>
    <div class="card rise" style="--i:7"><div class="hd"><h2>คลิปล่าสุด</h2><a class="btn sm" href="#/history" style="margin-left:auto">ดูทั้งหมด</a>
      <a class="btn sm pri" href="#/add">＋ เพิ่มวิดีโอ</a></div><div class="tbl-wrap" id="recent"></div></div></div>`;
  const d = await API.dashboard();
  const T = [["คลิปทั้งหมด", d.total, "var(--gold)"], ["ตรวจสอบแล้ว", d.done, "var(--ok)"],
    ["กำลังประมวลผล", d.processing, "var(--blue)"], ["มีปัญหา", d.failed, "var(--err)"],
    ["Keyword ที่พบ", d.keywords_found, "var(--ok)"], ["Keyword ที่ไม่พบ", d.keywords_not_found, "var(--warn)"]];
  $("#tiles").innerHTML = T.map(([l, n, c], i) =>
    `<div class="card tile rise" style="--c:${c};--i:${i + 1}"><small><span class="dot"></span>${l}</small><b data-n="${n}">0</b></div>`).join("");
  $("#tiles").querySelectorAll("b[data-n]").forEach(el => countUp(el, +el.dataset.n));
  spotlight($("#tiles"));
  const live = d.processing > 0, th = n => n.toLocaleString("th-TH");
  $("#wave").classList.toggle("live", live);
  $("#heroSub").textContent = live ? `กำลังถอดเสียงและตรวจ ${th(d.processing)} คลิป · หน้านี้อัปเดตอัตโนมัติ`
    : d.total ? `ตรวจแล้ว ${th(d.done)} จาก ${th(d.total)} คลิป · Watch less. Find more.`
    : "Turn videos into searchable text. Watch less. Find more.";
  $("#recent").innerHTML = d.recent.length ? videoTable(d.recent, false)
    : `<div class="empty"><b>Every clip. Every word.</b>ยังไม่มีคลิป เริ่มจากเมนู "เพิ่มวิดีโอ" เพื่ออัปโหลดคลิปแรก</div>`;
  bindVideoTable($("#recent"));
  return d.recent.some(v => v.status === "queued" || v.status === "processing");
}

/* ตัวเลขวิ่งขึ้น (ข้ามถ้าผู้ใช้ตั้งลดการเคลื่อนไหว) */
function countUp(el, n) {
  if (!n || matchMedia("(prefers-reduced-motion: reduce)").matches) { el.textContent = n.toLocaleString("th-TH"); return; }
  const t0 = performance.now(), dur = 1100;
  const tick = now => {
    const k = Math.min(1, (now - t0) / dur), e = 1 - Math.pow(1 - k, 3);
    el.textContent = Math.round(n * e).toLocaleString("th-TH");
    if (k < 1) requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}

/* แสงเรืองตามตำแหน่งเมาส์บนการ์ด */
function spotlight(wrap) {
  wrap.onpointermove = e => {
    const c = e.target.closest(".tile"); if (!c) return;
    const r = c.getBoundingClientRect();
    c.style.setProperty("--mx", (e.clientX - r.left) + "px");
    c.style.setProperty("--my", (e.clientY - r.top) + "px");
  };
}

function videoTable(rows, selectable) {
  return `<table class="t"><thead><tr>${selectable ? `<th style="width:34px"><input type="checkbox" data-all aria-label="เลือกทั้งหมด"></th>` : ""}
    <th>KOL</th><th>คลิป</th><th>แคมเปญ</th><th>วันที่ตรวจ</th><th>สถานะ</th><th style="min-width:170px">ความคืบหน้า</th><th>ผลตรวจ</th><th></th></tr></thead><tbody>
    ${rows.map(v => `<tr class="click" data-id="${v.id}">
      ${selectable ? `<td><input type="checkbox" data-sel="${v.id}" aria-label="เลือกคลิป"></td>` : ""}
      <td><b>${esc(v.kol_name || "—")}</b></td>
      <td>${esc(v.clip_title || v.original_filename || "—")}<br><small>${esc(sourceName(v))}${v.duration_sec ? " · " + fmtTs(v.duration_sec) : ""}</small></td>
      <td>${esc(v.campaign_name || "—")}</td>
      <td class="mono">${fmtDate(v.review_date)}</td>
      <td>${statusBadge(v)}</td>
      <td>${progressCell(v)}</td>
      <td>${resultCell(v)}</td>
      <td style="white-space:nowrap">${v.status === "failed" ? `<button class="btn sm" data-retry="${v.id}">ลองใหม่</button> ` : ""}
        <button class="btn sm ghost danger" data-del="${v.id}" ${v.status === "processing" ? "disabled title='กำลังประมวลผล ลบไม่ได้'" : ""}>ลบ</button></td>
    </tr>`).join("")}</tbody></table>`;
}

function bindVideoTable(wrap, onChange) {
  wrap.onclick = async e => {
    const rt = e.target.closest("[data-retry]"), dl = e.target.closest("[data-del]");
    if (e.target.closest("input[type=checkbox]")) return;
    if (rt) {
      e.stopPropagation();
      try { await API.retry(rt.dataset.retry); toast("ส่งเข้าคิวใหม่แล้ว", "ok"); onChange ? onChange() : route(); }
      catch (er) { toast(er.message, "err"); }
      return;
    }
    if (dl) {
      e.stopPropagation();
      if (!await confirmBox("ลบคลิปนี้?", "ผลถอดเสียงและผลตรวจของคลิปนี้จะถูกลบถาวร กู้คืนไม่ได้", "ลบถาวร")) return;
      try { await API.del(dl.dataset.del); await LocalMedia.del(dl.dataset.del); toast("ลบแล้ว", "ok"); onChange ? onChange() : route(); }
      catch (er) { toast(er.message, "err"); }
      return;
    }
    const tr = e.target.closest("tr[data-id]");
    if (tr) location.hash = "#/video/" + tr.dataset.id;
  };
}

/* ---------- เพิ่มวิดีโอ ---------- */
function pageAdd(view) {
  view.innerHTML = `<div class="stack">
    <div class="card"><div class="bd">
      <div class="tabs" role="tablist"><button class="on" data-tab="up">อัปโหลดวิดีโอ</button><button data-tab="drive">วางลิงก์ (Drive / โซเชียล)</button></div>
      <div data-pane="up">
        <div class="drop" id="drop" tabindex="0" role="button" aria-label="เลือกไฟล์วิดีโอ">
          <b>ลากไฟล์วิดีโอมาวางที่นี่ หรือคลิกเพื่อเลือกไฟล์</b>
          <span class="hint">รองรับ MP4, MOV, WebM · สูงสุด <span id="maxmb">${MAX_MB}</span> MB ต่อไฟล์ · เลือกหลายไฟล์พร้อมกันได้</span>
        </div>
        <input type="file" id="fileIn" accept="${ACCEPT.join(",")},video/mp4,video/quicktime,video/webm" multiple hidden>
        <div class="flist" id="flist"></div>
        <label class="row hint" style="margin-top:10px;gap:6px"><input type="checkbox" id="keepLocal" checked>
          เก็บสำเนาวิดีโอไว้ในเบราว์เซอร์เครื่องนี้ เพื่อเปิดเล่นคู่กับ Transcript ภายหลัง (เซิร์ฟเวอร์จะลบไฟล์ทิ้งหลังถอดเสียงเสร็จ)</label>
      </div>
      <div data-pane="drive" hidden>
        <div class="note" style="margin-bottom:12px">รองรับลิงก์ <b>Google Drive</b> (แชร์แบบ "ทุกคนที่มีลิงก์") และคลิปสาธารณะจาก
          <b>YouTube · TikTok · Instagram · Facebook</b><br>
          <span class="hint">ลิงก์โซเชียลเป็นแบบ "ลองดึงให้": บางแพลตฟอร์มไม่อนุญาตให้เซิร์ฟเวอร์ดึงอัตโนมัติ (โดยเฉพาะ IG/Facebook)
          ถ้าดึงไม่ได้ ระบบจะแจ้งในรายการคลิป ให้ดาวน์โหลดแล้วอัปโหลดจากเครื่องแทน</span></div>
        <div class="flist" id="dlist"></div>
        <button class="btn sm" id="addDrive" style="margin-top:10px">＋ เพิ่มลิงก์</button>
      </div>
    </div></div>

    <div class="card"><div class="hd"><h2>ข้อมูลการตรวจ (ใช้กับทุกคลิปในรอบนี้)</h2></div><div class="bd stack">
      <div class="grid3">
        <label class="f">ชื่อแคมเปญ<input type="text" id="campaign" maxlength="200" placeholder="เช่น Cabal Revolution CBT"></label>
        <label class="f">วันที่ตรวจสอบ<input type="date" id="rdate" value="${today()}"></label>
        <label class="f">ภาษาในคลิป<select id="lang"><option value="">ตรวจจับอัตโนมัติ (ไทย/อังกฤษ)</option><option value="th">ไทย</option><option value="en">อังกฤษ</option></select></label>
      </div>
      <label class="row" style="gap:8px;align-items:flex-start"><input type="checkbox" id="proof" checked style="margin-top:5px">
        <span><b>Proof Read ข้อความบนวิดีโอ (ไทย + อังกฤษ)</b><br><span class="hint">อ่านตัวหนังสือบนภาพด้วย OCR แล้วตรวจคำสะกดผิด · ใช้เวลาประมวลผลเพิ่มขึ้น</span></span></label>
      <label class="f">ชุด Keyword<select id="tpl"><option>กำลังโหลด…</option></select></label>
      <div><div class="f" style="margin-bottom:6px">Keyword ที่ต้องการตรวจ</div><div id="kwEd"></div></div>
      <div><div class="f" style="margin-bottom:6px">เงื่อนไขตาม Brief (Campaign Compliance)</div><div id="ruleEd"></div></div>
      <div class="row"><span class="hint grow" id="sumLine"></span><button class="btn pri" id="go">เริ่มตรวจสอบ</button></div>
    </div></div></div>`;

  const kwEd = keywordEditor($("#kwEd")), ruleEd = rulesEditor($("#ruleEd"));
  templatePicker($("#tpl"), kwEd, ruleEd);
  let tab = "up";
  const files = [];   // {file, kol, title, state, pct, msg, id}
  const drives = [{ url: "", kol: "", title: "" }];

  $$(".tabs button", view).forEach(b => b.onclick = () => {
    tab = b.dataset.tab;
    $$(".tabs button", view).forEach(x => x.classList.toggle("on", x === b));
    $$("[data-pane]", view).forEach(p => p.hidden = p.dataset.pane !== tab);
    sum();
  });

  function sum() {
    const n = tab === "up" ? files.filter(f => f.state === "ready").length : drives.filter(d => d.url.trim()).length;
    $("#sumLine").textContent = n ? `พร้อมส่งตรวจ ${n} คลิป` : "";
  }

  /* --- ไฟล์ --- */
  const drop = $("#drop"), fin = $("#fileIn");
  drop.onclick = () => fin.click();
  drop.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fin.click(); } };
  drop.ondragover = e => { e.preventDefault(); drop.classList.add("over"); };
  drop.ondragleave = () => drop.classList.remove("over");
  drop.ondrop = e => { e.preventDefault(); drop.classList.remove("over"); addFiles(e.dataTransfer.files); };
  fin.onchange = () => { addFiles(fin.files); fin.value = ""; };

  function addFiles(list) {
    for (const f of list) {
      const ext = "." + (f.name.split(".").pop() || "").toLowerCase();
      if (!ACCEPT.includes(ext)) { toast(`"${f.name}" ไม่รองรับ (รองรับ MP4, MOV, WebM)`, "err"); continue; }
      if (f.size > MAX_MB * 1024 * 1024) { toast(`"${f.name}" ใหญ่เกิน ${MAX_MB} MB`, "err"); continue; }
      if (f.size === 0) { toast(`"${f.name}" เป็นไฟล์ว่าง`, "err"); continue; }
      if (files.some(x => x.file.name === f.name && x.file.size === f.size && x.state === "ready")) continue;
      files.push({ file: f, kol: "", title: f.name.replace(/\.[^.]+$/, ""), state: "ready", pct: 0 });
    }
    renderFiles();
  }
  function renderFiles() {
    $("#flist").innerHTML = files.map((f, i) => `<div class="fitem" data-i="${i}">
      <div class="fname"><b>${esc(f.file.name)}</b><span class="muted">${fmtSize(f.file.size)}</span></div>
      <label class="f">ชื่อ KOL<input type="text" data-k="kol" value="${esc(f.kol)}" maxlength="200" ${f.state !== "ready" ? "disabled" : ""}></label>
      <label class="f">ชื่อคลิป<input type="text" data-k="title" value="${esc(f.title)}" maxlength="300" ${f.state !== "ready" ? "disabled" : ""}></label>
      <div></div>
      <button class="btn sm ghost danger" data-rm="${i}" ${f.state === "uploading" ? "disabled" : ""}>นำออก</button>
      <div class="fstat">${fileStat(f)}</div></div>`).join("");
    sum();
  }
  function fileStat(f) {
    if (f.state === "ready") return `<span class="muted">รออัปโหลด</span>`;
    if (f.state === "uploading") return `<span>กำลังอัปโหลด ${Math.round(f.pct * 100)}%</span><div class="bar"><span style="width:${f.pct * 100}%"></span></div>`;
    if (f.state === "done") return `<span class="badge b-ok">ส่งเข้าคิวแล้ว</span>${f.msg ? `<span class="muted">${esc(f.msg)}</span>` : ""}<a href="#/video/${f.id}">ดูผล</a>`;
    return `<span class="badge b-err">ไม่สำเร็จ</span><span class="err-t">${esc(f.msg)}</span>`;
  }
  $("#flist").addEventListener("input", e => {
    const k = e.target.dataset.k; if (!k) return;
    files[+e.target.closest("[data-i]").dataset.i][k] = e.target.value;
  });
  $("#flist").addEventListener("click", e => {
    const rm = e.target.closest("[data-rm]");
    if (rm) { files.splice(+rm.dataset.rm, 1); renderFiles(); }
  });

  /* --- Google Drive --- */
  function renderDrive() {
    $("#dlist").innerHTML = drives.map((d, i) => `<div class="fitem" data-i="${i}" style="grid-template-columns:2fr 1fr 1fr auto">
      <label class="f">ลิงก์วิดีโอ <span data-src class="muted" style="text-transform:none;letter-spacing:0">${esc(d.url.trim() ? parseLink(d.url).name || "" : "")}</span>
        <input type="url" data-k="url" value="${esc(d.url)}" placeholder="วางลิงก์ Drive, YouTube, TikTok, IG หรือ Facebook" ${d.state === "done" ? "disabled" : ""}>
        <span class="err-t" data-err>${esc(d.err || "")}</span></label>
      <label class="f">ชื่อ KOL<input type="text" data-k="kol" value="${esc(d.kol)}" maxlength="200" ${d.state === "done" ? "disabled" : ""}></label>
      <label class="f">ชื่อคลิป<input type="text" data-k="title" value="${esc(d.title)}" maxlength="300" ${d.state === "done" ? "disabled" : ""}></label>
      ${d.state === "done" ? `<a class="btn sm" href="#/video/${d.id}">ดูผล</a>` : `<button class="btn sm ghost danger" data-rm="${i}">นำออก</button>`}
    </div>`).join("");
    sum();
  }
  $("#dlist").addEventListener("input", e => {
    const k = e.target.dataset.k; if (!k) return;
    const d = drives[+e.target.closest("[data-i]").dataset.i];
    d[k] = e.target.value;
    if (k === "url") {
      const L = d.url.trim() ? parseLink(d.url) : {};
      d.err = L.error || "";
      const lab = e.target.closest("label");
      lab.querySelector("[data-err]").textContent = d.err;
      lab.querySelector("[data-src]").textContent = L.name || "";
      sum();
    }
  });
  $("#dlist").addEventListener("click", e => {
    const rm = e.target.closest("[data-rm]");
    if (rm) { drives.splice(+rm.dataset.rm, 1); if (!drives.length) drives.push({ url: "", kol: "", title: "" }); renderDrive(); }
  });
  $("#addDrive").onclick = () => { drives.push({ url: "", kol: "", title: "" }); renderDrive(); };
  renderDrive();

  /* --- ส่งตรวจ --- */
  $("#go").onclick = async () => {
    let keywords, rules;
    try { keywords = kwEd.get(); rules = ruleEd.get(); } catch (e) { return toast(e.message, "err"); }
    const common = { campaign_name: $("#campaign").value.trim(), review_date: $("#rdate").value || today(), language: $("#lang").value, proofread: $("#proof").checked ? "true" : "false" };
    const btn = $("#go");
    if (tab === "up") {
      const todo = files.filter(f => f.state === "ready");
      if (!todo.length) return toast("กรุณาเลือกไฟล์วิดีโออย่างน้อย 1 ไฟล์", "err");
      if (todo.some(f => !f.kol.trim())) return toast("กรุณากรอกชื่อ KOL ให้ครบทุกไฟล์", "err");
      btn.disabled = true;
      let ok = 0;
      for (const f of todo) {
        f.state = "uploading"; f.pct = 0; renderFiles();
        try {
          const r = await uploadVideo(f.file, { ...common, kol_name: f.kol.trim(), clip_title: f.title.trim(), keywords, rules },
            p => { f.pct = p; const el = $(`#flist [data-i="${files.indexOf(f)}"] .fstat`); if (el) el.innerHTML = fileStat(f); });
          f.state = "done"; f.id = r.id; ok++;
          f.msg = r.reused_transcript ? "ไฟล์นี้เคยถอดเสียงแล้ว ใช้ผลเดิม ไม่เสียโควตา" : "";
          if ($("#keepLocal").checked) LocalMedia.put(r.id, f.file).catch(() => toast("เก็บสำเนาในเครื่องไม่ได้ (พื้นที่เบราว์เซอร์อาจเต็ม)", "err"));
        } catch (e) { f.state = "error"; f.msg = e.message; }
        renderFiles();
      }
      btn.disabled = false;
      if (ok) { toast(`ส่งเข้าคิวแล้ว ${ok} คลิป`, "ok"); refreshBusy(); }
    } else {
      const todo = drives.filter(d => d.url.trim() && d.state !== "done");
      if (!todo.length) return toast("กรุณาวางลิงก์วิดีโออย่างน้อย 1 ลิงก์", "err");
      for (const d of todo) d.err = parseLink(d.url).error || "";
      if (todo.some(d => d.err)) { renderDrive(); return toast("มีลิงก์ที่ไม่ถูกต้อง", "err"); }
      if (todo.some(d => !d.kol.trim())) return toast("กรุณากรอกชื่อ KOL ให้ครบทุกลิงก์", "err");
      btn.disabled = true;
      let ok = 0;
      for (const d of todo) {
        try {
          const base = { ...common, kol_name: d.kol.trim(), clip_title: d.title.trim(), keywords, rules };
          const r = parseLink(d.url).kind === "drive" ? await API.addDrive({ ...base, drive_url: d.url.trim() })
            : await API.addLink({ ...base, url: d.url.trim() });
          d.state = "done"; d.id = r.id; ok++;
        } catch (e) { d.err = e.message; }
      }
      renderDrive();
      btn.disabled = false;
      if (ok) { toast(`ส่งเข้าคิวแล้ว ${ok} คลิป ระบบจะดาวน์โหลดจากลิงก์ให้`, "ok"); refreshBusy(); }
    }
  };
}

/* ---------- ตรวจสอบวิดีโอ (คิว / สถานะ) ---------- */
async function pageVideos(view) {
  if (!$("#vlist", view)) {
    view.innerHTML = `<div class="card"><div class="hd"><h2>คลิปทั้งหมด</h2>
      <select id="vst" style="width:auto;margin-left:auto"><option value="">ทุกสถานะ</option><option value="processing">กำลังประมวลผล</option>
      <option value="queued">รอคิว</option><option value="done">ตรวจเสร็จ</option><option value="failed">ล้มเหลว</option></select>
      <a class="btn sm pri" href="#/add">＋ เพิ่มวิดีโอ</a></div>
      <div class="bd" style="padding-top:10px"><div class="note" id="vsum"></div></div>
      <div class="tbl-wrap" id="vlist"></div></div>`;
    $("#vst").onchange = () => pageVideos(view);
  }
  const rows = await API.list({ status: $("#vst").value, limit: 200 });
  const c = s => rows.filter(v => v.status === s).length;
  $("#vsum").innerHTML = `แสดง ${rows.length} คลิป · รอคิว ${c("queued")} · กำลังประมวลผล ${c("processing")} · ตรวจเสร็จ ${c("done")} · ล้มเหลว ${c("failed")}
    <br><small>ระบบประมวลผลทีละคลิปตามลำดับคิว ปิดหน้านี้ได้ การประมวลผลยังทำต่อบนเซิร์ฟเวอร์</small>`;
  $("#vlist").innerHTML = rows.length ? videoTable(rows, false) : `<div class="empty"><b>ไม่มีคลิป</b>เพิ่มวิดีโอเพื่อเริ่มตรวจสอบ</div>`;
  bindVideoTable($("#vlist"), () => pageVideos(view));
  return rows.some(v => v.status === "queued" || v.status === "processing");
}

/* ---------- ชุด Keyword ---------- */
async function pageTemplates(view) {
  view.innerHTML = `<div class="stack"><div class="card" id="tplForm" hidden></div>
    <div class="card"><div class="hd"><h2>ชุด Keyword ที่บันทึกไว้</h2><button class="btn sm pri" id="newTpl" style="margin-left:auto">＋ สร้างชุดใหม่</button></div>
    <div id="tplList"><div class="empty"><span class="spin"></span></div></div></div></div>`;
  let tpls = [];
  async function load() {
    tpls = await API.templates();
    $("#tplList").innerHTML = tpls.length ? `<table class="t"><thead><tr><th>ชื่อชุด</th><th>Keyword</th><th>เงื่อนไข</th><th></th></tr></thead><tbody>
      ${tpls.map(t => `<tr><td><b>${esc(t.name)}</b></td>
        <td><div class="chips">${t.keywords.slice(0, 12).map(k => `<span class="chip" style="padding-right:10px">${esc(k)}</span>`).join("")}${t.keywords.length > 12 ? `<span class="muted">+${t.keywords.length - 12}</span>` : ""}</div></td>
        <td>${t.rules.length ? t.rules.map(r => `<div><small>${esc(ruleLabel(r))}</small></div>`).join("") : `<span class="muted">—</span>`}</td>
        <td style="white-space:nowrap"><button class="btn sm" data-edit="${t.id}">แก้ไข</button> <button class="btn sm ghost danger" data-del="${t.id}">ลบ</button></td></tr>`).join("")}
      </tbody></table>` : `<div class="empty"><b>ยังไม่มีชุด Keyword</b>สร้างชุดไว้ใช้ซ้ำกับหลายคลิปในแคมเปญเดียวกัน</div>`;
  }
  function form(t) {
    const f = $("#tplForm");
    f.hidden = false;
    f.innerHTML = `<div class="hd"><h2>${t ? "แก้ไขชุด Keyword" : "สร้างชุด Keyword ใหม่"}</h2></div><div class="bd stack">
      <label class="f">ชื่อชุด<input type="text" id="tName" maxlength="200" value="${esc(t?.name || "")}" placeholder="เช่น Cabal Revolution - CBT"></label>
      <div><div class="f" style="margin-bottom:6px">Keyword</div><div id="tKw"></div></div>
      <div><div class="f" style="margin-bottom:6px">เงื่อนไขตาม Brief</div><div id="tRules"></div></div>
      <div class="row" style="justify-content:flex-end"><button class="btn" id="tCancel">ยกเลิก</button><button class="btn pri" id="tSave">บันทึก</button></div></div>`;
    const kw = keywordEditor($("#tKw"), t?.keywords), ru = rulesEditor($("#tRules"), t?.rules);
    $("#tName").focus();
    f.scrollIntoView({ behavior: "smooth", block: "start" });
    $("#tCancel").onclick = () => { f.hidden = true; };
    $("#tSave").onclick = async () => {
      const name = $("#tName").value.trim();
      if (!name) return toast("กรุณาตั้งชื่อชุด Keyword", "err");
      let body;
      try { body = { name, keywords: kw.get(), rules: ru.get() }; } catch (e) { return toast(e.message, "err"); }
      if (!body.keywords.length && !body.rules.length) return toast("กรุณาใส่ Keyword หรือเงื่อนไขอย่างน้อย 1 รายการ", "err");
      try {
        t ? await API.updateTpl(t.id, body) : await API.createTpl(body);
        toast("บันทึกชุด Keyword แล้ว", "ok"); f.hidden = true; load();
      } catch (e) { toast(e.message, "err"); }
    };
  }
  $("#newTpl").onclick = () => form(null);
  $("#tplList").onclick = async e => {
    const ed = e.target.closest("[data-edit]"), dl = e.target.closest("[data-del]");
    if (ed) form(tpls.find(t => t.id === ed.dataset.edit));
    if (dl) {
      const t = tpls.find(x => x.id === dl.dataset.del);
      if (!await confirmBox("ลบชุด Keyword?", `ลบชุด "${esc(t.name)}" ถาวร (คลิปที่ตรวจไปแล้วไม่ได้รับผลกระทบ)`, "ลบ")) return;
      try { await API.deleteTpl(t.id); toast("ลบแล้ว", "ok"); load(); } catch (er) { toast(er.message, "err"); }
    }
  };
  await load();
}

/* ---------- ประวัติการตรวจสอบ ---------- */
async function pageHistory(view) {
  view.innerHTML = `<div class="card"><div class="hd">
      <input type="search" id="hq" placeholder="ค้นหาชื่อ KOL, แคมเปญ หรือชื่อคลิป" style="max-width:360px">
      <select id="hst" style="width:auto"><option value="">ทุกสถานะ</option><option value="done">ตรวจเสร็จ</option><option value="failed">ล้มเหลว</option>
        <option value="processing">กำลังประมวลผล</option><option value="queued">รอคิว</option></select>
      <div class="row" style="margin-left:auto"><span class="hint" id="hsel"></span>
        <button class="btn sm" data-x="xlsx">ส่งออก Excel</button><button class="btn sm" data-x="csv-keyword">CSV Keyword</button>
        <button class="btn sm" data-x="csv-compliance">CSV Compliance</button></div></div>
    <div class="tbl-wrap" id="hlist"></div>
    <div class="bd" style="text-align:center" id="hmore" hidden><button class="btn sm">โหลดเพิ่ม</button></div></div>`;
  let rows = [], timer;
  const sel = new Set();
  async function load(append = false) {
    const page = await API.list({ q: $("#hq").value.trim(), status: $("#hst").value, limit: 50, offset: append ? rows.length : 0 });
    rows = append ? rows.concat(page) : page;
    if (!append) sel.clear();
    $("#hlist").innerHTML = rows.length ? videoTable(rows, true) : `<div class="empty"><b>ไม่พบรายการ</b>ลองเปลี่ยนคำค้นหาหรือสถานะ</div>`;
    $$("[data-sel]", $("#hlist")).forEach(c => c.checked = sel.has(c.dataset.sel));
    $("#hmore").hidden = page.length < 50;
    upd();
  }
  function upd() {
    $("#hsel").textContent = sel.size ? `เลือก ${sel.size} คลิป` : "ส่งออกทุกคลิปที่ตรวจเสร็จ (หรือเลือกเฉพาะบางคลิป)";
  }
  $("#hq").oninput = () => { clearTimeout(timer); timer = setTimeout(() => load().catch(e => toast(e.message, "err")), 350); };
  $("#hst").onchange = () => load().catch(e => toast(e.message, "err"));
  $("#hmore button").onclick = () => load(true).catch(e => toast(e.message, "err"));
  $("#hlist").addEventListener("change", e => {
    if (e.target.matches("[data-all]")) {
      $$("[data-sel]", $("#hlist")).forEach(c => { c.checked = e.target.checked; c.checked ? sel.add(c.dataset.sel) : sel.delete(c.dataset.sel); });
    } else if (e.target.matches("[data-sel]")) {
      e.target.checked ? sel.add(e.target.dataset.sel) : sel.delete(e.target.dataset.sel);
    }
    upd();
  });
  bindVideoTable($("#hlist"), () => load());
  $$("[data-x]", view).forEach(b => b.onclick = async () => {
    const [fmt, sheet] = b.dataset.x === "xlsx" ? ["xlsx", "keyword"] : ["csv", b.dataset.x.split("-")[1]];
    b.disabled = true;
    try { await API.exportReport(fmt, sheet, [...sel]); } catch (e) { toast(e.message, "err"); }
    b.disabled = false;
  });
  await load();
}

/* ---------- ตั้งค่าระบบ ---------- */
async function pageSettings(view, session) {
  view.innerHTML = `<div class="stack" style="max-width:820px">
    <div class="card"><div class="hd"><h2>บัญชีของฉัน</h2><button class="btn sm" id="logout" style="margin-left:auto">ออกจากระบบ</button></div><div class="bd stack">
      <div><b>${esc(session?.user?.username || "—")}</b> ${session?.user?.is_admin ? `<span class="badge b-blue">ผู้ดูแลระบบ</span>` : ""}
        <br><small>ข้อมูลคลิปและชุด Keyword ของแต่ละบัญชีแยกจากกัน คนอื่นมองไม่เห็น</small></div>
      <form id="pwForm" class="grid3" autocomplete="off">
        <label class="f">รหัสผ่านปัจจุบัน<input type="password" id="pwCur" autocomplete="current-password"></label>
        <label class="f">รหัสผ่านใหม่<input type="password" id="pwNew" autocomplete="new-password"></label>
        <label class="f">ยืนยันรหัสผ่านใหม่<input type="password" id="pwNew2" autocomplete="new-password"></label>
        <div><button class="btn pri" type="submit">เปลี่ยนรหัสผ่าน</button></div>
      </form></div></div>
    ${session?.user?.is_admin ? `<div class="card"><div class="hd"><h2>จัดการผู้ใช้</h2><span class="muted">เฉพาะผู้ดูแลระบบ</span></div>
      <div class="bd stack"><form id="uForm" class="grid3" autocomplete="off" style="align-items:end">
        <label class="f">ชื่อผู้ใช้ใหม่<input type="text" id="uName" autocapitalize="none" spellcheck="false" placeholder="a-z, 0-9 . _ -"></label>
        <label class="f">รหัสผ่านเริ่มต้น<input type="password" id="uPw" autocomplete="new-password"></label>
        <div class="row"><label class="row hint" style="gap:6px"><input type="checkbox" id="uAdmin">ผู้ดูแลระบบ</label>
          <button class="btn pri" type="submit">＋ เพิ่มผู้ใช้</button></div></form>
        <div class="tbl-wrap" id="uList"></div></div></div>` : ""}
    <div class="card"><div class="hd"><h2>สถานะเซิร์ฟเวอร์</h2><button class="btn sm" id="recheck" style="margin-left:auto">ตรวจอีกครั้ง</button></div>
      <div class="bd" id="hstat"><span class="spin"></span> กำลังตรวจ…</div></div>
    <div class="card"><div class="hd"><h2>วิดีโอที่เก็บในเบราว์เซอร์นี้</h2></div><div class="bd stack">
      <div id="lstat" class="muted">กำลังตรวจ…</div>
      <div class="row"><button class="btn danger" id="lclear">ล้างวิดีโอที่เก็บในเครื่องนี้</button>
      <span class="hint">ไม่กระทบผลตรวจบนเซิร์ฟเวอร์ เพียงแต่จะต้องเลือกไฟล์ใหม่เมื่อต้องการเปิดเล่น</span></div></div></div>
    <div class="card"><div class="hd"><h2>การแสดงผล</h2></div><div class="bd">
      <label class="row" style="gap:10px"><input type="checkbox" id="fxOn" ${SnowFX.enabled() ? "checked" : ""}>
        <span>พื้นหลังหิมะเคลื่อนไหว<br><span class="hint">ปิดได้ถ้าเครื่องช้าหรือต้องการหน้าจอนิ่ง (จำค่าไว้ในเบราว์เซอร์นี้)</span></span></label></div></div>
    <div class="card"><div class="hd"><h2>การตั้งค่าการเชื่อมต่อ</h2></div><div class="bd">
      <table class="t"><tbody>
        <tr><td style="width:180px">Backend API</td><td><code>${esc(API_BASE)}</code></td></tr></tbody></table>
      <p class="hint">แก้ได้ที่ไฟล์ <code>frontend/js/config.js</code> · ฐานข้อมูลและ API Key ของ AI ตั้งค่าบนเซิร์ฟเวอร์เท่านั้น (Environment ของ Backend)</p></div></div></div>`;
  $("#logout").onclick = () => logout();
  $("#fxOn").onchange = e => SnowFX.set(e.target.checked);
  $("#pwForm").onsubmit = async e => {
    e.preventDefault();
    const cur = $("#pwCur").value, n1 = $("#pwNew").value, n2 = $("#pwNew2").value;
    if (!cur || !n1) return toast("กรุณากรอกรหัสผ่านให้ครบ", "err");
    if (n1 !== n2) return toast("รหัสผ่านใหม่ทั้งสองช่องไม่ตรงกัน", "err");
    try {
      const r = await API.changePassword(cur, n1);
      Auth.set(r.token, !!localStorage.getItem(TOKEN_KEY));
      $("#pwForm").reset();
      toast("เปลี่ยนรหัสผ่านแล้ว เครื่องอื่นที่ล็อกอินบัญชีนี้ไว้จะต้องล็อกอินใหม่", "ok");
    } catch (er) { toast(er.message, "err"); }
  };
  if (session?.user?.is_admin) adminUsers(session.user);
  async function check() {
    $("#hstat").innerHTML = `<span class="spin"></span> กำลังตรวจ… (เซิร์ฟเวอร์ฟรีอาจใช้เวลาตื่นประมาณ 1 นาที)`;
    const h = await health();
    if (!h) { $("#hstat").innerHTML = `<div class="note err">เชื่อมต่อ Backend ไม่ได้ ตรวจสอบ API_BASE ใน config.js และว่าเซิร์ฟเวอร์ทำงานอยู่</div>`; return; }
    const yes = (ok, t, f) => `<span class="badge ${ok ? "b-ok" : "b-err"}">${ok ? t : f}</span>`;
    $("#hstat").innerHTML = `<table class="t"><tbody>
      <tr><td style="width:180px">เซิร์ฟเวอร์</td><td>${yes(true, "ทำงานปกติ")}</td></tr>
      <tr><td>FFmpeg (แยกเสียง)</td><td>${yes(h.ffmpeg, "พร้อม", "ไม่พบ")}</td></tr>
      <tr><td>บริการถอดเสียง</td><td>${yes(h.stt_configured, "ตั้งค่าแล้ว", "ยังไม่ได้ตั้ง GROQ_API_KEY")} <small>${esc(h.stt_model || "")}</small></td></tr>
      <tr><td>AI วิเคราะห์ความหมาย</td><td><small>${esc(h.llm_model || "—")}</small></td></tr>
      ${"ocr" in h ? `<tr><td>OCR ข้อความบนวิดีโอ</td><td>${yes(h.ocr, "พร้อม (ไทย + อังกฤษ)", "ไม่พบ Tesseract ภาษาไทย/อังกฤษ")}</td></tr>` : ""}
      <tr><td>ขนาดไฟล์สูงสุด</td><td>${h.max_upload_mb || "—"} MB</td></tr></tbody></table>`;
  }
  $("#recheck").onclick = check;
  async function lstat() {
    const keys = await LocalMedia.keys();
    let usage = "";
    if (navigator.storage?.estimate) { const e = await navigator.storage.estimate(); usage = ` · ใช้พื้นที่ประมาณ ${fmtSize(e.usage || 0)}`; }
    $("#lstat").textContent = `เก็บไว้ ${keys.length} ไฟล์${usage}`;
  }
  $("#lclear").onclick = async () => {
    if (!await confirmBox("ล้างวิดีโอในเครื่องนี้?", "ลบสำเนาวิดีโอที่เก็บไว้ในเบราว์เซอร์นี้ทั้งหมด (ผลตรวจบนเซิร์ฟเวอร์ยังอยู่ครบ)", "ล้าง")) return;
    await LocalMedia.clear(); toast("ล้างแล้ว", "ok"); lstat();
  };
  lstat();
  check();
}

/* ---------- จัดการผู้ใช้ (ผู้ดูแลระบบ) ---------- */
async function adminUsers(me) {
  let users = [];
  async function load() {
    users = await API.users();
    $("#uList").innerHTML = `<table class="t"><thead><tr><th>ชื่อผู้ใช้</th><th>สิทธิ์</th><th>สถานะ</th><th>สร้างเมื่อ</th><th></th></tr></thead><tbody>
      ${users.map(u => `<tr data-u="${u.id}"><td><b>${esc(u.username)}</b>${u.id === me.id ? ` <small>(คุณ)</small>` : ""}</td>
        <td>${u.is_admin ? `<span class="badge b-blue">ผู้ดูแลระบบ</span>` : `<span class="badge b-gray">ผู้ใช้ทั่วไป</span>`}</td>
        <td>${u.disabled ? `<span class="badge b-err">ระงับ</span>` : `<span class="badge b-ok">ใช้งานได้</span>`}</td>
        <td class="mono">${fmtDate(u.created_at)}</td>
        <td style="white-space:nowrap">${u.id === me.id ? "" : `<button class="btn sm" data-a="pw">ตั้งรหัสใหม่</button>
          <button class="btn sm" data-a="admin">${u.is_admin ? "ถอดสิทธิ์ผู้ดูแล" : "ให้สิทธิ์ผู้ดูแล"}</button>
          <button class="btn sm" data-a="dis">${u.disabled ? "เปิดใช้งาน" : "ระงับ"}</button>
          <button class="btn sm ghost danger" data-a="del">ลบ</button>`}</td></tr>`).join("")}</tbody></table>`;
  }
  $("#uForm").onsubmit = async e => {
    e.preventDefault();
    try {
      const u = await API.createUser({ username: $("#uName").value.trim().toLowerCase(), password: $("#uPw").value, is_admin: $("#uAdmin").checked });
      toast(`เพิ่มผู้ใช้ "${u.username}" แล้ว ส่งชื่อผู้ใช้และรหัสผ่านให้เจ้าของบัญชีเอง`, "ok");
      $("#uForm").reset(); load();
    } catch (er) { toast(er.message, "err"); }
  };
  $("#uList").onclick = async e => {
    const b = e.target.closest("[data-a]"); if (!b) return;
    const u = users.find(x => x.id === b.closest("[data-u]").dataset.u);
    try {
      if (b.dataset.a === "pw") {
        const pw = await promptBox(`ตั้งรหัสผ่านใหม่ให้ "${u.username}"`, "รหัสผ่านใหม่ (อย่างน้อย 6 ตัวอักษร)");
        if (!pw) return;
        await API.updateUser(u.id, { password: pw });
        toast("ตั้งรหัสผ่านใหม่แล้ว ผู้ใช้คนนี้ต้องล็อกอินใหม่ทุกเครื่อง", "ok");
      } else if (b.dataset.a === "admin") {
        await API.updateUser(u.id, { is_admin: !u.is_admin }); toast("บันทึกแล้ว", "ok");
      } else if (b.dataset.a === "dis") {
        await API.updateUser(u.id, { disabled: !u.disabled }); toast(u.disabled ? "เปิดใช้งานแล้ว" : "ระงับบัญชีแล้ว", "ok");
      } else {
        if (!await confirmBox(`ลบผู้ใช้ "${esc(u.username)}"?`, "คลิป ผลตรวจ และชุด Keyword ทั้งหมดของบัญชีนี้จะถูกลบถาวร กู้คืนไม่ได้", "ลบถาวร")) return;
        await API.deleteUser(u.id); toast("ลบผู้ใช้แล้ว", "ok");
      }
      load();
    } catch (er) { toast(er.message, "err"); }
  };
  await load();
}
