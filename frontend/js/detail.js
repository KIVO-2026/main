/* หน้าผลตรวจของคลิป: Video Player + Transcript + Keyword + Compliance + Proof Read */
const STEPS = ["queued", "downloading", "extracting", "transcribing", "ocr", "proofreading", "analyzing", "done"];
const STAGE_X = { ocr: "อ่านข้อความบนวิดีโอ (OCR)", proofreading: "ตรวจคำผิดข้อความบนวิดีโอ" };
let DV = null;   // สถานะของหน้าที่เปิดอยู่

function stageName(s) { return STAGE_X[s] || STAGE[s] || s; }

async function pageDetail(view, id) {
  const v = await API.get(id);
  const sameDone = DV && DV.id === id && DV.v.status === "done" && v.status === "done" && $("#dv", view);
  if (sameDone) return false;
  if (v.status !== "done") { renderPending(view, v); return v.status !== "failed"; }
  renderDone(view, v);
  return false;
}

function headHtml(v) {
  return `<div class="dhead"><div class="grow"><div class="row"><h2>${esc(v.clip_title || v.original_filename || "ไม่มีชื่อคลิป")}</h2>${statusBadge(v)}
      ${v.compliance_overall ? badge(CP_ST, v.compliance_overall) : ""}</div>
    <div class="meta"><span>KOL: <b>${esc(v.kol_name || "—")}</b></span><span>แคมเปญ: ${esc(v.campaign_name || "—")}</span>
      <span>วันที่ตรวจ: ${fmtDate(v.review_date)}</span><span>ที่มา: ${v.source_url ? `<a href="${esc(v.source_url)}" target="_blank" rel="noopener">${esc(sourceName(v))}</a>` : esc(v.original_filename || "อัปโหลด")}</span>
      ${v.duration_sec ? `<span>ความยาว: ${fmtTs(v.duration_sec)}</span>` : ""}
      ${v.detected_language ? `<span>ภาษาที่ตรวจพบ: ${esc(v.detected_language)}</span>` : ""}</div></div>
    <div class="row">
      ${v.status === "done" ? `<button class="btn sm" data-x="txt">Transcript (.txt)</button><button class="btn sm" data-x="xlsx">รายงาน Excel</button>
        <button class="btn sm" data-x="csv-keyword">CSV Keyword</button><button class="btn sm" data-x="csv-compliance">CSV Compliance</button>
        ${v.ocr_results?.items?.length ? `<button class="btn sm" data-x="csv-proofread">CSV Proof Read</button>` : ""}` : ""}
      ${v.status === "failed" ? `<button class="btn sm pri" data-act="retry">ลองใหม่</button>` : ""}
      <button class="btn sm ghost danger" data-act="del" ${v.status === "processing" ? "disabled" : ""}>ลบ</button></div></div>`;
}

function bindHead(view, v) {
  $$("[data-x]", view).forEach(b => b.onclick = async () => {
    b.disabled = true;
    try {
      if (b.dataset.x === "txt") await API.exportTxt(v.id);
      else if (b.dataset.x === "xlsx") await API.exportReport("xlsx", "keyword", [v.id]);
      else await API.exportReport("csv", b.dataset.x.split("-")[1], [v.id]);
    } catch (e) { toast(e.message, "err"); }
    b.disabled = false;
  });
  const rt = $("[data-act=retry]", view), dl = $("[data-act=del]", view);
  if (rt) rt.onclick = async () => {
    try { await API.retry(v.id); toast("ส่งเข้าคิวใหม่แล้ว", "ok"); DV = null; route(); } catch (e) { toast(e.message, "err"); }
  };
  dl.onclick = async () => {
    if (!await confirmBox("ลบคลิปนี้?", "ผลถอดเสียงและผลตรวจของคลิปนี้จะถูกลบถาวร กู้คืนไม่ได้", "ลบถาวร")) return;
    try { await API.del(v.id); await LocalMedia.del(v.id); toast("ลบแล้ว", "ok"); location.hash = "#/videos"; } catch (e) { toast(e.message, "err"); }
  };
}

