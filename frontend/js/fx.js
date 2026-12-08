/* พื้นหลังหิมะตกช้า ๆ แบบบางเบา (ไม่ลายตา)
   - เกล็ดหิมะน้อย โปร่ง เคลื่อนช้า มี 3 ระดับความลึก
   - หยุดเมื่อแท็บถูกซ่อน, จำกัด 30 fps เพื่อประหยัดเครื่อง
   - ผู้ใช้ที่ตั้ง "ลดการเคลื่อนไหว" ในระบบ หรือปิดในหน้าตั้งค่า จะเห็นภาพนิ่ง */
const SnowFX = (() => {
  const KEY = "kvc_fx_off";
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let cv, ctx, flakes = [], w = 0, h = 0, dpr = 1, raf = 0, last = 0, wind = 0, t = 0;

  function size() {
    dpr = Math.min(2, devicePixelRatio || 1);
    w = innerWidth; h = innerHeight;
    cv.width = w * dpr; cv.height = h * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const n = Math.round(Math.min(110, Math.max(40, w * h / 16000)));
    while (flakes.length < n) flakes.push(make(true));
    flakes.length = n;
  }
  function make(anywhere) {
    const z = Math.random();                 // 0 ไกล .. 1 ใกล้
    return {
      x: Math.random() * w, y: anywhere ? Math.random() * h : -10,
      r: 0.5 + z * 1.9, z,
      vy: 0.12 + z * 0.45, a: 0.10 + z * 0.42,
      ph: Math.random() * 6.28, sw: 0.15 + Math.random() * 0.35,
    };
  }
  function draw() {
    ctx.clearRect(0, 0, w, h);
    for (const f of flakes) {
      ctx.globalAlpha = f.a;
      ctx.beginPath();
      ctx.arc(f.x, f.y, f.r, 0, 6.283);
      ctx.fill();
    }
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
      if (f.y > h + 6) Object.assign(f, make(false));
      if (f.x > w + 6) f.x = -6; else if (f.x < -6) f.x = w + 6;
    }
    draw();
  }
  function start() {
    if (raf || reduce || localStorage.getItem(KEY)) { draw(); return; }
    last = performance.now();
    raf = requestAnimationFrame(step);
  }
  function stop() { cancelAnimationFrame(raf); raf = 0; }

  function init() {
    cv = document.getElementById("fx");
    if (!cv) return;
    ctx = cv.getContext("2d");
    ctx.fillStyle = "#eef3f7";
    size();
    addEventListener("resize", () => { size(); ctx.fillStyle = "#eef3f7"; draw(); });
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
