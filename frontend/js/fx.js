/* พื้นหลังหิมะตกช้า ๆ สีขาวจาง (ไม่ลายตา)
   - เกล็ดไกล = จุดกลมเล็ก, เกล็ดใกล้ = เกล็ดหิมะ 6 แฉก หมุนช้า ๆ
   - หยุดเมื่อแท็บถูกซ่อน, จำกัด 30 fps เพื่อประหยัดเครื่อง
   - ผู้ใช้ที่ตั้ง "ลดการเคลื่อนไหว" ในระบบ หรือปิดในหน้าตั้งค่า จะเห็นภาพนิ่ง
   หมายเหตุ: การตั้งขนาด canvas จะล้างสีที่ตั้งไว้ จึงต้องตั้งสีใหม่ทุกครั้งที่วาด */
const SnowFX = (() => {
  const KEY = "kvc_fx_off";
  const COLOR = "255,255,255";
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let cv, ctx, flakes = [], w = 0, h = 0, dpr = 1, raf = 0, last = 0, wind = 0, t = 0;

  function size() {
    dpr = Math.min(2, devicePixelRatio || 1);
    w = innerWidth; h = innerHeight;
    cv.width = w * dpr; cv.height = h * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const n = Math.round(Math.min(120, Math.max(45, w * h / 15000)));
    while (flakes.length < n) flakes.push(make(true));
    flakes.length = n;
  }
  function make(anywhere) {
    const z = Math.random();                 // 0 ไกล .. 1 ใกล้
    const crystal = z > 0.62;                // เกล็ดใกล้วาดเป็น 6 แฉก
    return {
      x: Math.random() * w, y: anywhere ? Math.random() * h : -12,
      r: crystal ? 3 + z * 4 : 0.7 + z * 1.6, z, crystal,
      vy: 0.15 + z * 0.5, a: crystal ? 0.18 + z * 0.22 : 0.12 + z * 0.25,
      ph: Math.random() * 6.28, sw: 0.15 + Math.random() * 0.35,
      rot: Math.random() * 6.28, vr: (Math.random() - 0.5) * 0.012,
    };
  }
  function crystal(f) {
    const r = f.r, b = r * 0.38;
    ctx.save();
    ctx.translate(f.x, f.y);
    ctx.rotate(f.rot);
    ctx.beginPath();
    for (let k = 0; k < 6; k++) {
      ctx.moveTo(0, 0); ctx.lineTo(0, -r);
      // กิ่งเล็กสองข้างของแต่ละแฉก
      ctx.moveTo(0, -r * 0.55); ctx.lineTo(-b, -r * 0.55 - b);
      ctx.moveTo(0, -r * 0.55); ctx.lineTo(b, -r * 0.55 - b);
      ctx.rotate(Math.PI / 3);
    }
    ctx.stroke();
    ctx.restore();
  }
  function draw() {
    ctx.clearRect(0, 0, w, h);
    ctx.fillStyle = `rgb(${COLOR})`;
    ctx.strokeStyle = `rgb(${COLOR})`;
    ctx.lineWidth = 0.9;
    ctx.lineCap = "round";
    for (const f of flakes) {
      ctx.globalAlpha = f.a;
      if (f.crystal) crystal(f);
      else { ctx.beginPath(); ctx.arc(f.x, f.y, f.r, 0, 6.283); ctx.fill(); }
    }
    ctx.globalAlpha = 1;
  }
  function step(now) {
    raf = requestAnimationFrame(step);
    if (now - last < 33) return;              // ~30 fps
    const dt = Math.min(3, (now - last) / 16.7);
    last = now; t += dt * 0.004;
    wind = Math.sin(t) * 0.25;
    for (const f of flakes) {
      f.y += f.vy * dt;
      f.x += (Math.sin(f.ph += 0.01 * dt) * f.sw + wind * f.z) * dt;
      f.rot += f.vr * dt;
      if (f.y > h + 12) Object.assign(f, make(false));
      if (f.x > w + 12) f.x = -12; else if (f.x < -12) f.x = w + 12;
    }
    draw();
  }
  function start() {
    if (raf || reduce || localStorage.getItem(KEY)) { if (!localStorage.getItem(KEY)) draw(); return; }
    last = performance.now();
    raf = requestAnimationFrame(step);
  }
  function stop() { cancelAnimationFrame(raf); raf = 0; }

  function init() {
    cv = document.getElementById("fx");
    if (!cv) return;
    ctx = cv.getContext("2d");
    size();
    addEventListener("resize", () => { size(); if (!localStorage.getItem(KEY)) draw(); });
    document.addEventListener("visibilitychange", () => document.hidden ? stop() : start());
    start();
  }
  return {
    init,
    enabled: () => !localStorage.getItem(KEY),
    set(on) {
      on ? localStorage.removeItem(KEY) : localStorage.setItem(KEY, "1");
      stop();
      if (on) start(); else { ctx.clearRect(0, 0, w, h); }
    },
  };
})();
SnowFX.init();