function renderPending(view, v) {
  DV = { id: v.id, v };
  const steps = STEPS.filter(s => s !== "downloading" || v.source_type === "drive" || v.source_type === "social").filter(s => (s !== "ocr" && s !== "proofreading") || v.proofread);
  const cur = steps.indexOf(v.stage === "starting" ? "queued" : v.stage);
  view.innerHTML = `<div class="stack"><a href="#/videos" class="hint">← กลับไปหน้าตรวจสอบวิดีโอ</a>${headHtml(v)}
    <div class="card"><div class="bd">
      ${v.status === "failed" ? `<div class="note err"><b>ประมวลผลไม่สำเร็จ:</b> ${esc(v.error_message || "ไม่ทราบสาเหตุ")}</div>
        <p class="hint">กด "ลองใหม่" เพื่อส่งเข้าคิวอีกครั้ง (ลองแล้ว ${v.attempts} ครั้ง)</p>` : `
      <div class="row"><span class="spin"></span><b>${esc(stageName(v.stage))}</b><span class="muted">${v.progress || 0}%</span></div>
      <div class="bar" style="margin-top:10px"><span style="width:${Math.max(3, v.progress || 0)}%"></span></div>
      <div class="stage">${steps.map((s, i) => `<span class="${i < cur ? "ok" : i === cur ? "on" : ""}">${esc(stageName(s))}</span>`).join("")}</div>
      ${v.error_message ? `<div class="note warn" style="margin-top:12px">${esc(v.error_message)}</div>` : ""}
      <p class="hint" style="margin-top:12px">หน้านี้อัปเดตอัตโนมัติ ปิดหน้านี้ได้ ระบบยังประมวลผลต่อบนเซิร์ฟเวอร์</p>`}
    </div></div></div>`;
  bindHead(view, v);
}

