/* The robot. Drawn afresh for every frame at the screen's own resolution, so it is sharp at any
   size. Its visor is laid on a real sphere that turns towards the cursor; the eyes run ahead. */
const HUD = (() => {
  const S = { state: "IDLE", amp: 0, freq: null, mic: 0, paused: false, nick: "ROBOO" };
  const TINT = { IDLE: [110, 150, 255], LISTENING: [40, 215, 170], RECOGNISING: [255, 190, 70], THINKING: [170, 120, 255], PROCESSING: [255, 165, 70], SPEAKING: [60, 170, 255] };
  const at = { x: null, y: null };                       // the cursor, in page pixels
  const P = { yaw: 0, pitch: 0, ex: 0, ey: 0, open: 0, wide: 1, glow: .3, tint: [110, 150, 255], spin: 0, size: .86, talk: 0 };
  let cv, g, W = 0, H = 0, last = 0, blink = 2.5, happy = 0, moved = 0, before = "IDLE";
  const rgba = (c, a) => `rgba(${c.map(Math.round).join()},${a})`;
  const near = (v, to, speed, dt) => v + (to - v) * (1 - Math.exp(-speed * dt));
  const clamp = (v, n = 1) => Math.max(-n, Math.min(n, v));

  function face(g, cx, cy, R, o) {
    const sy = Math.sin(o.yaw), cyaw = Math.cos(o.yaw), sp = Math.sin(o.pitch), cp = Math.cos(o.pitch);
    const on = (u, v) => {                               // a point of the front, after the head has turned
      const z = Math.sqrt(Math.max(0, 1 - u * u - v * v)), z1 = z * cyaw - u * sy;
      return [cx + R * (u * cyaw + z * sy), cy + R * (v * cp + z1 * sp)];
    };
    const ring = (a, b, n = 2.75) => {
      g.beginPath();
      for (let i = 0; i < 120; i++) {
        const t = i / 120 * 2 * Math.PI, c = Math.cos(t), s = Math.sin(t);
        g.lineTo(...on(a * Math.sign(c) * Math.abs(c) ** (2 / n), b * Math.sign(s) * Math.abs(s) ** (2 / n)));
      }
      g.closePath();
    };
    // the head: glossy white, lavender in the shade
    const ball = () => { g.beginPath(); g.arc(cx, cy, R, 0, 7); };
    let f = g.createRadialGradient(cx - R * .22, cy - R * .5, R * .1, cx, cy - R * .05, R * 1.06);
    f.addColorStop(0, "#ffffff"); f.addColorStop(.5, "#f8f7fc"); f.addColorStop(.8, "#e6e6f3"); f.addColorStop(.94, "#cfd1e8"); f.addColorStop(1, "#b9bedd");
    ball(); g.fillStyle = f; g.fill();
    g.save(); ball(); g.clip();
    f = g.createLinearGradient(0, cy, 0, cy + R); f.addColorStop(0, "rgba(140,140,215,0)"); f.addColorStop(1, "rgba(140,140,215,.34)");
    g.fillStyle = f; g.fillRect(cx - R, cy, 2 * R, R);
    f = g.createRadialGradient(cx, cy + R * 1.05, 0, cx, cy + R * 1.05, R * .9);          // light from the floor
    f.addColorStop(0, rgba(o.tint, .30)); f.addColorStop(1, rgba(o.tint, 0)); g.fillStyle = f; g.fillRect(cx - R, cy, 2 * R, R);
    g.save(); g.translate(cx - R * .1 + sy * R * .12, cy - R * .79 + sp * R * .2); g.scale(1, .3);
    f = g.createRadialGradient(0, 0, 0, 0, 0, R * .5); f.addColorStop(0, "rgba(255,255,255,.95)"); f.addColorStop(1, "rgba(255,255,255,0)");
    g.fillStyle = f; g.fillRect(-R, -R, 2 * R, 2 * R); g.restore();
    // the coloured frame, sunk into the head
    const [mx, my] = on(0, 0);
    ring(.905, .645); g.fillStyle = "rgba(120,125,175,.38)"; g.fill();
    ring(.89, .63);
    if (g.createConicGradient) {
      f = g.createConicGradient(o.spin, mx, my);
      [["#14cdf2", 0], ["#1f86f8", .12], ["#2338ee", .25], ["#5a3df6", .36], ["#c94bf6", .48], ["#dc55f0", .53], ["#8d6cf2", .64], ["#3d6df4", .76], ["#24a9f6", .89], ["#14cdf2", 1]].forEach(([c, p]) => f.addColorStop(p, c));
    } else { f = g.createLinearGradient(cx - R, 0, cx + R, 0); f.addColorStop(0, "#dc55f0"); f.addColorStop(.5, "#2338ee"); f.addColorStop(1, "#14cdf2"); }
    g.save(); g.shadowColor = rgba(o.tint, .9); g.shadowBlur = R * (.04 + .22 * o.glow) * (o.dpr || 1); g.fillStyle = f; g.fill(); g.restore();
    ring(.868, .608); g.strokeStyle = "rgba(255,255,255,.28)"; g.lineWidth = R * .012; g.stroke();
    // black glass
    ring(.79, .505);
    f = g.createRadialGradient(mx - R * .3, my - R * .32, R * .05, mx, my, R * .95);
    f.addColorStop(0, "#20274a"); f.addColorStop(.45, "#0b0f20"); f.addColorStop(1, "#03040a"); g.fillStyle = f; g.fill();
    g.strokeStyle = "rgba(4,6,20,.55)"; g.lineWidth = R * .014; g.stroke();
    g.save(); ring(.775, .49); g.clip();
    f = g.createLinearGradient(mx - R * .5, my - R * .5, mx + R * .35, my + R * .25);
    f.addColorStop(0, "rgba(150,175,255,.24)"); f.addColorStop(1, "rgba(150,175,255,.02)");
    g.beginPath(); g.ellipse(mx - R * .12 - sy * R * .2, my - R * .62, R * .98, R * .55, -.1, 0, 7); g.fillStyle = f; g.fill();
    // the eyes
    for (const side of [-1, 1]) {
      const u = side * .37 + o.ex, v = -.03 + o.ey, [x, y] = on(u, v);
      const far = Math.max(.55, Math.cos(o.yaw + Math.asin(clamp(u, .95))) / Math.cos(Math.asin(.37)));       // narrower where the head turns away
      const rx = R * .148 * far * (2 - o.wide) ** .4, ry = R * .188 * o.wide * Math.max(.05, o.open);
      g.save(); g.shadowColor = "rgba(95,140,255,1)"; g.shadowBlur = R * (.13 + .1 * o.glow) * (o.dpr || 1);
      if (o.happy > .5) {
        g.strokeStyle = "#fff"; g.lineCap = "round"; g.lineWidth = R * .068;
        for (let k = 0; k < 2; k++) { g.beginPath(); g.ellipse(x, y + R * .06, rx * .95, R * .13, 0, Math.PI * 1.1, Math.PI * 1.9); g.stroke(); }
      } else {
        f = g.createRadialGradient(x, y, 0, x, y, Math.max(rx, ry));
        f.addColorStop(0, "#ffffff"); f.addColorStop(.72, "#ffffff"); f.addColorStop(1, "#d9e5ff"); g.fillStyle = f;
        for (let k = 0; k < 2; k++) { g.beginPath(); g.ellipse(x, y, rx, ry, 0, 0, 7); g.fill(); }
      }
      g.restore();
    }
    g.restore();
    g.restore();
  }

  function size() {
    const d = Math.min(3, window.devicePixelRatio || 1), b = cv.getBoundingClientRect();
    W = b.width; H = b.height; cv.width = Math.round(W * d); cv.height = Math.round(H * d); g.setTransform(d, 0, 0, d, 0, 0);
    P.dpr = d;
  }

  function frame(ms) {
    requestAnimationFrame(frame);
    if (S.paused || document.hidden || !W) { last = ms; return; }
    // Full speed while something moves; otherwise every second picture is enough.
    if (ms - moved > 900 && (S.state === "IDLE" || S.state === "LISTENING") && happy <= 0 && ms - last < 30) return;
    const t = ms / 1000, dt = Math.min(.05, (ms - last) / 1000); last = ms;
    const s = S.state, busy = s === "THINKING" || s === "PROCESSING" || s === "RECOGNISING";
    if (s !== before) { if (s !== "SPEAKING" && ["SPEAKING", "PROCESSING"].includes(before) && !busy) happy = 1.1; before = s; }
    happy = Math.max(0, happy - dt);
    const level = s === "SPEAKING" ? S.amp : s === "LISTENING" ? Math.min(1, S.mic * 1.5) : 0;
    P.talk = near(P.talk, level, 16, dt);
    const R0 = Math.min(W * .40, H * .365), cx = W / 2, cy = H * .435 + Math.sin(t * 1.25) * R0 * .022;
    const b = cv.getBoundingClientRect();
    let dx = at.x == null ? Math.sin(t * .5) * .3 : clamp((at.x - b.left - cx) / (innerWidth * .42)), dy = at.y == null ? 0 : clamp((at.y - b.top - cy) / (innerHeight * .46));
    P.yaw = near(P.yaw, dx * .36, 5.5, dt); P.pitch = near(P.pitch, dy * .28, 5.5, dt);
    P.ex = near(P.ex, dx * .13, 13, dt); P.ey = near(P.ey, dy * .13 - (busy ? .03 : 0), 13, dt);
    blink -= dt; if (blink < 0) blink = 2.2 + Math.random() * 3.8;
    const lid = blink < .16 ? Math.abs(blink / .08 - 1) : 1;
    P.open = near(P.open, 1, 7, dt);
    P.wide = near(P.wide, s === "LISTENING" ? 1.07 : busy ? .80 + .05 * Math.sin(t * 5) : 1 - P.talk * .16, 10, dt);
    P.glow = near(P.glow, s === "IDLE" ? .25 : .5 + P.talk * .9 + (busy ? .2 * Math.sin(t * 4) : 0), 8, dt);
    P.spin = busy ? P.spin + dt * 2.6 : near(P.spin % (2 * Math.PI), P.spin % (2 * Math.PI) > Math.PI ? 2 * Math.PI : 0, 4, dt);
    const want = TINT[s] || TINT.IDLE; P.tint = P.tint.map((v, i) => near(v, want[i], 6, dt));
    P.size = near(P.size, 1, 4, dt);
    const R = R0 * P.size * (1 + P.talk * .018);
    g.clearRect(0, 0, W, H);
    let f = g.createRadialGradient(cx, cy, R * .8, cx, cy, R * 1.42);                    // light around it
    f.addColorStop(0, rgba(P.tint, .20 + .25 * P.glow)); f.addColorStop(.45, rgba(P.tint, .07 + .1 * P.glow)); f.addColorStop(1, rgba(P.tint, 0));
    g.fillStyle = f; g.fillRect(0, 0, W, H);
    g.save(); g.translate(cx, H * .435 + R0 * 1.2); g.scale(1, .13);                     // its shadow
    f = g.createRadialGradient(0, 0, 0, 0, 0, R0 * .78); f.addColorStop(0, "rgba(30,36,90,.34)"); f.addColorStop(1, "rgba(30,36,90,0)");
    g.fillStyle = f; g.fillRect(-R0, -R0, 2 * R0, 2 * R0); g.restore();
    g.save(); g.translate(cx, cy); g.rotate(P.yaw * .10); g.translate(-cx, -cy);
    face(g, cx, cy, R, { ...P, open: P.open * lid, happy: happy > 0 && happy < 1 ? 1 : 0 });
    g.restore();
    document.documentElement.style.setProperty("--level", P.talk.toFixed(3));
  }

  return {
    S,
    look(x, y) { at.x = x; at.y = y; moved = performance.now(); },
    start() {
      cv = document.getElementById("robot"); g = cv.getContext("2d");
      size(); new ResizeObserver(size).observe(cv);
      window.addEventListener("pointermove", (e) => this.look(e.clientX, e.clientY));
      requestAnimationFrame(frame);
    },
    still(canvas, px, fill) {                            // the logo
      canvas.width = canvas.height = px;
      face(canvas.getContext("2d"), px / 2, px / 2, px / 2 * fill, { yaw: 0, pitch: 0, ex: 0, ey: 0, open: 1, wide: 1, glow: .25, spin: 0, tint: [110, 150, 255], happy: 0 });
    },
  };
})();
