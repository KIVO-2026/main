/* ตัวแก้ไข Keyword (chips) และเงื่อนไข Compliance ใช้ร่วมกันหลายหน้า */

function keywordEditor(container, initial = []) {
  let list = uniqKeywords(initial);
  container.innerHTML = `
    <div class="chips" data-chips></div>
    <div class="row" style="margin-top:8px">
      <textarea data-in rows="2" style="min-height:44px" class="grow" placeholder="พิมพ์ Keyword แล้วกด Enter · วางหลายคำพร้อมกันได้ (คั่นด้วยบรรทัดใหม่หรือจุลภาค)"></textarea>
      <button type="button" class="btn" data-add>เพิ่ม</button>
    </div>
    <div class="row hint" style="margin-top:4px"><span data-count></span>
      <button type="button" class="linkbtn" data-clear style="margin-left:auto">ล้างทั้งหมด</button></div>`;
  const chips = $("[data-chips]", container), input = $("[data-in]", container);

  function render() {
    chips.innerHTML = list.length ? list.map((k, i) =>
      `<span class="chip" data-i="${i}"><span>${esc(k)}</span>
        <button type="button" title="แก้ไข" data-edit="${i}">✎</button>
        <button type="button" title="ลบ" data-del="${i}">×</button></span>`).join("")
      : `<span class="hint">ยังไม่มี Keyword</span>`;
    $("[data-count]", container).textContent = `${list.length} คำ`;
  }
  function add() {
    const items = splitKeywords(input.value);
    if (!items.length) return;
    const before = list.length;
    list = uniqKeywords([...list, ...items]);
    if (list.length > 200) { list = list.slice(0, 200); toast("ใส่ Keyword ได้ไม่เกิน 200 คำ", "err"); }
    const dup = items.length - (list.length - before);
    if (dup > 0) toast(`ข้ามคำซ้ำ ${dup} คำ`);
    input.value = "";
    render();
  }
  input.addEventListener("keydown", e => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); add(); }
  });
  $("[data-add]", container).onclick = add;
  $("[data-clear]", container).onclick = () => { list = []; render(); };
  chips.addEventListener("click", e => {
    const d = e.target.closest("[data-del]"), ed = e.target.closest("[data-edit]");
    if (d) { list.splice(+d.dataset.del, 1); render(); }
    if (ed) {
      const i = +ed.dataset.edit, chip = ed.closest(".chip");
      chip.innerHTML = `<input value="${esc(list[i])}" aria-label="แก้ไข Keyword">`;
      const inp = $("input", chip);
      inp.focus(); inp.select();
      const commit = () => {
        const v = inp.value.trim();
        if (v && !list.some((k, j) => j !== i && k.toLocaleLowerCase() === v.toLocaleLowerCase())) list[i] = v;
        else if (!v) list.splice(i, 1);
        render();
      };
      inp.addEventListener("keydown", ev => { if (ev.key === "Enter") commit(); if (ev.key === "Escape") render(); });
      inp.addEventListener("blur", commit);
    }
  });
  render();
  return {
    get: () => { if (input.value.trim()) add(); return [...list]; },
    set: l => { list = uniqKeywords(l || []); render(); },
  };
}