/* ---------- ผลตรวจ ---------- */
function renderDone(view, v) {
  if (DV?.url) URL.revokeObjectURL(DV.url);
  DV = { id: v.id, v, segs: v.transcript || [], video: null, url: null, cur: -1, q: "" };
  const kr = v.keyword_results || [], cr = v.compliance_results || [], ocr = v.ocr_results;
  const low = DV.segs.filter(s => s.low_confidence).length;
  view.innerHTML = `<div class="stack" id="dv"><a href="#/videos" class="hint">← กลับไปหน้าตรวจสอบวิดีโอ</a>${headHtml(v)}
    <div class="two">
      <div class="card player"><div class="bd">
        <div class="vbox" id="vbox"></div>
        <div class="ctrl" id="ctrl" hidden>
          <button class="btn sm" id="pp" style="min-width:74px">▶ เล่น</button>
          <button class="btn sm ghost" data-skip="-5" title="ย้อน 5 วินาที">−5 วิ</button>
          <button class="btn sm ghost" data-skip="5" title="ไปข้างหน้า 5 วินาที">+5 วิ</button>
          <input type="range" id="tl" min="0" max="1000" value="0" step="1" aria-label="Timeline">
          <span class="time" id="tm">00:00:00 / 00:00:00</span>
          <label class="hint">ความเร็ว <select id="spd">${[0.5, 0.75, 1, 1.25, 1.5, 2].map(r => `<option value="${r}" ${r === 1 ? "selected" : ""}>${r}x</option>`).join("")}</select></label>
          <button class="btn sm ghost" id="fs" title="เต็มจอ">⛶</button>
        </div>
        <div id="vsrc" class="hint" style="margin-top:8px"></div>
      </div></div>

      <div class="card"><div class="hd"><h2>Transcript</h2><span class="muted">${DV.segs.length} ช่วง${low ? ` · ไม่มั่นใจ/ฟังไม่ชัด ${low} ช่วง` : ""}</span>
          <label class="hint row" style="margin-left:auto;gap:4px"><input type="checkbox" id="follow" checked>เลื่อนตามวิดีโอ</label></div>
        <div class="bd" style="padding-bottom:6px">
          <div class="row"><input type="search" id="tq" placeholder="ค้นหาใน Transcript" class="grow"><span class="hint" id="tqn"></span></div>
          <div class="legend" style="margin-top:8px"><span><i style="background:#cfe0ff"></i>Keyword ตรงตัว</span>
            <span><i style="background:#ffe3bf"></i>Keyword ใกล้เคียง (ต้องฟังซ้ำ)</span><span><i style="background:#fff19a"></i>คำค้นหา</span></div>
        </div>
        <div class="tr-list" id="tr"></div></div>
    </div>

    <div class="card"><div class="hd"><h2>ผลตรวจ Keyword</h2><span class="muted">${kr.filter(k => k.status !== "not_found").length} / ${kr.length} คำที่พบ</span></div>
      <div class="tbl-wrap">${kr.length ? `<table class="t"><thead><tr><th>Keyword</th><th>สถานะ</th><th>ตรงตัว</th><th>ใกล้เคียง</th><th>ตำแหน่งที่พบ (คลิกเพื่อเปิดวิดีโอ ณ เวลานั้น)</th></tr></thead><tbody>
        ${kr.map(k => `<tr><td><b>${esc(k.keyword)}</b></td><td>${badge(KW_ST, k.status)}</td><td class="mono">${k.exact_count}</td><td class="mono">${k.similar_count}</td>
          <td><div class="hits">${k.hits.map(h => `<button class="ts-btn ${h.type === "similar" ? "sim" : ""}" data-t="${h.time}" data-seg="${h.segment_index}"
            title="${esc((h.type === "similar" ? `ใกล้เคียง ${h.score}%: ` : "") + h.match_text)}">${fmtTs(h.time)}</button>`).join("") || `<span class="muted">—</span>`}</div></td></tr>`).join("")}
        </tbody></table>` : `<div class="empty">คลิปนี้ไม่ได้ระบุ Keyword · เพิ่มได้ที่ "แก้ไข Keyword / เงื่อนไข" ด้านล่าง</div>`}</div></div>

    <div class="card"><div class="hd"><h2>Campaign Compliance</h2>${v.compliance_overall ? `<span class="muted">ภาพรวม</span>${badge(CP_ST, v.compliance_overall)}` : ""}</div>
      <div class="bd">${cr.length ? cr.map(c => `<div class="cp"><div class="row">${badge(CP_ST, c.status)}<b class="grow">${esc(ruleLabel(c.rule))}</b>
          <span class="badge ${c.ai_judged ? "b-blue" : "b-gray"}">${c.ai_judged ? "AI วิเคราะห์ความหมาย – คนต้องตรวจซ้ำ" : "นับจาก Transcript"}</span></div>
        <div class="muted" style="margin-top:4px">${esc(c.note || "")}</div>
        ${c.evidence.length ? `<div class="ev">${c.evidence.map(e => `<div><button class="ts-btn ${e.type === "similar" ? "sim" : ""}" data-t="${e.time}" data-seg="${e.segment_index}">${fmtTs(e.time)}</button>
          <span>${esc(e.text)}</span></div>`).join("")}</div>` : ""}</div>`).join("")
        : `<div class="empty" style="padding:16px">คลิปนี้ไม่ได้ระบุเงื่อนไขตาม Brief</div>`}</div></div>

    ${proofreadHtml(v)}

    <details class="card" id="editBox"><summary class="hd" style="cursor:pointer"><h2>แก้ไขข้อมูลคลิป / Keyword / เงื่อนไข แล้ววิเคราะห์ใหม่</h2></summary>
      <div class="bd stack">
        <div class="grid2"><label class="f">ชื่อ KOL<input type="text" id="eKol" maxlength="200" value="${esc(v.kol_name)}"></label>
          <label class="f">ชื่อคลิป<input type="text" id="eTitle" maxlength="300" value="${esc(v.clip_title)}"></label>
          <label class="f">แคมเปญ<input type="text" id="eCamp" maxlength="200" value="${esc(v.campaign_name)}"></label>
          <label class="f">วันที่ตรวจสอบ<input type="date" id="eDate" value="${esc(v.review_date || "")}"></label></div>
        <label class="f">ใช้ชุด Keyword<select id="eTpl"></select></label>
        <div><div class="f" style="margin-bottom:6px">Keyword</div><div id="eKw"></div></div>
        <div><div class="f" style="margin-bottom:6px">เงื่อนไขตาม Brief</div><div id="eRules"></div></div>
        <div class="row" style="justify-content:flex-end"><span class="hint grow">วิเคราะห์ใหม่จาก Transcript เดิม ไม่ถอดเสียงซ้ำ ไม่เสียโควตาถอดเสียง</span>
          <button class="btn pri" id="eSave">บันทึกและวิเคราะห์ใหม่</button></div></div></details>
  </div>`;

  bindHead(view, v);
  renderTranscript();
  setupPlayer(v);

  $("#tq").oninput = e => { DV.q = e.target.value.trim(); renderTranscript(); };
  $("#tr").onclick = e => { const s = e.target.closest("[data-i]"); if (s) seek(DV.segs[+s.dataset.i].start, +s.dataset.i); };
  view.onclick = e => {
    const b = e.target.closest(".ts-btn[data-t]");
    if (b) seek(+b.dataset.t, b.dataset.seg !== undefined ? +b.dataset.seg : null);
  };
  bindProofread(view);

  const eKw = keywordEditor($("#eKw"), v.keywords), eRu = rulesEditor($("#eRules"), v.rules);
  $("#editBox").addEventListener("toggle", () => { if ($("#editBox").open && !$("#eTpl").options.length) templatePicker($("#eTpl"), eKw, eRu); });
  $("#eSave").onclick = async () => {
    let body;
    try {
      body = { keywords: eKw.get(), rules: eRu.get(), kol_name: $("#eKol").value, clip_title: $("#eTitle").value,
        campaign_name: $("#eCamp").value, review_date: $("#eDate").value || today() };
    } catch (e) { return toast(e.message, "err"); }
    try { await API.config(v.id, body); toast("บันทึกแล้ว กำลังวิเคราะห์ใหม่", "ok"); DV = null; route(); } catch (e) { toast(e.message, "err"); }
  };
}

/* ---------- Transcript ---------- */
function markRanges(text, ranges) {
  ranges.sort((a, b) => a.s - b.s || b.e - a.e);
  let out = "", pos = 0;
  for (const r of ranges) {
    if (r.s < pos || r.e <= r.s) continue;
    out += esc(text.slice(pos, r.s)) + `<mark class="${r.c}">${esc(text.slice(r.s, r.e))}</mark>`;
    pos = r.e;
  }
  return out + esc(text.slice(pos));
}

function renderTranscript() {
  const box = $("#tr");
  if (!DV.segs.length) { box.innerHTML = `<div class="empty"><b>ไม่พบเสียงพูดในคลิปนี้</b>ระบบไม่ได้ยินข้อความที่ถอดเป็นคำพูดได้</div>`; return; }
  const kwBySeg = {};
  for (const k of DV.v.keyword_results || []) for (const h of k.hits) {
    (kwBySeg[h.segment_index] ??= []).push({ s: h.start, e: h.end, c: h.type === "exact" ? "kx" : "ks" });
  }
  const q = DV.q.toLocaleLowerCase();
  let n = 0;
  box.innerHTML = DV.segs.map((s, i) => {
    let ranges = [...(kwBySeg[i] || [])];
    if (q) {
      const low = s.text.toLocaleLowerCase();
      const qr = [];
      for (let p = low.indexOf(q); p >= 0; p = low.indexOf(q, p + q.length)) qr.push({ s: p, e: p + q.length, c: "q" });
      if (!qr.length) return "";
      n += qr.length;
      ranges = qr;   // ขณะค้นหา เน้นเฉพาะคำค้น
    }
    return `<div class="seg ${s.low_confidence ? "low" : ""} ${i === DV.cur ? "now" : ""}" data-i="${i}">
      <span class="ts">${fmtTs(s.start)}<br><small class="muted">${fmtTs(s.end)}</small></span>
      <span class="tx">${markRanges(s.text, ranges)}${s.low_confidence ? `<span class="lowtag" title="AI ไม่มั่นใจในช่วงนี้ ควรฟังซ้ำ">ไม่มั่นใจ/ฟังไม่ชัด</span>` : ""}</span></div>`;
  }).join("") || `<div class="empty">ไม่พบ "${esc(DV.q)}"</div>`;
  $("#tqn").textContent = q ? `พบ ${n} ตำแหน่ง` : "";
}