function rulesEditor(container, initial = []) {
  let rules = (initial || []).map(r => ({ ...r }));
  container.innerHTML = `<div class="rules" data-rules></div>
    <div class="row" style="margin-top:8px">
      <button type="button" class="btn sm" data-add="keyword_count">＋ นับจำนวน Keyword</button>
      <button type="button" class="btn sm" data-add="phrase">＋ ต้องพูดข้อความนี้</button>
      <button type="button" class="btn sm" data-add="semantic">＋ ต้องพูดถึงเรื่องนี้ (AI)</button>
    </div>
    <p class="hint" style="margin:6px 0 0">เงื่อนไขเชิงความหมายใช้ AI วิเคราะห์ และจะแสดงประโยคอ้างอิงพร้อมเวลาให้คนตรวจซ้ำเสมอ</p>`;
  const box = $("[data-rules]", container);

  function field(r, i) {
    if (r.type === "keyword_count") return `
      <input type="text" data-f="keyword" data-i="${i}" value="${esc(r.keyword || "")}" placeholder="Keyword เช่น Cabal Revolution">
      <input type="number" data-f="min_count" data-i="${i}" value="${r.min_count || 1}" min="1" max="1000" title="อย่างน้อยกี่ครั้ง">`;
    if (r.type === "phrase") return `<input class="full" type="text" data-f="phrase" data-i="${i}" value="${esc(r.phrase || "")}" placeholder="ข้อความที่ต้องพูด เช่น ดาวน์โหลดได้แล้ววันนี้">`;
    return `<input class="full" type="text" data-f="description" data-i="${i}" value="${esc(r.description || "")}" placeholder="อธิบายเงื่อนไข เช่น ต้องพูดถึงเว็บไซต์ Official ของเกม">`;
  }
  function render() {
    box.innerHTML = rules.length ? rules.map((r, i) => `<div class="rule">
        <span class="badge b-blue" style="justify-self:start">${RULE_T[r.type]}</span>
        <input type="text" data-f="label" data-i="${i}" value="${esc(r.label || "")}" placeholder="ชื่อเงื่อนไข (ไม่บังคับ)">
        ${field(r, i)}
        <button type="button" class="btn ghost sm danger" data-del="${i}" title="ลบเงื่อนไข">ลบ</button>
      </div>`).join("") : `<span class="hint">ยังไม่มีเงื่อนไข (ไม่บังคับ)</span>`;
  }
  box.addEventListener("input", e => {
    const f = e.target.dataset.f;
    if (!f) return;
    const r = rules[+e.target.dataset.i];
    r[f] = f === "min_count" ? Math.max(1, parseInt(e.target.value) || 1) : e.target.value;
  });
  box.addEventListener("click", e => {
    const d = e.target.closest("[data-del]");
    if (d) { rules.splice(+d.dataset.del, 1); render(); }
  });
  $$("[data-add]", container).forEach(b => b.onclick = () => {
    if (rules.length >= 50) return toast("ใส่เงื่อนไขได้ไม่เกิน 50 ข้อ", "err");
    rules.push({ type: b.dataset.add, label: "", keyword: "", min_count: 1, phrase: "", description: "" });
    render();
    const ins = $$("input[data-f]:not([data-f=label])", box);
    ins[ins.length - 1]?.focus();
  });
  render();
  return {
    /* คืนค่าเงื่อนไขที่กรอกครบ, โยน Error ถ้ามีช่องว่าง */
    get: () => rules.map(r => {
      const need = { keyword_count: "keyword", phrase: "phrase", semantic: "description" }[r.type];
      if (!String(r[need] || "").trim()) throw new Error("กรุณากรอกเงื่อนไขให้ครบ หรือกดลบเงื่อนไขที่ไม่ใช้");
      return { type: r.type, label: (r.label || "").trim(), keyword: (r.keyword || "").trim(),
        min_count: r.min_count || 1, phrase: (r.phrase || "").trim(), description: (r.description || "").trim() };
    }),
    set: l => { rules = (l || []).map(r => ({ ...r })); render(); },
  };
}

/* ตัวเลือกชุด Keyword: เลือกแล้วเติม keyword/rules ให้ editor */
async function templatePicker(select, kwEd, ruleEd) {
  let tpls = [];
  try { tpls = await API.templates(); } catch (e) { toast(e.message, "err"); }
  select.innerHTML = `<option value="">— ไม่ใช้ชุด Keyword —</option>` +
    tpls.map(t => `<option value="${t.id}">${esc(t.name)} (${t.keywords.length} คำ, ${t.rules.length} เงื่อนไข)</option>`).join("");
  select.onchange = () => {
    const t = tpls.find(x => x.id === select.value);
    if (t) { kwEd.set(t.keywords); ruleEd.set(t.rules); toast(`ใช้ชุด "${t.name}" แล้ว แก้ไขเพิ่มได้`); }
  };
  return tpls;
}