/* ---------- Video Player ---------- */
async function setupPlayer(v) {
  const vbox = $("#vbox"), src = $("#vsrc");
  const blob = await LocalMedia.get(v.id);
  if (blob) { attachVideo(blob, "เล่นจากสำเนาที่เก็บในเบราว์เซอร์นี้"); return; }
  vbox.innerHTML = `<div class="ph"><div style="font-size:15px;color:#fff;margin-bottom:6px">ยังไม่มีวิดีโอสำหรับเล่นในเครื่องนี้</div>
    เซิร์ฟเวอร์ลบไฟล์วิดีโอทิ้งหลังถอดเสียงเสร็จเพื่อความปลอดภัย<br>เลือกไฟล์เดียวกันจากเครื่องเพื่อเปิดเล่นคู่กับ Transcript
    <div style="margin-top:12px"><button class="btn sm" id="pick">เลือกไฟล์วิดีโอ</button></div>
    ${v.source_url ? `<div style="margin-top:8px"><a href="${esc(v.source_url)}" target="_blank" rel="noopener" style="color:#9fc1ff">เปิดใน ${esc(sourceName(v))}</a></div>` : ""}</div>
    <input type="file" id="pickIn" accept="video/*,.mp4,.mov,.webm" hidden>`;
  src.textContent = "ไฟล์ที่เลือกจะเปิดในเบราว์เซอร์นี้เท่านั้น ไม่ถูกอัปโหลดซ้ำ";
  $("#pick").onclick = () => $("#pickIn").click();
  $("#pickIn").onchange = async e => {
    const f = e.target.files[0];
    if (!f) return;
    if (v.original_filename && f.name !== v.original_filename) toast(`ชื่อไฟล์ไม่ตรงกับไฟล์ที่ตรวจ (${v.original_filename}) ตรวจสอบว่าเป็นคลิปเดียวกัน`);
    attachVideo(f, "เล่นจากไฟล์ที่เลือก");
    LocalMedia.put(v.id, f).catch(() => {});
  };
}

function attachVideo(blob, label) {
  const vbox = $("#vbox");
  DV.url = URL.createObjectURL(blob);
  vbox.innerHTML = `<video id="vid" preload="metadata" playsinline></video>`;
  const vid = $("#vid");
  vid.src = DV.url;
  DV.video = vid;
  $("#ctrl").hidden = false;
  $("#vsrc").textContent = label;
  const pp = $("#pp"), tl = $("#tl"), tm = $("#tm");
  const upd = () => {
    const d = vid.duration || DV.v.duration_sec || 0;
    tm.textContent = `${fmtTs(vid.currentTime)} / ${fmtTs(d)}`;
    if (!tl.dragging && d) tl.value = Math.round(vid.currentTime / d * 1000);
    activeSeg(vid.currentTime);
  };
  pp.onclick = () => vid.paused ? vid.play() : vid.pause();
  vid.onclick = () => pp.click();
  vid.onplay = () => pp.textContent = "❚❚ หยุด";
  vid.onpause = () => pp.textContent = "▶ เล่น";
  vid.ontimeupdate = upd;
  vid.onloadedmetadata = upd;
  vid.onerror = () => { $("#vsrc").innerHTML = `<span class="err-t">เบราว์เซอร์เปิดไฟล์นี้ไม่ได้ (บางไฟล์ MOV เล่นได้เฉพาะ Safari)</span>`; };
  tl.oninput = () => { tl.dragging = true; const d = vid.duration || 0; tm.textContent = `${fmtTs(tl.value / 1000 * d)} / ${fmtTs(d)}`; };
  tl.onchange = () => { tl.dragging = false; vid.currentTime = tl.value / 1000 * (vid.duration || 0); };
  $("#spd").onchange = e => vid.playbackRate = +e.target.value;
  $$("[data-skip]").forEach(b => b.onclick = () => vid.currentTime = Math.max(0, vid.currentTime + +b.dataset.skip));
  $("#fs").onclick = () => vid.requestFullscreen?.();
}

function activeSeg(t) {
  let idx = -1;
  for (let i = 0; i < DV.segs.length; i++) {
    if (DV.segs[i].start <= t + 0.05 && t < DV.segs[i].end) { idx = i; break; }
  }
  if (idx === DV.cur) return;
  DV.cur = idx;
  $$("#tr .seg.now").forEach(e => e.classList.remove("now"));
  const el = $(`#tr .seg[data-i="${idx}"]`);
  if (el) {
    el.classList.add("now");
    if ($("#follow")?.checked) scrollInto(el);
  }
}

function scrollInto(el) {
  const box = $("#tr");
  const top = el.offsetTop - box.offsetTop - box.clientHeight / 3;
  box.scrollTo({ top, behavior: "smooth" });
}

function seek(t, segIndex) {
  if (segIndex != null) {
    const el = $(`#tr .seg[data-i="${segIndex}"]`);
    if (el) { scrollInto(el); el.classList.add("now"); setTimeout(() => { if (DV.cur !== segIndex) el.classList.remove("now"); }, 1500); }
  }
  if (DV.video) {
    DV.video.currentTime = Math.max(0, t - 0.3);
    DV.video.play().catch(() => {});
    $("#vbox").scrollIntoView({ behavior: "smooth", block: "nearest" });
  } else {
    toast(`เวลา ${fmtTs(t)} · เลือกไฟล์วิดีโอในเครื่องเพื่อเปิดเล่น ณ เวลานี้`);
  }
}

/* ---------- Proof Read ข้อความบนวิดีโอ ---------- */
function proofreadHtml(v) {
  const o = v.ocr_results;
  if (!v.proofread && !o) return "";
  const hd = `<div class="hd"><h2>Proof Read ข้อความบนวิดีโอ</h2>`;
  if (!o) return `<div class="card">${hd}</div><div class="bd muted">ยังไม่มีผล OCR สำหรับคลิปนี้</div></div>`;
  const items = o.items || [];
  const bad = items.filter(i => i.issues?.length).length;
  const notes = (o.notes || []).map(n => `<div class="note warn" style="margin-bottom:10px">${esc(n)}</div>`).join("");
  return `<div class="card" id="pr">${hd}<span class="muted">พบข้อความ ${items.length} ช่วง · มีจุดที่ควรแก้ ${bad} ช่วง</span>
      <label class="hint row" style="margin-left:auto;gap:4px"><input type="checkbox" id="prBad" ${bad ? "checked" : ""}>แสดงเฉพาะที่มีจุดควรแก้</label></div>
    <div class="bd">${notes}
      <p class="hint" style="margin-top:0">อ่านตัวหนังสือจากภาพด้วย OCR (ไทย + อังกฤษ) แล้วให้ AI ชี้คำที่น่าจะสะกดผิด ·
        OCR อาจอ่านฟอนต์ตกแต่งผิดเอง จึงต้องดูภาพจริงประกอบทุกครั้ง (คลิกเวลาเพื่อเปิดวิดีโอ ณ จุดนั้น)</p>
      <div id="prList"></div></div></div>`;
}

function bindProofread(view) {
  const o = DV.v.ocr_results;
  if (!o || !$("#prList", view)) return;
  const items = o.items || [];
  const draw = () => {
    const only = $("#prBad").checked;
    const list = items.filter(i => !only || i.issues?.length);
    $("#prList").innerHTML = list.length ? `<table class="t"><thead><tr><th style="width:110px">เวลา</th><th>ข้อความบนวิดีโอ (OCR)</th><th>จุดที่ควรแก้</th></tr></thead><tbody>
      ${list.map(it => {
        const ranges = [];
        for (const is of it.issues || []) {
          const p = it.text.indexOf(is.wrong);
          if (p >= 0) ranges.push({ s: p, e: p + is.wrong.length, c: "ks" });
        }
        return `<tr><td><button class="ts-btn" data-t="${it.start}">${fmtTs(it.start)}</button>${it.end > it.start + 1 ? `<br><small class="muted">ถึง ${fmtTs(it.end)}</small>` : ""}</td>
          <td style="white-space:pre-wrap">${markRanges(it.text, ranges)}${it.low_confidence ? `<span class="lowtag">OCR ไม่มั่นใจ</span>` : ""}</td>
          <td>${(it.issues || []).map(is => `<div><s class="err-t">${esc(is.wrong)}</s> → <b style="color:var(--ok)">${esc(is.suggest)}</b>
            ${is.reason ? `<br><small class="muted">${esc(is.reason)}</small>` : ""}</div>`).join("") || (it.checked === false ? `<span class="badge b-gray">ยังไม่ได้ตรวจคำผิด</span>` : `<span class="badge b-ok">ไม่พบจุดผิด</span>`)}</td></tr>`;
      }).join("")}</tbody></table>`
      : `<div class="empty" style="padding:16px">${items.length ? "ไม่พบจุดที่ควรแก้" : "ไม่พบข้อความบนวิดีโอ"}</div>`;
  };
  $("#prBad").onchange = draw;
  draw();
}
